# Pilots

Live runs with real worker sessions. Each record states what it exercised and
what it did not; automated tests cover bookkeeping only.

| Date | Version | Mode | Task | Outcome | Not exercised |
|---|---|---|---|---|---|
| 2026-12-12 | 0.3.1 | implementation | pipeline-lab feature, real repository, Codex reviewer of a Claude builder ([record](2026-12-12-implementation-pipeline-lab.md)) | Ready after 6 rounds; 24 real defects found by review | Checkpoint, continued sessions, follow-ups (added in 0.4 from this run) |
| 2026-12-12 | 0.2.0 | implementation | CSV deduplication CLI in a temporary repo | `ready` in round 1: 9 unit + 8 integration tests, 30 acceptance probes over 6 criteria, 12 review probes; native receipts; cleanup verified | Revision round, PR delivery, cross-harness review |

## Pending

- Implementation with a forced revision round and a delivered ready PR, reviewer on the other harness.
- Research on a real question with at least one review round that changes the report.
- Learning session with real learner attempts and a reviewer-proposed transfer problem.
- Design bundle handed to `loop-run --feature`.
- A live run on Windows.

Add one file per pilot (`YYYY-MM-DD-mode-topic.md`): task, criteria, rounds, findings and how each was resolved, evidence locations, limits.
