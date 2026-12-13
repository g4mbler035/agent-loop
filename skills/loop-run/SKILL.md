---
name: loop-run
description: Implement a feature through a bounded build, gate, acceptance, and independent review loop using accepted project decisions, ending in a reviewable change or PR. Invoke explicitly.
disable-model-invocation: true
---

Read the [orchestration skill](../loop-orchestrator/SKILL.md) and run in implementation mode. Accepted ADRs and the feature brief are the handoff from design; no prior chat is required.

1. **Establish the candidate workspace.** Read the profile, test recipe, task, ADRs, and repository instructions. Resolve the intended base and fetch when authorized/available. Create an isolated branch/worktree while preserving existing work. For multiple repos or stacked branches, use [task intake and dependencies](../loop-orchestrator/references/tasks.md). Done when the base, branch, task boundaries, and dependencies are recorded.
2. **Commission the builder.** Give the author the [builder contract](../loop-orchestrator/references/roles/builder.md). Done when a clean candidate commit and concise change/decision notes exist.
3. **Evaluate and revise.** Apply the orchestration cycle with [acceptance checking](../loop-orchestrator/references/roles/acceptance.md) and [implementation review](../loop-orchestrator/references/roles/review-implementation.md). Done when gates, acceptance, independent review, and resource cleanup all satisfy `finish`, or the loop stops with explicit findings.
4. **Deliver the PR.** For an accepted candidate, create a ready-for-review PR, or call `gh pr ready` on its existing draft. Use `gh pr view --json url,state,isDraft,headRefOid` to verify the remote head matches the accepted commit, then supply that JSON to `deliver --pr-receipt`. A partial PR stays draft; preserve its URL in run notes without marking the run delivered. Check for an existing run/branch PR before creating one. Done when the verified URL and validation evidence are returned. Merging remains the user's action.

A reviewer liking the code cannot waive failing gates or unobserved acceptance criteria. Branch rebases and stack synchronization change commits and require fresh evaluation.
