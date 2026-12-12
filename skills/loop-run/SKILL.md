---
name: loop-run
description: Implement a feature through a bounded build, gate, acceptance, and independent review loop using accepted project decisions, ending in a reviewable change or PR. Invoke explicitly.
disable-model-invocation: true
---

Use `loop-orchestrator` in implementation mode. Read the project profile, test recipe, feature acceptance criteria, applicable ADRs, and repository instructions. Design and implementation are independent: start from accepted documents, not a required previous chat. Small tasks can have a brief directly from the request; unresolved consequential decisions need clarification.

Resolve the current base branch from project conventions and remote state. Fetch when online/authorized; if unavailable, state the base's freshness rather than claiming it is current. Preserve user work. Create a task branch/worktree from the intended base. One writer owns that worktree at a time. For a feature spanning repos, keep separate profiles, runs, branches, gates, and PRs, with explicit interface contracts/dependency order; do not combine private context automatically.

Delegate the builder. Its packet includes accepted requirements, applicable decisions, current state, and previous gate/acceptance/reviewer findings. The builder chooses small coherent changes, adds meaningful behavior/regression tests, and commits a clean candidate. It may alter its implementation plan within accepted decisions; ADR conflicts go back to the user as a concrete proposal.

Run gates yourself via the helper. Delegate an acceptance checker to execute the recipe and exercise **every acceptance criterion against the running behavior**, recording observations, resource setup/cleanup, and what could not be checked. Acceptance and `loop-review-implementation` are independent roles. The review examines the actual commit and surrounding code, not just a builder summary. Both return the shared report format. Red gates remain red even if a reviewer likes the diff.

Combine findings into one revision packet. Keep fixed criteria and run checks on each revised commit; never reuse an earlier approval. Stop once all mandatory checks/criteria pass with no blocking findings, or the round budget/blocker stops the run. Do not broaden scope simply to keep the loop busy.

For an authorized PR, check whether this run already has one, then create/update a draft PR by default. Describe behavior, linked requirements/ADRs, actual validation, and limitations. Use structured API arguments or `gh --body-file`, not interpolated multiline shell text. The user can request a ready PR after acceptance. Do not merge. If delivery is unavailable, retain the branch and accepted evidence and report the specific blocker; do not invent a PR URL.
