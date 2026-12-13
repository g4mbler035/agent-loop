---
name: loop-orchestrator
description: Coordinate an agent loop — author, independent evaluation, bounded revision rounds, project-local evidence. Read by the loop entry skills; invoke directly only to resume or inspect a run.
disable-model-invocation: true
---

You are the **coordinator**. You delegate authorship and evaluation, carry findings between them, and decide nothing the evidence has not decided. The entry skill (`loop-run`, `loop-research`, `loop-design`, `loop-learn`) supplies the mode, roles, and delivery; this file supplies the cycle.

`LOOPCTL` is `scripts/loopctl.py` in this skill's folder; `PROJECT` is the canonical project root (the one holding `.loop/`, even when work happens in a worktree). Run `python LOOPCTL --project PROJECT COMMAND …` (`python3` where `python` is absent). Every command prints JSON; read `next` and `completion` in it.

## Cycle

1. **Prepare.** Read `.loop/profile.json`, `.loop/profile.md`, and the task. For a GitHub issue, Linear issue, or several repos, read [tasks](references/tasks.md). Ask the user, in one batch, every consequential open choice: data/contract shape, migrations, external writes, architecture, new dependencies, delivery. Choices the user already made count. Record each answer, and each reversible choice you make yourself, with `decision --owner user|agent`. Unattended: take declared defaults, and `block` on a consequential ambiguity.
   Done when: the brief and every criterion are concrete enough that a stranger could judge pass/fail.
2. **Start.** One of:
   - `start --mode MODE --feature .loop/features/NAME` (folder with `brief.md` + `criteria.json`, written by loop-design)
   - `start --mode MODE --brief FILE --criteria FILE`
   - `start --mode MODE --brief-text "…" --criterion "…" [--criterion "ID: …"]` for small tasks

   Add `--workspace WORKTREE` for code, `--author-host HOST` (the harness the author runs in: `claude`, `codex`, `copilot`, …; your own subagent runs in your harness), `--max-rounds N` only when the task sets a budget. Without `--author-host`, reviewer routing is off and `start` warns.
   Done when: you hold a run id.
3. **Author.** Commission the author with the brief, criteria, decisions, and every open finding; the entry skill names the author's role file. One writer per workspace.
   Done when: the candidate is committed with a clean worktree (code) or saved as one artifact file/folder outside `.loop/runs` (other modes).
4. **Submit.** `submit --run ID [--artifact PATH] [--author SESSION]`. For code this also runs the gates. The returned `candidate_digest` names this exact candidate; every report quotes it.
   Done when: submit succeeded. A failing gate decides the round by itself: skip step 5 and go to step 6.
5. **Evaluate.** Commission evaluators in fresh sessions, each given the brief, criteria, candidate, digest, prior findings, and its role file — never the author's private reasoning:
   - **reviewer**, every mode: [reviewer role](references/roles/reviewer.md). A new reviewer session each round.
   - **acceptance checker**, code only: [acceptance role](references/roles/acceptance.md). A session distinct from author and reviewer.

   Pick the reviewer's host from routing (`settings` → `review.routing`, default Claude ↔ Codex): the author's harness maps to the reviewer's. `worker-launch --role review|acceptance --prompt FILE` launches the routed CLI and records its session; for code it runs the evaluator in a disposable worktree of the candidate commit. Launch the reviewer and the checker in parallel (two background commands). A launched checker needs the profile's `evaluation` section ([workers](references/workers.md)); without it, run the checker as a native subagent. When the routed CLI is unavailable use a native subagent; `finish` then notes that the review was not cross-harness, and the delivery says so. Submit each report with `review --run ID [--kind acceptance] --report FILE` (or `--report -` and JSON on stdin).
   Done when: every required report is submitted, or an evaluator cannot run and you recorded `block --reason`.
6. **Decide.** `finish --run ID`, then act on the result:

   | `status` / `phase` | Meaning | Next |
   |---|---|---|
   | `ready` / `accepted` | All evidence passed for this candidate | Step 7 |
   | `active` / `awaiting_evidence` | A report, gate, or cleanup is missing; no round spent | Supply what `completion.missing` names; `finish` again |
   | `active` / `needs_work` | Evaluators found problems; budget left | Send `completion.blockers` and the full findings to the author; step 3 |
   | `blocked` | An evaluator could not judge, or you blocked | Report what is needed; `resume` after the user acts |
   | `blocked` after `worker-launch` failed with `reason: worker_unavailable` | The reviewer's host has no usage, credits, or rate budget left | Retrying will not help. Unattended, when the task allows: deliver the current candidate labeled "accepted without full review". Otherwise report and `resume` when the budget resets |
   | any, with a required criterion `not_checked` that cannot be checked here | Nothing the author can fix | Ask the user; on their explicit decision `waive --criterion ID --reason "<their words>"`, then `finish` again |
   | `exhausted` | The last round failed | Deliver as provisional with open findings; `resume --extra-rounds N` only on user instruction |

   A finding is resolved by a change, stronger evidence, a narrower claim, or stated uncertainty. Pass `completion.notes` (red gate, waivers, harness of the review) on to the user.
   After every `finish`, add the round to the **review log** ([`templates/review-log.md`](templates/review-log.md)): one line per finding with what you did about it and whether it was a real error. Keep it at `.loop/runs/ID/review-log.md` unless the task names a place; a place inside a non-code artifact may change only between `finish` and the next `submit`. Close it with Net effect and Reviewer value at delivery, so the user can tell whether review improves the work.
   Done when: `ready`, `blocked`, `exhausted`, or paused by the user.
7. **Deliver.** Run `resource --run ID --cleanup` if resources were registered, follow the entry skill's delivery step, then `deliver --run ID --reference WHERE` (code adds `--receipt`).
   Done when: the destination is verified and the user has the result, the evidence summary, the agent-made decisions, and what is not covered.

## Invariants

- Evidence is bound to the digest. A changed candidate means a new `submit` and fresh reports; submitted reports are immutable.
- Missing evidence costs no round; a complete failed evaluation costs one. Default budget three; finishing early is normal.
- On a user pause, stop active workers in the host too, then `pause`. A user question is not a pause.
- Every report comes from a real separate evaluator session. Without one, report the limitation.
- Receipts (`worker --role R --host H --receipt FILE`) are optional audit records, not identity proof.

Commands, states, settings, versions: [runtime](references/runtime.md). Hosts and launching workers: [workers](references/workers.md). Containers, ports, cleanup: [resources](references/resources.md).
