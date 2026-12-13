"""Shared primitives: versions, errors, atomic JSON, hashing, Git, settings."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from loop_platform import file_lock

# Package version: changes with every release. Only this file and the installer's
# manifest carry it; the installer reads it from here.
VERSION = "0.3.1"
# Run-state format: changes only when saved run state stops being readable by
# this helper. A package bump that keeps the format leaves active runs usable.
STATE_FORMAT = 1
MODES = ("design", "implementation", "research", "learning")
SCRIPTS = Path(__file__).resolve().parent
TEMPLATES = SCRIPTS.parent / "templates"


class LoopError(Exception):
    """A refused command. `reason`, when set, is a stable machine-readable code."""

    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LoopError(f"Cannot read JSON at {path}: {exc}") from exc


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if result.returncode:
        raise LoopError(result.stderr.strip() or "Git command failed")
    return result.stdout.strip()


def inside(path, root):
    path, root = Path(path).resolve(), Path(root).resolve()
    if not path.is_relative_to(root):
        raise LoopError(f"Path must stay inside {root}: {path}")
    return path


@contextmanager
def locked(directory, wait=0.0):
    """Exclusive lock; retries for up to `wait` seconds before failing fast."""
    deadline = time.monotonic() + wait
    while True:
        manager = file_lock(Path(directory) / ".lock")
        try:
            manager.__enter__()
            break
        except OSError as exc:
            if time.monotonic() >= deadline:
                raise LoopError(f"Resource busy: {directory}. Retry after the owning command finishes") from exc
            time.sleep(0.1)
    try:
        yield
    finally:
        manager.__exit__(None, None, None)


def template(name):
    return (TEMPLATES / name).read_text(encoding="utf-8")


# Built-in defaults < personal defaults file < project profile < command line.
BUILTIN_DEFAULTS = {
    "default_max_rounds": 3,
    "review": {
        "require_different_model": False,
        "require_different_host": False,
        # Author host -> reviewer host. Applied when the author's host is known.
        "routing": {"claude": "codex", "codex": "claude"},
    },
    "hosts": {
        "codex": {"extra_args": []},
        "claude": {"extra_args": []},
    },
}


def user_home():
    """Folder for personal agent-loop files; AGENT_LOOP_HOME overrides it."""
    base = os.environ.get("AGENT_LOOP_HOME")
    return Path(base) if base else Path.home() / ".agent-loop"


def user_defaults_path():
    return user_home() / "defaults.json"


def merge(base, override):
    result = dict(base)
    for key, value in override.items():
        result[key] = merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else value
    return result


def effective_settings(profile=None):
    path = user_defaults_path()
    personal = read_json(path) if path.exists() else {}
    if not isinstance(personal, dict):
        raise LoopError(f"{path} must contain a JSON object")
    settings = merge(BUILTIN_DEFAULTS, personal)
    if profile:
        settings = merge(settings, {k: profile[k] for k in ("default_max_rounds", "review", "hosts") if k in profile})
    rounds = settings["default_max_rounds"]
    if type(rounds) is not int or not 1 <= rounds <= 100:
        raise LoopError("default_max_rounds must be 1..100")
    return settings
