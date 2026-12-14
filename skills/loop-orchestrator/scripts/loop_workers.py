"""Worker identity from host receipts, and synchronous launch of CLI workers.

Local files cannot attest identity. Receipts make the process auditable; they
are optional for native subagents and recorded automatically for launches.
"""
import json
import re
import shutil
import subprocess

from loop_platform import process_options, resolve_argv, terminate_tree

HOSTS = ("native", "codex", "claude", "t3")
LAUNCHABLE = ("codex", "claude")
ACCESS = ("author", "review", "acceptance", "read")
CLAUDE_READ_TOOLS = ["Read", "Grep", "Glob", "WebSearch", "WebFetch"]
# Read-only Git, allowed for every evaluator.
CLAUDE_GIT_READ = ["Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(git status:*)", "Bash(git grep:*)", "Bash(git blame:*)"]
# Working-tree-only experiments inside the scratch worktree. Nothing here
# writes refs: no stash, no checkout (which can create branches).
CLAUDE_GIT_SCRATCH = ["Bash(git apply:*)", "Bash(git revert --no-commit:*)", "Bash(git restore:*)"]
CLAUDE_DENY = ["Edit", "Write", "NotebookEdit", "Bash(git commit:*)", "Bash(git push:*)", "Bash(git remote:*)",
               "Bash(git stash:*)", "Bash(git checkout:*)", "Bash(git branch:*)", "Bash(git tag:*)", "Bash(git reset:*)",
               "Bash(gh:*)", "Bash(rm:*)"]


# Phrases hosts use when an account has no usage, credits, or rate budget left.
LIMIT_PATTERN = re.compile(r"usage[ _]limit|rate[ _]limit|quota|credit balance|insufficient[ _](?:credits|funds|quota)"
                           r"|out of credits|too many requests|\b429\b|limit reached", re.IGNORECASE)
# Notices hosts print as errors although the run continues.
HOST_NOTICES = ("Skill descriptions were shortened", "Model metadata for")


class WorkerUnavailable(ValueError):
    """The host refused to work: no usage, credits, or rate budget left."""


def failure_text(host, output, stderr):
    """The host's own explanation of a failed run, newest message last."""
    messages = []
    if output.exists():
        text = output.read_text(encoding="utf-8", errors="replace")
        if host == "codex":
            for line in text.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                item = event.get("item") if isinstance(event.get("item"), dict) else {}
                for message in (event.get("message"), (event.get("error") or {}).get("message") if isinstance(event.get("error"), dict) else None, item.get("message") if item.get("type") == "error" else None):
                    if isinstance(message, str) and not message.startswith(HOST_NOTICES):
                        messages.append(message)
        else:
            try:
                value = json.loads(text)
                if isinstance(value, dict) and value.get("is_error"):
                    messages.append(str(value.get("result") or value.get("subtype") or "error"))
            except ValueError:
                messages.append(text[-2000:])
    if stderr.exists():
        tail = stderr.read_text(encoding="utf-8", errors="replace").strip()[-2000:]
        if tail:
            messages.append(tail)
    unique = list(dict.fromkeys(m.strip() for m in messages if m.strip()))
    return " | ".join(unique[-3:]) or "no error message"


def bash_prefix(argv):
    return f"Bash({' '.join(argv)}:*)"


def parse_receipt(host, text):
    if host == "codex":
        events = [json.loads(line) for line in text.splitlines() if line.strip().startswith("{")]
        ids = {e["thread_id"] for e in events if e.get("type") == "thread.started" and e.get("thread_id")}
        models = {e["model"] for e in events if isinstance(e.get("model"), str)}
        if len(ids) != 1:
            raise ValueError("Codex receipt must identify exactly one started thread")
        return {"session_id": ids.pop(), "model": next(iter(models)) if len(models) == 1 else None}
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Host receipt must be a JSON object")
    model = value.get("model") if isinstance(value.get("model"), str) else None
    if host == "native":
        identifier = value.get("task_name", value.get("session_id"))
    elif host == "claude":
        identifier = value.get("session_id")
        usage = value.get("modelUsage")
        if not model and isinstance(usage, dict) and usage:
            # Claude Code often uses a small helper model beside the main one;
            # the main model is the one that produced the most output.
            def output(name):
                entry = usage[name] if isinstance(usage[name], dict) else {}
                return (entry.get("outputTokens") or 0, entry.get("costUSD") or 0)
            model = max(usage, key=output)
    elif host == "t3":
        value = value.get("thread", value)
        identifier = value.get("id", value.get("threadId"))
    else:
        raise ValueError("Unsupported worker host")
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Host receipt does not contain a session identity")
    return {"session_id": identifier, "model": model}


def launch_argv(host, workspace, destination, model, access, extra_args, commands=(), read_dirs=(), write_dirs=(), network=False, resume=None):
    """Command line for a worker. `access`:
    - author: writes the candidate in its workspace;
    - review: code reviewer in a disposable worktree of the candidate; runs the
      project's checks and working-tree Git experiments, never writes refs;
    - acceptance: like review, plus the profile's acceptance commands, the
      helper itself (to register and clean resources), and optional network;
    - read: evaluator of a non-code artifact; reads and searches only.
    `commands` are argv prefixes the evaluator may run (Claude allowlist)."""
    if access not in ACCESS:
        raise ValueError("Unknown worker access")
    if host == "codex":
        # workspace-write confines writes to -C (plus --add-dir) and blocks network unless enabled.
        sandbox = "read-only" if access == "read" else "workspace-write"
        if resume:
            # A resumed session keeps its sandbox; Codex finds it by id from the same folder.
            return ["codex", "exec", "resume", "--json", "--skip-git-repo-check", "-o", str(destination / "result.txt"),
                    "-c", f"sandbox_mode={sandbox}", *(["--model", model] if model else []), *extra_args, resume, "-"]
        # Sessions persist so later rounds can resume them.
        argv = ["codex", "exec", "--json", "--color", "never", "--skip-git-repo-check",
                "--sandbox", sandbox, "-C", str(workspace), "-o", str(destination / "result.txt")]
        for directory in write_dirs:
            argv += ["--add-dir", str(directory)]
        if network and sandbox == "workspace-write":
            argv += ["-c", "sandbox_workspace_write.network_access=true"]
        if model:
            argv += ["--model", model]
        return argv + list(extra_args) + ["-"]
    if host == "claude":
        argv = ["claude", "-p", "--output-format", "json"] + (["--resume", resume] if resume else [])
        if access == "author":
            argv += ["--permission-mode", "acceptEdits", "--allowedTools", *CLAUDE_READ_TOOLS, "Edit", "Write", "Bash"]
        else:
            # dontAsk denies every tool call not on the allowlist.
            allowed = CLAUDE_READ_TOOLS + CLAUDE_GIT_READ
            if access in ("review", "acceptance"):
                allowed += CLAUDE_GIT_SCRATCH + [bash_prefix(c) for c in commands]
            argv += ["--permission-mode", "dontAsk", "--allowedTools", *allowed, "--disallowedTools", *CLAUDE_DENY]
        for directory in list(read_dirs) + list(write_dirs):
            argv += ["--add-dir", str(directory)]
        if model:
            argv += ["--model", model]
        return argv + list(extra_args)
    raise ValueError(f"{host} workers cannot be launched by the helper; register their receipt instead")


def launch(host, workspace, prompt, destination, model=None, access="read", timeout=900, extra_args=(), commands=(), read_dirs=(), write_dirs=(), network=False, resume=None):
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError("Worker timeout must be 1..86400 seconds")
    if not shutil.which(host):
        raise ValueError(f"{host} CLI is not installed or not on PATH")
    destination.mkdir(parents=True, exist_ok=True)
    argv = launch_argv(host, workspace, destination, model, access, extra_args, commands, read_dirs, write_dirs, network, resume)
    output = destination / ("events.jsonl" if host == "codex" else "result.json")
    with output.open("wb") as stdout, (destination / "stderr.log").open("wb") as stderr:
        process = subprocess.Popen(resolve_argv(argv), cwd=str(workspace), stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, **process_options())
        try:
            process.communicate(prompt.encode(), timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            terminate_tree(process)
            raise
    if process.returncode:
        reason = failure_text(host, output, destination / "stderr.log")
        if LIMIT_PATTERN.search(reason):
            raise WorkerUnavailable(f"{host} is out of usage, credits, or rate limit: {reason}")
        raise ValueError(f"{host} worker exited {process.returncode}: {reason} (logs: {output.name}, stderr.log in {destination})")
    text = output.read_text(encoding="utf-8")
    identity = parse_receipt(host, text)
    if host == "claude":
        (destination / "result.txt").write_text(str(json.loads(text).get("result", "")), encoding="utf-8")
    if not model and "--model" in extra_args[:-1]:
        model = extra_args[list(extra_args).index("--model") + 1]  # Set in profile hosts.HOST.extra_args.
    if not identity.get("model") and model:
        identity["model"] = model
        identity["model_source"] = "requested"
    return {**identity, "requested_model": model, "host": host, "provenance": "captured-launch", "access": access, "argv": argv,
            "receipt": str(output), "result": str(destination / "result.txt")}


def route_reviewer(settings, author_host):
    """Reviewer host for an author host under the routing table, or None."""
    return settings.get("review", {}).get("routing", {}).get(author_host) if author_host else None
