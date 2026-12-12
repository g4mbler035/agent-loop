# Architecture and decisions

## 1. Skills own orchestration

The user's chosen interface is an explicitly invoked skill in Claude/Codex, including hosts such as T3. The orchestration skill coordinates independent authors, acceptance checkers, and reviewers. `loopctl.py` is a deterministic helper, not an agent or scheduler. This avoids requiring a second runtime for every project while keeping budgets and evidence transitions inspectable.

eve is assessed during **project setup** when the project itself implements agents. Existing appropriate runtimes are retained. New runtime integration follows the project's requirements/ADRs and must be validated. Agent evaluations are a required gate for agentic projects independently of runtime choice.

## 2. One package, two verified installations

All ten skills are siblings so relative references work in either host. Shared instructions and the helper live in `loop-orchestrator`. `scripts/install.py` copies the same bundle to both global directories, records hashes, refuses unmanaged collisions/local modifications, stages both copies before replacing them, and rolls back replaced folders if installation fails. It does not install third-party skill collections or alter host-wide instruction files. Updates are deliberate rather than two independent auto-update streams.

## 3. Project-local knowledge

`.loop` stores project identity, context, commands, feature briefs, and run history. The default Git exclusion is local; no shared `.gitignore` change is needed. Plain folders work for non-code domains. Scope names (`work`, `university`, `personal`) aid organization; actual isolation comes from using the selected project's files and not searching other projects' knowledge without authorization.

Run state is stored in the canonical project, even when code lives in another worktree. The helper verifies both share a Git common directory. Per-project locking prevents overlapping helper mutations. It does not serialize all host-agent edits; the orchestration contract gives one writer ownership of a candidate worktree.

## 4. Fixed criteria, fresh evidence

A run snapshots the brief and profile, fixes criteria, and sets a maximum number of reviews. Each candidate is an exact clean Git commit or a content hash of a document bundle. A round contains that identity, check output, acceptance observations where applicable, and an independent review. Reports cannot be overwritten. Changing a candidate invalidates its prior evidence. `invalidate` records an aborted candidate and consumes that round; it never grants free retries.

Checks execute argument arrays with timeouts and workspace-bound working directories. No implicit shell expansion is added. The host must inspect configured commands: argument arrays are not a sandbox, exit zero is not proof of test quality, and review IDs are assertions rather than cryptographic identity.

Transitions: active work → evaluating → reviewed → ready or needs_work; blocked/exhausted preserve state; ready → completed only after delivery. A user can pause/resume cooperatively. The host must stop actual workers separately. A deliberate requirements change starts a new linked run instead of weakening an active one.

## 5. Domain-specific success

- Design: coherent choices and explicit user acceptance of consequential decisions.
- Implementation: mandatory unit/integration/other gates, observed acceptance, and independent code review.
- Research: task coverage, valid claim/source support, counterevidence, and calibrated uncertainty.
- Learning: correct materials and, only when requested and observed, demonstrated learner understanding.

The budget defaults to three reviews and is task-configurable. A research loop does not keep searching until all uncertainty disappears; it stops when the task is answered to its evidence standard or reports the remaining limits.

## 6. Delivery and recurring jobs

The task selects output and destination. Code defaults to a draft PR; no automatic merge. The host reconciles existing remote state before retrying delivery and records the result locally. Interrupted PR creation is not blindly repeated. A scheduler can explicitly invoke any suitable skill; unattended research records assumptions and limitations. Previous successful research and cutoffs are scoped to the task/project and advance only after accepted delivery.

## Validation boundaries

Unit/integration tests establish helper and installer behavior using real subprocess/filesystem/Git operations in temporary workspaces. Independent forward-testing exercises the skill protocol with synthetic source material. Neither establishes real-world research completeness or real reviewer accuracy. Validate those with representative live tasks and inspect outcomes before relying on unattended results.
