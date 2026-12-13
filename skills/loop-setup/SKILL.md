---
name: loop-setup
description: Set up a repository, research topic, or course folder for agent-loop — local profile, executable gates, acceptance recipe, agentic-project assessment. Invoke explicitly.
disable-model-invocation: true
---

Configures one project. `LOOPCTL` is `scripts/loopctl.py` in the sibling `loop-orchestrator` skill; commands and file roles: [runtime](../loop-orchestrator/references/runtime.md).

1. **Scope.** Read the repo's instructions, scripts, tests, CI, and architecture. Settle with the user: canonical root (the Git root, or the plain folder), scope `work|university|personal`, visibility `local` (default, nothing committed) or `shared`. `init --scope S [--visibility shared] [--agentic]` only when no profile exists; otherwise edit the existing one.
   Done when: `.loop/profile.json` exists and `validate` passes.
2. **Describe.** Fill `profile.json` from what you found: context paths, tracker provider and `allowed_writes` (default none), delivery (`ready-pr`, or `branch` without a forge), review policy only where it differs from the user's defaults (`settings` shows them). Put domain explanations in `profile.md`, never settings.
   Done when: every path and command in the profile was read from the repo, not guessed.
3. **Gates.** Add checks for the existing unit and integration suites (argv arrays, check-only formatters). Missing suites: describe the exact tests needed and ask; write tests only when the task authorizes changing the repo, as a reviewable branch. Inapplicable kinds get `required: false` with a reason; a profile with no checks also gets `no_gate_reason`.
   Done when: every required kind has a check, or the user has the precise list of missing tests.
4. **Recipe.** Write `test-recipe.md` from its template: start, ready signal, one flow per kind of criterion, every resource with cleanup and `verify_absent` ([resources](../loop-orchestrator/references/resources.md)). Run `baseline` and walk the recipe on the base branch.
   For launched evaluators, add the profile's `evaluation` section ([workers](../loop-orchestrator/references/workers.md)): the install command and untracked config a fresh checkout needs, and the commands the recipe uses to start and probe the system.
   Done when: the recipe's status line says what was verified and what was not, and evaluators either run the gates in a prepared scratch worktree or are known to run as native subagents.
5. **Agentic products.** Only when prompts, tools, or model behavior are part of the product: read [agentic projects](references/agentic-projects.md), assess eve, and add a required `agent_eval` gate.
   Done when: applicability, rationale, harness, and missing credentials are recorded.
6. **Hand off.** Tell the user which loops now apply, the start command for each, and which files stay local.
   Done when: the user has that summary and the setup gaps, if any.

Research and course folders get source scope, evidence standards, output defaults, and progress notes in `profile.md` instead of software gates (`gate_policy` all `required: false`, `no_gate_reason` set). Each project's knowledge stays in its own folder.
