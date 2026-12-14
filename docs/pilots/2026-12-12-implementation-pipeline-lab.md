# 2026-12-12 · implementation · pipeline-lab

Version 0.3.1. Builder: Claude Code subagent. Reviewer: Codex, launched. One
feature in a real repository, delivered as a ready PR.

## Outcome

Ready after 6 rounds. The reviewer raised 24 blocking findings. The coordinator
judged all of them real defects; the per-finding criteria, resolutions and
evidence stayed in the pipeline-lab project's local run folder and are not
reproduced here, so treat the count as the coordinator's assessment.

## Why it took six rounds

| Round | Why another round was needed | What 0.4 changes |
|---|---|---|
| 2–3 | Fixes patched a flawed design; new defects kept appearing in the same area | Design checkpoint (new finding in a file the last fix changed, or `design_concern`); design review before round 1 |
| 4–5 | Each fresh reviewer re-read the whole change and found unrelated issues | One reviewer session continues with a delta packet and a threshold rule; one fresh final review |
| 6 | The fixed budget forced a choice between more rounds and an undeliverable run | `max_rounds` per feature; `accept` with open findings; red gates spend no round |
| all | Coordinator toil: hand-built packets, malformed reports, decision bookkeeping, a usage limit on a native subagent, a ref from another tool failing the guard | `round-packet`, `evaluate`, `review --normalize`, `decision --file`, `block --reason worker_unavailable`, `evaluation.ignore_refs` |

## Limits

The round-by-round attribution comes from the coordinator's feedback after the
run, not from a per-finding review log (0.3.1 had just added it). Rerun a task
of the same shape on 0.4 and compare rounds used and where each defect was first
raised (design review, round 1, continued round, final review).
