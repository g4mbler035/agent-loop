---
name: loop-design
description: Work with the user to clarify a feature or system, compare tradeoffs, and produce requirements, ADRs, architecture views, and implementation criteria. Invoke explicitly; implementation starts separately with loop-run.
disable-model-invocation: true
---

Design mode of the [orchestrator cycle](../loop-orchestrator/SKILL.md); read it first. The user's decisions are authoritative; you research facts yourself and bring the user only decisions.

1. **Ground.** Read the profile, `[context] notes`, existing architecture, ADRs, glossary, and the user's materials.
   Done when: you can state the current system boundary and which existing decisions constrain this one.
2. **Interview.** Ask in small rounds, grouping independent questions and holding back those that depend on open answers (the `grilling` skill, if installed, when the user asks for a grilling). For each decision: options, consequences, your recommendation. A request for explanation is not agreement. Scale the process to the change: a tiny change needs a few decisions, not a full architecture.
   Done when: every consequential decision is `accepted` by the user, or recorded as an open question.
3. **Write the bundle** in `.loop/features/NAME/` (or the task's location):
   - `spec.md` ([`templates/spec.md`](../loop-orchestrator/templates/spec.md)): goal, scope, non-goals, tasks with Where and Watch out, rollout, decisions table with owner and status, open questions.
   - `feature.toml` ([`templates/feature.toml`](../loop-orchestrator/templates/feature.toml)): implementation acceptance criteria, each observable, each traceable to a requirement, and `max_rounds` proposed by risk (a rename: 1–2; a migration: 4–5). This is what `loop-run --feature` starts from.
   - ADRs in the project's ADR folder and format, status `proposed` until the user accepts.
   - Architecture at the useful levels: context and container (deployables, data stores) first; components only where they clarify a decision.
   - Implementation outline: small steps tied to criteria.

   Done when: every requirement maps to a criterion and every decision to an ADR or the brief's table.
4. **Review.** `start --mode design --spec .loop/features/NAME/spec.md --criteria DESIGN_CRITERIA` (default design-quality criteria: [`templates/criteria-design.json`](../loop-orchestrator/templates/criteria-design.json), extended by the task), `submit --artifact .loop/features/NAME`, then the [reviewer](../loop-orchestrator/references/roles/reviewer.md) (design lens), `finish`. Findings that need a user decision go back to step 2; the rest you fix in step 3.
   Done when: `finish` returns `ready`, `blocked`, or `exhausted`.
5. **Hand off.** Tell the user which ADRs are accepted, which are proposed, the open questions, and the command to implement: `loop-run` with `--feature .loop/features/NAME`. Record `deliver --reference .loop/features/NAME`.
   Done when: the user has that summary. Implementation, issues, and PRs start only when a task asks for them.

Unattended design produces proposals and open questions; acceptance comes only from the user.
