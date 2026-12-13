"""Local task normalization and dependency planning. Never mutates a tracker."""
from pathlib import Path
import re


def normalize(provider, value):
    if provider == "text":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Plain-text task must be nonempty")
        return {"source": {"provider": "text"}, "title": value.strip().splitlines()[0], "body": value.strip()}
    if not isinstance(value, dict):
        raise ValueError("Tracker export must be an object")
    if provider == "linear":
        value = value.get("data", {}).get("issue", value)
        identifier, body = value.get("identifier"), value.get("description")
    else:
        identifier, body = value.get("number"), value.get("body")
    if not identifier or not value.get("title") or not value.get("url"):
        raise ValueError("Tracker export needs identifier/number, title, url")
    return {"source": {"provider": provider, "id": str(identifier), "url": value["url"]}, "title": value["title"], "body": body or ""}


def plan(value, base=None, allow_absolute=True):
    """Validate a multi-repo plan. `project` is a path relative to `base` (the
    coordinating project); absolute paths are refused when the plan is shared."""
    tasks = value.get("tasks") if isinstance(value, dict) else None
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("Feature plan requires tasks")
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict) or not re.fullmatch(r"[a-zA-Z0-9_-]+", task.get("id", "")) or task["id"] in by_id:
            raise ValueError("Task IDs must be unique and safe")
        if not all(isinstance(task.get(k), str) and task[k].strip() for k in ("project", "brief", "contract")):
            raise ValueError("Each task needs project, brief, and interface contract")
        project = Path(task["project"])
        if project.is_absolute() and not allow_absolute:
            raise ValueError("Shared plans must use project paths relative to the coordinating project")
        if not project.is_absolute() and base is None:
            raise ValueError("Relative project paths need the coordinating project as base")
        deps = task.get("depends_on", [])
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ValueError("depends_on must be an ID list")
        if task.get("status", "pending") not in ("pending", "active", "accepted", "delivered", "blocked"):
            raise ValueError("Invalid task status")
        by_id[task["id"]] = task
    for task in tasks:
        if any(d not in by_id or d == task["id"] for d in task.get("depends_on", [])):
            raise ValueError("Unknown or self dependency")
    order, remaining = [], set(by_id)
    while remaining:
        next_ids = sorted(i for i in remaining if set(by_id[i].get("depends_on", [])) <= set(order))
        if not next_ids:
            raise ValueError("Dependency cycle in feature plan")
        order.extend(next_ids)
        remaining -= set(next_ids)
    accepted = {i for i, t in by_id.items() if t.get("status") in ("accepted", "delivered")}
    ready = [i for i in order if by_id[i].get("status", "pending") == "pending" and set(by_id[i].get("depends_on", [])) <= accepted]
    resolved = {t["id"]: str((Path(base) / t["project"]).resolve() if base is not None else Path(t["project"])) for t in tasks}
    return {"order": order, "ready": ready, "tasks": tasks, "resolved_projects": resolved}
