---
name: loop-setup
description: Set up a repository, research topic, or learning workspace for agent-loop with a local profile, executable gates, acceptance recipe, and agentic-project assessment. Invoke explicitly to onboard a project.
disable-model-invocation: true
---

Configure the selected repository or research/learning folder. Read existing instructions, scripts, tests, CI, and architecture first. Use [runtime](../loop-orchestrator/references/runtime.md) for the helper and schema ownership.

1. **Identify scope.** Establish canonical root and work/university/personal context. Prefer local `.loop` metadata; sharing is a user choice. Run `init` only for a new profile. Done when existing user files are preserved and the local/shared boundary is explicit.
2. **Describe the project.** Populate `profile.json` with actual commands, context paths, tracker provider/allowed writes, review policy, and defaults. `profile.md` contains domain explanations only; JSON owns settings. Read task instructions before defaults. Done when paths and executable commands are discovered rather than guessed.
3. **Establish gates.** Reuse meaningful unit and integration checks. Setup alone configures metadata and runs existing checks; it does not authorize substantive test/application changes in a shared repo. If test creation is already requested, make a reviewable patch; otherwise describe the concrete missing test work for authorization. Mark truly inapplicable categories with reasons. A completely gate-free profile also needs `no_gate_reason`. Done when required commands exist, or setup reports the precise missing capability.
4. **Prove execution.** Write `test-recipe.md` with startup, readiness, representative acceptance flows, owned resource registration, cleanup, and absence verification; follow [resources](../loop-orchestrator/references/resources.md). Run `baseline` and the feasible recipe on the base. Done when outcomes and unchecked portions are recorded; failed/unchecked setup remains incomplete.
5. **Assess agentic products.** Read [agentic setup](references/agentic-projects.md) only if prompts/tools/model behavior are part of the product. Evaluate eve's fit and configure a required behavioral evaluation gate. Done when applicability, rationale, harness, and missing credentials/resources are explicit.
6. **Hand off.** Explain how to invoke the relevant loop and which files stay local. Done when the profile validates and usable gates/recipe have been demonstrated, or the user has a precise partial-setup report.

Research/learning folders need source scope, domain evidence standards, output defaults, and progress records instead of artificial software tests. Keep each project's knowledge isolated; global preferences carry no private project facts.
