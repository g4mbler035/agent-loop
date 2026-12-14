# Runtime reference

`loopctl.py` keeps run state and evidence under `PROJECT/.loop/`. Python 3.11+, standard library only, macOS/Linux/Windows; Git for code work. No daemon and no model keys, except for optional `worker-launch`.

## Files

| Path | Written by | Content |
|---|---|---|
| `.loop/config.toml` | loop-setup | All settings: checks, gate policy, delivery, tracker, review policy, launched evaluators (`evaluation`) |
| `[context] notes` in `.loop/config.toml` | loop-setup | Domain context only |
| `[recipe]` in `.loop/config.toml` | loop-setup | How to start, exercise, and clean up the system |
| `.loop/features/NAME/` | loop-design | `spec.md`, `feature.toml`, design docs, ADR drafts |
| `.loop/tasks/` | `task` | Saved GitHub/Linear/text tasks; never committed |
| `.loop/features/NAME/run/` | runtime | The feature's implementation run: state, spec/config/settings snapshot, rounds, packets, reports, `review-log.md` |
| `.loop/features/NAME/history/run-N/` | `start --replace` | Earlier runs of the feature |
| `.loop/worktrees/NAME/` | `worktree` | The feature's checkout on its branch; `.scratch/` holds evaluator checkouts |
| `.loop/runs/ID/` | runtime | Research, learning, design, and `--spec-text` runs |
| `~/.agent-loop/config.toml` | `settings --init`, then you | Personal defaults (`AGENT_LOOP_HOME` names another folder) |

[`templates/`](../templates/) in the loop-orchestrator skill holds a valid example of every file and JSON shape; tests keep them in step with the validators.

Visibility `local` (default) excludes all of `.loop/` from Git via `.git/info/exclude`. `shared` keeps profile and features shareable and excludes `runs/`, `baseline/`, `locks/`, `tasks/`. `validate` re-applies the excludes. Hidden means untracked, not encrypted.

## Commands

All take `--project PROJECT` and print a short summary (`--full` before the command prints the whole state). Run commands take `--feature NAME` (implementation) or `--run ID`.

| Command | Purpose |
|---|---|
| `init --scope work\|university\|personal [--visibility shared] [--agentic]` | Create `.loop/config.toml` from the template, with `base_branch` detected; refuses to overwrite |
| `convert` | Move a 0.3 project to TOML: `config.toml`, `spec.md`, `feature.toml`; old files to `.loop/backup-0.3/`, `defaults.json` to `~/.agent-loop/config.toml` |
| `worktree --feature NAME [--branch B] [--base BRANCH]` | Fetch, create `.loop/worktrees/NAME` on a new branch from `origin/<base>`; refuses an existing path or branch |
| `sweep` | For each worktree whose PR is merged: remove it (no force), delete local and remote branches whose tips equal the PR head, scratch checkouts and debug logs; report the rest |
| `validate` | Check profile; repair Git excludes |
| `settings [--init] [--feature NAME]` | Every effective setting with the layer it came from; `--init` creates `~/.agent-loop/config.toml`. Works without a project |
| `baseline` | Run gates on the project root |
| `task --provider github\|linear\|text --input FILE` | Save a task locally |
| `feature-plan --input FILE` | Validate a multi-repo plan; print order and ready tasks |
| `start --mode M (--feature DIR \| --spec F --criteria F \| --spec-text T --criterion C…)` | New run; options `--workspace`, `--max-rounds`, `--author-host`, `--unattended`. `--criteria` may name a package template (`templates/criteria-MODE.json`) |
| `submit [--artifact P] [--author S] [--no-gates]` | Freeze candidate, open a round, run gates (code) |
| `evaluate [--model M] [--timeout S]` | Write packets, launch reviewer and checker in parallel (continuing their sessions), import reports with `--normalize`, `finish` |
| `round-packet --role author\|review\|acceptance [--out F] [--complete]` | Write the role's packet: full in round 1, the final review and fallbacks; a delta in continued rounds |
| `review [--kind acceptance] --report F\|- [--normalize] [--host H]` | Submit a report; returns verdict and blocking lines. `--normalize`: JSON from prose or fences, severity map (unknown: blocking), ids; never changes the verdict. `--host`: declared reviewer harness |
| `finish` | Judge the round; writes `completion` |
| `deliver --reference R [--receipt F]` | Record delivery of a `ready` or `accepted_by_user` run (the latter may be a draft PR); removes scratch checkouts |
| `status` | Read state (lock-free) |
| `check` | Re-run gates on the current candidate |
| `round` | Same as `submit --no-gates` |
| `worker --role R --host H --receipt F` | Import a host receipt |
| `worker-launch --role R [--host codex\|claude] --prompt F [--fresh] [--model M] [--timeout S]` | Launch a CLI worker, resuming the role's session unless `--fresh` or the final review; code evaluators run in `.loop/worktrees/.scratch/NAME-ROLE` |
| `decision --owner user\|agent --text T --basis B` · `decision --file F` | Decision ledger; a file (JSON list or TOML `[[decision]]`) is all or nothing |
| `checkpoint --choice continue\|redesign\|narrow --reason T [--extra-rounds N]` | The user's answer at a checkpoint |
| `defer --finding ID… \| --file F --reason T` | The user defers blocking review findings (never acceptance criteria) |
| `accept --reason T` | The user accepts an unfinished run with open findings; needs a green gate and cleaned resources; refused unattended |
| `label --file F` | Coordinator labels per finding; rewrites `review-log.md` |
| `cancel --reason T [--delete-remote\|--keep-remote]` | The user cancels a feature: deletes the run, its scratch checkouts and, only if `worktree` created them for this feature, the worktree and local branch; keeps `spec.md`, `feature.toml`, `history/`. A published branch needs one of the flags |
| `resource --spec F` / `resource --cleanup` | Register / clean owned resources |
| `absent --kind path\|docker-container\|docker-volume\|docker-network --name N [--root WORKSPACE]` | Exit 0 when verifiably gone; 1 when present or not verifiable |
| `waive --criterion ID --reason T` | On the user's decision, accept a required criterion every current report marks `not_checked`; refused on unattended runs; re-opens judgment of the current candidate |
| `block --reason T [--role R]` · `pause` · `resume --reason T [--extra-rounds N]` · `invalidate --reason T` | Flow control |

Exit codes: 0 ok; 1 a check or gate failed, or could not be verified (JSON on stdout); 2 refused (JSON `error` on stderr, plus a stable `reason` code where one applies, e.g. `worker_unavailable`).

## States

| Status | Phase | Entered by | Left by |
|---|---|---|---|
| `active` | `needs_work` | `start`; `finish` with findings | `submit` |
| `active` | `evaluating` | `submit`; acceptance report | `review`, `finish` |
| `active` | `reviewed` | review report | `finish` |
| `active` | `awaiting_evidence` | `finish` with something missing | supply it, `finish` |
| `active` | `final_review` | `finish` passing after a failed round (or after `defer` cleared the last finding) | an unused reviewer's report, `finish` |
| `checkpoint` | `needs_work` | `finish` on a failed round with a design concern or a new finding in a file the last fix changed; wins over `exhausted` | `checkpoint --choice`; `pause` |
| `accepted_by_user` | `accepted` | `accept` | `deliver` |
| `ready` | `accepted` | `finish` with everything passing | `deliver`, `invalidate`, `pause` |
| `blocked` | kept | `finish` with a blocked verdict (no round spent); `block`; `max_red_gates` red gates; an unattended checkpoint | `resume`; `waive`; `defer` |
| `exhausted` | `needs_work` | `finish` or `invalidate` when the spent rounds reach the budget | `resume --extra-rounds N`; `waive`; `defer`; `accept` |
| `paused` | kept | `pause` (from active, ready, checkpoint) | `resume` (restores prior status) |
| `completed` | kept | `deliver` | — |

## Completion

- **Code** is `ready` when, at one commit, the gate passed (or the profile is gate-free with `no_gate_reason`), acceptance passed, code review passed, and every registered resource is cleaned.
- **Other modes** need a passing review and cleaned resources.
- A red gate decides the round alone and spends no review round; `max_red_gates` in a row block the run (`red_gate`). Rounds count only complete failed evaluations (`spent`).
- After a failed round, a passing round goes to `final_review`: one reviewer session that has not reviewed this run, full packet, same digest; the checker's passing report counts. A failed final review spends a round, its reviewer continues, and no second final review follows; its commit cannot be submitted again until the user defers its blockers. A round-1 pass is ready at once.
- A finding id names one finding: only the session that first raised it may raise it again, and a deferred id may not be reused for a different issue. `review` refuses clashes; `--normalize` renames them. A deferral covers the whole finding except its id, severity and follow-up note (question, evidence, files, requested change, resolution condition, rubric item); any change needs a new deferral. A fresh session, explicit or after a failed resume, gets the full packet; text the operator supplied beyond the generated packet is kept after it.
- A final review that fails with unchecked or uncovered rubric items rejects its commit outright: only a changed commit or `accept` moves on. A final reviewer must not have evaluated the run in any role.
- A code review report passes when its verdict is `pass` or every blocking finding is deferred. Blocking findings name `fails` (rubric item or criterion), and code findings name `files`; every failed rubric item has a blocking finding. Acceptance reports carry the current `round`.
- A pass carries no failed or unchecked required criterion and no blocking finding. A criterion the user waived no longer counts as required; a report held back only by waived criteria counts as passing.
- `completion.notes` reports a red gate, waivers, and whether the review is shown to have run on a different harness from the author.
- In a round the acceptance checker and reviewer have different `reviewer_id`s; nobody reviews their own candidate. Implementation runs keep one reviewer session across rounds (the final review excepted); other modes need a new reviewer each round.
- Notes say `cross-harness (declared)` when the reviewer's host comes only from `--host` or `reviewer_host`; `require_different_host` is met only by launched or registered workers.
- `review.require_different_host` / `require_different_model` (off by default) require the reviewer to be registered (`worker` or `worker-launch`) and the author's host/model known (registered, or `--author-host`).
- Code delivery: `delivery.implementation: ready-pr` needs a receipt for an open, non-draft PR at the accepted commit — `gh pr view --json url,state,isDraft,headRefOid`, or `{url, open, draft, head_commit}` from any forge. `branch` needs `--reference BRANCH` whose head is the accepted commit.

## Gates

Checks are argv arrays (no shell), with `cwd` inside the workspace and a timeout. Kinds: `unit`, `integration`, `agent_eval`, `build`, `lint`, `other`. `gate_policy` marks which of unit/integration/agent_eval are required; an unrequired one carries a `reason`. A profile with no checks also needs `no_gate_reason`. Implementation runs refuse to start while a required kind has no check. Checks leave tracked files untouched (use check-only formatters). Exit zero proves only that the command passed; setup confirms each check exercises real behavior. Locks are per run, per workspace, and per named `resources` entry, so separate worktrees run gates concurrently. `created_by_run = true`: at `baseline` a failing check is `pending`, at submit it is required. `changed_only = true` (lint only): `{files}` expands to files changed against the merge base with `base_branch`, deletions excluded; no files means `not_applicable`; Windows runs long lists in chunks.

## Settings

Built-in < `~/.agent-loop/config.toml` (global) < `.loop/config.toml` (project) < `.loop/features/NAME/feature.toml` < flags. `settings` prints each value with its layer. `start` snapshots the resolved settings, config, and spec; mid-run edits do not affect that run.

| Key | Default | Layers | Meaning |
|---|---|---|---|
| `default_max_rounds` | 3 | global, project, feature (`max_rounds`), `--max-rounds` | Failed evaluations allowed |
| `max_red_gates` | 3 | global, project, feature | Red gates in a row before `blocked` (`red_gate`) |
| `review.routing` | claude→codex, codex→claude | global, project | Author harness → reviewer harness |
| `review.require_different_host` / `_model` | false | global, project | Enforce cross-harness / cross-model review |
| `review.checkpoint.unattended` | `block` | global, project, feature | What an unattended run does at a checkpoint: `block` or `continue` |
| `review.normalize.severity` | critical/high/major → blocking; medium/low/minor/info/nit → advisory | global, project | `review --normalize` map; unknown words are blocking |
| `hosts.HOST.extra_args` | [] | global, project | Extra CLI flags per launched host |
| `evaluation.ignore_refs` | [] | project | Ref globs other tools change during evaluation (e.g. `refs/t3/*`); remote-tracking refs are always ignored |

## Versions

`VERSION` (package) and `STATE_FORMAT` (saved run state, 2 since 0.4) live in `scripts/loop_core.py`. A run is usable while its state format matches. Runs started on 0.3 or earlier stay readable via `status` in `.loop/runs/`; start a new run to continue.

## Scheduled research

The scheduler invokes the entry skill with the task. Each automation keeps its last accepted report and cutoff under its own project; the cutoff advances only after accepted delivery; "what changed" compares with the last successful run.
