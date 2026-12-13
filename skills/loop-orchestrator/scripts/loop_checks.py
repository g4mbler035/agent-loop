"""Gate execution and owned-resource absence checks."""
from __future__ import annotations

from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import subprocess
import sys

from loop_core import LoopError, digest, git, inside, locked, now
from loop_platform import process_options, resolve_argv, terminate_tree
from loop_schema import validate_profile

ABSENCE_KINDS = ("path", "docker-container", "docker-volume", "docker-network")


def gate_preflight(profile, workspace):
    missing = [kind for kind, policy in profile["gate_policy"].items()
               if policy["required"] and not any(c["kind"] == kind and c.get("required", True) for c in profile["checks"])]
    for check in profile["checks"]:
        if not inside(Path(workspace) / check.get("cwd", "."), workspace).is_dir():
            raise LoopError(f'Check directory is missing: {check["id"]}')
    if not profile["checks"] and not missing and not str(profile.get("no_gate_reason", "")).strip():
        missing.append("no_gate_reason: explicitly justify a gate-free profile")
    return missing


def changed_files(profile, workspace):
    """Files changed against the merge base with base_branch, deletions excluded."""
    base = profile.get("base_branch")
    if not base:
        raise LoopError("changed_only checks need base_branch in the project config")
    for ref in ("origin/" + base, base):
        try:
            start = git(workspace, "merge-base", "HEAD", ref)
            break
        except LoopError:
            continue
    else:
        raise LoopError(f"base_branch {base} not found")
    listing = git(workspace, "diff", "--name-only", "--diff-filter=d", start, "HEAD")
    return [line for line in listing.splitlines() if line]


def expand(argv, files):
    """argv with "{files}" replaced; one argv per chunk on Windows (command-line length)."""
    size = 50 if os.name == "nt" else len(files) or 1
    return [[part for item in argv for part in (chunk if item == "{files}" else [item])]
            for chunk in (files[i:i + size] for i in range(0, len(files), size))]


def run_one(argv, cwd, stream, timeout):
    process = subprocess.Popen(resolve_argv(argv), cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, **process_options())
    try:
        return process.wait(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        terminate_tree(process)
        raise


def run_checks(profile, workspace, destination, state=None, baseline=False):
    """Run the gates. At baseline a missing created_by_run check is `pending`;
    a changed_only check with no changed files is `not_applicable`. Neither counts."""
    validate_profile(profile)
    destination.mkdir(parents=True, exist_ok=True)
    missing = gate_preflight(profile, workspace)
    results = []
    for check in profile["checks"]:
        cwd = inside(Path(workspace) / check.get("cwd", "."), workspace)
        log = destination / f'{check["id"]}.log'
        outcome = {"id": check["id"], "kind": check["kind"], "required": check.get("required", True), "argv": check["argv"], "log": str(log), "started_at": now()}
        commands = [check["argv"]]
        if check.get("changed_only"):
            files = changed_files(profile, workspace)
            outcome["files"] = files
            commands = expand(check["argv"], files)
        with ExitStack() as stack:
            if state:
                names = ["workspace-" + digest(str(Path(workspace).resolve()))] + check.get("resources", [])
                for name in sorted(set(names)):
                    stack.enter_context(locked(state / "locks" / name))
            stream = stack.enter_context(log.open("wb"))
            if not commands:
                outcome.update(status="not_applicable", reason="no changed files")
            try:
                codes = [run_one(argv, cwd, stream, check.get("timeout_seconds", 300)) for argv in commands]
                if commands:
                    outcome.update(status="pass" if not any(codes) else "fail", exit_code=max(codes))
            except subprocess.TimeoutExpired:
                outcome.update(status="not_checked", error="Timed out")
            except OSError as exc:
                outcome.update(status="not_checked", error=str(exc))
        if baseline and check.get("created_by_run") and outcome["status"] != "pass":
            outcome.update(status="pending", reason="created by the run; required at submit")
        outcome["finished_at"] = now()
        results.append(outcome)
    counted = [r for r in results if r["status"] not in ("pending", "not_applicable")]
    passed = not missing and bool(results) and all(r["status"] == "pass" for r in counted if r["required"])
    status = "pass" if passed else "not_applicable" if not results and not missing else "fail"
    return {"status": status, "missing_required_kinds": missing, "checks": results, "profile_digest": digest(profile), "finished_at": now()}


def absence_argv(kind, name, project, root):
    """argv that exits 0 only when the named resource is verifiably gone.
    `root` is where the run created it: the run's workspace, not the project."""
    return [sys.executable, str(Path(__file__).resolve().parent / "loopctl.py"), "--project", str(project), "absent", "--kind", kind, "--name", name, "--root", str(root)]


def is_absent(kind, name, workspace):
    if kind == "path":
        return not inside(Path(workspace) / name, workspace).exists()
    docker = shutil.which("docker")
    if not docker:
        raise OSError("docker is not on PATH, so absence cannot be verified")
    noun = kind.split("-", 1)[1]
    listing = {"container": ["ps", "-a", "--format", "{{.Names}}"], "volume": ["volume", "ls", "--format", "{{.Name}}"], "network": ["network", "ls", "--format", "{{.Name}}"]}[noun]
    result = subprocess.run([docker, *listing], capture_output=True, text=True)
    if result.returncode:
        raise OSError(result.stderr.strip() or "docker listing failed")
    return name not in result.stdout.split()
