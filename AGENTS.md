# Working on agent-loop

This repository supplies explicit Claude/Codex skills and a Python standard-library helper. Read docs/architecture.md before changing module boundaries. The orchestration skill owns workflow; runtime.md owns protocol details; role references own evaluation guidance. Link to authoritative instructions rather than duplicating them.

Keep private project facts, source materials, credentials, machine paths, and run histories out of tracked files. Global skills are procedures; project knowledge stays local. Preserve explicit invocation and identical managed content in both hosts.

Use executable invariants for evidence freshness, transitions, budgets, installer ownership, and process isolation. Real worker receipts improve traceability but are not secure attestation. Do not claim behavioral quality from schema tests alone.

Run `python -m unittest discover -s tests -v` and `python scripts/validate_skills.py`. Use isolated temporary workspaces for integration checks; automated tests need no model credentials. Windows, macOS, and Linux are supported.
