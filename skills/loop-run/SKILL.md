---
name: loop-run
description: Implement a feature through build, gates, observed acceptance, and independent code review in bounded rounds, ending in a ready-for-review PR. Invoke explicitly.
disable-model-invocation: true
---

Implementation mode of the [orchestrator cycle](../loop-orchestrator/SKILL.md); read it first. The handoff from design is `.loop/features/NAME/` (`spec.md`, `feature.toml`, accepted ADRs); no earlier chat is needed. For a small change, `--spec-text` and `--criterion` replace the folder.

1. **Workspace.** Read the task, applicable ADRs, and repo instructions. If step 1 of the cycle found consequential choices that no reviewed design covers, run the design lens once on the spec before building ([reviewer](../loop-orchestrator/references/roles/reviewer.md), design: Tasks, Rollout, Facts). Then `worktree --feature NAME`: it fetches and creates `.loop/worktrees/NAME` on a new branch from `origin/<base_branch>`. Issues, Linear, stacks, or several repos: [tasks](../loop-orchestrator/references/tasks.md).
   Done when: the worktree path, branch, and base commit are known and dependencies are installed.
2. **Start.** `start --mode implementation --feature NAME --workspace .loop/worktrees/NAME --author-host HOST`, where HOST is the harness the builder runs in (a subagent of Claude Code is `claude`). Run `sweep` first to clean up merged features.
   Done when: the run exists in `.loop/features/NAME/run/`. A refusal naming missing gates means `loop-setup` is unfinished: report it.
3. **Build.** Commission the builder with the [builder role](../loop-orchestrator/references/roles/builder.md) and the author packet.
   Done when: a commit exists and the worktree is clean.
4. **Evaluate.** `submit`, then `evaluate` (or native evaluators, as the cycle says). Loop to step 3 on `needs_work`; handle `final_review`, `checkpoint`, and follow-ups as the orchestrator's table says.
   Done when: `ready`, `accepted_by_user`, `blocked`, or `exhausted`.
5. **Deliver.** If a PR for this branch exists, reuse it.
   - `ready`: push the branch and open the PR ready for review (`gh pr create` without `--draft`), body from [`templates/pr-body.md`](../loop-orchestrator/templates/pr-body.md). Then `gh pr view N --json url,state,isDraft,headRefOid > pr.json` and `deliver --feature NAME --reference URL --receipt pr.json`. Other forges: write `{url, open, draft, head_commit}` yourself. `delivery.implementation = "branch"` projects: `deliver --reference BRANCH`.
   - `accepted_by_user`: the same, draft or ready as the user chose; the PR body's first line says it was accepted with open findings and lists them.
   - `blocked` / `exhausted`: report the open findings and ask the user: accept, extra rounds, a draft PR, or `cancel`.
   Done when: the PR URL, gate results, acceptance and review outcome, rounds used, deferred follow-ups, and agent decisions are with the user. Merging is the user's; the next `sweep` removes the worktree and branches once the PR is merged.

**Cancel** (only on the user's word): `cancel --feature NAME --reason "<their words>"` deletes the worktree, the run, and the local branch, and keeps `spec.md` and `feature.toml`. A pushed branch needs the user's yes for `--delete-remote`, or `--keep-remote`.

Passing review never outweighs a failing gate or an unobserved criterion; only the user can waive a criterion that no evaluator could check here (`waive`); list waivers in the PR body. A rebase or stack sync changes the commit: `submit` again.
