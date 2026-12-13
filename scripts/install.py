#!/usr/bin/env python3
"""Install, inspect, repair, or remove matching managed skills in both hosts."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import sys
import re
import uuid

MANIFEST = ".agent-loop-install.json"
SOURCE = Path(__file__).resolve().parents[1] / "skills"


def package_version():
    text = (SOURCE / "loop-orchestrator/scripts/loop_core.py").read_text(encoding="utf-8")
    return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)


def hashes(root):
    if root.is_symlink():
        raise ValueError(f"Managed skill is a symlink: {root}")
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlinks are not supported in managed skills: {path}")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def install(destinations, check=False, repair=False, uninstall=False, plan=False):
    names = sorted(p.name for p in SOURCE.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    expected = {} if uninstall else {name: hashes(SOURCE / name) for name in names}
    if len({p.resolve() for p in destinations}) != len(destinations):
        raise ValueError("Claude and Codex destinations must differ")
    inventories, conflicts = {}, []
    for destination in destinations:
        if destination.is_symlink():
            raise ValueError(f"Destination must not be a symlink: {destination}")
        manifest = destination / MANIFEST
        previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {"skills": {}}
        inventories[destination] = previous["skills"]
        for name, old in previous["skills"].items():
            if Path(name).name != name or not name.startswith("loop-"):
                raise ValueError("Invalid managed skill name in manifest")
            target = destination / name
            if not target.is_dir() or hashes(target) != old:
                conflicts.append(str(target))
        for name in expected:
            target = destination / name
            if target.is_symlink() or (target.exists() and name not in previous["skills"]):
                raise ValueError(f"Unmanaged existing skill preserved: {target}. Move/rename it explicitly")
            if check and (not target.is_dir() or hashes(target) != expected[name]):
                raise ValueError(f"Installation differs: {target}. Inspect --plan, then --repair")
        if check and set(previous["skills"]) != set(expected):
            raise ValueError("Managed skill set differs; run the installer to migrate")
    if plan:
        return {"conflicts": conflicts, "desired_skills": sorted(expected), "removals": {str(p): sorted(set(old) - set(expected)) for p, old in inventories.items()}, "repair": "--repair archives managed edits before replacement/removal"}
    if conflicts and not repair:
        raise ValueError("Managed edits/removals preserved: " + ", ".join(conflicts) + ". Use --plan; --repair archives old content and restores the package")
    if check:
        return {"verified": True, "skills": len(names), "destinations": [str(p) for p in destinations]}
    stages, backups, changed, manifests, archives = [], [], [], {}, []
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    try:
        for destination in destinations:
            destination.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix=".agent-loop-stage-", dir=destination))
            backup = Path(tempfile.mkdtemp(prefix=".agent-loop-backup-", dir=destination))
            stages.append(stage)
            backups.append(backup)
            manifests[destination] = (destination / MANIFEST).read_bytes() if (destination / MANIFEST).exists() else None
            for name in expected:
                shutil.copytree(SOURCE / name, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                if hashes(stage / name) != expected[name]:
                    raise ValueError(f"Staging verification failed: {name}")
        for destination, stage, backup in zip(destinations, stages, backups):
            for name in sorted(set(inventories[destination]) | set(expected)):
                target = destination / name
                existed = target.exists()
                if existed:
                    target.rename(backup / name)
                changed.append((target, backup / name, existed))
                if name in expected:
                    (stage / name).rename(target)
        payload = json.dumps({"package": "agent-loop", "version": package_version(), "skills": expected}, indent=2) + "\n"
        for destination in destinations:
            if uninstall:
                (destination / MANIFEST).unlink(missing_ok=True)
            else:
                (destination / MANIFEST).write_text(payload, encoding="utf-8")
            for name in expected:
                if hashes(destination / name) != expected[name]:
                    raise ValueError(f"Final verification failed: {destination / name}")
        for destination, backup in zip(destinations, backups):
            if any(backup.iterdir()):
                archive = destination / ".agent-loop-backups" / stamp
                archives.append(archive)
                shutil.copytree(backup, archive)
                if manifests[destination] is not None:
                    (archive / MANIFEST).write_bytes(manifests[destination])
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
        for archive in archives:
            shutil.rmtree(archive, ignore_errors=True)
        raise
    finally:
        for directory in stages + backups:
            shutil.rmtree(directory, ignore_errors=True)
    return {"uninstalled" if uninstall else "installed": True, "skills": len(expected), "destinations": [str(p) for p in destinations], "backups": [str(p) for p in archives]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-dir", type=Path, default=Path.home() / ".codex/skills")
    parser.add_argument("--claude-dir", type=Path, default=Path.home() / ".claude/skills")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--uninstall", action="store_true")
    parser.add_argument("--repair", action="store_true", help="Archive managed edits and restore/remove package copies")
    args = parser.parse_args()
    try:
        print(json.dumps(install([args.codex_dir, args.claude_dir], args.check, args.repair, args.uninstall, args.plan), indent=2))
    except (ValueError, OSError) as exc:
        print(f"Install stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
