# Runtime reference

`loopctl.py` keeps run state and evidence under `PROJECT/.loop/`. Python 3.11+, standard library only, macOS/Linux/Windows; Git for code work. No daemon and no model keys, except for optional `worker-launch`.

## Files

| Path | Written by | Content |
|---|---|---|
| `.loop/profile.json` | loop-setup | All settings: checks, gate policy, delivery, tracker, review policy, launched evaluators (`evaluation`) |
| `.loop/profile.md` | loop-setup | Domain context only |
| `.loop/test-recipe.md` | loop-setup | How to start, exercise, and clean up the system |
| `.loop/features/NAME/` | loop-design | `brief.md`, `criteria.json`, design docs, ADR drafts |
| `.loop/tasks/` | `task` | Saved GitHub/Linear/text tasks; never committed |
| `.loop/runs/ID/` | runtime | State, brief/profile snapshot, rounds, reports, logs |
| `~/.agent-loop/defaults.json` | `settings --init`, then you | Personal defaults (`AGENT_LOOP_HOME` names another folder) |

[`templates/`](../templates/) in the loop-orchestrator skill holds a valid example of every file and JSON shape; tests keep them in step with the validators.

Visibility `local` (default) excludes all of `.loop/` from Git via `.git/info/exclude`. `shared` keeps profile and features shareable and excludes `runs/`, `baseline/`, `locks/`, `tasks/`. `validate` re-applies the excludes. Hidden means untracked, not encrypted.

## Commands

All take `--project PROJECT`; run commands also take `--run ID`.

| Command | Purpose |
|---|---|
| `init --scope work\|university\|personal [--visibility shared] [--agentic]` | Create profile from templates; refuses to overwrite |
| `validate` | Check profile; repair Git excludes |
| `settings [--init]` | Effective defaults, routing, versions; `--init` creates personal defaults. Works without a profile |
| `baseline` | Run gates on the project root |
| `task --provider github\|linear\|text --input FILE` | Save a task locally |
| `feature-plan --input FILE` | Validate a multi-repo plan; print order and ready tasks |
| `start --mode M (--feature DIR \| --brief F --criteria F \| --brief-text T --criterion C…)` | New run; options `--workspace`, `--max-rounds`, `--author-host`, `--unattended`. `--criteria` may name a package template (`templates/criteria-MODE.json`) |
| `submit [--artifact P] [--author S] [--no-gates]` | Freeze candidate, open a round, run gates (code) |
| `review [--kind acceptance] --report F\|-` | Submit a report for the current candidate |
| `finish` | Judge the round; writes `completion` |
| `deliver --reference R [--receipt F]` | Record delivery of a `ready` run |
| `status` | Read state (lock-free) |
| `check` | Re-run gates on the current candidate |
| `round` | Same as `submit --no-gates` |
| `worker --role R --host H --receipt F` | Import a host receipt |
| `worker-launch --role R [--host codex\|claude] --prompt F [--model M] [--timeout S]` | Launch a CLI worker (code evaluators in a scratch worktree); record its session |
| `decision --owner user\|agent --text T --basis B` | Decision ledger |
| `resource --spec F` / `resource --cleanup` | Register / clean owned resources |
| `absent --kind path\|docker-container\|docker-volume\|docker-network --name N [--root WORKSPACE]` | Exit 0 when verifiably gone; 1 when present or not verifiable |
| `waive --criterion ID --reason T` | On the user's decision, accept a required criterion every current report marks `not_checked`; refused on unattended runs; re-opens judgment of the current candidate |
| `block --reason T` · `pause` · `resume --reason T [--extra-rounds N]` · `invalidate --reason T` | Flow control |

Exit codes: 0 ok; 1 a check or gate failed, or could not be verified (JSON on stdout); 2 refused (JSON `error` on stderr, plus a stable `reason` code where one applies, e.g. `worker_unavailable`).

## States

| Status | Phase | Entered by | Left by |
|---|---|---|---|
| `active` | `needs_work` | `start`; `finish` with findings | `submit` |
| `active` | `evaluating` | `submit`; acceptance report | `review`, `finish` |
| `active` | `reviewed` | review report | `finish` |
| `active` | `awaiting_evidence` | `finish` with something missing | supply it, `finish` |
| `ready` | `accepted` | `finish` with everything passing | `deliver`, `invalidate`, `pause` |
| `blocked` | kept | `finish` with a blocked verdict; `block` | `resume`; `waive` |
| `exhausted` | `needs_work` | `finish` or `invalidate` on the last round | `resume --extra-rounds N`; `waive` |
| `paused` | kept | `pause` | `resume` (restores prior status) |
| `completed` | kept | `deliver` | — |

## Completion

- **Code** is `ready` when, at one commit, the gate passed (or the profile is gate-free with `no_gate_reason`), acceptance passed, code review passed, and every registered resource is cleaned.
- **Other modes** need a passing review and cleaned resources.
- A failed gate decides the round alone: `finish` stops waiting for acceptance and review reports.
- A pass carries no failed or unchecked required criterion and no blocking finding. A criterion the user waived no longer counts as required; a report held back only by waived criteria counts as passing.
- `completion.notes` reports a red gate, waivers, and whether the review is shown to have run on a different harness from the author.
- In a round the acceptance checker and reviewer have different `reviewer_id`s; each round's reviewer is new to the run; nobody reviews their own candidate.
- `review.require_different_host` / `require_different_model` (off by default) require the reviewer to be registered (`worker` or `worker-launch`) and the author's host/model known (registered, or `--author-host`).
- Code delivery: `delivery.implementation: ready-pr` needs a receipt for an open, non-draft PR at the accepted commit — `gh pr view --json url,state,isDraft,headRefOid`, or `{url, open, draft, head_commit}` from any forge. `branch` needs `--reference BRANCH` whose head is the accepted commit.

## Gates

Checks are argv arrays (no shell), with `cwd` inside the workspace and a timeout. Kinds: `unit`, `integration`, `agent_eval`, `build`, `lint`, `other`. `gate_policy` marks which of unit/integration/agent_eval are required; an unrequired one carries a `reason`. A profile with no checks also needs `no_gate_reason`. Implementation runs refuse to start while a required kind has no check. Checks leave tracked files untouched (use check-only formatters). Exit zero proves only that the command passed; setup confirms each check exercises real behavior. Locks are per run, per workspace, and per named `resources` entry, so separate worktrees run gates concurrently.

## Settings precedence

Built-in < `~/.agent-loop/defaults.json` < `profile.json` (`default_max_rounds`, `review`, `hosts`) < command-line flags. `start` snapshots profile and brief; mid-run edits do not affect that run. Changed requirements mean a new run.

## Versions

`VERSION` (package) and `STATE_FORMAT` (saved run state) live in `scripts/loop_core.py`. A run is usable while its state format matches, so package upgrades that keep the format do not interrupt runs. v0.2 runs are format 1. Older runs stay readable via `status`; continue them by starting a linked new run.

## Scheduled research

The scheduler invokes the entry skill with the task. Each automation keeps its last accepted report and cutoff under its own project; the cutoff advances only after accepted delivery; "what changed" compares with the last successful run.
