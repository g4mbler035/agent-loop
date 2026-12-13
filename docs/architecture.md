# Architecture

The skill is the orchestration owner. The helper provides durable local state and executable invariants; it does not become a scheduler or a second agent framework. An optional Codex CLI adapter captures real worker output and session identity. Other hosts use native delegation and imported receipts.

## Boundaries

| Component | Responsibility |
|---|---|
| Entry skills | Domain workflow and success criteria |
| Orchestration skill | Delegation, questions, decisions, revisions, external delivery |
| Role references | Builder, observed acceptance, domain-specific review |
| `loopctl.py` | Run state, frozen candidates, checks, evidence, completion diagnostics |
| `loop_platform.py` | Portable locks and owned-process termination |
| `loop_workers.py` | Host receipts and optional Codex subprocess launch |
| `loop_tasks.py` | Local task normalization and dependency DAG validation |
| Installer | Manifest ownership, two-host transactions, migration, recovery |

Six skill directories are siblings in both hosts. Internal roles are references rather than discoverable skills. Installation preserves unrelated packages and retains backups on update/repair/removal.

## State and concurrency

The canonical project owns `.loop`, even when candidates live in worktrees. Structured settings have one authority, `profile.json`; prose context and execution recipes supplement it. Brief/profile snapshots bind a run's criteria and checks. Mid-run edits cannot silently weaken that run's checks.

State mutation locks belong to runs. Short setup/start operations use a project lock; baseline has its own lock. Workspace and named-resource locks protect conflicting subprocess execution without blocking all other runs. Atomically replaced state supports lock-free status reads. These cooperative locks do not constrain unrelated host-agent file edits.

A round binds an exact clean commit or artifact hash. Immutable reports separate behavioral acceptance from code-review judgment. Missing evidence waits in the same round; findings cause revision; exhausted budgets preserve unresolved work. Changing the candidate requires fresh evidence. The [runtime contract](../skills/loop-orchestrator/references/runtime.md) owns transition and configuration details.

## Decisions

- Skills provide portability across Claude, Codex, and hosts such as T3; provider adapters expose their real limitations rather than pretending tools are interchangeable.
- Worker receipts improve traceability without claiming authenticated identity. Requested and observed models are distinct; strict model diversity requires observed metadata.
- Per-repo runs keep checks and private knowledge local. A parent dependency plan coordinates multi-repo features; a same-repo PR stack is a separate delivery concern.
- Agentic product evaluation is independent of runtime choice. eve is assessed during project setup, not imposed on ordinary projects.
- Partial PRs remain drafts; accepted implementations become ready only after all required evidence and cleanup. No automatic merge.

## Validation boundaries

Automated tests validate local mechanics with real filesystem/Git/process operations and synthetic reports. Behavioral exercises use real independent workers and inspect their produced artifacts; their bounded outcomes do not establish general reviewer accuracy, research completeness, or production readiness. Unexercised host/provider combinations and external integrations must be labeled accordingly.
