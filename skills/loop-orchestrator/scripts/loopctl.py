#!/usr/bin/env python3
"""Local state and evidence bookkeeping for skill-driven loops. Optional host worker launch; no background service."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_platform import file_lock, process_options, terminate_tree
from loop_workers import parse_receipt, launch_codex
from loop_tasks import normalize, plan

VERSION = "0.2.0"
MODES = ("design", "implementation", "research", "learning")


class LoopError(Exception):
    pass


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


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise LoopError("Profile must be an object")
    if profile.get("version") != 1 or not isinstance(profile.get("project_id"), str):
        raise LoopError("Profile must have version 1 and project_id")
    if profile.get("scope") not in ("work", "university", "personal"):
        raise LoopError("Profile scope must be work, university, or personal")
    if type(profile.get("default_max_rounds", 3)) is not int or not 1 <= profile.get("default_max_rounds", 3) <= 100:
        raise LoopError("default_max_rounds must be 1..100")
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
        if not isinstance(check.get("resources", []), list) or not all(isinstance(r, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", r) for r in check.get("resources", [])):
            raise LoopError(f"{name}: resources must contain safe lock names")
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
    manager = file_lock(state / ".lock")
    try:
        manager.__enter__()
    except OSError as exc:
        raise LoopError(f"Resource busy: {state}. Retry after the owning command finishes") from exc
    try:
        yield
    finally:
        manager.__exit__(None, None, None)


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


def gate_preflight(profile, workspace):
    missing = [kind for kind, policy in profile["gate_policy"].items() if policy["required"] and not any(c["kind"] == kind and c.get("required", True) for c in profile["checks"])]
    for check in profile["checks"]:
        if not inside(Path(workspace) / check.get("cwd", "."), workspace).is_dir():
            raise LoopError(f'Check directory is missing: {check["id"]}')
    if not profile["checks"] and not missing and not str(profile.get("no_gate_reason", "")).strip():
        missing.append("no_gate_reason: explicitly justify a gate-free task/profile")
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
                process = subprocess.Popen(check["argv"], cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, **process_options())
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


def validate_review(report, run, candidate, kind="review"):
    if not isinstance(report, dict):
        raise LoopError("Review must be an object")
    if report.get("artifact_digest") != candidate["snapshot"]["digest"]:
        raise LoopError("Review does not identify this candidate's artifact_digest")
    if not report.get("reviewer_id") or report["reviewer_id"] == candidate["author_id"]:
        raise LoopError("Reviewer must identify a different agent/session from the author")
    if report.get("independent") is not True:
        raise LoopError("Independent review is required; self-review cannot satisfy the gate")
    workers = run.get("workers", {})
    if workers:
        identity = report["reviewer_id"]
        if identity not in workers or workers[identity]["role"] != kind:
            raise LoopError(f"A registered {kind} worker must submit this report")
        if kind == "review" and run.get("review_policy", {}).get("require_different_model"):
            author_model = workers[candidate["author_id"]].get("model")
            reviewer_model = workers[identity].get("model")
            if not author_model or not reviewer_model or author_model == reviewer_model:
                raise LoopError("Different-model review is required but not demonstrated by host metadata")
    if report.get("verdict") not in ("pass", "revise", "blocked"):
        raise LoopError("Review verdict must be pass, revise, or blocked")
    code_review = run.get("mode") == "implementation" and kind == "review"
    criteria = report.get("rubric" if code_review else "criteria")
    if not isinstance(criteria, list) or not all(isinstance(c, dict) for c in criteria):
        raise LoopError("Review must list criteria")
    expected = {"correctness", "architecture", "test_quality"} if code_review else {c["id"] for c in run["criteria"]}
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
        required = expected if code_review else {c["id"] for c in run["criteria"] if c.get("required", True)}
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
               "delivery": {"implementation": "ready-pr", "other": "task-defined", "auto_merge": False},
               "tracker": {"provider": "none", "allowed_writes": []}, "review": {"require_different_model": False}}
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
        entries = ["/.loop/"] if args.visibility == "local" else ["/.loop/runs/", "/.loop/baseline/", "/.loop/locks/", "/.loop/.lock"]
        previous = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        additions = [entry for entry in entries if entry not in previous.splitlines()]
        if additions:
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with exclude.open("a", encoding="utf-8") as stream:
                stream.write("\n# agent-loop local files\n" + "\n".join(additions) + "\n")
    write_json(state / "profile.json", profile)
    (state / "features").mkdir()
    (state / "profile.md").write_text("# Project profile\n\nRecord domain context and explanations here.\nprofile.json is the only authority for settings and paths; do not duplicate them here. No credentials belong in either file.\n")
    (state / "test-recipe.md").write_text("# Acceptance recipe\n\nStatus: NOT VERIFIED\n\nDescribe setup, real local resources, representative user flows, and cleanup.\nRun the configured unit and integration gates on the base branch; record failures honestly.\nFor non-code workspaces, mark code gates not applicable with reasons in profile.json.\n")
    return {"project_id": profile["project_id"], "profile": str(state / "profile.json"), "status": "needs_configuration"}


def execute(args):
    root, state = paths(args.project)
    if args.command == "status":
        _, run = load_run(state, args.run)
        return run
    if getattr(args, "run", None):
        load_run(state, args.run)  # Validate before using an ID as a filesystem component.
        lock_root = state / "runs" / args.run
    else:
        lock_root = state / "baseline" if args.command == "baseline" else state
    with locked(lock_root):
        if args.command == "init":
            return initialize(args, root, state)
        profile = validate_profile(read_json(state / "profile.json"))
        if args.command == "validate":
            return {"valid": True, "project_id": profile["project_id"]}
        if args.command == "baseline":
            result = run_checks(profile, root, state / "baseline", state)
            write_json(state / "baseline" / "result.json", result)
            return result
        if args.command == "start":
            max_rounds = args.max_rounds if args.max_rounds is not None else profile.get("default_max_rounds", 3)
            if not 1 <= max_rounds <= 100:
                raise LoopError("max-rounds must be 1..100")
            brief = inside(args.brief, root)
            criteria = read_json(inside(args.criteria, root))
            if not isinstance(criteria, list) or not criteria or not all(isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"].strip() and isinstance(c.get("description"), str) and c["description"].strip() and isinstance(c.get("required", True), bool) for c in criteria):
                raise LoopError("Criteria must be a nonempty list of id, description, optional required")
            if len({c["id"] for c in criteria}) != len(criteria) or not any(c.get("required", True) for c in criteria):
                raise LoopError("Criteria need unique IDs and at least one required criterion")
            workspace = same_workspace(root, args.workspace or root)
            if args.mode == "implementation":
                missing = gate_preflight(profile, workspace)
                if missing:
                    raise LoopError("Setup incomplete; configure gates before starting: " + ", ".join(missing))
            run_id = uuid.uuid4().hex[:12]
            directory = state / "runs" / run_id
            directory.mkdir(parents=True)
            (directory / "brief.md").write_bytes(brief.read_bytes())
            write_json(directory / "profile.json", profile)
            run = {"id": run_id, "project_id": profile["project_id"], "version": VERSION, "mode": args.mode, "workspace": str(workspace), "criteria": criteria, "max_rounds": max_rounds, "round": 0, "status": "active", "phase": "needs_work", "unattended": args.unattended, "created_at": now(), "artifact": None, "delivery": None,
                   "delivery_policy": profile.get("delivery", {"implementation": "ready-pr"}), "review_policy": profile.get("review", {}), "workers": {}, "resources": {}, "decisions": [], "context": profile.get("context", {}), "tracker": profile.get("tracker", {})}
            save_run(directory, run)
            return run
        if args.command in ("task", "feature-plan"):
            try:
                if args.command == "task":
                    raw = Path(args.input).read_text(encoding="utf-8") if args.provider == "text" else read_json(args.input)
                    value = normalize(args.provider, raw)
                    target = state / "tasks" / (digest(value)[:12] + ".json")
                else:
                    value = plan(read_json(args.input))
                    target = state / "features" / ("plan-" + digest(value)[:12] + ".json")
                write_json(target, value)
                return {**value, "path": str(target)}
            except ValueError as exc:
                raise LoopError(str(exc)) from exc
        directory, run = load_run(state, args.run)
        if run.get("version") != VERSION:
            raise LoopError("This run uses an older runtime. Inspect its status, then start a linked v0.2 run; do not rewrite its evidence")
        if args.command in ("worker", "worker-launch"):
            if run["status"] not in ("active", "blocked"):
                raise LoopError("Workers can only join an active or blocked run")
            if args.command == "worker-launch":
                try:
                    record = launch_codex(Path(run["workspace"]), Path(args.prompt).read_text(encoding="utf-8"), directory / "workers" / uuid.uuid4().hex[:12], args.model, args.role == "author", args.timeout)
                except (ValueError, subprocess.TimeoutExpired) as exc:
                    raise LoopError(str(exc)) from exc
            else:
                text = Path(args.receipt).read_text(encoding="utf-8")
                try:
                    record = {**parse_receipt(args.host, text), "host": args.host, "provenance": "imported-host-receipt"}
                except (ValueError, TypeError) as exc:
                    raise LoopError(str(exc)) from exc
                receipt = directory / "workers" / (digest(text) + ".json")
                receipt.parent.mkdir(exist_ok=True)
                receipt.write_text(text, encoding="utf-8")
                record["receipt"] = str(receipt)
            identifier = record["session_id"]
            if identifier in run["workers"] and run["workers"][identifier]["role"] != args.role:
                raise LoopError("Author, acceptance checker, and reviewer must use distinct sessions")
            record.update(role=args.role, registered_at=now())
            run["workers"][identifier] = record
        elif args.command == "decision":
            run["decisions"].append({"owner": args.owner, "decision": args.text, "basis": args.basis, "at": now()})
        elif args.command == "resource":
            if args.spec and run["status"] != "active":
                raise LoopError("Resource registration requires an active run")
            if args.spec:
                spec = read_json(args.spec)
                name = spec.get("name", "")
                if not re.fullmatch(r"loop-" + run["id"] + r"-[a-zA-Z0-9_-]+", name):
                    raise LoopError("Owned resource names must start with loop-RUN_ID-")
                for field in ("cleanup", "verify_absent"):
                    if not isinstance(spec.get(field), list) or not spec[field] or not all(isinstance(s, str) and s for s in spec[field]):
                        raise LoopError(f"Resource {field} must be an argv array")
                if name in run["resources"]:
                    raise LoopError("Resource already registered")
                run["resources"][name] = {**spec, "status": "owned", "registered_at": now()}
            else:
                for name, resource in run["resources"].items():
                    if resource["status"] == "cleaned":
                        continue
                    cleanup_profile = {**profile, "checks": [
                        {"id": "cleanup", "kind": "other", "argv": resource["cleanup"], "timeout_seconds": 120},
                        {"id": "verify", "kind": "other", "argv": resource["verify_absent"], "timeout_seconds": 30}],
                        "gate_policy": {k: {"required": False, "reason": "Resource cleanup"} for k in ("unit", "integration", "agent_eval")}, "agentic": {"enabled": False}}
                    result = run_checks(cleanup_profile, Path(run["workspace"]), directory / "cleanup" / name, state)
                    write_json(directory / "cleanup" / name / "result.json", result)
                    resource["status"] = "cleaned" if result["status"] == "pass" else "cleanup_failed"
                    resource["verified_at"] = now()
        elif args.command == "block":
            if run["status"] != "active":
                raise LoopError("Only an active run can be marked blocked")
            run.setdefault("blocks", []).append({"reason": args.reason, "at": now()})
            run["status"] = "blocked"
        elif args.command == "pause":
            if run["status"] not in ("active", "ready"):
                raise LoopError("Only active or ready runs can be paused")
            run["paused_status"] = run["status"]
            run["status"] = "paused"
        elif args.command == "resume":
            if run["status"] not in ("paused", "blocked", "exhausted"):
                raise LoopError("Run is not paused, blocked, or exhausted")
            if args.extra_rounds < 0 or run["max_rounds"] + args.extra_rounds > 100:
                raise LoopError("Invalid extra round budget")
            if run["status"] == "exhausted" and not args.extra_rounds:
                raise LoopError("Budget exhausted; explicit extra rounds are required")
            run["max_rounds"] += args.extra_rounds
            run.setdefault("resumptions", []).append({"reason": args.reason, "extra_rounds": args.extra_rounds, "at": now()})
            run["status"] = run.pop("paused_status", "active") if run["status"] == "paused" else "active"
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
            if run["mode"] == "implementation":
                receipt = read_json(args.pr_receipt) if args.pr_receipt else {}
                if receipt.get("url") != args.reference or receipt.get("state") != "OPEN" or receipt.get("headRefOid") != run["candidate_digest"]:
                    raise LoopError("Delivery needs gh pr view JSON for the open PR at the reviewed commit")
                if receipt.get("isDraft") is not False:
                    raise LoopError("Accepted implementations must be ready for review, not draft")
            run.update(status="completed", delivery=args.reference)
        else:
            if run["status"] != "active":
                raise LoopError(f'Run is {run["status"]}; it is not active')
            if args.command == "round":
                if args.author not in run["workers"] or run["workers"][args.author]["role"] != "author":
                    raise LoopError("Register the actual author host receipt before beginning a round")
                if run["round"] >= run["max_rounds"]:
                    raise LoopError("Review budget exhausted; finish or request an explicit extension")
                if run["round"]:
                    previous = directory / "rounds" / str(run["round"])
                    if not (previous / "review.json").exists() and not (previous / "invalidated.json").exists():
                        raise LoopError("Submit a review (including blocked/not_checked if needed) before another round")
                    if run["phase"] != "needs_work":
                        raise LoopError("Finish the current evaluation or explicitly invalidate it before another round")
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
                attempt = len(list(round_dir.glob("gate-attempt-*.json"))) + 1
                result = run_checks(read_json(directory / "profile.json"), Path(run["workspace"]), round_dir / "checks" / str(attempt), state)
                if snapshot(run) != candidate["snapshot"]:
                    raise LoopError("Checks modified the candidate; results cannot approve this version")
                result["artifact_digest"] = candidate["snapshot"]["digest"]
                write_json(round_dir / f"gate-attempt-{attempt}.json", result)
                write_json(round_dir / "gate.json", result)
                return result
            elif args.command == "review":
                round_dir, candidate = current_round(directory, run)
                if args.kind == "acceptance" and run["mode"] != "implementation":
                    raise LoopError("Acceptance reports are specific to implementation")
                target = round_dir / f"{args.kind}.json"
                if target.exists():
                    raise LoopError("A submitted report is immutable; revise in a new round")
                report = validate_review(read_json(args.report), run, candidate, args.kind)
                if args.kind == "review":
                    for old in (directory / "rounds").glob("*/review.json"):
                        if read_json(old)["reviewer_id"] == report["reviewer_id"]:
                            raise LoopError("Each review round requires a fresh reviewer session")
                write_json(target, report)
                run["phase"] = "reviewed" if args.kind == "review" else "evaluating"
            elif args.command == "finish":
                round_dir, candidate = current_round(directory, run)
                required_reports = ["review"] + (["acceptance"] if run["mode"] == "implementation" else [])
                reports = [read_json(round_dir / f"{name}.json") if (round_dir / f"{name}.json").exists() else {} for name in required_reports]
                missing = [name + " report" for name, report in zip(required_reports, reports) if not report]
                blockers = [name + ": " + report["verdict"] for name, report in zip(required_reports, reports) if report and report["verdict"] != "pass"]
                passed = all(r.get("verdict") == "pass" for r in reports)
                if run["mode"] == "implementation":
                    gate = read_json(round_dir / "gate.json") if (round_dir / "gate.json").exists() else {}
                    if not gate:
                        missing.append("gate result")
                    elif gate["status"] == "fail":
                        blockers.extend(["gate: " + r["id"] + " " + r["status"] for r in gate["checks"] if r["required"] and r["status"] != "pass"])
                        blockers.extend("gate missing: " + k for k in gate["missing_required_kinds"])
                    permitted_na = gate.get("status") == "not_applicable" and bool(read_json(directory / "profile.json").get("no_gate_reason"))
                    passed = passed and (gate.get("status") == "pass" or permitted_na) and gate.get("artifact_digest") == candidate["snapshot"]["digest"]
                pending_resources = [name for name, resource in run["resources"].items() if resource["status"] != "cleaned"]
                missing += ["cleanup: " + name for name in pending_resources]
                run["completion"] = {"missing": missing, "blockers": blockers, "next_action": "supply missing evidence" if missing else "deliver" if passed else "revise or resolve blockers"}
                if missing:
                    run["phase"] = "awaiting_evidence"
                elif passed:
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
    task = sub.add_parser("task")
    task.add_argument("--provider", choices=("text", "github", "linear"), required=True)
    task.add_argument("--input", required=True)
    feature = sub.add_parser("feature-plan")
    feature.add_argument("--input", required=True)
    start = sub.add_parser("start")
    start.add_argument("--mode", choices=MODES, required=True)
    start.add_argument("--brief", required=True)
    start.add_argument("--criteria", required=True)
    start.add_argument("--workspace")
    start.add_argument("--max-rounds", type=int)
    start.add_argument("--unattended", action="store_true")
    for name in ("status", "round", "check", "review", "finish", "pause", "resume", "deliver", "invalidate", "worker", "worker-launch", "decision", "resource", "block"):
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
            command.add_argument("--pr-receipt")
        elif name in ("invalidate", "block"):
            command.add_argument("--reason", required=True)
        elif name in ("worker", "worker-launch"):
            command.add_argument("--role", choices=("author", "acceptance", "review"), required=True)
            if name == "worker":
                command.add_argument("--host", choices=("codex", "claude", "t3", "native"), required=True)
                command.add_argument("--receipt", required=True)
            else:
                command.add_argument("--prompt", required=True)
                command.add_argument("--model")
                command.add_argument("--timeout", type=int, default=900)
        elif name == "decision":
            command.add_argument("--owner", choices=("user", "agent"), required=True)
            command.add_argument("--text", required=True)
            command.add_argument("--basis", required=True)
        elif name == "resource":
            group = command.add_mutually_exclusive_group(required=True)
            group.add_argument("--spec")
            group.add_argument("--cleanup", action="store_true")
    return result


def main():
    try:
        result = execute(parser().parse_args())
        print(json.dumps(result, indent=2))
        return 1 if result.get("status") == "fail" else 0
    except (LoopError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(json.dumps({"error": "Interrupted; owned process stopped. Resume the run when ready."}), file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
