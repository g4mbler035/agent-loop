#!/usr/bin/env python3
"""Local state and evidence bookkeeping for skill-driven loops. Optional worker launch; no background service.

Typical round: start -> submit -> review (acceptance + review) -> finish -> deliver.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_core import (LoopError, MODES, STATE_FORMAT, TEMPLATES, VERSION, digest, effective_settings, git, inside, locked,  # noqa: E402
                       now, read_json, template, user_defaults_path, write_json)
from loop_schema import (delivery_receipt, inline_criteria, validate_criteria, validate_profile,  # noqa: E402,F401
                         validate_review)
from loop_checks import ABSENCE_KINDS, absence_argv, gate_preflight, is_absent, run_checks  # noqa: E402,F401
from loop_platform import resolve_argv  # noqa: E402
from loop_workers import HOSTS, LAUNCHABLE, WorkerUnavailable, launch, parse_receipt, route_reviewer  # noqa: E402
from loop_tasks import normalize, plan  # noqa: E402

LOCAL_EXCLUDES = ["/.loop/"]
SHARED_EXCLUDES = ["/.loop/runs/", "/.loop/baseline/", "/.loop/locks/", "/.loop/tasks/", "/.loop/.lock"]


# ---------------------------------------------------------------- project ---

def paths(project):
    root = Path(project).resolve()
    if not root.is_dir():
        raise LoopError(f"Project directory does not exist: {root}")
    state = root / ".loop"
    if state.is_symlink():
        raise LoopError(".loop must be a real directory, not a symlink")
    return root, state


def ensure_excludes(root, visibility):
    """Keep run evidence, issue bodies, and locks out of Git. Idempotent."""
    try:
        repo_root = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
    except LoopError:
        return None  # Plain folder: nothing to exclude from.
    if repo_root != root:
        raise LoopError("Use the Git repository root as the project")
    exclude = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
    entries = LOCAL_EXCLUDES if visibility == "local" else SHARED_EXCLUDES
    previous = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    additions = [entry for entry in entries if entry not in previous.splitlines()]
    if additions:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as stream:
            stream.write("\n# agent-loop local files\n" + "\n".join(additions) + "\n")
    return additions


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


# ------------------------------------------------------------------- runs ---

def load_run(state, run_id):
    if not re.fullmatch(r"[0-9a-f]{12}", run_id):
        raise LoopError("Invalid run id")
    directory = state / "runs" / run_id
    run = read_json(directory / "state.json")
    if run["project_id"] != read_json(state / "profile.json")["project_id"]:
        raise LoopError("Run belongs to another project")
    return directory, run


def run_state_format(run):
    if "state_format" in run:
        return run["state_format"]
    return 1 if str(run.get("version", "")).startswith("0.2") else 0  # v0.2 runs share format 1.


def save_run(directory, run):
    run["updated_at"] = now()
    write_json(directory / "state.json", run)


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
        raise LoopError("Submit a candidate first")
    path = directory / "rounds" / str(run["round"])
    if (path / "invalidated.json").exists():
        raise LoopError("This candidate was invalidated; submit a new one")
    candidate = read_json(path / "candidate.json")
    if snapshot(run) != candidate["snapshot"]:
        raise LoopError("Candidate changed after evaluation began; submit it as a new round")
    return path, candidate


def require_active(run):
    if run["status"] != "active":
        raise LoopError(f'Run is {run["status"]}; it is not active')


# --------------------------------------------------------------- commands ---

def cmd_init(ctx, args):
    root, state = ctx["root"], ctx["state"]
    if (state / "profile.json").exists():
        raise LoopError("Project is already configured; inspect/edit its profile instead of overwriting")
    for name in ("profile.md", "test-recipe.md", "features"):
        if (state / name).exists() or (state / name).is_symlink():
            raise LoopError(f"Existing {name} preserved; reconcile partial setup before initializing")
    profile = json.loads(template("profile.json"))
    profile.update(project_id=uuid.uuid4().hex, name=args.name or root.name, scope=args.scope, visibility=args.visibility)
    if args.agentic:
        profile["gate_policy"]["agent_eval"] = {"required": True}
        profile["agentic"] = {"enabled": True, "runtime": None, "eve": {"status": "assess", "rationale": ""}}
    validate_profile(profile)
    ensure_excludes(root, args.visibility)
    write_json(state / "profile.json", profile)
    (state / "features").mkdir()
    (state / "profile.md").write_text(template("profile.md"), encoding="utf-8")
    (state / "test-recipe.md").write_text(template("test-recipe.md"), encoding="utf-8")
    return {"project_id": profile["project_id"], "profile": str(state / "profile.json"), "status": "needs_configuration"}


def cmd_validate(ctx, args):
    profile = ctx["profile"]
    added = ensure_excludes(ctx["root"], profile.get("visibility", "local"))
    return {"valid": True, "project_id": profile["project_id"], "excludes_added": added or []}


def cmd_settings(ctx, args):
    path = user_defaults_path()
    created = bool(args.init) and not path.exists()
    if created:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template("defaults.json"), encoding="utf-8")
    return {"created": created, "settings": effective_settings(ctx.get("profile")), "personal_defaults": str(user_defaults_path()), "version": VERSION, "state_format": STATE_FORMAT}


def cmd_baseline(ctx, args):
    result = run_checks(ctx["profile"], ctx["root"], ctx["state"] / "baseline", ctx["state"])
    write_json(ctx["state"] / "baseline" / "result.json", result)
    return result


def cmd_task(ctx, args):
    raw = Path(args.input).read_text(encoding="utf-8") if args.provider == "text" else read_json(args.input)
    try:
        value = normalize(args.provider, raw)
    except ValueError as exc:
        raise LoopError(str(exc)) from exc
    target = ctx["state"] / "tasks" / (digest(value)[:12] + ".json")
    write_json(target, value)
    return {**value, "path": str(target)}


def cmd_feature_plan(ctx, args):
    shared = ctx["profile"].get("visibility") == "shared"
    try:
        value = plan(read_json(args.input), base=ctx["root"], allow_absolute=not shared)
    except ValueError as exc:
        raise LoopError(str(exc)) from exc
    target = ctx["state"] / "features" / ("plan-" + digest(value["tasks"])[:12] + ".json")
    write_json(target, {k: v for k, v in value.items() if k != "resolved_projects"})
    return {**value, "path": str(target)}


def cmd_absent(ctx, args):
    root = Path(args.root).resolve() if args.root else ctx["root"]
    if root != ctx["root"]:
        same_workspace(ctx["root"], root)
    try:
        absent = is_absent(args.kind, args.name, root)
    except OSError as exc:
        return {"kind": args.kind, "name": args.name, "absent": None, "status": "not_checked", "error": str(exc)}
    return {"kind": args.kind, "name": args.name, "root": str(root), "absent": absent, "status": "pass" if absent else "fail"}


def criteria_file(path, root):
    """Criteria come from the project, or from the package's default templates."""
    resolved = Path(path).resolve()
    if resolved.is_relative_to(TEMPLATES.resolve()):
        return read_json(resolved)
    return read_json(inside(path, root))


def resolve_brief(args, root):
    if args.feature:
        folder = inside(args.feature, root)
        brief, criteria = folder / "brief.md", folder / "criteria.json"
        if not brief.is_file() or not criteria.is_file():
            raise LoopError(f"{folder} needs brief.md and criteria.json (loop-design writes both)")
        return brief.read_bytes(), validate_criteria(read_json(criteria))
    if args.brief_text:
        brief_bytes = args.brief_text.encode("utf-8")
    elif args.brief:
        brief_bytes = inside(args.brief, root).read_bytes()
    else:
        raise LoopError("Give --feature DIR, --brief FILE, or --brief-text TEXT")
    if args.criteria:
        return brief_bytes, validate_criteria(criteria_file(args.criteria, root))
    if args.criterion:
        return brief_bytes, inline_criteria(args.criterion)
    raise LoopError("Give --criteria FILE or one or more --criterion TEXT")


def cmd_start(ctx, args):
    root, state, profile = ctx["root"], ctx["state"], ctx["profile"]
    settings = effective_settings(profile)
    max_rounds = args.max_rounds if args.max_rounds is not None else settings["default_max_rounds"]
    if not 1 <= max_rounds <= 100:
        raise LoopError("max-rounds must be 1..100")
    brief, criteria = resolve_brief(args, root)
    workspace = same_workspace(root, args.workspace or root)
    if args.mode == "implementation":
        missing = gate_preflight(profile, workspace)
        if missing:
            raise LoopError("Setup incomplete; configure gates before starting: " + ", ".join(missing))
    run_id = uuid.uuid4().hex[:12]
    directory = state / "runs" / run_id
    directory.mkdir(parents=True)
    (directory / "brief.md").write_bytes(brief)
    write_json(directory / "profile.json", profile)
    run = {"id": run_id, "project_id": profile["project_id"], "version": VERSION, "state_format": STATE_FORMAT, "mode": args.mode,
           "workspace": str(workspace), "criteria": criteria, "max_rounds": max_rounds, "round": 0, "status": "active", "phase": "needs_work",
           "unattended": args.unattended, "created_at": now(), "artifact": None, "delivery": None, "author_host": args.author_host,
           "delivery_policy": profile.get("delivery", {"implementation": "ready-pr"}), "review_policy": settings["review"],
           "workers": {}, "resources": {}, "decisions": [], "context": profile.get("context", {}), "tracker": profile.get("tracker", {})}
    save_run(directory, run)
    result = {**run, "next": "Have the author produce a candidate, then: submit --run " + run_id + ("" if args.mode == "implementation" else " --artifact PATH")}
    if author_host(run) is None:
        result["warning"] = "Author harness unknown: reviewer routing is off. Pass --author-host claude|codex (a Claude Code subagent is claude)."
    return result


def begin_round(ctx, args):
    root, state, directory, run = ctx["root"], ctx["state"], ctx["directory"], ctx["run"]
    require_active(run)
    if run["round"] >= run["max_rounds"]:
        raise LoopError("Review budget exhausted; finish or request an explicit extension")
    if run["round"]:
        previous = directory / "rounds" / str(run["round"])
        if not (previous / "review.json").exists() and not (previous / "invalidated.json").exists():
            raise LoopError("Submit a review (blocked/not_checked if needed) for the current candidate first")
        if run["phase"] != "needs_work":
            raise LoopError("Finish the current evaluation or explicitly invalidate it before another round")
    if run["mode"] != "implementation":
        if not args.artifact:
            raise LoopError("This mode requires --artifact pointing to the work being reviewed")
        candidate_path = Path(args.artifact).resolve()
        if not any(candidate_path.is_relative_to(p) for p in (root, Path(run["workspace"]))):
            raise LoopError("Artifact must belong to this project")
        if candidate_path == state or candidate_path in directory.parents or candidate_path == directory or candidate_path.is_relative_to(state / "runs"):
            raise LoopError("Use a dedicated artifact file/folder, not the run or state directory")
        run["artifact"] = str(candidate_path)
    authors = [sid for sid, w in run["workers"].items() if w["role"] == "author"]
    author = args.author or (authors[-1] if authors else "author")
    if author in run["workers"] and run["workers"][author]["role"] != "author":
        raise LoopError(f"{author} is registered as {run['workers'][author]['role']}, not author")
    host = run["workers"].get(author, {}).get("host") or run.get("author_host")
    candidate = snapshot(run)
    run["candidate_digest"] = candidate["digest"]
    run["round"] += 1
    write_json(directory / "rounds" / str(run["round"]) / "candidate.json", {"snapshot": candidate, "author_id": author, "author_host": host, "at": now()})
    run["phase"] = "evaluating"


def gate(ctx):
    directory, run = ctx["directory"], ctx["run"]
    if run["mode"] != "implementation":
        raise LoopError("Gates apply to implementation; other modes are evaluated by review")
    round_dir, candidate = current_round(directory, run)
    attempt = len(list(round_dir.glob("gate-attempt-*.json"))) + 1
    result = run_checks(read_json(directory / "profile.json"), Path(run["workspace"]), round_dir / "checks" / str(attempt), ctx["state"])
    if snapshot(run) != candidate["snapshot"]:
        raise LoopError("Checks modified the candidate; results cannot approve this version")
    result["artifact_digest"] = candidate["snapshot"]["digest"]
    write_json(round_dir / f"gate-attempt-{attempt}.json", result)
    write_json(round_dir / "gate.json", result)
    return result


def cmd_submit(ctx, args):
    begin_round(ctx, args)
    save_run(ctx["directory"], ctx["run"])
    result = dict(ctx["run"])
    if ctx["run"]["mode"] == "implementation" and not args.no_gates:
        result["gate"] = gate(ctx)
    needed = ["acceptance report", "review report"] if ctx["run"]["mode"] == "implementation" else ["review report"]
    result["next"] = f"Commission {', '.join(needed)} for digest {ctx['run']['candidate_digest']}, submit each with `review`, then `finish`"
    return result


def cmd_round(ctx, args):
    begin_round(ctx, args)
    return None


def cmd_check(ctx, args):
    require_active(ctx["run"])
    return {"__return__": gate(ctx)}


def cmd_review(ctx, args):
    directory, run = ctx["directory"], ctx["run"]
    require_active(run)
    round_dir, candidate = current_round(directory, run)
    if args.kind == "acceptance" and run["mode"] != "implementation":
        raise LoopError("Acceptance reports are specific to implementation")
    target = round_dir / f"{args.kind}.json"
    if target.exists():
        raise LoopError("A submitted report is immutable; revise in a new round")
    raw = json.loads(sys.stdin.read()) if args.report == "-" else read_json(args.report)
    report = validate_review(raw, run, candidate, args.kind)
    other = round_dir / ("review.json" if args.kind == "acceptance" else "acceptance.json")
    if other.exists() and read_json(other)["reviewer_id"] == report["reviewer_id"]:
        raise LoopError("Acceptance checker and reviewer must be distinct sessions")
    if args.kind == "review":
        for old in (directory / "rounds").glob("*/review.json"):
            if read_json(old)["reviewer_id"] == report["reviewer_id"]:
                raise LoopError("Each review round requires a fresh reviewer session")
    write_json(target, report)
    run["phase"] = "reviewed" if args.kind == "review" else "evaluating"


def report_passes(report, run, code_review):
    """A report passes when its verdict is pass, or when the only items keeping
    it from passing are criteria the user waived."""
    if not report:
        return False
    if report["verdict"] == "pass":
        return True
    waived = set(run.get("waivers", {}))
    if code_review or not waived or any(f["severity"] == "blocking" for f in report["findings"]):
        return False
    required = {c["id"] for c in run["criteria"] if c.get("required", True)} - waived
    return all(c["status"] == "pass" for c in report["criteria"] if c["id"] in required)


def cmd_finish(ctx, args):
    directory, run = ctx["directory"], ctx["run"]
    require_active(run)
    round_dir, candidate = current_round(directory, run)
    code = run["mode"] == "implementation"
    names = ["review"] + (["acceptance"] if code else [])
    reports = {name: read_json(round_dir / f"{name}.json") if (round_dir / f"{name}.json").exists() else {} for name in names}
    verdicts = {name: report_passes(report, run, code and name == "review") for name, report in reports.items()}
    missing = [name + " report" for name, report in reports.items() if not report]
    blockers = [name + ": " + report["verdict"] for name, report in reports.items() if report and not verdicts[name]]
    for name, report in reports.items():
        blockers += [f"{name} finding {f['id']}: {f['requested_change']}" for f in report.get("findings", []) if f["severity"] == "blocking"]
    passed = all(verdicts.values())
    notes = []
    if code:
        result = read_json(round_dir / "gate.json") if (round_dir / "gate.json").exists() else {}
        if not result:
            missing.append("gate result (run `check`)")
        elif result["status"] == "fail":
            blockers += ["gate: " + r["id"] + " " + r["status"] for r in result["checks"] if r["required"] and r["status"] != "pass"]
            blockers += ["gate missing: " + k for k in result["missing_required_kinds"]]
            # A red gate already decides the round; evaluators would judge a known-bad commit.
            missing = [m for m in missing if not m.endswith(" report")]
            notes.append("gate failed: evaluators skipped for this candidate")
        permitted_na = result.get("status") == "not_applicable" and bool(read_json(directory / "profile.json").get("no_gate_reason"))
        passed = passed and (result.get("status") == "pass" or permitted_na) and result.get("artifact_digest") == candidate["snapshot"]["digest"]
    missing += ["cleanup: " + name for name, resource in run["resources"].items() if resource["status"] != "cleaned"]
    next_action = "supply missing evidence (no round is spent)" if missing else "deliver" if passed else "send findings to the author, then submit a revision"
    if reports["review"]:
        reviewer = run["workers"].get(reports["review"]["reviewer_id"], {}).get("host")
        source = candidate.get("author_host") if candidate.get("author_host") != "native" else None
        if not reviewer or not source:
            notes.append("cross-harness review not shown: reviewer or author harness unknown")
        elif reviewer == source:
            notes.append(f"review ran on the author's harness ({source})")
    if run.get("waivers"):
        notes.append("waived by user: " + ", ".join(sorted(run["waivers"])))
    run["completion"] = {"missing": missing, "blockers": blockers, "notes": notes, "next_action": next_action, "round": run["round"], "max_rounds": run["max_rounds"]}
    if missing:
        run["phase"] = "awaiting_evidence"
    elif passed:
        run.update(status="ready", phase="accepted")
    elif run["round"] >= run["max_rounds"]:
        run.update(status="exhausted", phase="needs_work")
        run["completion"]["next_action"] = "report unresolved findings; resume --extra-rounds N only on user instruction"
    elif any(r.get("verdict") == "blocked" for r in reports.values()):
        run.update(status="blocked", phase="needs_work")
    else:
        run["phase"] = "needs_work"


def cmd_worker(ctx, args):
    run = ctx["run"]
    if run["status"] not in ("active", "blocked"):
        raise LoopError("Workers can only join an active or blocked run")
    text = Path(args.receipt).read_text(encoding="utf-8")
    try:
        record = {**parse_receipt(args.host, text), "host": args.host, "provenance": "imported-host-receipt"}
    except (ValueError, TypeError) as exc:
        raise LoopError(str(exc)) from exc
    receipt = ctx["directory"] / "workers" / (digest(text) + ".json")
    receipt.parent.mkdir(exist_ok=True)
    receipt.write_text(text, encoding="utf-8")
    record["receipt"] = str(receipt)
    register(run, record, args.role)


def register(run, record, role):
    identifier = record["session_id"]
    if identifier in run["workers"] and run["workers"][identifier]["role"] != role:
        raise LoopError("Author, acceptance checker, and reviewer must use distinct sessions")
    record.update(role=role, registered_at=now())
    run["workers"][identifier] = record
    return record


def author_host(run):
    """The harness the author runs in, or None when unknown. A native subagent
    has no harness of its own: --author-host names the parent's harness."""
    registered = [w.get("host") for w in run["workers"].values() if w["role"] == "author" and w.get("host") not in (None, "native")]
    host = registered[-1] if registered else run.get("author_host")
    return None if host in (None, "native") else host


def repository_refs(workspace):
    """Every ref of the shared repository, stash included. Worktree removal
    does not undo ref changes, so evaluators must leave these untouched."""
    return git(workspace, "for-each-ref", "--format=%(refname) %(objectname)")


@contextmanager
def scratch_worktree(run, evaluation, logs):
    """A disposable detached worktree at the candidate commit, prepared with the
    profile's copied files and setup commands, removed afterwards."""
    workspace = Path(run["workspace"])
    folder = Path(tempfile.mkdtemp(prefix=f"loop-{run['id']}-scratch-"))
    folder.rmdir()
    git(workspace, "worktree", "add", "--detach", str(folder), run["candidate_digest"])
    try:
        for relative in evaluation.get("scratch_copy", []):
            source = inside(workspace / relative, workspace)
            if not source.exists():
                raise LoopError(f"evaluation.scratch_copy: {relative} does not exist in the workspace")
            target = folder / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
        for number, argv in enumerate(evaluation.get("scratch_setup", []), 1):
            log = logs / f"setup-{number}.log"
            logs.mkdir(parents=True, exist_ok=True)
            with log.open("wb") as stream:
                code = subprocess.run(resolve_argv(argv), cwd=folder, stdout=stream, stderr=subprocess.STDOUT, timeout=1800).returncode
            if code:
                raise LoopError(f"Scratch setup {' '.join(argv)} exited {code}; see {log}")
        yield folder
    finally:
        subprocess.run(["git", "-C", str(workspace), "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
        subprocess.run(["git", "-C", str(workspace), "worktree", "prune"], capture_output=True)


def prepare_launch(ctx, args):
    """Under the run lock: decide host, access, and what the worker may do."""
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] not in ("active", "blocked"):
        raise LoopError("Workers can only join an active or blocked run")
    profile = read_json(directory / "profile.json")
    settings = effective_settings(profile)
    evaluation = profile.get("evaluation", {})
    host = args.host
    if not host and args.role != "author":
        source = author_host(run)
        if not source:
            raise LoopError("Author's harness is unknown, so routing cannot pick a reviewer. Start with --author-host HOST "
                            "(a Claude Code subagent is claude), or pass --host")
        host = route_reviewer(settings, source)
        if not host:
            raise LoopError(f"No routing rule for author host {source}; add one to review.routing or pass --host")
    if host not in LAUNCHABLE:
        raise LoopError(f"Workers can be launched on {' or '.join(LAUNCHABLE)} only; run {host} workers yourself and import their receipt")
    code = run["mode"] == "implementation"
    plan = {"host": host, "code": code, "evaluation": evaluation, "workspace": run["workspace"],
            "common": dict(model=args.model, timeout=args.timeout, extra_args=settings["hosts"].get(host, {}).get("extra_args", []), read_dirs=[str(ctx["state"])])}
    if args.role == "author":
        plan["access"] = "author"
    elif not code:
        plan["access"] = "read"
    else:
        if run["round"] < 1:
            raise LoopError("Submit a candidate before launching evaluators")
        candidate = current_round(directory, run)[1]
        plan.update(candidate=candidate["snapshot"], refs=repository_refs(run["workspace"]), run_for_scratch={"id": run["id"], "workspace": run["workspace"], "candidate_digest": run["candidate_digest"]})
        checks = [c["argv"] for c in profile["checks"]]
        if args.role == "review":
            plan.update(access="review", commands=checks)
        else:
            if not evaluation.get("acceptance_launch"):
                raise LoopError("Launched acceptance checkers need evaluation.acceptance_launch and acceptance_commands in the profile. "
                                "Otherwise run the checker as a native subagent with your own permissions")
            loopctl = str(Path(__file__).resolve())
            helper = [[exe, loopctl] for exe in (sys.executable, "python", "python3")]
            plan.update(access="acceptance", commands=checks + evaluation["acceptance_commands"] + helper,
                        network=evaluation.get("acceptance_network", False), write_dirs=[str(ctx["state"])])
    return plan


def run_worker(plan, prompt, destination):
    """Outside any lock: the worker may run for many minutes."""
    common = dict(plan["common"])
    extra = {k: plan[k] for k in ("commands", "network", "write_dirs") if k in plan}
    if plan["access"] in ("review", "acceptance"):
        with scratch_worktree(plan["run_for_scratch"], plan["evaluation"], destination) as scratch:
            record = launch(plan["host"], scratch, prompt, destination, access=plan["access"], **common, **extra)
        workspace = Path(plan["workspace"])
        try:
            head = git(workspace, "rev-parse", "HEAD")
            clean = not git(workspace, "status", "--porcelain", "--untracked-files=all")
        except LoopError:
            head, clean = None, False
        if head != plan["candidate"]["digest"] or not clean or repository_refs(workspace) != plan["refs"]:
            raise LoopError("The evaluator changed the candidate workspace or the repository's refs; its output cannot count. Restore them and relaunch")
        return record
    return launch(plan["host"], Path(plan["workspace"]), prompt, destination, access=plan["access"], **common, **extra)


def worker_launch(ctx, args, lock_root):
    """worker-launch holds the run lock only to prepare and to register, so
    the acceptance checker and the reviewer can run at the same time."""
    prompt = Path(args.prompt).read_text(encoding="utf-8")
    with locked(lock_root, wait=60):
        ctx["directory"], ctx["run"] = load_run(ctx["state"], args.run)
        plan = prepare_launch(ctx, args)
    destination = ctx["state"] / "runs" / args.run / "workers" / uuid.uuid4().hex[:12]
    try:
        record = run_worker(plan, prompt, destination)
    except WorkerUnavailable as exc:
        raise LoopError(str(exc), reason="worker_unavailable") from exc
    except (ValueError, subprocess.TimeoutExpired) as exc:
        raise LoopError(str(exc)) from exc
    with locked(lock_root, wait=60):
        directory, run = load_run(ctx["state"], args.run)
        if plan.get("candidate") and run.get("candidate_digest") != plan["candidate"]["digest"]:
            raise LoopError("A new candidate was submitted while the worker ran; its output belongs to the old one")
        register(run, record, args.role)
        save_run(directory, run)
        return run


def cmd_decision(ctx, args):
    ctx["run"]["decisions"].append({"owner": args.owner, "decision": args.text, "basis": args.basis, "at": now()})


def cmd_resource(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    if args.spec:
        if run["status"] != "active":
            raise LoopError("Resource registration requires an active run")
        spec = read_json(args.spec)
        name = spec.get("name", "")
        if not isinstance(name, str) or not re.fullmatch(r"loop-" + run["id"] + r"-[a-zA-Z0-9_.-]+", name):
            raise LoopError("Owned resource names must start with loop-RUN_ID-")
        if isinstance(spec.get("verify_absent"), str):
            if spec["verify_absent"] not in ABSENCE_KINDS:
                raise LoopError("verify_absent must be an argv array or one of " + ", ".join(ABSENCE_KINDS))
            spec["verify_absent"] = absence_argv(spec["verify_absent"], name if spec["verify_absent"] != "path" else spec.get("path", name), ctx["root"], run["workspace"])
        for field in ("cleanup", "verify_absent"):
            if not isinstance(spec.get(field), list) or not spec[field] or not all(isinstance(s, str) and s for s in spec[field]):
                raise LoopError(f"Resource {field} must be an argv array")
        if name in run["resources"]:
            raise LoopError("Resource already registered")
        run["resources"][name] = {**spec, "status": "owned", "registered_at": now()}
        return
    for name, resource in run["resources"].items():
        if resource["status"] == "cleaned":
            continue
        cleanup_profile = {**ctx["profile"], "checks": [
            {"id": "cleanup", "kind": "other", "argv": resource["cleanup"], "timeout_seconds": 120},
            {"id": "verify", "kind": "other", "argv": resource["verify_absent"], "timeout_seconds": 30}],
            "gate_policy": {k: {"required": False, "reason": "Resource cleanup"} for k in ("unit", "integration", "agent_eval")}, "agentic": {"enabled": False}}
        result = run_checks(cleanup_profile, Path(run["workspace"]), directory / "cleanup" / name, ctx["state"])
        write_json(directory / "cleanup" / name / "result.json", result)
        resource["status"] = "cleaned" if result["status"] == "pass" else "cleanup_failed"
        resource["verified_at"] = now()


def cmd_waive(ctx, args):
    run = ctx["run"]
    if run["status"] not in ("active", "blocked", "exhausted", "paused"):
        raise LoopError("Waivers apply to an unfinished run")
    if run.get("unattended"):
        raise LoopError("Waivers need the user's decision; an unattended run reports the criterion as not checked instead")
    ids = {c["id"] for c in run["criteria"]}
    if args.criterion not in ids:
        raise LoopError(f"Unknown criterion {args.criterion}")
    # Only a criterion evaluators could not check may be waived; a failed one goes back to the author.
    round_dir = ctx["directory"] / "rounds" / str(run["round"])
    statuses = [entry["status"] for name in ("acceptance", "review") if (round_dir / f"{name}.json").exists()
                for entry in read_json(round_dir / f"{name}.json").get("criteria", []) if entry["id"] == args.criterion]
    if not statuses or any(status != "not_checked" for status in statuses):
        raise LoopError(f"{args.criterion} can be waived only when the current round's reports mark it not_checked (found: {statuses or 'no report'})")
    run.setdefault("waivers", {})[args.criterion] = {"reason": args.reason, "at": now()}
    if run["status"] in ("blocked", "exhausted") and run["round"]:
        # The waiver changes the judgment, not the candidate: let finish re-judge it.
        run["status"] = "active"


def cmd_block(ctx, args):
    run = ctx["run"]
    require_active(run)
    run.setdefault("blocks", []).append({"reason": args.reason, "at": now()})
    run["status"] = "blocked"


def cmd_pause(ctx, args):
    run = ctx["run"]
    if run["status"] not in ("active", "ready"):
        raise LoopError("Only active or ready runs can be paused")
    run["paused_status"] = run["status"]
    run["status"] = "paused"


def cmd_resume(ctx, args):
    run = ctx["run"]
    if run["status"] not in ("paused", "blocked", "exhausted"):
        raise LoopError("Run is not paused, blocked, or exhausted")
    if args.extra_rounds < 0 or run["max_rounds"] + args.extra_rounds > 100:
        raise LoopError("Invalid extra round budget")
    if run["status"] == "exhausted" and not args.extra_rounds:
        raise LoopError("Budget exhausted; explicit extra rounds are required")
    run["max_rounds"] += args.extra_rounds
    run.setdefault("resumptions", []).append({"reason": args.reason, "extra_rounds": args.extra_rounds, "at": now()})
    run["status"] = run.pop("paused_status", "active") if run["status"] == "paused" else "active"


def cmd_invalidate(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] not in ("active", "ready") or not run["round"]:
        raise LoopError("Only an active/ready candidate can be invalidated")
    write_json(directory / "rounds" / str(run["round"]) / "invalidated.json", {"reason": args.reason, "at": now()})
    run.update(status="exhausted" if run["round"] >= run["max_rounds"] else "active", phase="needs_work")


def cmd_deliver(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] != "ready":
        raise LoopError("Only ready runs can be marked delivered")
    current_round(directory, run)
    if run["mode"] == "implementation":
        if run["delivery_policy"].get("implementation", "ready-pr") == "branch":
            head = git(run["workspace"], "rev-parse", "--verify", "refs/heads/" + args.reference)
            if head != run["candidate_digest"]:
                raise LoopError("Branch head is not the accepted commit")
        else:
            if not args.receipt:
                raise LoopError("Delivery needs --receipt: `gh pr view --json url,state,isDraft,headRefOid` or {url, open, draft, head_commit}")
            receipt = delivery_receipt(read_json(args.receipt))
            if receipt["url"] != args.reference or receipt["open"] is not True or receipt["head_commit"] != run["candidate_digest"]:
                raise LoopError("Receipt must describe the open PR at the accepted commit")
            if receipt["draft"] is not False:
                raise LoopError("Accepted implementations must be ready for review, not draft")
    run.update(status="completed", delivery=args.reference)


def cmd_status(ctx, args):
    return {"__return__": ctx["run"]}


# Commands that work without a run, and whether they need a configured profile.
PROJECT_COMMANDS = {"init": cmd_init, "validate": cmd_validate, "settings": cmd_settings, "baseline": cmd_baseline,
                    "task": cmd_task, "feature-plan": cmd_feature_plan, "absent": cmd_absent, "start": cmd_start}
RUN_COMMANDS = {"status": cmd_status, "submit": cmd_submit, "round": cmd_round, "check": cmd_check, "review": cmd_review,
                "finish": cmd_finish, "worker": cmd_worker, "worker-launch": None, "decision": cmd_decision,
                "resource": cmd_resource, "waive": cmd_waive, "block": cmd_block, "pause": cmd_pause, "resume": cmd_resume,
                "invalidate": cmd_invalidate, "deliver": cmd_deliver}


def execute(args):
    root, state = paths(args.project)
    ctx = {"root": root, "state": state}
    if args.command == "status":
        ctx["directory"], ctx["run"] = load_run(state, args.run)
        return ctx["run"]  # Lock-free read of atomically replaced state.
    if args.command == "absent":
        return cmd_absent(ctx, args)
    if args.command == "settings" and not (state / "profile.json").exists():
        return cmd_settings(ctx, args)  # Personal defaults need no project (and leave no lock behind).
    if args.command in RUN_COMMANDS:
        load_run(state, args.run)  # Validate the ID before using it as a path.
        lock_root = state / "runs" / args.run
        if args.command == "worker-launch":
            validate_profile(read_json(state / "profile.json"))
            return worker_launch(ctx, args, lock_root)
    else:
        lock_root = state / "baseline" if args.command == "baseline" else state
    with locked(lock_root):
        if args.command == "init":
            return cmd_init(ctx, args)
        ctx["profile"] = validate_profile(read_json(state / "profile.json"))
        if args.command in PROJECT_COMMANDS:
            return PROJECT_COMMANDS[args.command](ctx, args)
        ctx["directory"], ctx["run"] = load_run(state, args.run)
        if run_state_format(ctx["run"]) != STATE_FORMAT:
            raise LoopError("This run's saved state format is not supported by this helper. Inspect it with status, then start a linked new run")
        result = RUN_COMMANDS[args.command](ctx, args)
        if isinstance(result, dict) and "__return__" in result:
            if args.command != "status":
                save_run(ctx["directory"], ctx["run"])
            return result["__return__"]
        save_run(ctx["directory"], ctx["run"])
        return result if result is not None else ctx["run"]


def host_name(value):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", value):
        raise argparse.ArgumentTypeError("host names are lowercase words, e.g. claude, codex, copilot")
    return value


def parser():
    result = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    result.add_argument("--project", required=True, help="Canonical project root containing .loop")
    sub = result.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Create a local profile")
    init.add_argument("--scope", required=True, choices=("work", "university", "personal"))
    init.add_argument("--name")
    init.add_argument("--visibility", choices=("local", "shared"), default="local")
    init.add_argument("--agentic", action="store_true")
    sub.add_parser("validate", help="Validate the profile and repair Git excludes")
    settings = sub.add_parser("settings", help="Show effective defaults, routing, and versions")
    settings.add_argument("--init", action="store_true", help="Create ~/.agent-loop/defaults.json from the template if missing")
    sub.add_parser("baseline", help="Run gates on the project root")
    task = sub.add_parser("task", help="Save a GitHub/Linear/plain-text task locally")
    task.add_argument("--provider", choices=("text", "github", "linear"), required=True)
    task.add_argument("--input", required=True)
    feature = sub.add_parser("feature-plan", help="Validate a multi-repo dependency plan")
    feature.add_argument("--input", required=True)
    absent = sub.add_parser("absent", help="Exit 0 when a named resource no longer exists")
    absent.add_argument("--kind", choices=ABSENCE_KINDS, required=True)
    absent.add_argument("--name", required=True)
    absent.add_argument("--root", help="Workspace the resource lives in (default: project root)")
    start = sub.add_parser("start", help="Start a run")
    start.add_argument("--mode", choices=MODES, required=True)
    start.add_argument("--feature", help="Folder with brief.md and criteria.json (written by loop-design)")
    start.add_argument("--brief")
    start.add_argument("--brief-text")
    start.add_argument("--criteria")
    start.add_argument("--criterion", action="append", help='Repeatable: "TEXT" or "ID: TEXT"')
    start.add_argument("--workspace")
    start.add_argument("--max-rounds", type=int)
    start.add_argument("--author-host", type=host_name, help="Harness the author runs in (claude, codex, copilot, cursor, ...); selects the reviewer via routing")
    start.add_argument("--unattended", action="store_true")
    for name in RUN_COMMANDS:
        command = sub.add_parser(name)
        command.add_argument("--run", required=True)
        if name in ("submit", "round"):
            command.add_argument("--author", help="Author session id (defaults to the registered author)")
            command.add_argument("--artifact")
            if name == "submit":
                command.add_argument("--no-gates", action="store_true", help="Freeze the candidate without running gates yet")
        elif name == "review":
            command.add_argument("--kind", choices=("review", "acceptance"), default="review")
            command.add_argument("--report", required=True, help="Report JSON file, or - for stdin")
        elif name == "resume":
            command.add_argument("--extra-rounds", type=int, default=0)
            command.add_argument("--reason", required=True)
        elif name == "deliver":
            command.add_argument("--reference", required=True, help="PR URL, branch name, or output path")
            command.add_argument("--receipt", "--pr-receipt", dest="receipt")
        elif name == "waive":
            command.add_argument("--criterion", required=True)
            command.add_argument("--reason", required=True, help="The user's words and why the criterion cannot be checked here")
        elif name in ("invalidate", "block"):
            command.add_argument("--reason", required=True)
        elif name == "worker":
            command.add_argument("--role", choices=("author", "acceptance", "review"), required=True)
            command.add_argument("--host", choices=HOSTS, required=True)
            command.add_argument("--receipt", required=True)
        elif name == "worker-launch":
            command.add_argument("--role", choices=("author", "acceptance", "review"), required=True)
            command.add_argument("--host", choices=LAUNCHABLE, help="Defaults to the routing rule for the author's host")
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
        failed = result.get("status") in ("fail", "not_checked") or result.get("gate", {}).get("status") == "fail"
        return 1 if failed else 0
    except (LoopError, OSError, ValueError) as exc:
        error = {"error": str(exc)}
        if getattr(exc, "reason", None):
            error["reason"] = exc.reason
        print(json.dumps(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(json.dumps({"error": "Interrupted; owned process stopped. Resume the run when ready."}), file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
