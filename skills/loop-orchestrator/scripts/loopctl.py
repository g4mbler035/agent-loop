#!/usr/bin/env python3
"""Local state and evidence bookkeeping for skill-driven loops. No model calls."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import uuid

VERSION = "0.1.0"
MODES = ("design", "implementation", "research", "learning")


class LoopError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise LoopError(f"Cannot read JSON at {path}: {exc}") from exc


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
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


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise LoopError("Profile must be an object")
    if profile.get("version") != 1 or not isinstance(profile.get("project_id"), str):
        raise LoopError("Profile must have version 1 and project_id")
    if profile.get("scope") not in ("work", "university", "personal"):
        raise LoopError("Profile scope must be work, university, or personal")
    if not isinstance(profile.get("checks"), list):
        raise LoopError("Profile checks must be a list")
    ids = set()
    for check in profile["checks"]:
        if not isinstance(check, dict):
            raise LoopError("Each check must be an object")
        name = check.get("id", "")
        argv = check.get("argv")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or name in ids:
            raise LoopError("Each check needs a unique safe id")
        ids.add(name)
        if not isinstance(argv, list) or not argv or not all(isinstance(s, str) and s for s in argv):
            raise LoopError(f"{name}: argv must be a nonempty string array, not a shell command")
        if check.get("kind") not in ("unit", "integration", "agent_eval", "build", "lint", "other"):
            raise LoopError(f"{name}: unsupported kind")
        if not isinstance(check.get("required", True), bool):
            raise LoopError(f"{name}: required must be boolean")
        seconds = check.get("timeout_seconds", 300)
        if type(seconds) is not int or not 1 <= seconds <= 86400:
            raise LoopError(f"{name}: timeout_seconds must be 1..86400")
        if not isinstance(check.get("cwd", "."), str):
            raise LoopError(f"{name}: cwd must be a relative path")
        if Path(check.get("cwd", ".")).is_absolute():
            raise LoopError(f"{name}: cwd must be a relative path")
    if not isinstance(profile.get("gate_policy"), dict) or set(profile["gate_policy"]) != {"unit", "integration", "agent_eval"}:
        raise LoopError("gate_policy must define exactly unit, integration, agent_eval")
    if not isinstance(profile.get("agentic", {}), dict):
        raise LoopError("agentic must be an object")
    for kind in ("unit", "integration", "agent_eval"):
        policy = profile.get("gate_policy", {}).get(kind)
        if not isinstance(policy, dict) or not isinstance(policy.get("required"), bool):
            raise LoopError(f"gate_policy.{kind} needs a boolean required field")
        if not policy["required"] and not str(policy.get("reason", "")).strip():
            raise LoopError(f"gate_policy.{kind}: explain why it is not applicable")
    if profile.get("agentic", {}).get("enabled") and not profile["gate_policy"]["agent_eval"]["required"]:
        raise LoopError("Agentic projects must require agent_eval checks")
    return profile


def paths(project):
    root = Path(project).resolve()
    if not root.is_dir():
        raise LoopError(f"Project directory does not exist: {root}")
    state = root / ".loop"
    if state.is_symlink():
        raise LoopError(".loop must be a real directory, not a symlink")
    return root, state


@contextmanager
def locked(state):
    state.mkdir(parents=True, exist_ok=True)
    with (state / ".lock").open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise LoopError("Another loop command is running in this project; retry after it finishes") from exc
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def load_run(state, run_id):
    if not re.fullmatch(r"[0-9a-f]{12}", run_id):
        raise LoopError("Invalid run id")
    directory = state / "runs" / run_id
    run = read_json(directory / "state.json")
    if run["project_id"] != read_json(state / "profile.json")["project_id"]:
        raise LoopError("Run belongs to another project")
    return directory, run


def save_run(directory, run):
    run["updated_at"] = now()
    write_json(directory / "state.json", run)


def same_workspace(project, workspace):
    workspace = Path(workspace).resolve()
    try:
        common_project = git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")
        common_workspace = git(workspace, "rev-parse", "--path-format=absolute", "--git-common-dir")
    except LoopError:
        if workspace != project:
            raise LoopError("Non-Git work must use the project directory")
    else:
        if common_project != common_workspace:
            raise LoopError("Workspace must be a worktree of this project")
    return workspace


def file_snapshot(artifact):
    artifact = Path(artifact)
    if artifact.is_symlink() or not artifact.exists():
        raise LoopError("Artifact must exist and must not be a symlink")
    files = [artifact] if artifact.is_file() else sorted(artifact.rglob("*"))
    records = {}
    for path in files:
        if path.is_symlink():
            raise LoopError("Artifact bundles must not contain symlinks")
        if path.is_file():
            records[path.name if artifact.is_file() else str(path.relative_to(artifact))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if not records:
        raise LoopError("Artifact has no files")
    return {"kind": "files", "digest": digest(records), "files": records}


def snapshot(run):
    if run["mode"] == "implementation":
        root = Path(run["workspace"])
        if git(root, "status", "--porcelain", "--untracked-files=all"):
            raise LoopError("Commit the candidate and keep the worktree clean before evaluation")
        head = git(root, "rev-parse", "HEAD")
        return {"kind": "git", "commit": head, "digest": head}
    return file_snapshot(run["artifact"])


def current_round(directory, run):
    if run["round"] < 1:
        raise LoopError("Begin a round first")
    path = directory / "rounds" / str(run["round"])
    if (path / "invalidated.json").exists():
        raise LoopError("This candidate was invalidated; begin a new round")
    candidate = read_json(path / "candidate.json")
    if snapshot(run) != candidate["snapshot"]:
        raise LoopError("Candidate changed after evaluation began; begin a new round")
    return path, candidate


def run_checks(profile, workspace, destination):
    validate_profile(profile)
    destination.mkdir(parents=True, exist_ok=True)
    missing = []
    for kind, policy in profile["gate_policy"].items():
        if policy["required"] and not any(c["kind"] == kind and c.get("required", True) for c in profile["checks"]):
            missing.append(kind)
    results = []
    for check in profile["checks"]:
        cwd = inside(Path(workspace) / check.get("cwd", "."), workspace)
        log = destination / f'{check["id"]}.log'
        outcome = {"id": check["id"], "kind": check["kind"], "required": check.get("required", True), "argv": check["argv"], "log": str(log), "started_at": now()}
        with log.open("wb") as stream:
            try:
                process = subprocess.Popen(check["argv"], cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = process.wait(timeout=check.get("timeout_seconds", 300))
                    outcome.update(status="pass" if code == 0 else "fail", exit_code=code)
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                    outcome.update(status="not_checked", error="Timed out or interrupted")
            except OSError as exc:
                outcome.update(status="not_checked", error=str(exc))
        outcome["finished_at"] = now()
        results.append(outcome)
    passed = not missing and bool(results) and all(r["status"] == "pass" for r in results if r["required"])
    status = "pass" if passed else "not_applicable" if not results and not missing else "fail"
    return {"status": status, "missing_required_kinds": missing, "checks": results, "profile_digest": digest(profile), "finished_at": now()}


def validate_review(report, run, candidate):
    if not isinstance(report, dict):
        raise LoopError("Review must be an object")
    if report.get("artifact_digest") != candidate["snapshot"]["digest"]:
        raise LoopError("Review does not identify this candidate's artifact_digest")
    if not report.get("reviewer_id") or report["reviewer_id"] == candidate["author_id"]:
        raise LoopError("Reviewer must identify a different agent/session from the author")
    if report.get("independent") is not True:
        raise LoopError("Independent review is required; self-review cannot satisfy the gate")
    if report.get("verdict") not in ("pass", "revise", "blocked"):
        raise LoopError("Review verdict must be pass, revise, or blocked")
    criteria = report.get("criteria")
    if not isinstance(criteria, list) or not all(isinstance(c, dict) for c in criteria):
        raise LoopError("Review must list criteria")
    expected = {c["id"] for c in run["criteria"]}
    if len(criteria) != len(expected) or {c.get("id") for c in criteria} != expected:
        raise LoopError("Review must cover every original criterion exactly once")
    for item in criteria:
        if item.get("status") not in ("pass", "fail", "not_checked"):
            raise LoopError("Criterion status must be pass, fail, or not_checked")
        if not isinstance(item.get("evidence"), list) or not item["evidence"] or not all(isinstance(s, str) and s.strip() for s in item["evidence"]):
            raise LoopError("Each criterion needs evidence or an explicit explanation of what was not checked")
    findings = report.get("findings")
    if not isinstance(findings, list):
        raise LoopError("Review must include a findings list")
    for finding in findings:
        if not isinstance(finding, dict) or finding.get("severity") not in ("blocking", "advisory"):
            raise LoopError("Finding severity must be blocking or advisory")
        if not all(isinstance(finding.get(k), str) and finding[k].strip() for k in ("id", "question", "evidence", "requested_change", "resolution_condition")):
            raise LoopError("Findings need id, question, evidence, requested_change, resolution_condition")
    if report["verdict"] == "pass":
        required = {c["id"] for c in run["criteria"] if c.get("required", True)}
        if any(c["id"] in required and c["status"] != "pass" for c in criteria) or any(f["severity"] == "blocking" for f in findings):
            raise LoopError("A pass cannot have unresolved required criteria or blocking findings")
    return report


def initialize(args, root, state):
    if (state / "profile.json").exists():
        raise LoopError("Project is already configured; inspect/edit its profile instead of overwriting")
    for name in ("profile.md", "test-recipe.md", "features"):
        if (state / name).exists() or (state / name).is_symlink():
            raise LoopError(f"Existing {name} preserved; reconcile partial setup before initializing")
    profile = {"version": 1, "project_id": uuid.uuid4().hex, "name": args.name or root.name, "scope": args.scope, "visibility": args.visibility, "default_max_rounds": 3,
               "context": {"instructions": ["AGENTS.md", "CLAUDE.md"], "architecture": "docs/architecture", "adrs": "docs/adr", "features": ".loop/features"},
               "gate_policy": {"unit": {"required": True}, "integration": {"required": True}, "agent_eval": {"required": args.agentic, "reason": "" if args.agentic else "Not an agentic application"}},
               "checks": [], "agentic": {"enabled": args.agentic, "runtime": None, "eve": {"status": "assess" if args.agentic else "not_applicable", "rationale": ""}},
               "delivery": {"implementation": "draft-pr", "other": "task-defined", "auto_merge": False}}
    # Exclusions are local, including in shared mode. Git must never see run evidence by default.
    try:
        repo_root = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
        if repo_root != root:
            raise LoopError("Run setup at the Git repository root")
        exclude = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
    except LoopError:
        try:
            git(root, "rev-parse", "--show-toplevel")
        except LoopError:
            exclude = None
        else:
            raise
    if exclude:
        entries = ["/.loop/"] if args.visibility == "local" else ["/.loop/runs/", "/.loop/baseline/", "/.loop/.lock"]
        previous = exclude.read_text() if exclude.exists() else ""
        additions = [entry for entry in entries if entry not in previous.splitlines()]
        if additions:
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with exclude.open("a") as stream:
                stream.write("\n# agent-loop local files\n" + "\n".join(additions) + "\n")
    write_json(state / "profile.json", profile)
    (state / "features").mkdir()
    (state / "profile.md").write_text("# Project profile\n\nRecord domain context, conventions, base branch, PR policy, and knowledge boundaries here.\nRead profile.json for executable checks. No credentials belong in either file.\n")
    (state / "test-recipe.md").write_text("# Acceptance recipe\n\nStatus: NOT VERIFIED\n\nDescribe setup, real local resources, representative user flows, and cleanup.\nRun the configured unit and integration gates on the base branch; record failures honestly.\nFor non-code workspaces, mark code gates not applicable with reasons in profile.json.\n")
    return {"project_id": profile["project_id"], "profile": str(state / "profile.json"), "status": "needs_configuration"}


def execute(args):
    root, state = paths(args.project)
    if args.command == "status":
        _, run = load_run(state, args.run)
        return run
    with locked(state):
        if args.command == "init":
            return initialize(args, root, state)
        profile = validate_profile(read_json(state / "profile.json"))
        if args.command == "validate":
            return {"valid": True, "project_id": profile["project_id"]}
        if args.command == "baseline":
            result = run_checks(profile, root, state / "baseline")
            write_json(state / "baseline" / "result.json", result)
            return result
        if args.command == "start":
            if not 1 <= args.max_rounds <= 100:
                raise LoopError("max-rounds must be 1..100")
            brief = inside(args.brief, root)
            criteria = read_json(inside(args.criteria, root))
            if not isinstance(criteria, list) or not criteria or not all(isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"].strip() and isinstance(c.get("description"), str) and c["description"].strip() and isinstance(c.get("required", True), bool) for c in criteria):
                raise LoopError("Criteria must be a nonempty list of id, description, optional required")
            if len({c["id"] for c in criteria}) != len(criteria) or not any(c.get("required", True) for c in criteria):
                raise LoopError("Criteria need unique IDs and at least one required criterion")
            workspace = same_workspace(root, args.workspace or root)
            run_id = uuid.uuid4().hex[:12]
            directory = state / "runs" / run_id
            directory.mkdir(parents=True)
            (directory / "brief.md").write_bytes(brief.read_bytes())
            write_json(directory / "profile.json", profile)
            run = {"id": run_id, "project_id": profile["project_id"], "version": VERSION, "mode": args.mode, "workspace": str(workspace), "criteria": criteria, "max_rounds": args.max_rounds, "round": 0, "status": "active", "phase": "needs_work", "unattended": args.unattended, "created_at": now(), "artifact": None, "delivery": None}
            save_run(directory, run)
            return run
        directory, run = load_run(state, args.run)
        if args.command == "pause":
            if run["status"] not in ("active", "ready"):
                raise LoopError("Only active or ready runs can be paused")
            run["status"] = "paused"
        elif args.command == "resume":
            if run["status"] not in ("paused", "blocked", "exhausted"):
                raise LoopError("Run is not paused, blocked, or exhausted")
            if args.extra_rounds < 0 or run["max_rounds"] + args.extra_rounds > 100:
                raise LoopError("Invalid extra round budget")
            if run["round"] >= run["max_rounds"] and not args.extra_rounds:
                raise LoopError("Budget exhausted; explicit extra rounds are required")
            run["max_rounds"] += args.extra_rounds
            run.setdefault("resumptions", []).append({"reason": args.reason, "extra_rounds": args.extra_rounds, "at": now()})
            run.update(status="active", phase="needs_work")
        elif args.command == "invalidate":
            if run["status"] not in ("active", "ready") or not run["round"]:
                raise LoopError("Only an active/ready candidate can be invalidated")
            round_dir = directory / "rounds" / str(run["round"])
            write_json(round_dir / "invalidated.json", {"reason": args.reason, "at": now()})
            run.update(status="exhausted" if run["round"] >= run["max_rounds"] else "active", phase="needs_work")
        elif args.command == "deliver":
            if run["status"] != "ready":
                raise LoopError("Only ready runs can be marked delivered")
            current_round(directory, run)
            run.update(status="completed", delivery=args.reference)
        else:
            if run["status"] != "active":
                raise LoopError(f'Run is {run["status"]}; it is not active')
            if args.command == "round":
                if run["round"] >= run["max_rounds"]:
                    raise LoopError("Review budget exhausted; finish or request an explicit extension")
                if run["round"]:
                    previous = directory / "rounds" / str(run["round"])
                    if not (previous / "review.json").exists() and not (previous / "invalidated.json").exists():
                        raise LoopError("Submit a review (including blocked/not_checked if needed) before another round")
                if run["mode"] != "implementation":
                    if not args.artifact:
                        raise LoopError("This mode requires --artifact pointing to the work being reviewed")
                    candidate_path = Path(args.artifact).resolve()
                    if not any(candidate_path.is_relative_to(p) for p in (root, Path(run["workspace"]))):
                        raise LoopError("Artifact must belong to this project")
                    # Keep mutable round/state files out of the artifact bundle.
                    if candidate_path == state or candidate_path in directory.parents or candidate_path == directory:
                        raise LoopError("Use a dedicated artifact file/folder, not the run or state directory")
                    run["artifact"] = str(candidate_path)
                candidate = snapshot(run)
                run["candidate_digest"] = candidate["digest"]
                run["round"] += 1
                round_dir = directory / "rounds" / str(run["round"])
                write_json(round_dir / "candidate.json", {"snapshot": candidate, "author_id": args.author, "at": now()})
                run["phase"] = "evaluating"
            elif args.command == "check":
                if run["mode"] != "implementation":
                    raise LoopError("Use check for implementation; other modes submit evidence through review")
                round_dir, candidate = current_round(directory, run)
                result = run_checks(read_json(directory / "profile.json"), Path(run["workspace"]), round_dir / "checks")
                if snapshot(run) != candidate["snapshot"]:
                    raise LoopError("Checks modified the candidate; results cannot approve this version")
                result["artifact_digest"] = candidate["snapshot"]["digest"]
                write_json(round_dir / "gate.json", result)
                return result
            elif args.command == "review":
                round_dir, candidate = current_round(directory, run)
                if args.kind == "acceptance" and run["mode"] != "implementation":
                    raise LoopError("Acceptance reports are specific to implementation")
                target = round_dir / f"{args.kind}.json"
                if target.exists():
                    raise LoopError("A submitted report is immutable; revise in a new round")
                report = validate_review(read_json(args.report), run, candidate)
                write_json(target, report)
                run["phase"] = "reviewed" if args.kind == "review" else "evaluating"
            elif args.command == "finish":
                round_dir, candidate = current_round(directory, run)
                required_reports = ["review"] + (["acceptance"] if run["mode"] == "implementation" else [])
                reports = [read_json(round_dir / f"{name}.json") if (round_dir / f"{name}.json").exists() else {} for name in required_reports]
                passed = all(r.get("verdict") == "pass" for r in reports)
                if run["mode"] == "implementation":
                    gate = read_json(round_dir / "gate.json") if (round_dir / "gate.json").exists() else {}
                    passed = passed and gate.get("status") == "pass" and gate.get("artifact_digest") == candidate["snapshot"]["digest"]
                if passed:
                    run.update(status="ready", phase="accepted")
                elif run["round"] >= run["max_rounds"]:
                    run.update(status="exhausted", phase="needs_work")
                elif any(r.get("verdict") == "blocked" for r in reports):
                    run.update(status="blocked", phase="needs_work")
                else:
                    run["phase"] = "needs_work"
        save_run(directory, run)
        return run


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--project", required=True, help="Canonical project root containing .loop")
    sub = result.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--scope", required=True, choices=("work", "university", "personal"))
    init.add_argument("--name")
    init.add_argument("--visibility", choices=("local", "shared"), default="local")
    init.add_argument("--agentic", action="store_true")
    sub.add_parser("validate")
    sub.add_parser("baseline")
    start = sub.add_parser("start")
    start.add_argument("--mode", choices=MODES, required=True)
    start.add_argument("--brief", required=True)
    start.add_argument("--criteria", required=True)
    start.add_argument("--workspace")
    start.add_argument("--max-rounds", type=int, default=3)
    start.add_argument("--unattended", action="store_true")
    for name in ("status", "round", "check", "review", "finish", "pause", "resume", "deliver", "invalidate"):
        command = sub.add_parser(name)
        command.add_argument("--run", required=True)
        if name == "round":
            command.add_argument("--author", required=True)
            command.add_argument("--artifact")
        elif name == "review":
            command.add_argument("--kind", choices=("review", "acceptance"), default="review")
            command.add_argument("--report", required=True)
        elif name == "resume":
            command.add_argument("--extra-rounds", type=int, default=0)
            command.add_argument("--reason", required=True)
        elif name == "deliver":
            command.add_argument("--reference", required=True)
        elif name == "invalidate":
            command.add_argument("--reason", required=True)
    return result


def main():
    try:
        result = execute(parser().parse_args())
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if result.get("status") == "fail" else 0
    except (LoopError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
