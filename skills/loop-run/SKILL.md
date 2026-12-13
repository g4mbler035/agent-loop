---
name: loop-run
description: Implement a feature through build, gates, observed acceptance, and independent code review in bounded rounds, ending in a ready-for-review PR. Invoke explicitly.
disable-model-invocation: true
---

Implementation mode of the [orchestrator cycle](../loop-orchestrator/SKILL.md); read it first. The handoff from design is `.loop/features/NAME/` (`brief.md`, `criteria.json`, accepted ADRs); no earlier chat is needed. For a small change, `--brief-text` and `--criterion` replace the folder.

1. **Workspace.** Read the profile, `test-recipe.md`, the task, applicable ADRs, and repo instructions. Fetch the base branch if permitted. Create a worktree on a new branch, leaving existing work untouched. Issues, Linear, stacks, or several repos: [tasks](../loop-orchestrator/references/tasks.md).
   Done when: base commit, branch, worktree path, and dependencies are known.
2. **Start.** `start --mode implementation --feature .loop/features/NAME --workspace WORKTREE --author-host HOST`, where HOST is the harness the builder runs in (a subagent of Claude Code is `claude`).
   Done when: a run id exists. A refusal naming missing gates means `loop-setup` is unfinished: report it.
3. **Build.** Commission the builder with the [builder role](../loop-orchestrator/references/roles/builder.md).
   Done when: a commit exists and the worktree is clean.
4. **Evaluate.** `submit`, then the [acceptance checker](../loop-orchestrator/references/roles/acceptance.md) and the [reviewer](../loop-orchestrator/references/roles/reviewer.md) (implementation lens) in separate sessions, then `finish`. Loop to step 3 on `needs_work` as the orchestrator's table says.
   Done when: `finish` returns `ready`, `blocked`, or `exhausted`.
5. **Deliver.** If a PR for this branch exists, reuse it.
   - `ready`: push the branch and open the PR ready for review (`gh pr create` without `--draft`, or `gh pr ready N`), body from [`templates/pr-body.md`](../loop-orchestrator/templates/pr-body.md). Then `gh pr view N --json url,state,isDraft,headRefOid > pr.json` and `deliver --run ID --reference URL --receipt pr.json`. Other forges: write `{url, open, draft, head_commit}` yourself from the forge's response. `delivery.implementation: branch` projects: `deliver --reference BRANCH`.
   - `blocked` / `exhausted`: report the open findings and ask the user whether to push a **draft** PR with them; unattended, push one only if the task authorizes it. Leave the run undelivered.
   Done when: the PR URL, gate results, acceptance and review outcome, rounds used, and agent decisions are with the user. Merging is the user's.

Passing review never outweighs a failing gate or an unobserved criterion; only the user can waive a criterion that no evaluator could check here (`waive`); list waivers in the PR body. A rebase or stack sync changes the commit: `submit` again.
