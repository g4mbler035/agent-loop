"""Validation for profiles, criteria, reports, and delivery receipts.

The templates folder holds a valid example of every shape checked here; tests
keep the two in agreement.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from loop_core import LoopError

SAFE_ID = r"[a-zA-Z0-9_-]+"
GATE_KINDS = ("unit", "integration", "agent_eval")
CODE_RUBRIC = ("correctness", "architecture", "test_quality")


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise LoopError("Profile must be an object")
    if profile.get("version") != 1 or not isinstance(profile.get("project_id"), str):
        raise LoopError("Profile must have version 1 and project_id")
    if profile.get("scope") not in ("work", "university", "personal"):
        raise LoopError("Profile scope must be work, university, or personal")
    rounds = profile.get("default_max_rounds", 3)
    if type(rounds) is not int or not 1 <= rounds <= 100:
        raise LoopError("default_max_rounds must be 1..100")
    if not isinstance(profile.get("checks"), list):
        raise LoopError("Profile checks must be a list")
    ids = set()
    for check in profile["checks"]:
        if not isinstance(check, dict):
            raise LoopError("Each check must be an object")
        name = check.get("id", "")
        argv = check.get("argv")
        if not isinstance(name, str) or not re.fullmatch(SAFE_ID, name) or name in ids:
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
        cwd = check.get("cwd", ".")
        if not isinstance(cwd, str) or Path(cwd).is_absolute():
            raise LoopError(f"{name}: cwd must be a relative path")
        for flag in ("created_by_run", "changed_only"):
            if not isinstance(check.get(flag, False), bool):
                raise LoopError(f"{name}: {flag} must be boolean")
        if check.get("changed_only") and check["kind"] != "lint":
            raise LoopError(f"{name}: changed_only is allowed only for lint checks; a unit or type check on changed files misses breakage elsewhere")
        if check.get("changed_only") and "{files}" not in argv:
            raise LoopError(f"{name}: changed_only needs {{files}} in argv")
        resources = check.get("resources", [])
        if not isinstance(resources, list) or not all(isinstance(r, str) and re.fullmatch(SAFE_ID, r) for r in resources):
            raise LoopError(f"{name}: resources must contain safe lock names")
    policy = profile.get("gate_policy")
    if not isinstance(policy, dict) or set(policy) != set(GATE_KINDS):
        raise LoopError("gate_policy must define exactly unit, integration, agent_eval")
    for kind in GATE_KINDS:
        entry = policy[kind]
        if not isinstance(entry, dict) or not isinstance(entry.get("required"), bool):
            raise LoopError(f"gate_policy.{kind} needs a boolean required field")
        if not entry["required"] and not str(entry.get("reason", "")).strip():
            raise LoopError(f"gate_policy.{kind}: explain why it is not applicable")
    if not isinstance(profile.get("agentic", {}), dict):
        raise LoopError("agentic must be an object")
    if profile.get("agentic", {}).get("enabled") and not policy["agent_eval"]["required"]:
        raise LoopError("Agentic projects must require agent_eval checks")
    if not isinstance(profile.get("base_branch", ""), str):
        raise LoopError("base_branch must be a branch name")
    validate_evaluation(profile.get("evaluation", {}))
    delivery = profile.get("delivery", {}).get("implementation", "ready-pr")
    if delivery not in ("ready-pr", "branch"):
        raise LoopError("delivery.implementation must be ready-pr or branch")
    return profile


def argv_list(value, field):
    if not isinstance(value, list) or not all(isinstance(a, list) and a and all(isinstance(x, str) and x for x in a) for a in value):
        raise LoopError(f"evaluation.{field} must be a list of argv arrays")


def validate_evaluation(evaluation):
    """Optional profile section for launched evaluators (see workers.md)."""
    if not isinstance(evaluation, dict):
        raise LoopError("evaluation must be an object")
    argv_list(evaluation.get("scratch_setup", []), "scratch_setup")
    argv_list(evaluation.get("acceptance_commands", []), "acceptance_commands")
    copy = evaluation.get("scratch_copy", [])
    if not isinstance(copy, list) or not all(isinstance(c, str) and c and not Path(c).is_absolute() and ".." not in Path(c).parts for c in copy):
        raise LoopError("evaluation.scratch_copy must list relative paths inside the workspace")
    for flag in ("acceptance_launch", "acceptance_network"):
        if not isinstance(evaluation.get(flag, False), bool):
            raise LoopError(f"evaluation.{flag} must be boolean")
    ignore = evaluation.get("ignore_refs", [])
    if not isinstance(ignore, list) or not all(isinstance(r, str) and r.startswith("refs/") for r in ignore):
        raise LoopError("evaluation.ignore_refs must list ref globs such as refs/t3/*")
    if evaluation.get("acceptance_launch") and not evaluation.get("acceptance_commands"):
        raise LoopError("evaluation.acceptance_launch needs acceptance_commands: how to start and probe the system")


def validate_criteria(criteria):
    if not isinstance(criteria, list) or not criteria:
        raise LoopError("Criteria must be a nonempty list")
    for item in criteria:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and item[k].strip() for k in ("id", "description")):
            raise LoopError("Each criterion needs id and description")
        if not isinstance(item.get("required", True), bool):
            raise LoopError("Criterion required must be boolean")
    if len({c["id"] for c in criteria}) != len(criteria) or not any(c.get("required", True) for c in criteria):
        raise LoopError("Criteria need unique IDs and at least one required criterion")
    return criteria


def inline_criteria(texts):
    """Turn repeated --criterion "TEXT" (or "ID: TEXT") flags into criteria."""
    result = []
    for number, text in enumerate(texts, 1):
        match = re.fullmatch(r"(" + SAFE_ID + r"):\s*(.+)", text.strip(), re.S)
        identifier, description = (match.group(1), match.group(2)) if match else (f"AC-{number}", text.strip())
        result.append({"id": identifier, "description": description, "required": True})
    return validate_criteria(result)


def validate_review(report, run, candidate, kind="review"):
    if not isinstance(report, dict):
        raise LoopError("Report must be an object")
    if report.get("artifact_digest") != candidate["snapshot"]["digest"]:
        raise LoopError("Report does not identify this candidate's artifact_digest")
    identity = report.get("reviewer_id")
    if not isinstance(identity, str) or not identity.strip() or identity == candidate["author_id"]:
        raise LoopError("Reviewer must identify a different agent/session from the author")
    if report.get("independent", True) is not True:
        raise LoopError("Independent review is required; self-review cannot satisfy the gate")
    workers = run.get("workers", {})
    if identity in workers and workers[identity]["role"] != kind:
        raise LoopError(f"Session {identity} is registered as {workers[identity]['role']}, not {kind}")
    policy = run.get("review_policy", {})
    if kind == "review" and (policy.get("require_different_model") or policy.get("require_different_host")):
        author = workers.get(candidate["author_id"]) or {"host": candidate.get("author_host")}
        reviewer = workers.get(identity, {})
        for field, flag in (("model", "require_different_model"), ("host", "require_different_host")):
            if policy.get(flag) and (not author.get(field) or not reviewer.get(field) or author[field] == reviewer[field]):
                raise LoopError(f"Different-{field} review is required but not demonstrated by registered workers")
    if report.get("verdict") not in ("pass", "revise", "blocked"):
        raise LoopError("Verdict must be pass, revise, or blocked")
    code_review = run.get("mode") == "implementation" and kind == "review"
    entries = report.get("rubric" if code_review else "criteria")
    if not isinstance(entries, list) or not all(isinstance(c, dict) for c in entries):
        raise LoopError("Report must list " + ("rubric" if code_review else "criteria"))
    expected = set(CODE_RUBRIC) if code_review else {c["id"] for c in run["criteria"]}
    if len(entries) != len(expected) or {c.get("id") for c in entries} != expected:
        raise LoopError("Report must cover every " + ("rubric item" if code_review else "original criterion") + " exactly once")
    for item in entries:
        if item.get("status") not in ("pass", "fail", "not_checked"):
            raise LoopError("Status must be pass, fail, or not_checked")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence or not all(isinstance(s, str) and s.strip() for s in evidence):
            raise LoopError("Each entry needs evidence or an explanation of what was not checked")
    findings = report.get("findings")
    if not isinstance(findings, list):
        raise LoopError("Report must include a findings list")
    for finding in findings:
        if not isinstance(finding, dict) or finding.get("severity") not in ("blocking", "advisory"):
            raise LoopError("Finding severity must be blocking or advisory")
        if not all(isinstance(finding.get(k), str) and finding[k].strip() for k in ("id", "question", "evidence", "requested_change", "resolution_condition")):
            raise LoopError("Findings need id, question, evidence, requested_change, resolution_condition")
        finding_extras(finding, code_review, expected)
    if code_review:
        for item in entries:
            if item["status"] == "fail" and not any(f["severity"] == "blocking" and f.get("fails") == item["id"] for f in findings):
                raise LoopError(f"Rubric item {item['id']} fails without a blocking finding that names it in fails")
    if kind == "acceptance" and run.get("mode") == "implementation" and report.get("round") != run.get("round"):
        raise LoopError("Acceptance evidence must come from the current round: set round to " + str(run.get("round")))
    if report["verdict"] == "pass":
        waived = set(run.get("waivers", {}))
        required = expected if code_review else {c["id"] for c in run["criteria"] if c.get("required", True) and c["id"] not in waived}
        if any(c["id"] in required and c["status"] != "pass" for c in entries) or any(f["severity"] == "blocking" for f in findings):
            raise LoopError("A pass cannot have unresolved required criteria or blocking findings")
    return report


def finding_extras(finding, code_review, allowed):
    """files, fails, design_concern and follow_up (v0.4)."""
    files = finding.get("files", [])
    if not isinstance(files, list) or not all(isinstance(f, str) and f.strip() for f in files):
        raise LoopError("Finding files must be a list of paths")
    blocking = finding["severity"] == "blocking"
    if blocking and code_review and not files:
        raise LoopError(f"Blocking code finding {finding['id']} must name the files it concerns")
    if blocking and finding.get("fails") not in allowed:
        raise LoopError(f"Blocking finding {finding['id']} must name in fails the rubric item or criterion it fails: {', '.join(sorted(allowed))}")
    concern = finding.get("design_concern")
    if concern is not None and not (isinstance(concern, str) and concern.strip()):
        raise LoopError("design_concern must say which decision it questions, and why")
    follow = finding.get("follow_up")
    if follow is not None and not (isinstance(follow, dict) and isinstance(follow.get("reason"), str) and follow["reason"].strip()):
        raise LoopError("follow_up must be {reason}")


def extract_json(text):
    """The first JSON object in prose or a code fence."""
    for match in re.finditer(r"\{", text):
        try:
            value, _ = json.JSONDecoder().raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise LoopError("No JSON object found in the report")


def normalize_report(raw, round_number, severities, prefix="R"):
    """review --normalize: shape repairs that never change the verdict."""
    changes = []
    report = raw if isinstance(raw, dict) else extract_json(raw)
    if not isinstance(raw, dict):
        changes.append("extracted JSON from text")
    for number, finding in enumerate(report.get("findings") or [], 1):
        if not isinstance(finding, dict):
            continue
        word = str(finding.get("severity", "")).strip().lower()
        mapped = severities.get(word, "blocking")
        if finding.get("severity") != mapped:
            changes.append(f"severity {finding.get('severity')!r} -> {mapped}" + ("" if word in severities else " (unknown: fail closed)"))
            finding["severity"] = mapped
        if not finding.get("id"):
            finding["id"] = f"{prefix}{round_number}-{number}"
            changes.append(f"assigned id {finding['id']}")
    blocking = any(isinstance(f, dict) and f.get("severity") == "blocking" for f in report.get("findings") or [])
    if report.get("verdict") == "pass" and blocking:
        raise LoopError("The verdict contradicts the findings (pass with blocking findings); --normalize does not change verdicts")
    report["normalized"] = changes
    return report


def delivery_receipt(receipt):
    """Accept `gh pr view --json url,state,isDraft,headRefOid` or the generic
    {url, open, draft, head_commit} shape that any other forge can produce."""
    if not isinstance(receipt, dict):
        raise LoopError("Delivery receipt must be an object")
    if "headRefOid" in receipt:
        return {"url": receipt.get("url"), "open": receipt.get("state") == "OPEN", "draft": receipt.get("isDraft"), "head_commit": receipt.get("headRefOid")}
    return {"url": receipt.get("url"), "open": receipt.get("open"), "draft": receipt.get("draft"), "head_commit": receipt.get("head_commit")}
