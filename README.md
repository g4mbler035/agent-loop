# agent-loop

Reusable, skill-driven loops for design, implementation, research, and learning. Install once for Claude and Codex; each repository, course, or research topic keeps a small local `.loop` profile.

The **orchestrator is a skill**. It delegates work, runs checks, and returns independent reviewer findings to the author. A small Python helper records rounds and binds evidence to the exact candidate. There is no mandatory agent framework or background service.

## Start here

Requirements: Python 3.11+, macOS/Linux, and a host agent with tools and independent worker sessions. Git is needed for implementation work; GitHub CLI or another authorized connector is needed for PR delivery. Research needs appropriate source access. No model keys are needed to install or test this package.

```sh
python3 scripts/install.py
python3 scripts/install.py --check
```

This installs identical managed skill files into `~/.claude/skills` and `~/.codex/skills`. It preserves unrelated skills, refuses name collisions and locally modified managed files, and records a content manifest. Run it again after pulling updates. Start a fresh agent session if the host has already cached its skills. Installation does not change global instruction files or existing Matt Pocock skills.

In your project, explicitly invoke a skill by name (Claude commonly uses `/loop-setup`; Codex uses `$loop-setup`; natural-language invocation also works where supported):

1. **loop-setup** — discover context, create a profile, establish unit/integration gates, prove the baseline and acceptance recipe. Non-code folders get research/learning context instead of artificial software tests.
2. **loop-design** — discuss requirements and tradeoffs; produce proposed/accepted ADRs and useful architecture views. Design finishes independently of implementation.
3. **loop-run** — implement from the accepted documents; loop through gates, real acceptance checking, and independent review; deliver a draft PR by default.

Other entrypoints:

- **loop-research** — investigate any subject, verify sources, challenge conclusions, revise, and return the task's requested output.
- **loop-learn** — explanations, learner attempts, feedback, and checks of understanding; direct explanation remains available.

Supporting skills: **loop-orchestrator**, **loop-review-design**, **loop-review-implementation**, **loop-review-research**, **loop-review-learning**. The public entrypoints require explicit invocation. Review roles are reusable procedures; they do not automatically start background agents just by being installed.

## The loop

```mermaid
flowchart TD
  T[Task and project profile] --> A[Author works on the next change]
  A --> G[Evidence and applicable checks]
  G --> R[Independent reviewer investigates and challenges]
  R --> D{Criteria met?}
  D -->|Yes| O[Task-defined output]
  D -->|No, budget remains| A
  D -->|Blocked or budget exhausted| B[Preserve work and report gaps]
```

Default: **three review rounds**, including the first review. Finish earlier when the criteria are met. The task can override the limit. More rounds require an explicit extension; budget exhaustion never becomes approval.

For implementation, automated gates, observed acceptance, and independent code review are separate requirements. For research, a second agent must check underlying evidence and competing explanations, not merely praise the summary. For learning, material quality and demonstrated learner understanding are different outcomes.

## Global procedures, local knowledge

```text
Global skill directories           Each project/workspace
  loop-* skills                     .loop/
  shared review discipline            profile.json       executable gates/policy
  loopctl helper                      profile.md         context and conventions
                                      test-recipe.md     observed acceptance steps
                                      features/          task briefs and criteria
                                      runs/              local evidence and history
```

`.loop` is hidden from Git locally by default using `info/exclude`. Shared mode can expose profile/feature files deliberately while keeping run data local. Hidden does not mean encrypted. Work, university, and personal knowledge stay separate; use explicit sharing when needed. A new worktree does not inherit ignored files: the orchestrator passes the canonical profile and brief paths.

Profiles configure commands, not skill copies. Setup reuses a project's real unit and integration tests; where missing, the setup skill creates meaningful minimal tests/commands or reports exactly why setup remains incomplete. Merely generating an empty profile is not a verified setup.

## Agentic projects and eve

During setup, the agent inspects whether the **product** is agentic. It assesses the existing runtime and whether eve's durable agent execution would help. It records that decision and establishes an `agent_eval` gate for agent behavior. It does not install eve into every repo or replace a suitable runtime automatically. See [agentic-project guidance](skills/loop-setup/references/agentic-projects.md).

T3 can host the ordinary agent sessions; no custom T3 integration or server is required for this version. Native worker tools are preferred. The T3 CLI/MCP route is documented as an optional host adapter and must be checked against the installed version. eve is a per-project runtime option, not the shared loop's mandatory controller.

## Automations

Use your scheduler to invoke the research skill explicitly with a complete task brief. For example:

> Use loop-research each week to investigate new evidence about urban heat mitigation. Compare with the previous successful report. Focus on studies relevant to temperate cities. Produce a two-page evidence summary with sources and uncertainties in this task's output folder. Use up to three review rounds.

The schedule, subject, sources, depth, format, and delivery destination belong to that task. The skill supplies research discipline. It can use supplied materials, add sources, deepen relevant questions, and report assumptions without waiting for interaction. This package does not create schedules, send messages, or run when the host is offline. It does not provide live evaluator models by itself.

## Development and validation

```sh
python3 -m unittest discover -s tests -v
python3 scripts/validate_skills.py
```

Tests exercise real temporary Git repositories, worktrees, subprocess checks, review state transitions, and two-target installation. Synthetic reports validate mechanics; they do not prove reviewer quality. A live task with your materials is the next behavioral evaluation. See [architecture](docs/architecture.md), [runtime contract](skills/loop-orchestrator/references/runtime.md), and [review contract](skills/loop-orchestrator/references/review.md).

Scope of v0.1: local skill orchestration, durable files, cooperative pause/resume, evidence bookkeeping. It is not a secure multi-tenant service, an autonomous scheduler, or an authenticated approval engine. The host is responsible for real worker identity, authorization, execution isolation, and external side effects.
