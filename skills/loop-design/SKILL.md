---
name: loop-design
description: Collaboratively clarify a feature or system, examine tradeoffs, and produce accepted requirements, ADRs, and appropriate architecture views. Invoke explicitly; implementation starts separately.
disable-model-invocation: true
---

Work with the user before building. Read the current project profile, relevant existing architecture/ADRs, and their starting materials. Ask focused questions only where a decision is missing; research facts yourself. Explain alternatives, consequences, and your recommendation. A user's request for clarification is not agreement.

Use `grill-me`/`grilling` if installed and explicitly requested; otherwise follow this interview procedure directly. Group independent questions into small rounds; defer questions that depend on unanswered decisions. Track accepted decisions, assumptions, and unresolved questions distinctly. Do not force a full architectural process onto a tiny change.

Produce a feature/design bundle in the task-selected location (default `.loop/features/NAME/`): requirements, non-goals, identifiable acceptance criteria, alternatives, selected decisions and consequences, relevant ADR links, and an implementation outline. Include architecture at useful levels: context and deployable/data-store boundaries first, components where they clarify decisions; code-level diagrams only when useful. Keep shared vocabulary consistent with the project's domain documents.

Read the [orchestration skill](../loop-orchestrator/SKILL.md) and commission [the design reviewer](../loop-orchestrator/references/roles/review-design.md) to independently challenge the candidate design. The designer may be a worker, but the user's decisions remain authoritative. Findings feed another clarification/revision round; a material decision returns to the user. In unattended design work produce proposals and open questions; do not manufacture acceptance.

A reviewed design is not automatically user-accepted. Record consequential ADRs as proposed until the user accepts them. Completion criteria should include the necessary explicit decisions. Stop at a versioned design package with statuses clear. Do not trigger implementation, publish issues, or create PRs unless the task asks for those actions.
