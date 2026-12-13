"""Capture worker identity from host receipts; no identity can be attested by local files."""
import json
from pathlib import Path
import subprocess
from loop_platform import process_options, terminate_tree


def parse_receipt(host, text):
    if host == "codex":
        events = [json.loads(line) for line in text.splitlines() if line.strip().startswith("{")]
        ids = {e["thread_id"] for e in events if e.get("type") == "thread.started" and e.get("thread_id")}
        models = {e["model"] for e in events if isinstance(e.get("model"), str)}
        if len(ids) != 1:
            raise ValueError("Codex receipt must identify exactly one started thread")
        return {"session_id": ids.pop(), "model": next(iter(models)) if len(models) == 1 else None}
    value = json.loads(text)
    if host == "native":
        identifier = value.get("task_name")
    elif host == "claude":
        identifier = value.get("session_id")
    elif host == "t3":
        value = value.get("thread", value)
        identifier = value.get("id", value.get("threadId"))
    else:
        raise ValueError("Unsupported worker host")
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Host receipt does not contain a session identity")
    return {"session_id": identifier, "model": value.get("model") if isinstance(value.get("model"), str) else None}


def launch_codex(workspace, prompt, destination, model=None, writable=False, timeout=900):
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError("Worker timeout must be 1..86400 seconds")
    destination.mkdir(parents=True, exist_ok=False)
    argv = ["codex", "exec", "--json", "--ephemeral", "--color", "never", "--skip-git-repo-check", "--sandbox", "workspace-write" if writable else "read-only", "-C", str(workspace), "-o", str(destination / "result.txt")]
    if model:
        argv += ["--model", model]
    argv.append("-")
    with (destination / "events.jsonl").open("wb") as stdout, (destination / "stderr.log").open("wb") as stderr:
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, **process_options())
        try:
            process.communicate(prompt.encode(), timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            terminate_tree(process)
            raise
    if process.returncode:
        raise ValueError(f"Worker exited {process.returncode}; inspect {destination / 'stderr.log'}")
    identity = parse_receipt("codex", (destination / "events.jsonl").read_text(encoding="utf-8"))
    return {**identity, "requested_model": model, "host": "codex", "provenance": "captured-launch", "argv": argv, "receipt": str(destination / "events.jsonl"), "result": str(destination / "result.txt")}
