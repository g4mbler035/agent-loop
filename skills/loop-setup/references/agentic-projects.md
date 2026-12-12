# Agentic projects and eve

An agentic project implements an agent/LLM application: prompts, tools, agent state, model calls, or autonomous behavior are part of the product. The loop package itself and ordinary projects edited by an agent do not automatically qualify.

Inspect the existing runtime and deployment architecture before choosing anything. Record `agentic.enabled`, the runtime, and `agentic.eve.status` as `not_applicable`, `existing`, `candidate`, `selected`, or `declined`, with rationale. Use the project's ADR process for consequential runtime choices.

eve is a runtime/framework for durable backend agents, not a universal code-evaluation engine. Consider it when persistent sessions, tool execution, human input, recovery across restarts, or multiple channels are actual product requirements. Keep an existing suitable runtime. A simple stateless model call or a scheduler invoking a skill may not need eve. Avoid introducing a second orchestration owner.

For an existing eve project, discover its version and documented test/runtime commands, then exercise them. For a selected new eve integration, use current official setup documentation, scaffold only what the project needs, and prove a small behavior end to end before claiming it works. Store prerequisites and missing credentials as setup blockers, not fake checks. Major migration/deployment choices need a concrete recommendation and the user's decision when not already authorized. No framework dependencies are installed by agent-loop itself.

An agentic project requires an `agent_eval` gate in addition to software unit/integration checks. Reuse its eval harness if present. Otherwise define a small representative dataset with expected observable behavior: ordinary tasks, edge cases, tool selection/results, refusal or escalation boundaries relevant to the product, and regression cases. Use deterministic checks where feasible and a calibrated independent rubric where interpretation is necessary. Keep evaluator criteria independent of the implementation under evaluation. Track dataset/version, model/configuration, cost/time if available, and per-case outcomes; do not accept a favorable average that hides a critical failure.

Use offline/fake model fixtures for plumbing where useful, but do not label them live agent-behavior validation. Live evaluations may need separately configured credentials or spend limits. Record `not_checked` if they cannot run. Eve does not supply the project's success criteria automatically.

Official starting points (verify current interfaces when setting up a project):
- https://eve.dev/
- https://github.com/vercel/eve
- https://github.com/vercel/eve/blob/main/docs/concepts/execution-model-and-durability.mdx
- https://www.promptfoo.dev/docs/guides/evaluate-coding-agents/
- https://inspect.aisi.org.uk/scoring.html
