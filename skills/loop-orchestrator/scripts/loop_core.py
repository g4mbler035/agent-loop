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
VERSION = "0.4.0"
# Run-state format: changes only when saved run state stops being readable by
# this helper. A package bump that keeps the format leaves active runs usable.
STATE_FORMAT = 2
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


# Built-in < global config < project config < feature < command line.
SETTING_KEYS = ("default_max_rounds", "max_red_gates", "review", "hosts")
BUILTIN_DEFAULTS = {
    "default_max_rounds": 3,
    # Consecutive red gates before the run blocks; a red gate spends no round.
    "max_red_gates": 3,
    "review": {
        "require_different_model": False,
        "require_different_host": False,
        # Author host -> reviewer host. Applied when the author's host is known.
        "routing": {"claude": "codex", "codex": "claude"},
        # What an unattended run does at a design checkpoint: block or continue.
        "checkpoint": {"unattended": "block"},
        # review --normalize: severity word -> blocking|advisory. Unknown words are blocking.
        "normalize": {"severity": {"critical": "blocking", "high": "blocking", "blocking": "blocking", "major": "blocking",
                                   "medium": "advisory", "low": "advisory", "minor": "advisory", "info": "advisory",
                                   "advisory": "advisory", "nit": "advisory"}},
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


def user_config_path():
    return user_home() / "config.toml"


def merge(base, override):
    result = dict(base)
    for key, value in override.items():
        result[key] = merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else value
    return result


def _flatten(value, prefix=""):
    if isinstance(value, dict) and value:
        items = {}
        for key, child in value.items():
            items.update(_flatten(child, f"{prefix}.{key}" if prefix else key))
        return items
    return {prefix: value}


def setting_layers(profile=None, feature=None):
    """(layer name, settings dict) from lowest to highest precedence."""
    import tomllib
    path = user_config_path()
    personal = {}
    if path.exists():
        try:
            personal = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise LoopError(f"Cannot read TOML at {path}: {exc}") from exc
    layers = [("built-in", BUILTIN_DEFAULTS), ("global", personal)]
    for name, source in (("project", profile), ("feature", feature)):
        if source:
            layers.append((name, {k: source[k] for k in SETTING_KEYS if k in source}))
    return layers


def effective_settings(profile=None, feature=None, sources=False):
    settings, origin = {}, {}
    for name, layer in setting_layers(profile, feature):
        settings = merge(settings, {k: layer[k] for k in SETTING_KEYS if k in layer})
        origin.update({key: name for key in _flatten({k: layer[k] for k in SETTING_KEYS if k in layer})})
    for key in ("default_max_rounds", "max_red_gates"):
        value = settings[key]
        if type(value) is not int or not 1 <= value <= 100:
            raise LoopError(f"{key} must be 1..100")
    if settings["review"]["checkpoint"].get("unattended") not in ("block", "continue"):
        raise LoopError("review.checkpoint.unattended must be block or continue")
    if sources:
        flat = _flatten(settings)
        return settings, {key: {"value": flat[key], "from": origin.get(key, "built-in")} for key in sorted(flat)}
    return settings
