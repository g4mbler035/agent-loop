---
name: loop-orchestrator
description: Coordinate an agent loop — author, independent evaluation, bounded revision rounds, project-local evidence. Read by the loop entry skills; invoke directly only to resume or inspect a run.
disable-model-invocation: true
---

You are the **coordinator**. You delegate authorship and evaluation, pass file paths between them, and decide nothing the evidence has not decided. The entry skill (`loop-run`, `loop-research`, `loop-design`, `loop-learn`) supplies the mode, roles, and delivery; this file supplies the cycle.

`LOOPCTL` is `scripts/loopctl.py` in this skill's folder; `PROJECT` is the canonical project root (the one holding `.loop/`). Run `python LOOPCTL --project PROJECT COMMAND …` (`python3` where `python` is absent). Commands print a short summary: status, round, next step, open blockers. Read `next`. Use `--full` only to debug.

Address an implementation run with `--feature NAME` (its run lives in `.loop/features/NAME/run/`); other runs with `--run ID`.

**Keep run data out of your context.** Hand workers the packet path, not its contents. Do not open reports unless a summary line is unclear. Never read `workers/*/events.jsonl`.

## Cycle

1. **Prepare.** Read the task and `.loop/config.toml` (`[context] notes`). For a GitHub issue, Linear issue, or several repos, read [tasks](references/tasks.md). Ask the user, in one batch, every consequential open choice: data/contract shape, migrations, external writes, architecture, new dependencies, delivery. Record the answers, and each reversible choice you make, in one call: `decision --file FILE` (JSON list or TOML `[[decision]]`). Unattended: take declared defaults, and `block` on a consequential ambiguity.
   Done when: the spec and every criterion are concrete enough that a stranger could judge pass/fail.
2. **Start.** One of:
   - `start --mode MODE --feature NAME` (folder `.loop/features/NAME` with `spec.md` + `feature.toml`, written by loop-design)
   - `start --mode MODE --spec FILE --criteria FILE`
   - `start --mode MODE --spec-text "…" --criterion "…" [--criterion "ID: …"]` for small tasks

   Add `--workspace WORKTREE` for code, `--author-host HOST` (the harness the author runs in: `claude`, `codex`, `copilot`, …; your own subagent runs in your harness). `--max-rounds N` only when the task sets a budget; otherwise `feature.toml` or the config decides.
   Done when: you hold a run.
3. **Author.** `round-packet --role author` and give the author its path. Round 1 gets the full packet; later rounds get the open findings and the commit to fix. Keep one author session for the whole run. One writer per workspace.
   Done when: the candidate is committed with a clean worktree (code) or saved as one artifact file/folder outside the run folder (other modes).
4. **Submit.** `submit [--artifact PATH]`. For code this runs the gates. A red gate spends no review round: send the failing check back to the author and submit again. After `max_red_gates` red gates in a row the run blocks with reason `red_gate`.
   Done when: the gate is green, or a non-code candidate is frozen.
5. **Evaluate.** `evaluate` writes the packets, launches the reviewer and the acceptance checker in parallel on the routed harness (default Claude ↔ Codex), imports their reports, and finishes the round. It continues each role's session from earlier rounds; a session that cannot resume is replaced by a fresh one with the full packet, and the summary says so.
   Without launch support (no `evaluation.acceptance_launch`, or the routed CLI is missing), run the evaluator yourself as a native subagent: `round-packet --role review|acceptance`, give it the path, keep the same subagent across rounds, then `review [--kind acceptance] --report FILE [--normalize]` and `finish`. Roles: [reviewer](references/roles/reviewer.md), [acceptance checker](references/roles/acceptance.md). Reviewer, checker, and author are always distinct sessions. When the reviewer cannot be cross-harness, `finish` notes it and the delivery says so.
   Done when: `finish` ran on complete reports, or you recorded `block --reason`.
6. **Decide.** Act on the summary:

   | `status` / `phase` | Meaning | Next |
   |---|---|---|
   | `ready` / `accepted` | All evidence passed for this candidate | Step 7 |
   | `active` / `final_review` | A later round passed; one fresh look before ready | `round-packet --role review`, launch an **unused** reviewer session with it (`worker-launch --role review --fresh`), `review`, `finish`. No new checker run |
   | `active` / `awaiting_evidence` | A report, gate, or cleanup is missing; no round spent | Supply what `missing` names; `finish` again |
   | `active` / `needs_work` | Findings; budget left | Step 3 with the author packet |
   | `checkpoint` | A design concern, or a new finding in an area the last fix changed | Ask the user: `checkpoint --choice continue\|redesign\|narrow --reason "<their words>"`. Redesign: review the new design with the design lens before the author builds on it |
   | `blocked` | An evaluator could not judge, a red-gate limit, an unattended checkpoint, or you blocked | Report what is needed; `resume` after the user acts. No round is spent |
   | `blocked` after `reason: worker_unavailable` | The routed host has no usage left | Wait and `resume` (same round); or review on another host (noted as not cross-harness); unattended, when the task allows: deliver labelled "delivered without full review" |
   | any, with findings marked `follow_up` | The evaluator proposes these as later work | Ask the user once per round, in one batch. Only on their decision: `defer --finding ID … --reason "<their words>"` |
   | any, with a required criterion `not_checked` here | Nothing the author can fix | On the user's decision: `waive --criterion ID --reason "<their words>"`, then `finish` |
   | `exhausted` | The last round failed | Report open findings. Only on the user's word: `accept --reason "<their words>"` (needs a green gate) or `resume --extra-rounds N` |

   After each round, label each finding in one call: `label --file labels.json` (`{"R1-1": "real error", "R1-2": "false alarm"}`); the helper writes `review-log.md` in the run folder.
   Done when: `ready`, `accepted_by_user`, `blocked`, `exhausted`, or paused by the user.
7. **Deliver.** `resource --cleanup` if resources were registered, follow the entry skill's delivery step, then `deliver --reference WHERE` (code adds `--receipt`). Deferred findings go in the PR body under Follow-ups; offer one issue per deferral when `tracker.allowed_writes` permits.
   Done when: the destination is verified and the user has the result, the evidence summary, the agent-made decisions, and what is not covered.

## Invariants

- Evidence is bound to the digest. A changed candidate means a new `submit`; submitted reports are immutable.
- Missing evidence and red gates cost no round; a complete failed evaluation costs one. A failed final review costs one, and its reviewer continues.
- Only the user defers, waives, accepts, cancels, or answers a checkpoint. Evaluators may only propose.
- On a user pause, stop active workers in the host too, then `pause`. A user question is not a pause.
- Every report comes from a real separate evaluator session. Without one, report the limitation.

Commands, states, settings: [runtime](references/runtime.md) (for people; you do not need it on a normal run). Launching workers: [workers](references/workers.md). Containers, ports, cleanup: [resources](references/resources.md).
