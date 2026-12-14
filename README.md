# agent-loop

Skills for loops that check their own work: design, implementation, research, and learning. An author produces a candidate; independent evaluators (gates, an acceptance checker, a reviewer in its own session, by default on the other harness) judge it against fixed criteria; findings go back to the author for up to three rounds. Install once for Claude Code and Codex; each repo, course, or research topic keeps a small local `.loop/config.toml`.

![How agent-loop works: you hand over work, five skills on your machine run it through a shared checking cycle, each project keeps a small .loop folder, and you get a pull request, report or notes to review](docs/diagrams/how-it-works.svg)

One round: findings from the gate, the acceptance check and the review go back to the author together, until everything passes or the round budget runs out.

![One round: author, gate, acceptance check and cross-harness review, with failures going back to the author](docs/diagrams/one-round.svg)

## Install

Python 3.11+ on macOS, Linux, or Windows. Code work also needs Git and a forge CLI such as `gh`. Optional worker launch needs Codex CLI or Claude Code.

```sh
python scripts/install.py          # install or update both hosts
python scripts/install.py --check  # verify both are identical
```

The six skills install as one package into `~/.claude/skills` and `~/.codex/skills`; they link to each other and need to stay together. Start a fresh session after updating.

## Use

Invoke explicitly (Claude `/loop-setup`, Codex `$loop-setup`):

| Skill | Gives you |
|---|---|
| `loop-setup` | Project config, real gates, acceptance recipe, or the exact gaps |
| `loop-design` | Requirements, ADRs, architecture views, and `feature.toml` for implementation |
| `loop-run` | Implementation checked by gates, observed acceptance, and code review; ends in a ready-for-review PR |
| `loop-research` | Evidence-checked research on any subject, in the format the task asks for |
| `loop-learn` | Coaching with your own attempts, checked materials, and progress notes |
| `loop-orchestrator` | The shared cycle the others follow; invoke to resume or inspect a run |

Design hands off to implementation through `.loop/features/NAME/` (`spec.md` + `feature.toml`). Small tasks skip the files:

```sh
python loopctl.py --project . start --mode research --spec-text "Compare X and Y for Z" --criterion "Answers the question with cited evidence"
```

A scheduler can invoke `loop-research` with a task that names subject, sources, time window, budget, and destination; the package creates no schedules itself.

## Reviewer routing

`python skills/loop-orchestrator/scripts/loopctl.py --project . settings --init` creates `~/.agent-loop/config.toml`: round budget, and `review.routing`, which maps the author's harness to the reviewer's (default Claude ↔ Codex). Projects override in `.loop/config.toml`. Start runs with `--author-host` (a Claude Code subagent counts as `claude`) so routing can act; `finish` notes when a review was not cross-harness. `require_different_host` / `require_different_model` turn the preference into an enforced rule.

Launched code evaluators work in a disposable worktree of the candidate commit. Claude Code evaluators run with an allowlist (read tools, read-only git, the project's checks) and cannot commit or push; Codex evaluators get a sandbox confined to that worktree.

## Local by default

`.loop/` is excluded from Git through `.git/info/exclude`; shared mode commits only the config and feature specs. Feature worktrees live in `.loop/worktrees/` and are cleaned up after merge (`sweep`). Run evidence, saved issues, and logs stay local. Global skills carry procedures; project knowledge stays in its project. Hidden means untracked, not encrypted.

## Layout

| Path | What |
|---|---|
| `skills/` | The six skills. Helper: `loop-orchestrator/scripts/`. Templates for every file and JSON shape: `loop-orchestrator/templates/` |
| `examples/` | One worked spec + feature.toml per mode (repo only; default criteria per mode ship in `templates/`) |
| `docs/architecture.md` | Module boundaries and design decisions |
| `docs/diagrams/` | The README diagrams; regenerate with `python scripts/diagrams.py` |
| `CHANGELOG.md` | Releases; the version lives in `loop_core.py` |

## Develop

```sh
python -m unittest discover -s tests -v
python scripts/validate_skills.py
```

CI runs both on Ubuntu, macOS, and Windows with Python 3.11 and 3.14. Tests use real temporary Git repos, worktrees, and subprocesses with synthetic reports: they prove bookkeeping, not reviewer quality. Live pilots are recorded in `docs/pilots/`.

## Limits

Coordination is cooperative: receipts and reports are local files that a coordinator could forge, and a zero exit code says nothing about test quality. Multi-repo work is a validated checklist, not automation. Live Linear writes, gh-stack submission, and T3 workers are documented but not yet exercised.

## Contributing

Issues are welcome: bugs, ideas and questions. Only the maintainer pushes branches and opens pull requests.

## License

[MIT](LICENSE)
