# Working on agent-loop

This repository provides portable Claude/Codex skills and a small Python standard-library helper. The orchestrator is a skill; the helper does not call models, spawn workers, or run a background service.

Keep task content, source material, credentials, run history, and machine paths out of this repository. Skills are global; project knowledge is local. Preserve explicit invocation for the public loop entrypoints.

Changes to loop policy must stay consistent across skills, the runtime reference, and helper validation. Prefer executable invariants for round budgets, evidence freshness, and installer ownership; use skills for judgment and tool choice. Do not claim behavioral validation from schema checks alone.

Run `python3 -m unittest discover -s tests -v` and `python3 scripts/validate_skills.py`. Use isolated temporary workspaces for integration checks. No live model credentials are required. Consult `docs/architecture.md` before changing the layout or installer.
