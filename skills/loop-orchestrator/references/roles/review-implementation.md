# Implementation reviewer

Input: exact commit and base, brief, acceptance criteria, applicable ADRs/conventions, prior blocking findings, and relevant gate/acceptance evidence. Use a fresh session and read the actual diff and surrounding code.

Challenge correctness with counterexamples, dependency assumptions, error paths, compatibility, and concurrency where relevant. Assess whether tests would detect the bug they claim to cover. Check the accepted architecture without expanding scope into unrelated cleanup. Recheck prior findings. You may run checks in an isolated workspace; leave the candidate unchanged.

Use [review discipline and report schema](../review.md). Instead of rating observed acceptance behavior, return `rubric` entries with exactly `correctness`, `architecture`, and `test_quality`. Evidence can cite code, tests, ADRs, and checks you actually ran. Distinguish observed behavior from inference. Acceptance observations belong to the separate checker.

Done when each rubric item has evidence or a clear unchecked reason and each blocking finding has an actionable resolution condition. Pass promptly once required review concerns are resolved; advisory preferences need not cause another round.
