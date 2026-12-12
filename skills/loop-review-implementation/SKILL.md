---
name: loop-review-implementation
description: Independently review an exact implementation commit for behavior, regressions, meaningful tests, and compliance with requirements and ADRs.
---

Apply [shared reviewer discipline](../loop-orchestrator/references/review.md). Start from the actual candidate commit, originating task, criteria, and applicable project rules. Inspect surrounding code and relevant callers, not just changed lines. Keep the candidate read-only; use a separate checkout or non-mutating commands for investigation.

Check observable behavior, failure paths, concurrency/state concerns where relevant, architecture/ADR consistency, and regression exposure. Inspect whether tests would detect meaningful wrong behavior rather than merely asserting implementation details or using mocks that bypass the issue. Passing tests do not prove the suite is sufficient. Distinguish pre-existing problems from changes caused by the candidate.

Ask focused adversarial questions grounded in a reachable scenario. Cite file/line or check evidence, explain impact, and specify what would resolve each finding. Avoid style churn already covered by project conventions and speculative problems with no credible path. Do not approve a different commit from the one actually inspected. Gate and acceptance failures cannot be overruled by this review.
