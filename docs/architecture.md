# Architecture

The skills own the workflow; the helper owns state and the rules that can be checked mechanically. The helper never calls a model on its own initiative and is not a scheduler.

## Components

| Component | Responsibility |
|---|---|
| Entry skills (`loop-setup`, `-design`, `-run`, `-research`, `-learn`) | Mode-specific steps, roles, delivery |
| `loop-orchestrator/SKILL.md` | The shared cycle: prepare, start, author, submit, evaluate, decide, deliver |
| `references/roles/` | Builder, acceptance checker, reviewer (one file, a lens per mode) |
| `references/` | Runtime tables, workers, tasks, resources — read on demand |
| `templates/` | A valid instance of every file and JSON shape; `init` copies from here |
| `scripts/loopctl.py` | CLI and one handler per command |
| `scripts/loop_core.py` | Versions, atomic JSON, Git, locks, settings precedence |
| `scripts/loop_schema.py` | Profile, criteria, report, and delivery-receipt validation |
| `scripts/loop_checks.py` | Gate execution, resource absence checks |
| `scripts/loop_workers.py` | Host receipts, Codex/Claude launch, reviewer routing |
| `scripts/loop_tasks.py` | Task normalization, multi-repo plan validation |
| `scripts/loop_platform.py` | Portable file locks and process-tree termination |
| `scripts/install.py` | Two-host transactional install, repair, uninstall |

Reading depth from an entry skill: entry → orchestrator or a role file. References are one hop further and needed only on their branch (several repos, containers, launching CLIs).

## State

The canonical project owns `.loop/`, even for candidates in worktrees. `.loop/config.toml` is the single source of settings. `start` snapshots the config, settings, and spec so a run's checks cannot be weakened mid-run. A feature's implementation run lives in its feature folder; its worktree lives in `.loop/worktrees/`. A round binds one exact commit or artifact hash; every report quotes it; a changed candidate is a new round. Missing evidence and red gates wait in the same round; complete failed evaluations cost a round.

Locks: one per run for state, one per workspace and per named resource for gates, one for project setup. Separate worktrees evaluate concurrently. `status` reads atomically replaced state without locking.

`VERSION` and `STATE_FORMAT` are separate so releases do not strand running work.

## Decisions

- **Skills over a framework.** Claude Code and Codex already run agents; the package adds procedure and evidence. eve is assessed per project for agentic products, not used as the loop runtime.
- **Receipts optional.** Native subagents have no verifiable identity, so requiring receipts added work without proof. Distinct reviewer IDs per role, and an unused reviewer for the final review, are checked regardless; host/model diversity is enforced only when the user opts in and workers are registered.
- **Cross-harness review by routing.** The default reviewer runs on the other harness (Claude ↔ Codex), because a different model family catches different mistakes. The routing table is data, so other hosts can be added without code.
- **Ready PRs only when accepted.** Draft until gates, acceptance, review, and cleanup pass at one commit; never auto-merge. Non-GitHub forges use a generic receipt; repos without a forge deliver a branch.
- **Per-repo runs.** Multi-repo work is a plan of per-repo runs plus one cross-repo acceptance check, kept by the coordinator.

## Validation boundary

Automated tests exercise real filesystem, Git, and process behavior with synthetic reports. They establish that the bookkeeping is right, not that reviewers are good. Live pilots (`docs/pilots/`) are the evidence for behavior, each bounded to what it exercised.
