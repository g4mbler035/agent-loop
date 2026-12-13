# Working on agent-loop

Read `docs/architecture.md` before moving module boundaries.

Each meaning has one home: the cycle in `loop-orchestrator/SKILL.md`, commands/states/settings in `references/runtime.md`, evaluator behavior in `references/roles/`, JSON shapes in `templates/` (tests check them against `loop_schema.py`), the version in `loop_core.py`. Link to the home instead of restating it. Skills are written as numbered steps, each ending in "Done when:".

Tracked files hold procedures only: private project facts, source materials, credentials, machine paths, and run history stay in each project's `.loop/`. All six skills keep explicit invocation and install identically into both hosts.

Mechanical rules (evidence freshness, transitions, budgets, installer ownership, process isolation) belong in code with tests. Behavior claims need a live pilot in `docs/pilots/`.

Before committing: `python -m unittest discover -s tests -v` and `python scripts/validate_skills.py`. Tests use temporary workspaces and need no model credentials. Add a `CHANGELOG.md` entry; bump `STATE_FORMAT` only when saved run state changes shape.
