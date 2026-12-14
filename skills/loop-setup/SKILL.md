---
name: loop-setup
description: Set up a repository, research topic, or course folder for agent-loop — one TOML config with executable gates, acceptance recipe, and agentic-project assessment. Invoke explicitly.
disable-model-invocation: true
---

Configures one project. `LOOPCTL` is `scripts/loopctl.py` in the sibling `loop-orchestrator` skill; commands and file roles: [runtime](../loop-orchestrator/references/runtime.md).

1. **Scope.** Read the repo's instructions, scripts, tests, CI, and architecture. Settle with the user: canonical root (the Git root, or the plain folder), scope `work|university|personal`, visibility `local` (default, nothing committed) or `shared`. `init --scope S [--visibility shared] [--agentic]` only when no config exists; it detects `base_branch` from `origin/HEAD`. A 0.3 project (`profile.json`): run `convert` instead. Otherwise edit the existing config.
   Done when: `.loop/config.toml` exists and `validate` passes.
2. **Describe.** Fill `.loop/config.toml` from what you found: context paths, tracker provider and `allowed_writes` (default none), delivery (`ready-pr`, or `branch` without a forge), review policy only where it differs from the user's defaults (`settings` shows them). Put domain explanations in `[context] notes`, never settings. List in `context.instructions` only instruction files that exist. When none exist, offer the user a committed `AGENTS.md` written from what you learned, through a normal PR; record their answer with `decision`. Notes meant only for the loop stay in `[context] notes`: worktrees cannot see an untracked local file.
   Done when: every path and command in the config was read from the repo, not guessed.
3. **Gates.** Add checks for the existing unit and integration suites (argv arrays, check-only formatters). Missing suites: describe the exact tests needed and ask; write tests only when the task authorizes changing the repo, as a reviewable branch. Inapplicable kinds get `required = false` with a reason; a config with no checks also gets `no_gate_reason`. A check for tests the run will write gets `created_by_run = true` (pending at baseline). A lint check may set `changed_only = true` with `{files}` in argv.
   Done when: every required kind has a check, or the user has the precise list of missing tests.
4. **Recipe.** Write `[recipe]` from its template: start, ready signal, one flow per kind of criterion, every resource with cleanup and `verify_absent` ([resources](../loop-orchestrator/references/resources.md)). Run `baseline` and walk the recipe on the base branch.
   For launched evaluators, add the config's `[evaluation]` section ([workers](../loop-orchestrator/references/workers.md)): the install command and untracked config a fresh checkout needs, and the commands the recipe uses to start and probe the system.
   Done when: the recipe's status line says what was verified and what was not, and evaluators either run the gates in a prepared scratch worktree or are known to run as native subagents.
5. **Agentic products.** Only when prompts, tools, or model behavior are part of the product: read [agentic projects](references/agentic-projects.md), assess eve, and add a required `agent_eval` gate.
   Done when: applicability, rationale, harness, and missing credentials are recorded.
6. **Hand off.** Tell the user which loops now apply, the start command for each, and which files stay local (local mode: all of `.loop/`, including `worktrees/`).
   Done when: the user has that summary and the setup gaps, if any.

Research and course folders get source scope, evidence standards, output defaults, and progress notes in `[context] notes` instead of software gates (`gate_policy` all `required: false`, `no_gate_reason` set). Each project's knowledge stays in its own folder.
