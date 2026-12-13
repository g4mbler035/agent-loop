"""Gate execution and owned-resource absence checks."""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import shutil
import subprocess
import sys

from loop_core import LoopError, digest, inside, locked, now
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


def run_checks(profile, workspace, destination, state=None):
    validate_profile(profile)
    destination.mkdir(parents=True, exist_ok=True)
    missing = gate_preflight(profile, workspace)
    results = []
    for check in profile["checks"]:
        cwd = inside(Path(workspace) / check.get("cwd", "."), workspace)
        log = destination / f'{check["id"]}.log'
        outcome = {"id": check["id"], "kind": check["kind"], "required": check.get("required", True), "argv": check["argv"], "log": str(log), "started_at": now()}
        with ExitStack() as stack:
            if state:
                names = ["workspace-" + digest(str(Path(workspace).resolve()))] + check.get("resources", [])
                for name in sorted(set(names)):
                    stack.enter_context(locked(state / "locks" / name))
            stream = stack.enter_context(log.open("wb"))
            try:
                process = subprocess.Popen(resolve_argv(check["argv"]), cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, **process_options())
                try:
                    code = process.wait(timeout=check.get("timeout_seconds", 300))
                    outcome.update(status="pass" if code == 0 else "fail", exit_code=code)
                except subprocess.TimeoutExpired:
                    terminate_tree(process)
                    outcome.update(status="not_checked", error="Timed out")
                except KeyboardInterrupt:
                    terminate_tree(process)
                    raise
            except OSError as exc:
                outcome.update(status="not_checked", error=str(exc))
        outcome["finished_at"] = now()
        results.append(outcome)
    passed = not missing and bool(results) and all(r["status"] == "pass" for r in results if r["required"])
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
