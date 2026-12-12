#!/usr/bin/env python3
"""Install the same managed skill bundle into Claude and Codex; preserve other skills."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import sys

MANIFEST = ".agent-loop-install.json"
SOURCE = Path(__file__).resolve().parents[1] / "skills"


def hashes(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlinks are not supported in managed skills: {path}")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def install(destinations, check=False):
    names = sorted(p.name for p in SOURCE.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    expected = {name: hashes(SOURCE / name) for name in names}
    if len({p.resolve() for p in destinations}) != len(destinations):
        raise ValueError("Claude and Codex destinations must be different directories")
    for destination in destinations:
        if destination.is_symlink():
            raise ValueError(f"Skill destination must not be a symlink: {destination}")
        manifest = destination / MANIFEST
        previous = json.loads(manifest.read_text()) if manifest.exists() else {"skills": {}}
        for name, old in previous["skills"].items():
            if name not in names:
                raise ValueError(f"Managed skill removal requires explicit migration: {name}")
            if not (destination / name).is_dir() or hashes(destination / name) != old:
                raise ValueError(f"Managed skill was modified; preserve/reconcile before updating: {destination / name}")
        for name in names:
            target = destination / name
            if target.is_symlink() or (target.exists() and name not in previous["skills"]):
                raise ValueError(f"Unmanaged existing skill preserved: {target}")
            if check and (not target.is_dir() or hashes(target) != expected[name]):
                raise ValueError(f"Installation differs from this checkout: {target}")
    if check:
        return {"verified": True, "skills": len(names), "destinations": [str(p) for p in destinations]}
    # Stage both sets before changing either installation. Roll back installed directories on failure.
    stages, backups, changed = [], [], []
    manifests = {}
    try:
        for destination in destinations:
            destination.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix=".agent-loop-stage-", dir=destination))
            backup = Path(tempfile.mkdtemp(prefix=".agent-loop-backup-", dir=destination))
            stages.append(stage)
            backups.append(backup)
            manifests[destination] = (destination / MANIFEST).read_bytes() if (destination / MANIFEST).exists() else None
            for name in names:
                shutil.copytree(SOURCE / name, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                if hashes(stage / name) != expected[name]:
                    raise ValueError(f"Staging verification failed: {name}")
        for destination, stage, backup in zip(destinations, stages, backups):
            for name in names:
                target = destination / name
                existed = target.exists()
                if existed:
                    target.rename(backup / name)
                changed.append((target, backup / name, existed))
                (stage / name).rename(target)
        payload = json.dumps({"package": "agent-loop", "version": "0.1.0", "skills": expected}, indent=2) + "\n"
        for destination in destinations:
            (destination / MANIFEST).write_text(payload)
        for destination in destinations:
            for name in names:
                if hashes(destination / name) != expected[name]:
                    raise ValueError(f"Final verification failed: {destination / name}")
    except Exception:
        for target, backup, existed in reversed(changed):
            if target.exists():
                shutil.rmtree(target)
            if existed and backup.exists():
                backup.rename(target)
        for destination, data in manifests.items():
            manifest = destination / MANIFEST
            if data is None:
                manifest.unlink(missing_ok=True)
            else:
                manifest.write_bytes(data)
        raise
    finally:
        for directory in stages + backups:
            shutil.rmtree(directory, ignore_errors=True)
    return {"installed": True, "skills": len(names), "destinations": [str(p) for p in destinations]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-dir", type=Path, default=Path.home() / ".codex/skills")
    parser.add_argument("--claude-dir", type=Path, default=Path.home() / ".claude/skills")
    parser.add_argument("--check", action="store_true", help="Verify parity without modifying files")
    args = parser.parse_args()
    try:
        print(json.dumps(install([args.codex_dir, args.claude_dir], args.check), indent=2))
    except (ValueError, OSError) as exc:
        print(f"Install stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
