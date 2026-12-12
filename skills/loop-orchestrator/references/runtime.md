# Running a loop

Python 3.11+ on macOS/Linux and Git for code work. No Python packages, model keys, eve, daemon, or cloud service are needed by the helper. The host agent supplies models, delegation, research, tool access, and scheduling.

The canonical root contains `.loop/profile.json`, `profile.md`, `test-recipe.md`, `features/`, and local `runs/`. Start a project through `loop-setup`; configure the profile before using gates. Worktrees can be elsewhere, but they must share the canonical repository's Git common directory. Always pass `--project` as the canonical root, even when the worker is in a worktree. Hidden `.loop` data is not automatically present in new worktrees: pass explicit read paths and copy only needed instructions/briefs.

Use the absolute path to `scripts/loopctl.py` in this skill. Commands below use `LOOPCTL` and `PROJECT` as illustrative variables; supply actual paths with proper argument quoting. Do not put secrets in commands, profiles, briefs, or logs.

```sh
python3 "$LOOPCTL" --project "$PROJECT" init --scope personal
python3 "$LOOPCTL" --project "$PROJECT" validate
python3 "$LOOPCTL" --project "$PROJECT" baseline
```

`init` is non-destructive and refuses an existing profile. Local visibility adds `/.loop/` to Git's local `info/exclude`, not the repository `.gitignore`. `--visibility shared` keeps profiles and feature documents shareable while locally excluding runs/baseline/lock files. In a non-Git directory it simply creates the hidden folder. Hidden means untracked/local by default, not encryption or access control.

Checks are configured as argument arrays (no implicit shell). The helper executes configured programs with the current user's permissions; inspect commands during setup. `cwd` must resolve inside the workspace. Each check has a timeout. Missing required categories, failed programs, unavailable commands, and timeouts fail the gate. A zero exit code only means a command passed; setup/review must confirm it actually exercises relevant behavior.

Brief and criteria files must live in the canonical project. For example, `.loop/features/invitations.md` and `.loop/features/invitations.criteria.json`. Criteria:

```json
[{"id":"AC-1","description":"An expired invitation cannot be accepted","required":true}]
```

```sh
python3 "$LOOPCTL" --project "$PROJECT" start --mode implementation --brief "$PROJECT/.loop/features/invitations.md" --criteria "$PROJECT/.loop/features/invitations.criteria.json" --workspace /path/to/feature-worktree --max-rounds 3
python3 "$LOOPCTL" --project "$PROJECT" round --run RUN_ID --author AUTHOR_SESSION
python3 "$LOOPCTL" --project "$PROJECT" check --run RUN_ID
python3 "$LOOPCTL" --project "$PROJECT" review --run RUN_ID --kind acceptance --report /path/to/acceptance.json
python3 "$LOOPCTL" --project "$PROJECT" review --run RUN_ID --report /path/to/review.json
python3 "$LOOPCTL" --project "$PROJECT" finish --run RUN_ID
```

For design/research/learning, use the appropriate mode and `round --artifact /path/to/artifact-bundle --author AUTHOR_SESSION`. Put the deliverable and its source/evidence ledger together in a dedicated folder; keep reports and run state outside it. Non-code modes require independent review, not software gates.

Round means one candidate plus one independent review (and gates/acceptance for code). Author revision creates the next round. Three rounds means at most three candidate reviews, not an initial review plus three retries. The task can override the budget. Do not spend a review round for every search/tool call. Reviewer investigations within a round are bounded by the task's time/cost budget.

Reports are immutable once submitted. Changes after a round starts invalidate that candidate's evaluation; make a new round after recording the previous findings. If evaluation was interrupted before a report or a ready candidate changed, use `invalidate --run ID --reason TEXT` to revoke that round explicitly, then start a fresh round. Invalidation still consumes a round and cannot revive old approval. Gate commands must not modify tracked source. Use read-only formatting checks, not format-in-place commands. Evidence is bound to the commit/hash; changing the work requires fresh evidence.

`finish` returns `ready`, `active` with `needs_work`, `blocked`, or `exhausted`. `deliver --reference URL_OR_PATH` records delivery only from `ready`. For a partial draft at exhaustion, retain that status and store its reference in run-local notes. `status --run ID` reads state. `pause` prevents subsequent work commands. `resume --reason TEXT [--extra-rounds N]` requires a genuine user instruction; this script does not itself implement human authorization. Delivery/report metadata is bookkeeping, not a security boundary.

The profile and brief are copied at start. Mid-run project configuration edits do not weaken checks for that run. A deliberate change to requirements/profile should start a new run linked to the previous one, rather than silently replace its criteria. Task-specific source/time/output policy lives in the brief, never in global skill files.

## Hosts and workers

Prefer native independent sessions/subagents. A fresh reviewer each round receives task, fixed criteria, candidate, sources, and the previous findings list. An implementer may keep its context. Acceptance checking uses a separate session; model diversity is optional/configurable. All workers operate on the same candidate commit or a read-only copy.

T3 can host those sessions. As of the checked documentation, its host CLI supports `t3 thread start`, `send`, `show`, and `list`, with `--wait` and JSON output. Its external MCP API exposes thread launch/read/wait tools. Inspect installed CLI help or tool schemas before use; provider/version capabilities vary. Persist actual thread IDs, and distinguish “needs input” from completion. Do not make an additional T3 workflow or eve service own the same loop.

Source: https://t3.codes/docs/outside-agents (checked 2026-12-13).

## Scheduled research

The scheduler invokes the entry skill explicitly. This package does not create schedules or invent delivery channels. Store each automation's prior successful report/cutoff under its own project/task identity. Advance that cutoff only after accepted delivery. Compare with the last successful run, not simply the last attempt. Corrections to earlier claims are reportable developments. If no prior report exists, declare the initial window from the task. Never borrow another project's history. An unanswered material ambiguity becomes a stated assumption, limited conclusion, or blocked result according to impact; do not wait indefinitely for a person in an unattended run.
