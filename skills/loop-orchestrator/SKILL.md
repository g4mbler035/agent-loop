---
name: loop-orchestrator
description: Coordinate explicitly requested agent loops using independent workers, evidence, bounded review rounds, and project-local state. Used by the loop entrypoint skills.
disable-model-invocation: true
---

Coordinate an explicitly requested loop. Delegate authorship and independent evaluation; maintain the task, evidence, decisions, and stopping conditions. Read [runtime](references/runtime.md) for executable state rules. Load only the roles needed by the selected entry skill.

1. **Prepare.** Read the canonical project profile and task. Use [task intake](references/tasks.md) for issues, Linear tasks, or multiple repos. Ask together about consequential unresolved choices: data/contracts, migrations, external writes, architecture, dependencies, and delivery. Existing authorization counts. Record user decisions and reversible agent assumptions with `decision`. In unattended mode, follow declared defaults; block consequential ambiguity. Done when the brief and identifiable acceptance criteria are complete enough to start, with consequential decisions resolved.
2. **Build a candidate.** Start the run and delegate the author using actual host sessions, accepted decisions, and previous findings. Register the host receipt. Keep one writer per workspace. Done when the committed code or artifact bundle is ready to freeze with `round`.
3. **Evaluate.** Run applicable gates. For code, commission a separate acceptance checker. Commission a fresh reviewer with [review discipline](references/review.md) and the mode's role file. Pass task, candidate, source evidence, and prior findings; exclude the author's private reasoning. Done when required reports are submitted, or missing evidence has a specific documented blocker.
4. **Respond.** Run `finish` and inspect `completion`. For `awaiting_evidence`, obtain missing evidence in this round; if an essential worker/tool is unavailable, record `block --reason` and report what is needed to resume. For `needs_work`, send a combined revision packet to the author and repeat from the candidate step. Resolve reviewer questions with observations, stronger sources, narrower claims, or corrections. Done when accepted, blocked, explicitly paused, or the review budget is exhausted.
5. **Deliver.** Use the entry skill's delivery format. Preserve partial results with their unresolved findings when stopped. Record accepted delivery only through `deliver`. Done when the destination is verified, or a concrete delivery blocker is reported.

Use [worker adapters](references/workers.md) for native, Codex, Claude, or T3 sessions. Worker receipts and independent judgment are process evidence, not an identity security system. If separate workers are unavailable, report that limitation instead of manufacturing approval. A question during a run does not cancel it; an explicit pause requires stopping active workers through the host as well as saving state.
