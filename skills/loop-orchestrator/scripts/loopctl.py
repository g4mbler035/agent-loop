#!/usr/bin/env python3
"""Local state and evidence bookkeeping for skill-driven loops. Optional worker launch; no background service.

Typical round: worktree -> start -> submit -> evaluate (or review + finish) -> deliver.
Implementation runs live in .loop/features/NAME/run/; address them with --feature NAME.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fnmatch
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_core import (LoopError, MODES, STATE_FORMAT, TEMPLATES, VERSION, digest, effective_settings, git, inside, locked,  # noqa: E402
                       now, read_json, template, user_config_path, user_home, write_json)
from loop_config import convert, load_feature, load_profile, read_toml, save_profile, toml_dumps  # noqa: E402
from loop_schema import (CODE_RUBRIC, delivery_receipt, inline_criteria, normalize_report, validate_criteria,  # noqa: E402,F401
                         validate_profile, validate_review)
from loop_checks import ABSENCE_KINDS, absence_argv, gate_preflight, is_absent, run_checks  # noqa: E402,F401
from loop_platform import resolve_argv  # noqa: E402
from loop_workers import HOSTS, LAUNCHABLE, WorkerUnavailable, launch, parse_receipt, route_reviewer  # noqa: E402
from loop_tasks import normalize, plan  # noqa: E402

LOCAL_EXCLUDES = ["/.loop/"]
SHARED_EXCLUDES = ["/.loop/runs/", "/.loop/baseline/", "/.loop/locks/", "/.loop/tasks/", "/.loop/.lock", "/.loop/worktrees/",
                   "/.loop/features/*/run/", "/.loop/features/*/history/", "/.loop/backup-0.3/"]
ROLES = Path(__file__).resolve().parent.parent / "references" / "roles"
UNFINISHED = ("active", "blocked", "paused", "checkpoint", "exhausted")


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
    """Keep run evidence, worktrees, and locks out of Git. Idempotent."""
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


def detect_base_branch(root):
    try:
        return git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").split("/", 1)[1]
    except (LoopError, IndexError):
        try:
            return git(root, "rev-parse", "--abbrev-ref", "HEAD")
        except LoopError:
            return None


# ------------------------------------------------------------------- runs ---

def feature_name(value):
    name = Path(value).name if "/" in value or "\\" in value else value
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or name.startswith("."):
        raise LoopError("Feature names are letters, digits, dot, dash, underscore")
    return name


def run_location(state, run_id=None, feature=None):
    if feature:
        return state / "features" / feature_name(feature) / "run"
    if not run_id or not re.fullmatch(r"[0-9a-f]{12}", run_id):
        raise LoopError("Invalid run id")
    direct = state / "runs" / run_id
    if direct.exists():
        return direct
    for candidate in (state / "features").glob("*/run/state.json"):
        if read_json(candidate).get("id") == run_id:
            return candidate.parent
    return direct


def load_run(state, run_id=None, feature=None):
    directory = run_location(state, run_id, feature)
    if not (directory / "state.json").exists():
        raise LoopError(f"No run at {directory}" + (f"; start one with start --feature {feature}" if feature else ""))
    run = read_json(directory / "state.json")
    if run["project_id"] != load_profile(state)["project_id"]:
        raise LoopError("Run belongs to another project")
    return directory, run


def run_state_format(run):
    if "state_format" in run:
        return run["state_format"]
    return 1 if str(run.get("version", "")).startswith("0.2") else 0  # v0.2 runs share format 1.


def save_run(directory, run):
    run["updated_at"] = now()
    write_json(directory / "state.json", run)


def address(run):
    return f"--feature {run['feature']}" if run.get("feature") else f"--run {run['id']}"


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


def awaiting_final(run):
    """The current round waits for a final review; kept in state so polling,
    imports and packets agree even after finish reports missing evidence."""
    return bool(run["round"]) and run.get("final_pending") == run["round"]


def require_active(run):
    if run["status"] != "active":
        raise LoopError(f'Run is {run["status"]}; it is not active')


def round_reports(directory, number):
    folder = directory / "rounds" / str(number)
    return {name: read_json(folder / f"{name}.json") for name in ("review", "acceptance", "final-review") if (folder / f"{name}.json").exists()}


def fingerprint(finding):
    """Identity of the whole finding except its id, severity and follow-up
    note: a deferral covers this finding only. Any change in what it says,
    where, or what resolves it is a new issue that needs its own decision."""
    content = {k: v for k, v in finding.items() if k not in ("id", "severity", "follow_up")}
    content["files"] = sorted(content.get("files") or [])
    return digest(json.dumps(content, ensure_ascii=False, sort_keys=True))


def is_deferred(run, finding, source):
    """Only review findings can be deferred; acceptance findings never are."""
    entry = run.get("deferred", {}).get(finding["id"])
    return source != "acceptance" and bool(entry) and entry.get("fingerprint") in (None, fingerprint(finding))


def open_findings(directory, run, blocking_only=True, current=False):
    """Blocking findings that are not deferred: from the last judged round,
    plus (current=True) the reports of the current round, newest first."""
    rounds = sorted({int(n) for n in run.get("judged", {})})[-1:]
    if current and run["round"] and run["round"] not in rounds:
        rounds.append(run["round"])
    found, seen = [], set()
    for number in reversed(rounds):
        for name, report in round_reports(directory, number).items():
            for finding in report.get("findings", []):
                if (finding["severity"] == "blocking" or not blocking_only) and not is_deferred(run, finding, name) and finding["id"] not in seen:
                    seen.add(finding["id"])
                    found.append({**finding, "source": name})
    return found


def gate_valid(directory, run, round_dir, candidate):
    """The saved gate passed (or the config is gate-free with a reason) at the submitted digest."""
    result = read_json(round_dir / "gate.json") if (round_dir / "gate.json").exists() else {}
    permitted_na = result.get("status") == "not_applicable" and bool(read_json(directory / "profile.json").get("no_gate_reason"))
    return result, (result.get("status") == "pass" or permitted_na) and result.get("artifact_digest") == candidate["snapshot"]["digest"]


# ---------------------------------------------------------------- project commands ---

def cmd_init(ctx, args):
    root, state = ctx["root"], ctx["state"]
    if (state / "config.toml").exists() or (state / "profile.json").exists():
        raise LoopError("Project is already configured; inspect/edit .loop/config.toml instead of overwriting (0.3 projects: convert)")
    if (state / "features").exists():
        raise LoopError("Existing features preserved; reconcile partial setup before initializing")
    profile = read_toml(TEMPLATES / "config.toml")
    profile.update(project_id=uuid.uuid4().hex, name=args.name or root.name, scope=args.scope, visibility=args.visibility)
    base = detect_base_branch(root)
    if base:
        profile["base_branch"] = base
    if args.agentic:
        profile["gate_policy"]["agent_eval"] = {"required": True}
        profile["agentic"] = {"enabled": True, "eve": {"status": "assess", "rationale": ""}}
    validate_profile(profile)
    ensure_excludes(root, args.visibility)
    state.mkdir(exist_ok=True)
    text = template("config.toml")
    for key in ("project_id", "name", "scope", "visibility"):
        text = re.sub(rf'^{key} = "[^"]*"', f'{key} = {json.dumps(profile[key])}', text, count=1, flags=re.M)
    if base:
        text = re.sub(r'^base_branch = "[^"]*"', f'base_branch = {json.dumps(base)}', text, count=1, flags=re.M)
    (state / "config.toml").write_text(text, encoding="utf-8")
    if args.agentic:
        save_profile(state, profile, "# agent-loop project config")
    (state / "features").mkdir()
    return {"project_id": profile["project_id"], "config": str(state / "config.toml"), "base_branch": base, "status": "needs_configuration"}


def cmd_convert(ctx, args):
    converted = convert(ctx["state"], user_home())
    if converted:
        ensure_excludes(ctx["root"], load_profile(ctx["state"]).get("visibility", "local"))
    return {"converted": converted, "backup": str(ctx["state"] / "backup-0.3") if converted else None}


def cmd_validate(ctx, args):
    profile = ctx["profile"]
    added = ensure_excludes(ctx["root"], profile.get("visibility", "local"))
    instructions = [p for p in profile.get("context", {}).get("instructions", []) if (ctx["root"] / p).exists()]
    return {"valid": True, "project_id": profile["project_id"], "excludes_added": added or [], "instructions_found": instructions}


def cmd_settings(ctx, args):
    path = user_config_path()
    created = bool(args.init) and not path.exists()
    if created:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template("global.toml"), encoding="utf-8")
    feature = load_feature(ctx["state"] / "features" / feature_name(args.feature))[2] if args.feature and ctx.get("profile") else None
    _, sources = effective_settings(ctx.get("profile"), feature, sources=True)
    return {"created": created, "settings": sources, "global_config": str(path), "version": VERSION, "state_format": STATE_FORMAT}


def cmd_baseline(ctx, args):
    result = run_checks(ctx["profile"], ctx["root"], ctx["state"] / "baseline", ctx["state"], baseline=True)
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


def marker(worktree):
    return Path(git(worktree, "rev-parse", "--path-format=absolute", "--git-dir")) / "agent-loop-owner"


def owns(owner, worktree):
    try:
        found = marker(worktree)
    except LoopError:
        return False
    return bool(owner.get("token")) and found.is_file() and found.read_text(encoding="utf-8").strip() == owner["token"]


def checked_out_elsewhere(root, branch, except_path=None):
    listing = git(root, "worktree", "list", "--porcelain").split("\n\n")
    return [b.splitlines()[0][9:] for b in listing if f"branch refs/heads/{branch}" in b.splitlines()
            and (except_path is None or Path(b.splitlines()[0][9:]).resolve() != Path(except_path).resolve())]


def owner_file(state, name):
    return state / "worktrees" / ".owners" / f"{name}.json"


def cmd_worktree(ctx, args):
    """Create .loop/worktrees/NAME on a new branch from origin/<base_branch>."""
    root, state = ctx["root"], ctx["state"]
    name = feature_name(args.feature)
    branch = args.branch or name
    base = args.base or ctx["profile"].get("base_branch") or detect_base_branch(root)
    if not base:
        raise LoopError("No base branch: set base_branch in .loop/config.toml or pass --base")
    folder = state / "worktrees" / name
    if folder.exists():
        raise LoopError(f"{folder} already exists")
    if subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "refs/heads/" + branch], capture_output=True).returncode == 0:
        raise LoopError(f"Branch {branch} already exists")
    fetched = subprocess.run(["git", "-C", str(root), "fetch", "--quiet", "origin", base], capture_output=True).returncode == 0
    start = "origin/" + base if fetched else base
    git(root, "worktree", "add", "-q", "-b", branch, str(folder), start)
    token = uuid.uuid4().hex
    # The marker lives in Git's private folder for this worktree, which Git
    # deletes with the worktree: a checkout recreated at the same path lacks it.
    marker(folder).write_text(token, encoding="utf-8")
    write_json(owner_file(state, name), {"worktree": str(folder.resolve()), "branch": branch, "base": base, "token": token, "at": now()})
    return {"worktree": str(folder), "branch": branch, "base": start, "base_commit": git(folder, "rev-parse", "HEAD"),
            "next": f"start --mode implementation --feature {name} --workspace {folder} --author-host HOST"}


# ------------------------------------------------------------------- start ---

def criteria_file(path, root):
    """Criteria from the project (JSON or TOML), or from the package's templates."""
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(TEMPLATES.resolve()):
        resolved = inside(path, root)
    if resolved.suffix == ".toml":
        return read_toml(resolved).get("criteria")
    return read_json(resolved)


def resolve_spec(args, root, state):
    """(spec bytes, criteria, feature settings, feature name)."""
    if args.feature:
        name = feature_name(args.feature)
        spec, criteria, feature = load_feature(state / "features" / name)
        return spec, validate_criteria(criteria), feature, name
    if args.spec_text:
        spec = args.spec_text.encode("utf-8")
    elif args.spec:
        spec = inside(args.spec, root).read_bytes()
    else:
        raise LoopError("Give --feature NAME, --spec FILE, or --spec-text TEXT")
    if args.criteria:
        return spec, validate_criteria(criteria_file(args.criteria, root)), {}, None
    if args.criterion:
        return spec, inline_criteria(args.criterion), {}, None
    raise LoopError("Give --criteria FILE or one or more --criterion TEXT")


def archive_run(folder):
    """Move features/NAME/run to features/NAME/history/run-N."""
    history = folder.parent / "history"
    number = len(list(history.glob("run-*"))) + 1 if history.exists() else 1
    history.mkdir(exist_ok=True)
    target = history / f"run-{number}"
    folder.rename(target)
    return target


def cmd_start(ctx, args):
    root, state, profile = ctx["root"], ctx["state"], ctx["profile"]
    spec, criteria, feature, name = resolve_spec(args, root, state)
    settings = effective_settings(profile, feature)
    max_rounds = args.max_rounds if args.max_rounds is not None else feature.get("max_rounds", settings["default_max_rounds"])
    if type(max_rounds) is not int or not 1 <= max_rounds <= 100:
        raise LoopError("max-rounds must be 1..100")
    workspace = same_workspace(root, args.workspace or root)
    if args.mode == "implementation":
        missing = gate_preflight(profile, workspace)
        if missing:
            raise LoopError("Setup incomplete; configure gates before starting: " + ", ".join(missing))
    run_id = uuid.uuid4().hex[:12]
    previous = None
    if name and args.mode == "implementation":
        directory = state / "features" / name / "run"
        if (directory / "state.json").exists():
            old = read_json(directory / "state.json")
            if old["status"] in UNFINISHED and not args.replace:
                raise LoopError(f"Feature {name} has a {old['status']} run; continue it, cancel it, or start with --replace to archive it")
            previous = str(archive_run(directory))
    else:
        directory = state / "runs" / run_id
    directory.mkdir(parents=True)
    (directory / "spec.md").write_bytes(spec)
    write_json(directory / "profile.json", profile)
    write_json(directory / "settings.json", settings)
    branch = None
    if args.mode == "implementation":
        try:
            branch = git(workspace, "rev-parse", "--abbrev-ref", "HEAD")
        except LoopError:
            branch = None
    run = {"id": run_id, "project_id": profile["project_id"], "version": VERSION, "state_format": STATE_FORMAT, "mode": args.mode,
           "feature": name if args.mode == "implementation" else None, "previous_run": previous,
           "workspace": str(workspace), "branch": branch, "base_commit": git(workspace, "rev-parse", "HEAD") if branch else None,
           "criteria": criteria, "max_rounds": max_rounds, "round": 0, "spent": 0, "red_gates": 0, "judged": {},
           "status": "active", "phase": "needs_work", "unattended": args.unattended, "created_at": now(), "artifact": None,
           "delivery": None, "pr_url": None, "author_host": args.author_host,
           "delivery_policy": profile.get("delivery", {"implementation": "ready-pr"}), "review_policy": settings["review"],
           "max_red_gates": settings["max_red_gates"], "sessions": {}, "deferred": {}, "labels": {},
           "workers": {}, "resources": {}, "decisions": [], "context": profile.get("context", {}), "tracker": profile.get("tracker", {})}
    save_run(directory, run)
    result = {**run, "next": f"Have the author produce a candidate, then: submit {address(run)}" + ("" if args.mode == "implementation" else " --artifact PATH")}
    if author_host(run) is None:
        result["warning"] = "Author harness unknown: reviewer routing is off. Pass --author-host claude|codex (a Claude Code subagent is claude)."
    return result


# ------------------------------------------------------------------ rounds ---

def begin_round(ctx, args):
    root, state, directory, run = ctx["root"], ctx["state"], ctx["directory"], ctx["run"]
    require_active(run)
    if run.get("spent", 0) >= run["max_rounds"]:
        raise LoopError("Review budget exhausted; finish or request an explicit extension")
    if run["round"]:
        previous = directory / "rounds" / str(run["round"])
        gate_red = (previous / "gate.json").exists() and read_json(previous / "gate.json")["status"] == "fail"
        if not gate_red and not (previous / "review.json").exists() and not (previous / "invalidated.json").exists():
            raise LoopError("Submit a review (blocked/not_checked if needed) for the current candidate first")
        if run["phase"] != "needs_work":
            raise LoopError("Finish the current evaluation or explicitly invalidate it before another round")
    if run["mode"] != "implementation":
        if not args.artifact:
            raise LoopError("This mode requires --artifact pointing to the work being reviewed")
        candidate_path = Path(args.artifact).resolve()
        if not any(candidate_path.is_relative_to(p) for p in (root, Path(run["workspace"]))):
            raise LoopError("Artifact must belong to this project")
        if candidate_path == state or candidate_path in directory.parents or candidate_path == directory or candidate_path.is_relative_to(state / "runs") \
                or candidate_path.is_relative_to(state / "features") and "run" in candidate_path.parts:
            raise LoopError("Use a dedicated artifact file/folder, not the run or state directory")
        run["artifact"] = str(candidate_path)
    authors = [sid for sid, w in run["workers"].items() if w["role"] == "author"]
    author = args.author or (authors[-1] if authors else "author")
    if author in run["workers"] and run["workers"][author]["role"] != "author":
        raise LoopError(f"{author} is registered as {run['workers'][author]['role']}, not author")
    host = run["workers"].get(author, {}).get("host") or run.get("author_host")
    candidate = snapshot(run)
    if candidate["digest"] in rejected_open(run):
        raise LoopError("The final review rejected this commit (" + ", ".join(rejected_open(run)[candidate["digest"]])
                        + "). Commit a change, or the user defers those findings or accepts the run (accept)")
    previous_digest = run.get("evaluated_digest")
    run["candidate_digest"] = candidate["digest"]
    run["round"] += 1
    write_json(directory / "rounds" / str(run["round"]) / "candidate.json",
               {"snapshot": candidate, "previous_digest": previous_digest, "author_id": author, "author_host": host, "at": now()})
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


def red_gate(ctx, result):
    """A red gate spends no review round; too many in a row block the run."""
    run = ctx["run"]
    run["red_gates"] = run.get("red_gates", 0) + 1
    run["phase"] = "needs_work"
    failing = [f"{c['id']} {c['status']}" for c in result["checks"] if c["required"] and c["status"] not in ("pass", "pending", "not_applicable")]
    failing += ["missing " + kind for kind in result["missing_required_kinds"]]
    run["completion"] = {"missing": [], "blockers": ["gate: " + f for f in failing], "notes": ["red gate: no review round spent"],
                         "next_action": "fix the gate locally, commit, submit again", "round": run["round"], "spent": run["spent"], "max_rounds": run["max_rounds"]}
    if run["red_gates"] >= run.get("max_red_gates", 3):
        run["status"] = "blocked"
        run.setdefault("blocks", []).append({"reason": "red_gate", "at": now()})
        run["completion"]["next_action"] = f"{run['red_gates']} red gates in a row: report to the user; resume after they act"


def cmd_submit(ctx, args):
    begin_round(ctx, args)
    run = ctx["run"]
    result = {}
    if run["mode"] == "implementation" and not args.no_gates:
        result["gate"] = gate(ctx)
        if result["gate"]["status"] == "fail":
            red_gate(ctx, result["gate"])
            return {"__return__": {**run, **result}}
        run["red_gates"] = 0
    needed = ["acceptance report", "review report"] if run["mode"] == "implementation" else ["review report"]
    kind = "final review" if awaiting_final(run) else "evaluation"
    run["next"] = f"evaluate {address(run)} (launches {kind}), or commission {', '.join(needed)} for digest {run['candidate_digest']}, submit each with `review`, then `finish`"
    return {"__return__": {**run, **result}}


def cmd_round(ctx, args):
    begin_round(ctx, args)
    return None


def cmd_check(ctx, args):
    require_active(ctx["run"])
    return {"__return__": gate(ctx)}


def final_reviewers(directory):
    """Every session that has evaluated this run in any role."""
    return {read_json(p)["reviewer_id"] for name in ("review", "final-review", "acceptance") for p in (directory / "rounds").glob(f"*/{name}.json")}


ID_PREFIX = {"review": "R", "final-review": "F", "acceptance": "A"}


def unique_ids(directory, raw, name, number, normalize, deferred_by_id=None):
    """A finding id names one finding in the run. Only the session that first
    raised an id may raise it again (a continuing reviewer re-checking its own
    finding); ids are unique within a report. Clashes are refused, or renamed
    with --normalize to ids no report uses or reserves."""
    deferred_by_id = deferred_by_id or {}
    findings = [f for f in (raw.get("findings") or [] if isinstance(raw, dict) else []) if isinstance(f, dict)]
    me = raw.get("reviewer_id") if isinstance(raw, dict) else None
    owners = {}
    for path in (directory / "rounds").glob("*/*.json"):
        if path.stem in ID_PREFIX:
            report = read_json(path)
            for f in report.get("findings", []):
                owners.setdefault(f["id"], set()).add(report["reviewer_id"])
    seen, clashes = set(), []
    for finding in findings:
        ident = finding.get("id")
        entry = deferred_by_id.get(ident)
        changed = bool(entry) and entry.get("fingerprint") not in (None, fingerprint(finding))
        if ident in seen or owners.get(ident, {me}) != {me} or changed:
            clashes.append(finding)
        seen.add(ident)
    if clashes and not normalize:
        raise LoopError("Finding ids already used by another session, twice in this report, or deferred for a different issue: " + ", ".join(str(f.get("id")) for f in clashes)
                        + "; rename them or pass --normalize")
    reserved = set(owners) | {f.get("id") for f in findings}
    count = 0
    for finding in clashes:
        new = None
        while new is None or new in reserved:
            count += 1
            new = f"{ID_PREFIX[name]}{number}-{count}"
        reserved.add(new)
        raw.setdefault("normalized", []).append(f"id {finding.get('id')} -> {new} (already used)")
        finding["id"] = new


def cmd_review(ctx, args):
    directory, run = ctx["directory"], ctx["run"]
    require_active(run)
    round_dir, candidate = current_round(directory, run)
    if args.kind == "acceptance" and run["mode"] != "implementation":
        raise LoopError("Acceptance reports are specific to implementation")
    final = args.kind == "review" and awaiting_final(run)
    target = round_dir / ("final-review.json" if final else f"{args.kind}.json")
    if target.exists():
        raise LoopError("A submitted report is immutable; revise in a new round")
    text = sys.stdin.read() if args.report == "-" else Path(args.report).read_text(encoding="utf-8")
    if args.normalize:
        settings = read_json(directory / "settings.json") if (directory / "settings.json").exists() else effective_settings()
        try:
            raw = json.loads(text)
        except ValueError:
            raw = text
        prefix = {"acceptance": "A"}.get(args.kind, "F" if final else "R")
        raw = normalize_report(raw, run["round"], settings["review"]["normalize"]["severity"], prefix)
    else:
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise LoopError(f"Report is not JSON ({exc}); fix it or pass --normalize") from exc
    if args.host and not raw.get("reviewer_host"):
        raw["reviewer_host"] = args.host
    if getattr(args, "session", None) and isinstance(raw, dict):
        if raw.get("reviewer_id") != args.session:
            raw.setdefault("normalized", []).append(f"reviewer_id {raw.get('reviewer_id')!r} -> launched session {args.session}")
        raw["reviewer_id"] = args.session
    name = "final-review" if final else args.kind
    unique_ids(directory, raw, name, run["round"], args.normalize, run.get("deferred", {}))
    report = validate_review(raw, run, candidate, args.kind)
    other = round_dir / ("review.json" if args.kind == "acceptance" else "acceptance.json")
    if other.exists() and read_json(other)["reviewer_id"] == report["reviewer_id"]:
        raise LoopError("Acceptance checker and reviewer must be distinct sessions")
    if final:
        if report["reviewer_id"] in final_reviewers(directory):
            raise LoopError("The final review needs a reviewer session that has not reviewed this run")
    elif args.kind == "review" and run["mode"] != "implementation":
        for old in (directory / "rounds").glob("*/review.json"):
            if read_json(old)["reviewer_id"] == report["reviewer_id"]:
                raise LoopError("Each review round requires a fresh reviewer session")
    worker = run["workers"].get(report["reviewer_id"])
    report["host_source"] = worker.get("provenance", "registered") if worker else ("declared" if report.get("reviewer_host") else None)
    write_json(target, report)
    if args.kind in ("review", "acceptance") and not final:
        run.setdefault("sessions", {}).setdefault(args.kind, report["reviewer_id"])
    run["phase"] = "final_review" if final or awaiting_final(run) and args.kind == "acceptance" else "reviewed" if args.kind == "review" else "evaluating"
    blocking = [f"{f['id']} ({f.get('fails', '')}): {f['requested_change'][:120]}" for f in report["findings"] if f["severity"] == "blocking"]
    return {"__return__": {"report": str(target), "verdict": report["verdict"], "blocking": blocking,
                           "advisory": sum(f["severity"] == "advisory" for f in report["findings"]), "normalized": report.get("normalized", [])}}


def report_passes(report, run, code_review, source="review"):
    """Pass: verdict pass; or (code review) the user deferred every blocking
    finding and those cover every failed rubric item, none unchecked; or
    (acceptance) only criteria the user waived hold the report back."""
    if not report:
        return False
    if report["verdict"] == "pass":
        return True
    if code_review:
        blocking = [f for f in report["findings"] if f["severity"] == "blocking"]
        rubric = report.get("rubric", [])
        if report["verdict"] == "blocked" or not blocking or not all(is_deferred(run, f, source) for f in blocking):
            return False
        if any(item["status"] not in ("pass", "fail") for item in rubric):
            return False
        return {item["id"] for item in rubric if item["status"] == "fail"} <= {f.get("fails") for f in blocking}
    waived = set(run.get("waivers", {}))
    if not waived or any(f["severity"] == "blocking" for f in report["findings"]):
        return False
    required = {c["id"] for c in run["criteria"] if c.get("required", True)} - waived
    return all(c["status"] == "pass" for c in report["criteria"] if c["id"] in required)


def changed_between(workspace, old, new):
    if not old or not new:
        return set()
    try:
        return set(git(workspace, "diff", "--name-only", old, new).splitlines())
    except LoopError:
        return set()


def checkpoint_reason(directory, run, reports, candidate):
    """A design concern, or a new blocking finding in a file the last fix changed."""
    blocking = [f for name, r in reports.items() for f in r.get("findings", []) if f["severity"] == "blocking" and not is_deferred(run, f, name)]
    concerns = [f for f in blocking if f.get("design_concern")]
    if concerns:
        return {"trigger": "design_concern", "findings": [{"id": f["id"], "design_concern": f["design_concern"]} for f in concerns]}
    judged = sorted(int(n) for n in run.get("judged", {}) if int(n) < run["round"])
    if run["mode"] != "implementation" or not judged:
        return None
    earlier = {f["id"] for r in round_reports(directory, judged[-1]).values() for f in r.get("findings", []) if f["severity"] == "blocking"}
    fixed = changed_between(run["workspace"], candidate.get("previous_digest"), run["candidate_digest"])
    suppress = set(run.get("suppress_files", {}).get(str(run["round"]), []))
    reopened = [f for f in blocking if f["id"] not in earlier and (set(f.get("files", [])) & fixed) - suppress]
    if reopened:
        return {"trigger": "reopened_area", "findings": [{"id": f["id"], "files": sorted(set(f["files"]) & fixed)} for f in reopened]}
    return None


VERDICT_BLOCK = "final verdict (unchecked or uncovered rubric items)"


def rejected_open(run):
    """Commits a final review rejected, with blockers the user has not deferred."""
    deferred = run.get("deferred", {})
    return {d: [i for i in ids if i not in deferred] for d, ids in run.get("rejected", {}).items() if any(i not in deferred for i in ids)}


def cmd_finish(ctx, args):
    directory, run = ctx["directory"], ctx["run"]
    require_active(run)
    round_dir, candidate = current_round(directory, run)
    code = run["mode"] == "implementation"
    # A final review stays authoritative for its candidate, even after it failed.
    final = awaiting_final(run) or (round_dir / "final-review.json").exists()
    names = (["final-review"] if final else ["review"]) + (["acceptance"] if code else [])
    reports = {name: read_json(round_dir / f"{name}.json") if (round_dir / f"{name}.json").exists() else {} for name in names}
    verdicts = {name: report_passes(report, run, code and name != "acceptance", name) for name, report in reports.items()}
    missing = [name + " report" for name, report in reports.items() if not report]
    blockers = [name + ": " + report["verdict"] for name, report in reports.items() if report and not verdicts[name]]
    for name, report in reports.items():
        blockers += [f"{name} finding {f['id']}: {f['requested_change']}" for f in report.get("findings", [])
                     if f["severity"] == "blocking" and not is_deferred(run, f, name)]
    passed = all(verdicts.values())
    notes = []
    if code:
        result, valid = gate_valid(directory, run, round_dir, candidate)
        if not result:
            missing.append("gate result (run `check`)")
        elif result["status"] == "fail":
            if run["phase"] != "needs_work":
                red_gate(ctx, result)
            return None
        passed = passed and valid
    missing += ["cleanup: " + name for name, resource in run["resources"].items() if resource["status"] != "cleaned"]
    review = reports.get("final-review") or reports.get("review")
    if review:
        worker = run["workers"].get(review["reviewer_id"], {})
        reviewer = worker.get("host") or review.get("reviewer_host")
        source = candidate.get("author_host") if candidate.get("author_host") != "native" else None
        declared = "" if worker.get("host") else " (declared)"
        if not reviewer or not source:
            notes.append("cross-harness review not shown: reviewer or author harness unknown")
        elif reviewer == source:
            notes.append(f"review ran on the author's harness ({source})")
        else:
            notes.append(f"cross-harness{declared}: {source} author, {reviewer} reviewer")
    if run.get("waivers"):
        notes.append("waived by user: " + ", ".join(sorted(run["waivers"])))
    if run.get("deferred"):
        notes.append("deferred by user (follow-ups): " + ", ".join(sorted(run["deferred"])))
    run["completion"] = {"missing": missing, "blockers": blockers, "notes": notes, "round": run["round"], "spent": run["spent"], "max_rounds": run["max_rounds"]}
    if missing:
        run["phase"] = "awaiting_evidence"
        run["completion"]["next_action"] = "supply missing evidence (no round is spent)"
        return None
    blocked = any(r.get("verdict") == "blocked" for r in reports.values())
    if passed or not blocked:
        run["evaluated_digest"] = run["candidate_digest"]
    if passed and run["candidate_digest"] in rejected_open(run):
        passed = False
        run["completion"]["blockers"].append("the final review rejected this commit: " + ", ".join(rejected_open(run)[run["candidate_digest"]]))
    if passed:
        if code and run["spent"] > 0 and not final and not run.get("final_done"):
            run["phase"] = "final_review"
            run["final_pending"] = run["round"]
            run["completion"]["next_action"] = "final review: an unused reviewer session with the full packet at the same digest (round-packet --role review)"
            return None
        if final:
            run["final_done"] = True
            run.pop("final_pending", None)
        run.update(status="ready", phase="accepted")
        run["completion"]["next_action"] = "deliver"
        return None
    if blocked:
        run.update(status="blocked", phase="needs_work")
        run["completion"]["next_action"] = "report what the evaluator needs; resume after the user acts (no round spent)"
        return None
    if str(run["round"]) not in run["judged"]:
        run["spent"] += 1
    run["judged"][str(run["round"])] = "fail"
    run["phase"] = "needs_work"
    if final:
        # The final reviewer continues; the next pass needs no second final review.
        run["sessions"]["review"] = reports["final-review"]["reviewer_id"]
        run["final_done"] = True
        run.pop("final_pending", None)
        final_report = reports["final-review"]
        ids = [f["id"] for f in final_report["findings"] if f["severity"] == "blocking"]
        covered = {item["id"] for item in final_report.get("rubric", []) if item["status"] == "fail"} <= {f.get("fails") for f in final_report["findings"] if f["severity"] == "blocking"}
        if not ids or not covered or any(item["status"] not in ("pass", "fail") for item in final_report.get("rubric", [])):
            ids.append(VERDICT_BLOCK)  # Not deferrable: the commit must change, or the user accepts the run.
        run.setdefault("rejected", {})[run["candidate_digest"]] = ids
    reason = checkpoint_reason(directory, run, reports, candidate)
    if reason and run.get("unattended") and run["review_policy"].get("checkpoint", {}).get("unattended", "block") == "continue":
        notes.append(f"checkpoint skipped (unattended continue): {reason['trigger']}")
        reason = None
    if reason:
        run["checkpoint"] = {**reason, "round": run["round"], "at": now()}
        if run.get("unattended"):
            run["status"] = "blocked"
            run.setdefault("blocks", []).append({"reason": "checkpoint", "at": now()})
            run["completion"]["next_action"] = "checkpoint: the user decides continue, redesign, or narrow"
        else:
            run["status"] = "checkpoint"
            run["completion"]["next_action"] = "ask the user: checkpoint --choice continue|redesign|narrow --reason \"<their words>\""
        return None
    if run["spent"] >= run["max_rounds"]:
        run["status"] = "exhausted"
        run["completion"]["next_action"] = "report unresolved findings; accept or resume --extra-rounds N only on user instruction"
        return None
    run["completion"]["next_action"] = "send the round-packet (role author) to the builder, then submit a revision"
    return None


# ------------------------------------------------------------- user choices ---

def user_only(run, what):
    if run.get("unattended"):
        raise LoopError(f"{what} needs the user's decision; an unattended run cannot make it")


def cmd_checkpoint(ctx, args):
    run = ctx["run"]
    if run["status"] != "checkpoint" and not (run["status"] == "blocked" and run.get("checkpoint")):
        raise LoopError("The run is not at a checkpoint")
    point = run.pop("checkpoint")
    run["decisions"].append({"owner": "user", "decision": f"checkpoint: {args.choice}", "basis": args.reason, "at": now(), "checkpoint": point})
    if args.choice == "continue":
        files = sorted({f for item in point.get("findings", []) for f in item.get("files", [])})
        run.setdefault("suppress_files", {})[str(run["round"] + 1)] = files
    elif args.choice == "redesign":
        run["sessions"] = {k: v for k, v in run.get("sessions", {}).items() if k == "author"}
        run["final_done"] = False
        run.pop("final_pending", None)
    if args.extra_rounds:
        if args.choice != "redesign" or run["max_rounds"] + args.extra_rounds > 100:
            raise LoopError("--extra-rounds goes with redesign, up to 100 rounds in all")
        run["max_rounds"] += args.extra_rounds
    run["status"] = "active"
    run["phase"] = "needs_work"
    if run["spent"] >= run["max_rounds"]:
        run["status"] = "exhausted"
    return {"__return__": {**run, "next": {"continue": "send the round-packet to the builder", "redesign": "review the new design (design lens), then send it to the builder",
                                           "narrow": "defer findings or waive not_checked criteria the user names, then finish"}[args.choice]}}


def cmd_defer(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    user_only(run, "Deferring a finding")
    ids = list(args.finding or [])
    if args.file:
        value = read_json(args.file)
        ids += value if isinstance(value, list) else value.get("findings", [])
    known = {}
    for path in sorted((directory / "rounds").glob("*/*review.json"), key=lambda p: int(p.parent.name)):
        for f in read_json(path)["findings"]:
            if f["severity"] == "blocking":
                known[f["id"]] = (path.stem, fingerprint(f))
    for identifier in ids:
        if identifier not in known:
            raise LoopError(f"{identifier} is not a blocking review finding of this run; acceptance criteria cannot be deferred")
    for identifier in ids:
        run["deferred"][identifier] = {"reason": args.reason, "source": known[identifier][0], "fingerprint": known[identifier][1], "at": now()}
    if run["status"] in ("blocked", "exhausted", "checkpoint") and run["round"]:
        run["status"] = "active"
    run["phase"] = "evaluating" if run["status"] == "active" and run["round"] else run["phase"]


def cmd_accept(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    user_only(run, "Accepting with open findings")
    if run["status"] not in ("exhausted", "blocked", "active", "checkpoint"):
        raise LoopError(f"Run is {run['status']}; accept applies to an unfinished run")
    if run["round"] < 1:
        raise LoopError("Nothing to accept: no candidate was submitted")
    round_dir, candidate = current_round(directory, run)
    if run["mode"] == "implementation":
        if not gate_valid(directory, run, round_dir, candidate)[1]:
            raise LoopError("accept needs a green gate at the current candidate: passing review never outweighs a failing gate")
    dirty = [name for name, r in run["resources"].items() if r["status"] != "cleaned"]
    if dirty:
        raise LoopError("Clean registered resources first: " + ", ".join(dirty))
    found = [f"{f['id']}: {f['requested_change']}" for f in open_findings(directory, run, current=True)]
    acceptance = round_reports(directory, run["round"]).get("acceptance") or {}
    found += [f"{c['id']}: {c['status']}" for c in acceptance.get("criteria", []) if c["status"] != "pass" and c["id"] not in run.get("waivers", {})]
    run["accepted"] = {"reason": args.reason, "open_findings": found, "at": now()}
    run.update(status="accepted_by_user", phase="accepted")
    return {"__return__": {**run, "pr_first_line": f"Accepted by the user with {len(found)} open findings."}}


def cmd_label(ctx, args):
    """The coordinator's verdict per finding, in one call; the review log is regenerated."""
    labels = read_json(args.file)
    if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
        raise LoopError("Labels file must map finding id to a label such as 'real error' or 'false alarm'")
    ctx["run"]["labels"].update(labels)
    write_review_log(ctx["directory"], ctx["run"])
    return {"__return__": {"labelled": len(labels), "log": str(ctx["directory"] / "review-log.md")}}


def write_review_log(directory, run):
    lines = [f"# Review log: {run.get('feature') or run['id']}", f"Status: {run['status']}. Rounds spent {run['spent']} of {run['max_rounds']}.", ""]
    for folder in sorted((directory / "rounds").glob("*"), key=lambda p: int(p.name) if p.name.isdigit() else 0):
        reports = round_reports(directory, int(folder.name)) if folder.name.isdigit() else {}
        if not reports:
            continue
        lines.append(f"## Round {folder.name}")
        for name, report in reports.items():
            lines.append(f"- {name}: {report['verdict']} ({report['reviewer_id']})")
            for f in report["findings"]:
                state = "deferred" if f["id"] in run.get("deferred", {}) else ""
                label = run.get("labels", {}).get(f["id"], "unlabelled")
                lines.append(f"  - {f['id']} {f['severity']}: {f['question'][:140]} · {label}{' · ' + state if state else ''}")
        lines.append("")
    (directory / "review-log.md").write_text("\n".join(lines), encoding="utf-8")


# ------------------------------------------------------------------ packets ---

def round_kind(directory, run, role):
    if awaiting_final(run) and role == "review":
        return "final"
    if run["mode"] != "implementation" or not run.get("judged") or role not in run.get("sessions", {}):
        return "first"
    return "continued"


def build_packet(ctx, role, full=False):
    directory, run = ctx["directory"], ctx["run"]
    kind = "first" if full else round_kind(directory, run, role)
    candidate = read_json(directory / "rounds" / str(run["round"]) / "candidate.json") if run["round"] else {}
    role_file = ROLES / {"author": "builder.md", "review": "reviewer.md", "acceptance": "acceptance.md"}[role]
    parts = [f"# {role} packet: {run.get('feature') or run['id']}, round {run['round']} ({kind})", f"Role file: {role_file}"]
    if kind in ("first", "final"):
        root = ctx["root"]
        instructions = [p for p in run.get("context", {}).get("instructions", []) if (root / p).exists()]
        parts += ["", "## Spec", (directory / "spec.md").read_text(encoding="utf-8"), "", "## Criteria"]
        parts += [f"- {c['id']}{'' if c.get('required', True) else ' (optional)'}: {c['description']}" for c in run["criteria"]]
        users = [d for d in run["decisions"] if d["owner"] == "user" or role == "author"]
        if users:
            parts += ["", "## Decisions"] + [f"- ({d['owner']}) {d['decision']}: {d['basis']}" for d in users]
        if instructions:
            parts += ["", "## Repository instructions", *[f"- {p}" for p in instructions]]
        notes = run.get("context", {}).get("notes")
        if notes and role == "author":
            parts += ["", "## Project notes", notes]
        recipe = read_json(directory / "profile.json").get("recipe") if role == "acceptance" else None
        if recipe:
            parts += ["", "## Test recipe", toml_dumps(recipe).strip()]
    else:
        judged = sorted(int(n) for n in run.get("judged", {}))
        since = read_json(directory / "rounds" / str(judged[-1]) / "candidate.json")["at"] if judged else ""
        new = [d for d in run["decisions"] if d["at"] >= since and (d["owner"] == "user" or role == "author")]
        if new:
            parts += ["", "## Decisions since the last evaluated candidate"] + [f"- ({d['owner']}) {d['decision']}: {d['basis']}" for d in new]
    parts += ["", "## Candidate", f"- workspace: {run['workspace']}"] + ([f"- artifact: {run['artifact']}"] if run.get("artifact") else [])
    if run["round"]:
        parts += [f"- digest: {run.get('candidate_digest')}", f"- previous digest: {candidate.get('previous_digest')}"]
        if candidate.get("previous_digest") and run["mode"] == "implementation":
            parts.append(f"- fix range: {candidate['previous_digest']}..{run['candidate_digest']}")
        if role == "acceptance":
            parts.append(f"- round: {run['round']} (report every criterion with evidence from this round; set \"round\": {run['round']})")
            parts += [f"- resource {n}: {r['status']}" for n, r in run["resources"].items()]
    found = open_findings(directory, run)
    if found:
        parts += ["", "## Open findings"] + [f"- {f['id']} [{f.get('fails', '')}] {f['question']} → change: {f['requested_change']}; resolved when: {f['resolution_condition']}"
                                              + (f"; files: {', '.join(f.get('files', []))}" if f.get("files") else "") for f in found]
    if run.get("deferred"):
        parts += ["", "## Deferred by the user (do not raise again)"] + [f"- {k}: {v['reason']}" for k, v in run["deferred"].items()]
    if kind == "continued" and role != "author":
        parts += ["", "Check your open findings and the changes in the fix range. Outside them, report only what breaks something: a bug, data loss, a security problem, or a contract a caller depends on."]
    if kind in ("first", "final") and role != "author":
        example = "code-review-report.json" if role == "review" and run["mode"] == "implementation" else "acceptance-report.json" if role == "acceptance" else "review-report.json"
        parts += ["", "## Report schema (reply with this JSON only)", "```json", template(example).strip(), "```"]
    if role == "author" and run["round"]:
        parts += ["", "Fix every open finding, run the project's checks, commit, and leave the worktree clean."]
    return "\n".join(parts) + "\n", kind


def cmd_round_packet(ctx, args):
    text, kind = build_packet(ctx, args.role, args.complete)
    run = ctx["run"]
    target = Path(args.out) if args.out else ctx["directory"] / "rounds" / str(run["round"]) / "packets" / f"{args.role}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return {"__return__": {"packet": str(target), "kind": kind, "bytes": len(text.encode())}}


# ------------------------------------------------------------------ workers ---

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


def repository_refs(workspace, ignore=()):
    """Every ref except remote-tracking refs and ignored globs. Worktree removal
    does not undo ref changes, so evaluators must leave these untouched; an
    unknown new namespace fails until the user lists it in ignore_refs."""
    lines = git(workspace, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
    return "\n".join(line for line in lines if not line.startswith("refs/remotes/") and not any(fnmatch.fnmatch(line.split(" ")[0], g) for g in ignore))


def scratch_folder(state, run, role):
    return state / "worktrees" / ".scratch" / f"{run.get('feature') or run['id']}-{role}"


@contextmanager
def scratch_worktree(run, evaluation, logs, folder):
    """A stable detached worktree per run and role, moved to the candidate and
    reset clean, so a resumed session finds the same folder every round."""
    workspace = Path(run["workspace"])
    if (folder / ".git").exists():
        git(folder, "checkout", "-q", "--detach", "--force", run["candidate_digest"])
        git(folder, "reset", "-q", "--hard", run["candidate_digest"])
        git(folder, "clean", "-q", "-fdx")
    else:
        if folder.exists():
            shutil.rmtree(folder)
        folder.parent.mkdir(parents=True, exist_ok=True)
        git(workspace, "worktree", "add", "-q", "--detach", str(folder), run["candidate_digest"])
    for relative in evaluation.get("scratch_copy", []):
        source = inside(workspace / relative, workspace)
        if not source.exists():
            raise LoopError(f"evaluation.scratch_copy: {relative} does not exist in the workspace")
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if source.is_dir() else shutil.copy2)(source, target, **({"dirs_exist_ok": True} if source.is_dir() else {}))
    for number, argv in enumerate(evaluation.get("scratch_setup", []), 1):
        log = logs / f"setup-{number}.log"
        logs.mkdir(parents=True, exist_ok=True)
        with log.open("wb") as stream:
            code = subprocess.run(resolve_argv(argv), cwd=folder, stdout=stream, stderr=subprocess.STDOUT, timeout=1800).returncode
        if code:
            raise LoopError(f"Scratch setup {' '.join(argv)} exited {code}; see {log}")
    yield folder


def remove_scratch(state, run):
    for folder in (scratch_folder(state, run, role) for role in ("review", "acceptance")):
        if not folder.exists():
            continue
        subprocess.run(["git", "-C", run["workspace"], "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
    subprocess.run(["git", "-C", run["workspace"], "worktree", "prune"], capture_output=True)


def prepare_launch(ctx, args):
    """Under the run lock: decide host, session, access, and what the worker may do."""
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] not in ("active", "blocked"):
        raise LoopError("Workers can only join an active or blocked run")
    profile = read_json(directory / "profile.json")
    settings = read_json(directory / "settings.json") if (directory / "settings.json").exists() else effective_settings(profile)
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
    final = awaiting_final(run) and args.role == "review"
    session = None if final or getattr(args, "fresh", False) or not code else run.get("sessions", {}).get(args.role)
    if session and run["workers"].get(session, {}).get("host") != host:
        session = None
    prompt_dir = Path(args.prompt).resolve().parent
    plan = {"host": host, "code": code, "evaluation": evaluation, "workspace": run["workspace"], "resume": session, "role": args.role,
            "common": dict(model=args.model, timeout=args.timeout, extra_args=settings["hosts"].get(host, {}).get("extra_args", []), read_dirs=[str(prompt_dir)])}
    if args.role == "author":
        plan["access"] = "author"
    elif not code:
        plan["access"] = "read"
    else:
        if run["round"] < 1:
            raise LoopError("Submit a candidate before launching evaluators")
        candidate = current_round(directory, run)[1]
        ignore = evaluation.get("ignore_refs", [])
        plan.update(candidate=candidate["snapshot"], refs=repository_refs(run["workspace"], ignore), ignore=ignore,
                    scratch=str(scratch_folder(ctx["state"], run, args.role)),
                    run_for_scratch={"id": run["id"], "workspace": run["workspace"], "candidate_digest": run["candidate_digest"]})
        checks = [c["argv"] for c in profile["checks"]]
        if args.role == "review":
            plan.update(access="review", commands=checks)
        else:
            if not evaluation.get("acceptance_launch"):
                raise LoopError("Launched acceptance checkers need evaluation.acceptance_launch and acceptance_commands in the project config. "
                                "Otherwise run the checker as a native subagent with your own permissions")
            loopctl = str(Path(__file__).resolve())
            helper = [[exe, loopctl] for exe in (sys.executable, "python", "python3")]
            plan.update(access="acceptance", commands=checks + evaluation["acceptance_commands"] + helper,
                        network=evaluation.get("acceptance_network", False), write_dirs=[str(directory)])
    return plan


def run_worker(plan, prompt, destination):
    """Outside any lock: the worker may run for many minutes."""
    common = dict(plan["common"])
    extra = {k: plan[k] for k in ("commands", "network", "write_dirs") if k in plan}

    def attempt(resume, text):
        if plan["access"] in ("review", "acceptance"):
            with scratch_worktree(plan["run_for_scratch"], plan["evaluation"], destination, Path(plan["scratch"])) as scratch:
                return launch(plan["host"], scratch, text, destination, access=plan["access"], resume=resume, **common, **extra)
        return launch(plan["host"], Path(plan["workspace"]), text, destination, access=plan["access"], resume=resume, **common, **extra)

    fallback = None
    try:
        record = attempt(plan["resume"], prompt)
    except WorkerUnavailable:
        raise
    except ValueError as exc:
        if not plan["resume"]:
            raise
        fallback = f"resume of {plan['resume']} failed ({str(exc)[:200]}); a fresh session started from the full packet"
        record = attempt(None, plan["full_prompt"])
    if fallback:
        record["fallback"] = fallback
    if plan["access"] in ("review", "acceptance"):
        workspace = Path(plan["workspace"])
        try:
            head = git(workspace, "rev-parse", "HEAD")
            clean = not git(workspace, "status", "--porcelain", "--untracked-files=all")
        except LoopError:
            head, clean = None, False
        if head != plan["candidate"]["digest"] or not clean or repository_refs(workspace, plan["ignore"]) != plan["refs"]:
            raise LoopError("The evaluator changed the candidate workspace or the repository's refs; its output cannot count. Restore them and relaunch")
    return record


def fresh_prompt(supplied, delta, full, role, fallback=False):
    """A fresh session needs the whole packet, not a delta. The exact generated
    packet is replaced; any other text is kept as given after the full context.
    An explicit fresh launch with the operator's own prompt keeps it alone; a
    fallback from a failed resume always adds the full context."""
    lines = supplied.splitlines()
    generated = bool(lines) and lines[0].startswith(f"# {role} packet:") and "(continued)" in lines[0]
    if not generated and not fallback:
        return supplied
    if supplied.strip() in (delta.strip(), full.strip()):
        return full
    return f"{full}\n\n---\n\n## Supplied prompt (kept as given; the full context above replaces its delta)\n\n{supplied}"


def worker_launch(ctx, args, lock_root, load):
    """worker-launch holds the run lock only to prepare and to register, so
    the acceptance checker and the reviewer can run at the same time."""
    prompt = Path(args.prompt).read_text(encoding="utf-8")
    with locked(lock_root, wait=60):
        ctx["directory"], ctx["run"] = load()
        plan = prepare_launch(ctx, args)
        full, delta = build_packet(ctx, args.role, full=True)[0], build_packet(ctx, args.role)[0]
        plan["full_prompt"] = fresh_prompt(prompt, delta, full, args.role, fallback=True)
        if not plan["resume"]:
            prompt = fresh_prompt(prompt, delta, full, args.role)
    destination = ctx["directory"] / "workers" / uuid.uuid4().hex[:12]
    try:
        record = run_worker(plan, prompt, destination)
    except WorkerUnavailable as exc:
        raise LoopError(str(exc), reason="worker_unavailable") from exc
    except (ValueError, subprocess.TimeoutExpired) as exc:
        raise LoopError(str(exc)) from exc
    with locked(lock_root, wait=60):
        directory, run = load()
        if plan.get("candidate") and run.get("candidate_digest") != plan["candidate"]["digest"]:
            raise LoopError("A new candidate was submitted while the worker ran; its output belongs to the old one")
        register(run, record, args.role)
        if args.role != "review" or not awaiting_final(run):
            run.setdefault("sessions", {})[args.role] = record["session_id"]
        save_run(directory, run)
        return {**run, "launched": {"session_id": record["session_id"], "host": record["host"], "resumed": bool(plan["resume"]) and not record.get("fallback"),
                                    "fallback": record.get("fallback"), "result": record["result"]}}


def cmd_evaluate(ctx, args, lock_root, load):
    """Write the packets, launch reviewer and checker in parallel, import their
    reports (normalized), and finish. Returns only the summary."""
    with locked(lock_root, wait=60):
        ctx["directory"], ctx["run"] = load()
        run = ctx["run"]
        require_active(run)
        profile = read_json(ctx["directory"] / "profile.json")
        roles = ["review"] + (["acceptance"] if run["mode"] == "implementation" and not awaiting_final(run)
                              and profile.get("evaluation", {}).get("acceptance_launch") else [])
        packets, kinds = {}, {}
        for role in roles:
            text, kinds[role] = build_packet(ctx, role)
            target = ctx["directory"] / "rounds" / str(run["round"]) / "packets" / f"{role}.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            packets[role] = target

    def one(role):
        launch_args = argparse.Namespace(role=role, host=None, prompt=str(packets[role]), model=args.model, timeout=args.timeout, fresh=False, packet_kind=kinds[role])
        return role, worker_launch(dict(ctx), launch_args, lock_root, load)["launched"]

    with ThreadPoolExecutor(max_workers=len(roles)) as pool:
        results = dict(pool.map(one, roles))
    summary = {}
    for role, record in results.items():
        review_args = argparse.Namespace(kind=role, report=record["result"], normalize=True, host=None, session=record["session_id"])
        with locked(lock_root, wait=60):
            ctx["directory"], ctx["run"] = load()
            out = cmd_review(ctx, review_args)["__return__"]
            save_run(ctx["directory"], ctx["run"])
        Path(record["result"]).unlink(missing_ok=True)  # The report in rounds/ is the result.
        summary[role] = {"verdict": out["verdict"], "blocking": out["blocking"], "resumed": record["resumed"], "fallback": record["fallback"]}
    with locked(lock_root, wait=60):
        ctx["directory"], ctx["run"] = load()
        if "acceptance" not in roles and run["mode"] == "implementation" and not awaiting_final(ctx["run"]):
            summary["acceptance"] = "not launched: run the checker as a native subagent with round-packet --role acceptance, submit with review --kind acceptance, then finish"
        else:
            cmd_finish(ctx, args)
            write_review_log(ctx["directory"], ctx["run"])
            save_run(ctx["directory"], ctx["run"])
        return {**short(ctx["run"]), "evaluated": summary}


# --------------------------------------------------------------- lifecycle ---

def cmd_decision(ctx, args):
    run = ctx["run"]
    if args.file:
        path = Path(args.file)
        entries = read_toml(path).get("decision", []) if path.suffix == ".toml" else read_json(path)
        if not isinstance(entries, list) or not entries:
            raise LoopError("Decision file must hold a nonempty list ([[decision]] in TOML)")
        valid = []
        for number, entry in enumerate(entries, 1):
            text = entry.get("decision", entry.get("text")) if isinstance(entry, dict) else None
            if not isinstance(entry, dict) or entry.get("owner") not in ("user", "agent") or not isinstance(text, str) or not text.strip() \
                    or not isinstance(entry.get("basis"), str) or not entry["basis"].strip():
                raise LoopError(f"Decision {number} needs owner user|agent, decision, and basis; nothing was recorded")
            valid.append({"owner": entry["owner"], "decision": text, "basis": entry["basis"], "at": now()})
        run["decisions"] += valid
        return
    if not (args.owner and args.text and args.basis):
        raise LoopError("Give --owner, --text and --basis, or --file")
    run["decisions"].append({"owner": args.owner, "decision": args.text, "basis": args.basis, "at": now()})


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
    if run["status"] not in UNFINISHED:
        raise LoopError("Waivers apply to an unfinished run")
    user_only(run, "A waiver")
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
    if run["status"] in ("blocked", "exhausted", "checkpoint") and run["round"]:
        # The waiver changes the judgment, not the candidate: let finish re-judge it.
        run["status"] = "active"


def cmd_block(ctx, args):
    run = ctx["run"]
    require_active(run)
    entry = {"reason": args.reason, "at": now()}
    if args.role:
        entry["role"] = args.role
    run.setdefault("blocks", []).append(entry)
    run["status"] = "blocked"
    if args.reason == "worker_unavailable":
        run["next"] = f"resume {address(run)} when the {args.role or 'evaluator'}'s usage resets; the same round continues and no round is spent"


def cmd_pause(ctx, args):
    run = ctx["run"]
    if run["status"] not in ("active", "ready", "checkpoint"):
        raise LoopError("Only active, ready, or checkpoint runs can be paused")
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
    if run["status"] == "blocked" and run.get("blocks", [{}])[-1].get("reason") == "red_gate":
        run["red_gates"] = 0
    if run["status"] == "blocked" and run.get("checkpoint"):
        run["status"] = "checkpoint"
        return
    run["status"] = run.pop("paused_status", "active") if run["status"] == "paused" else "active"


def cmd_invalidate(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] not in ("active", "ready") or not run["round"]:
        raise LoopError("Only an active/ready candidate can be invalidated")
    write_json(directory / "rounds" / str(run["round"]) / "invalidated.json", {"reason": args.reason, "at": now()})
    run.update(status="exhausted" if run["spent"] >= run["max_rounds"] else "active", phase="needs_work")


def cmd_deliver(ctx, args):
    run, directory = ctx["run"], ctx["directory"]
    if run["status"] not in ("ready", "accepted_by_user"):
        raise LoopError("Only ready or user-accepted runs can be marked delivered")
    accepted = run["status"] == "accepted_by_user"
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
            if receipt["draft"] is not False and not accepted:
                raise LoopError("Accepted implementations must be ready for review, not draft")
            run["pr_url"] = args.reference
    run.update(status="completed", delivery=args.reference, delivered_as="accepted_by_user" if accepted else "ready")
    remove_scratch(ctx["state"], run)
    write_review_log(directory, run)


def cmd_cancel(ctx, args):
    """User-only: delete what `worktree` created for this feature (worktree,
    branch), its scratch checkouts and the run; keep spec.md, feature.toml, history/."""
    run, directory, root, state = ctx["run"], ctx["directory"], ctx["root"], ctx["state"]
    user_only(run, "Cancel")
    if not run.get("feature"):
        raise LoopError("cancel applies to a feature's implementation run (--feature NAME)")
    owner_path = owner_file(state, run["feature"])
    owner = read_json(owner_path) if owner_path.exists() else {}
    workspace = Path(run["workspace"]).resolve()
    branch = owner.get("branch")
    base = ctx["profile"].get("base_branch") or owner.get("base")
    owned = bool(owner) and Path(owner["worktree"]).resolve() == workspace and workspace != root.resolve() and branch and branch != base
    if owned:
        owned = workspace.exists() and owns(owner, workspace)
    if owned:
        try:
            owned = git(workspace, "rev-parse", "--abbrev-ref", "HEAD") == branch and not checked_out_elsewhere(root, branch, workspace)
        except LoopError:
            owned = False
    remote = None
    has_origin = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True).returncode == 0
    if owned and has_origin and not args.keep_remote:
        listing = subprocess.run(["git", "-C", str(root), "ls-remote", "--heads", "origin", branch], capture_output=True, text=True)
        if listing.returncode:
            raise LoopError(f"Could not check whether {branch} is on origin ({listing.stderr.strip()[:200]}). "
                            "Cancel again with --keep-remote, or fix access and use --delete-remote", reason="remote_unknown")
        remote = listing.stdout.split()[0] if listing.stdout.strip() else None
        if remote and not args.delete_remote:
            raise LoopError(f"Branch {branch} is published on origin. Ask the user, then cancel again with --delete-remote "
                            "(and close any open PR yourself), or --keep-remote", reason="published")
    report = {"cancelled": run["feature"], "reason": args.reason}
    if remote:
        # First, while ownership evidence still exists: a failed delete changes nothing and can be retried.
        git(root, "push", f"--force-with-lease=refs/heads/{branch}:{remote}", "origin", "--delete", branch)
        report["remote_deleted"] = branch
    remove_scratch(state, run)
    if not owned:
        report["kept"] = f"worktree {workspace} and its branch: not created by `worktree` for this feature, recreated since, or in use elsewhere"
    else:
        git(root, "worktree", "remove", "--force", str(workspace))
        report["worktree_removed"] = str(workspace)
        if subprocess.run(["git", "-C", str(root), "branch", "-D", branch], capture_output=True).returncode == 0:
            report["branch_deleted"] = branch
        owner_path.unlink()
    shutil.rmtree(directory)
    report["kept_files"] = sorted(p.name for p in directory.parent.iterdir())
    return {"__return__": report, "__deleted__": True}


def pr_info(root, branch):
    """{state, headRefOid, url} of the PR for a branch, or None. Tests set
    AGENT_LOOP_PR_INFO to a JSON file mapping branch -> info."""
    import os
    fake = os.environ.get("AGENT_LOOP_PR_INFO")
    if fake:
        return read_json(fake).get(branch)
    if not shutil.which("gh"):
        return None
    result = subprocess.run(["gh", "pr", "view", branch, "--json", "state,headRefOid,url"], cwd=root, capture_output=True, text=True)
    return json.loads(result.stdout) if result.returncode == 0 else None


def cmd_sweep(ctx, args):
    """After a merge: remove the worktree (no force), the local and remote
    branches when their tips match the PR head, scratch checkouts and debug logs.
    Everything else is reported and left alone."""
    root, state = ctx["root"], ctx["state"]
    report = []
    for folder in sorted((state / "worktrees").glob("*")) if (state / "worktrees").is_dir() else []:
        if folder.name.startswith("."):
            continue
        entry = {"worktree": str(folder)}
        try:
            branch = git(folder, "rev-parse", "--abbrev-ref", "HEAD")
        except LoopError:
            report.append({**entry, "action": "skipped: not a worktree"})
            continue
        entry["branch"] = branch
        info = pr_info(root, branch)
        if not info:
            report.append({**entry, "action": "kept: no PR found or no forge access"})
            continue
        if info.get("state") != "MERGED":
            report.append({**entry, "action": f"kept: PR {info.get('state', '?').lower()}", "pr": info.get("url")})
            continue
        removal = subprocess.run(["git", "-C", str(root), "worktree", "remove", str(folder)], capture_output=True, text=True)
        if removal.returncode:
            report.append({**entry, "action": "kept: uncommitted work blocks removal", "detail": removal.stderr.strip()})
            continue
        actions = ["worktree removed"]
        tip = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "refs/heads/" + branch], capture_output=True, text=True).stdout.strip()
        elsewhere = checked_out_elsewhere(root, branch) if tip else []
        if elsewhere:
            actions.append("local branch kept: checked out in " + ", ".join(elsewhere))
        elif tip and tip == info.get("headRefOid"):
            # Conditional: a branch advanced since inspection is kept.
            if subprocess.run(["git", "-C", str(root), "update-ref", "-d", "refs/heads/" + branch, tip], capture_output=True).returncode == 0:
                actions.append("local branch deleted")
            else:
                actions.append("local branch kept: it moved during sweep")
        elif tip:
            actions.append("local branch kept: tip differs from the PR head")
        remote = subprocess.run(["git", "-C", str(root), "ls-remote", "--heads", "origin", branch], capture_output=True, text=True).stdout.split()
        if remote and remote[0] == info.get("headRefOid"):
            lease = f"--force-with-lease=refs/heads/{branch}:{remote[0]}"
            if subprocess.run(["git", "-C", str(root), "push", lease, "origin", "--delete", branch], capture_output=True).returncode == 0:
                actions.append("remote branch deleted")
        run_dir = state / "features" / folder.name / "run"
        if (run_dir / "state.json").exists():
            run = read_json(run_dir / "state.json")
            remove_scratch(state, run)
            for log in run_dir.glob("workers/*/events.jsonl"):
                log.unlink()
            actions.append("scratch checkouts and debug logs removed; run kept")
        owner_file(state, folder.name).unlink(missing_ok=True)
        report.append({**entry, "action": ", ".join(actions), "pr": info.get("url")})
    return {"swept": report}


def short(run):
    """The few lines a coordinator needs; --full prints everything."""
    completion = run.get("completion", {})
    result = {"run": run["id"], "feature": run.get("feature"), "status": run["status"], "phase": run["phase"],
              "round": run["round"], "rounds_spent": f"{run.get('spent', 0)}/{run['max_rounds']}"}
    for key in ("next", "warning"):
        if run.get(key):
            result[key] = run[key]
    if completion.get("next_action"):
        result["next"] = completion["next_action"]
    for key in ("blockers", "missing", "notes"):
        if completion.get(key):
            result[key] = [line[:200] for line in completion[key]]
    if run.get("checkpoint"):
        result["checkpoint"] = run["checkpoint"]
    if run.get("gate"):
        result["gate"] = {"status": run["gate"]["status"], "failing": [c["id"] for c in run["gate"]["checks"] if c["status"] not in ("pass", "pending", "not_applicable")]}
    return result


def cmd_status(ctx, args):
    return {"__return__": ctx["run"]}


# Commands that work without a run, and whether they need a configured profile.
PROJECT_COMMANDS = {"init": cmd_init, "validate": cmd_validate, "settings": cmd_settings, "baseline": cmd_baseline,
                    "task": cmd_task, "feature-plan": cmd_feature_plan, "absent": cmd_absent, "start": cmd_start,
                    "worktree": cmd_worktree, "sweep": cmd_sweep, "convert": cmd_convert}
RUN_COMMANDS = {"status": cmd_status, "submit": cmd_submit, "round": cmd_round, "check": cmd_check, "review": cmd_review,
                "finish": cmd_finish, "worker": cmd_worker, "worker-launch": None, "evaluate": None, "decision": cmd_decision,
                "resource": cmd_resource, "waive": cmd_waive, "block": cmd_block, "pause": cmd_pause, "resume": cmd_resume,
                "invalidate": cmd_invalidate, "deliver": cmd_deliver, "checkpoint": cmd_checkpoint, "defer": cmd_defer,
                "accept": cmd_accept, "label": cmd_label, "round-packet": cmd_round_packet, "cancel": cmd_cancel}


def execute(args):
    root, state = paths(args.project)
    ctx = {"root": root, "state": state}
    if args.command == "absent":
        return cmd_absent(ctx, args)
    if args.command == "convert":
        with locked(state):
            return cmd_convert(ctx, args)
    if args.command == "settings" and not (state / "config.toml").exists():
        return cmd_settings(ctx, args)  # Global config needs no project (and leaves no lock behind).
    if args.command in RUN_COMMANDS:
        feature = getattr(args, "feature", None)
        run_id = getattr(args, "run", None)
        directory = run_location(state, run_id, feature)

        def load():
            return load_run(state, run_id, feature)
        load()  # Validate the address before using it as a path.
        if args.command == "status":
            ctx["directory"], ctx["run"] = load()
            return ctx["run"] if args.full else short(ctx["run"])  # Lock-free read of atomically replaced state.
        lock_root = state if args.command == "cancel" else directory
        if args.command in ("worker-launch", "evaluate"):
            validate_profile(load_profile(state))
            if args.command == "evaluate":
                return cmd_evaluate(ctx, args, lock_root, load)
            launched = worker_launch(ctx, args, lock_root, load)
            return launched if args.full else {**short(launched), "launched": launched["launched"]}
    else:
        lock_root = state / "baseline" if args.command == "baseline" else state
    with locked(lock_root):
        if args.command == "init":
            return cmd_init(ctx, args)
        ctx["profile"] = validate_profile(load_profile(state))
        if args.command in PROJECT_COMMANDS:
            return PROJECT_COMMANDS[args.command](ctx, args)
        ctx["directory"], ctx["run"] = load()
        if run_state_format(ctx["run"]) != STATE_FORMAT:
            raise LoopError("This run's saved state format is not supported by this helper. Inspect it with status, then start a new run")
        result = RUN_COMMANDS[args.command](ctx, args)
        if isinstance(result, dict) and result.get("__deleted__"):
            return result["__return__"]
        if isinstance(result, dict) and "__return__" in result:
            save_run(ctx["directory"], ctx["run"])
            value = result["__return__"]
            return (short(value) if not args.full else value) if isinstance(value, dict) and "max_rounds" in value and "id" in value else value
        save_run(ctx["directory"], ctx["run"])
        if result is not None:
            return result
        return ctx["run"] if args.full else short(ctx["run"])


def host_name(value):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", value):
        raise argparse.ArgumentTypeError("host names are lowercase words, e.g. claude, codex, copilot")
    return value


def parser():
    result = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    result.add_argument("--project", required=True, help="Canonical project root containing .loop")
    result.add_argument("--full", action="store_true", help="Print the full JSON state instead of the short summary")
    sub = result.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Create .loop/config.toml")
    init.add_argument("--scope", required=True, choices=("work", "university", "personal"))
    init.add_argument("--name")
    init.add_argument("--visibility", choices=("local", "shared"), default="local")
    init.add_argument("--agentic", action="store_true")
    sub.add_parser("convert", help="Move a 0.3 project (profile.json, brief.md, criteria.json) to the TOML layout")
    sub.add_parser("validate", help="Validate the config and repair Git excludes")
    settings = sub.add_parser("settings", help="Show effective settings with the layer each came from")
    settings.add_argument("--init", action="store_true", help="Create ~/.agent-loop/config.toml from the template if missing")
    settings.add_argument("--feature", help="Include a feature's overrides")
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
    worktree = sub.add_parser("worktree", help="Create .loop/worktrees/NAME on a new branch from origin/<base_branch>")
    worktree.add_argument("--feature", required=True)
    worktree.add_argument("--branch")
    worktree.add_argument("--base")
    sub.add_parser("sweep", help="Clean up worktrees and branches of merged PRs")
    start = sub.add_parser("start", help="Start a run")
    start.add_argument("--mode", choices=MODES, required=True)
    start.add_argument("--feature", help="Feature name (folder in .loop/features with spec.md and feature.toml)")
    start.add_argument("--spec", "--brief", dest="spec")
    start.add_argument("--spec-text", "--brief-text", dest="spec_text")
    start.add_argument("--criteria")
    start.add_argument("--criterion", action="append", help='Repeatable: "TEXT" or "ID: TEXT"')
    start.add_argument("--workspace")
    start.add_argument("--max-rounds", type=int)
    start.add_argument("--author-host", type=host_name, help="Harness the author runs in (claude, codex, copilot, cursor, ...); selects the reviewer via routing")
    start.add_argument("--unattended", action="store_true")
    start.add_argument("--replace", action="store_true", help="Archive the feature's unfinished run to history/ and start fresh")
    for name in RUN_COMMANDS:
        command = sub.add_parser(name)
        target = command.add_mutually_exclusive_group(required=True)
        target.add_argument("--run")
        target.add_argument("--feature")
        if name in ("submit", "round"):
            command.add_argument("--author", help="Author session id (defaults to the registered author)")
            command.add_argument("--artifact")
            if name == "submit":
                command.add_argument("--no-gates", action="store_true", help="Freeze the candidate without running gates yet")
        elif name == "review":
            command.add_argument("--kind", choices=("review", "acceptance"), default="review")
            command.add_argument("--report", required=True, help="Report JSON file, or - for stdin")
            command.add_argument("--normalize", action="store_true", help="Extract JSON from prose, map severities (unknown: blocking), assign ids")
            command.add_argument("--host", type=host_name, help="The reviewer's harness when the worker is not registered (recorded as declared)")
        elif name == "resume":
            command.add_argument("--extra-rounds", type=int, default=0)
            command.add_argument("--reason", required=True)
        elif name == "deliver":
            command.add_argument("--reference", required=True, help="PR URL, branch name, or output path")
            command.add_argument("--receipt", "--pr-receipt", dest="receipt")
        elif name == "waive":
            command.add_argument("--criterion", required=True)
            command.add_argument("--reason", required=True, help="The user's words and why the criterion cannot be checked here")
        elif name == "invalidate":
            command.add_argument("--reason", required=True)
        elif name == "block":
            command.add_argument("--reason", required=True)
            command.add_argument("--role", choices=("author", "acceptance", "review"))
        elif name == "worker":
            command.add_argument("--role", choices=("author", "acceptance", "review"), required=True)
            command.add_argument("--host", choices=HOSTS, required=True)
            command.add_argument("--receipt", required=True)
        elif name in ("worker-launch", "evaluate"):
            if name == "worker-launch":
                command.add_argument("--role", choices=("author", "acceptance", "review"), required=True)
                command.add_argument("--host", choices=LAUNCHABLE, help="Defaults to the routing rule for the author's host")
                command.add_argument("--prompt", required=True)
                command.add_argument("--fresh", action="store_true", help="Start a new session instead of resuming the role's session")
            command.add_argument("--model")
            command.add_argument("--timeout", type=int, default=900)
        elif name == "decision":
            command.add_argument("--owner", choices=("user", "agent"))
            command.add_argument("--text")
            command.add_argument("--basis")
            command.add_argument("--file", help="JSON list or TOML [[decision]] tables; all or nothing")
        elif name == "resource":
            group = command.add_mutually_exclusive_group(required=True)
            group.add_argument("--spec")
            group.add_argument("--cleanup", action="store_true")
        elif name == "checkpoint":
            command.add_argument("--choice", choices=("continue", "redesign", "narrow"), required=True)
            command.add_argument("--reason", required=True, help="The user's words")
            command.add_argument("--extra-rounds", type=int, default=0)
        elif name == "defer":
            command.add_argument("--finding", action="append")
            command.add_argument("--file", help="JSON list of finding ids")
            command.add_argument("--reason", required=True, help="The user's words")
        elif name == "accept":
            command.add_argument("--reason", required=True, help="The user's words")
        elif name == "label":
            command.add_argument("--file", required=True, help="JSON {finding id: label}")
        elif name == "round-packet":
            command.add_argument("--role", choices=("author", "review", "acceptance"), required=True)
            command.add_argument("--out")
            command.add_argument("--complete", action="store_true", help="The full packet (fallback session)")
        elif name == "cancel":
            command.add_argument("--reason", required=True, help="The user's words")
            remote = command.add_mutually_exclusive_group()
            remote.add_argument("--delete-remote", action="store_true")
            remote.add_argument("--keep-remote", action="store_true")
    return result


def main():
    try:
        args = parser().parse_args()
        if not hasattr(args, "full"):
            args.full = False
        result = execute(args)
        print(json.dumps(result, indent=1 if args.full else None))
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
