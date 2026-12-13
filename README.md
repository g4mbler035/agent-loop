# agent-loop

Reusable skills for design, implementation, research, and learning. Install once for Claude and Codex; each repo, course, or research topic keeps a small local `.loop` profile.

The orchestrator is a skill. It delegates authorship, collects independent evidence, and returns findings to the author until accepted or the task's budget is exhausted. Default: up to three review rounds, including the first; stop earlier when the evidence is sufficient.

## Install and start

Requires Python 3.11+, macOS/Linux/Windows, and a host with tools and independent worker sessions. Code tasks also need Git and an authorized PR connector such as `gh`. Optional direct worker launch needs an authenticated Codex CLI. Installation and automated tests need no model keys.

```sh
python scripts/install.py
python scripts/install.py --check
```

Use `python3` if that is your Python command. The installer maintains identical managed files in `~/.claude/skills` and `~/.codex/skills`, preserving unrelated skills and instruction files. Start a fresh host session after updating cached skills.

Invoke explicitly in your project (Claude `/loop-setup`, Codex `$loop-setup`, or the host's supported explicit invocation):

| Skill | Outcome |
|---|---|
| `loop-setup` | Project profile, real gates and execution recipe, or specific setup gaps |
| `loop-design` | Requirements, tradeoffs, ADRs and useful architecture views |
| `loop-run` | Implementation evaluated through gates, observed acceptance, independent review, and a ready-for-review PR |
| `loop-research` | Evidence-checked research on any subject, in the task's requested format |
| `loop-learn` | Explanations, learner attempts, feedback, and checks of understanding |

The sixth skill, `loop-orchestrator`, coordinates these workflows and is also explicit-only. Builder/checker/reviewer contracts are supporting files, loaded only for the relevant role.

## How work loops

```mermaid
flowchart TD
  T[Task and project profile] --> A[Author creates candidate]
  A --> E[Gates and independent evaluation]
  E --> D{Evidence sufficient?}
  D -->|Accepted| O[Task output or ready PR]
  D -->|Findings and budget remains| A
  D -->|Missing evidence| E
  D -->|Blocked or exhausted| B[Preserve work and explain gaps]
```

For implementation, code review, runtime acceptance, and automated gates answer different questions. A pass requires all applicable evidence and cleanup at the same commit. Incomplete work remains draft; merging is the user's action. GitHub Issues, Linear tasks, and plain text share local task intake. Multi-repo tasks use a dependency plan and separate runs/PRs; same-repo stacked branches can use `gh-stack`.

## Global procedures, local knowledge

Global skills contain procedures, not private project facts. `.loop/profile.json` owns project settings and executable checks; `profile.md` contains domain explanations; `test-recipe.md` describes real acceptance execution. Briefs, decisions, receipts, evidence, and run history stay local by default through Git's `info/exclude`. Explicit sharing is available. Hidden files are not encrypted.

Setup reuses existing tests. Creating or changing application/test code requires that scope in the task; missing gates are reported precisely. Research/learning folders use domain evidence standards instead of artificial code tests. Work, university, and personal knowledge stay separate.

Agentic products get an assessment of eve's usefulness and a required agent-behavior evaluation gate. eve is not the universal code reviewer or mandatory loop controller. See [agentic setup](skills/loop-setup/references/agentic-projects.md).

A scheduler can explicitly invoke a skill with subject, sources, time window, depth, budget, and destination. For example: “Use loop-research weekly to investigate new evidence about urban heat mitigation; compare with this task's previous successful report and write a two-page sourced summary.” The package does not create schedules or choose delivery channels.

## Update, repair, remove

```sh
python scripts/install.py --plan
python scripts/install.py
python scripts/install.py --repair
python scripts/install.py --uninstall
```

Normal updates refuse edited/deleted managed files. `--plan` explains differences; `--repair` archives existing managed content before restoring the package. Backups are retained under each destination's `.agent-loop-backups/`. Uninstall removes only manifest-owned skills, with backups; edited files require `--repair`. Unmanaged collisions always stay untouched. Updating from v0.1 migrates the four reviewer skills into role references and removes their old managed copies.

## Development and evidence

```sh
python -m unittest discover -s tests -v
python scripts/validate_skills.py
```

CI covers Ubuntu, macOS, and Windows on Python 3.11 and 3.14. Tests exercise real temporary Git repos/worktrees, subprocess gates, concurrency, state transitions, task planning, and two-host installation. Synthetic review fixtures test bookkeeping, not reviewer accuracy. Live exercise outcomes are documented separately when performed.

Read [architecture](docs/architecture.md) for module boundaries and [runtime](skills/loop-orchestrator/references/runtime.md) for the authoritative protocol. v0.2 provides cooperative coordination, not secure attestation: imported session/PR receipts can be forged, and exit zero cannot prove test quality. The host remains responsible for authorization, truthful evidence, and actual independent workers. T3/Claude receipts are supported adapters; successful local helper tests do not imply every host/provider configuration has been exercised.
