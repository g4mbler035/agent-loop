"""Worker identity from host receipts, and synchronous launch of CLI workers.

Local files cannot attest identity. Receipts make the process auditable; they
are optional for native subagents and recorded automatically for launches.
"""
import json
import shutil
import subprocess

from loop_platform import process_options, resolve_argv, terminate_tree

HOSTS = ("native", "codex", "claude", "t3")
LAUNCHABLE = ("codex", "claude")
# Tools a reviewer or checker may use in Claude Code: read, search, run commands.
CLAUDE_READ_TOOLS = "Read Grep Glob WebSearch WebFetch Bash"
CLAUDE_DENY_WRITES = "Edit Write NotebookEdit"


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
        if not model and isinstance(usage, dict) and len(usage) == 1:
            model = next(iter(usage))
    elif host == "t3":
        value = value.get("thread", value)
        identifier = value.get("id", value.get("threadId"))
    else:
        raise ValueError("Unsupported worker host")
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Host receipt does not contain a session identity")
    return {"session_id": identifier, "model": model}


def launch_argv(host, workspace, destination, model, writable, extra_args):
    if host == "codex":
        argv = ["codex", "exec", "--json", "--ephemeral", "--color", "never", "--skip-git-repo-check",
                "--sandbox", "workspace-write" if writable else "read-only", "-C", str(workspace), "-o", str(destination / "result.txt")]
        if model:
            argv += ["--model", model]
        return argv + list(extra_args) + ["-"]
    if host == "claude":
        argv = ["claude", "-p", "--output-format", "json", "--no-session-persistence"]
        if writable:
            argv += ["--permission-mode", "acceptEdits", "--allowedTools", CLAUDE_READ_TOOLS + " Edit Write"]
        else:
            argv += ["--allowedTools", CLAUDE_READ_TOOLS, "--disallowedTools", CLAUDE_DENY_WRITES]
        if model:
            argv += ["--model", model]
        return argv + list(extra_args)
    raise ValueError(f"{host} workers cannot be launched by the helper; register their receipt instead")


def launch(host, workspace, prompt, destination, model=None, writable=False, timeout=900, extra_args=()):
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError("Worker timeout must be 1..86400 seconds")
    if not shutil.which(host):
        raise ValueError(f"{host} CLI is not installed or not on PATH")
    destination.mkdir(parents=True, exist_ok=False)
    argv = launch_argv(host, workspace, destination, model, writable, extra_args)
    output = destination / ("events.jsonl" if host == "codex" else "result.json")
    with output.open("wb") as stdout, (destination / "stderr.log").open("wb") as stderr:
        process = subprocess.Popen(resolve_argv(argv), cwd=str(workspace), stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, **process_options())
        try:
            process.communicate(prompt.encode(), timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            terminate_tree(process)
            raise
    if process.returncode:
        raise ValueError(f"Worker exited {process.returncode}; inspect {destination / 'stderr.log'}")
    text = output.read_text(encoding="utf-8")
    identity = parse_receipt(host, text)
    if host == "claude":
        (destination / "result.txt").write_text(str(json.loads(text).get("result", "")), encoding="utf-8")
    return {**identity, "requested_model": model, "host": host, "provenance": "captured-launch", "argv": argv,
            "receipt": str(output), "result": str(destination / "result.txt")}


def route_reviewer(settings, author_host):
    """Reviewer host for an author host under the routing table, or None."""
    return settings.get("review", {}).get("routing", {}).get(author_host) if author_host else None
