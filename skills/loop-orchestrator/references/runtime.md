# Running a loop

Python 3.11+ on macOS, Linux, or Windows and Git for code work. State and gate commands need no Python packages, model keys, eve, daemon, or cloud service. Optional `worker-launch` requires an installed/authenticated Codex CLI. The host agent supplies models, delegation, research, tool access, and scheduling.

The canonical root contains `.loop/profile.json`, `profile.md`, `test-recipe.md`, `features/`, and local `runs/`. Start a project through `loop-setup`; configure the profile before using gates. Worktrees can be elsewhere, but they must share the canonical repository's Git common directory. Always pass `--project` as the canonical root, even when the worker is in a worktree. Hidden `.loop` data is not automatically present in new worktrees: pass explicit read paths and copy only needed instructions/briefs.

Use the absolute path to `scripts/loopctl.py` in this skill. Use `python3` where `python` is unavailable. Shell examples use POSIX variable syntax; PowerShell users supply their equivalent variables or literal paths. Commands below use `LOOPCTL` and `PROJECT` as illustrative variables; supply actual paths with proper argument quoting. Do not put secrets in commands, profiles, briefs, or logs.

```sh
python "$LOOPCTL" --project "$PROJECT" init --scope personal
python "$LOOPCTL" --project "$PROJECT" validate
python "$LOOPCTL" --project "$PROJECT" baseline
```

`init` is non-destructive and refuses an existing profile. Local visibility adds `/.loop/` to Git's local `info/exclude`, not the repository `.gitignore`. `--visibility shared` keeps profiles and feature documents shareable while locally excluding runs/baseline/lock files. In a non-Git directory it simply creates the hidden folder. Hidden means untracked/local by default, not encryption or access control.

Checks are configured as argument arrays (no implicit shell). The helper executes configured programs with the current user's permissions; inspect commands during setup. `cwd` must resolve inside the workspace. Each check has a timeout. Missing required categories, failed programs, unavailable commands, and timeouts fail the gate. A zero exit code only means a command passed; setup/review must confirm it actually exercises relevant behavior.

Brief and criteria files must live in the canonical project. For example, `.loop/features/invitations.md` and `.loop/features/invitations.criteria.json`. Criteria:

```json
[{"id":"AC-1","description":"An expired invitation cannot be accepted","required":true}]
```

```sh
python "$LOOPCTL" --project "$PROJECT" start --mode implementation --brief "$PROJECT/.loop/features/invitations.md" --criteria "$PROJECT/.loop/features/invitations.criteria.json" --workspace /path/to/feature-worktree --max-rounds 3
python "$LOOPCTL" --project "$PROJECT" worker --run RUN_ID --role author --host native --receipt /path/to/actual-host-receipt.json
python "$LOOPCTL" --project "$PROJECT" round --run RUN_ID --author AUTHOR_SESSION
python "$LOOPCTL" --project "$PROJECT" check --run RUN_ID
python "$LOOPCTL" --project "$PROJECT" review --run RUN_ID --kind acceptance --report /path/to/acceptance.json
python "$LOOPCTL" --project "$PROJECT" review --run RUN_ID --report /path/to/review.json
python "$LOOPCTL" --project "$PROJECT" finish --run RUN_ID
```

For design/research/learning, use the appropriate mode and `round --artifact /path/to/artifact-bundle --author AUTHOR_SESSION`. Put the deliverable and its source/evidence ledger together in a dedicated folder; keep reports and run state outside it. Non-code modes require independent review, not software gates.

Round means one candidate plus one independent review (and gates/acceptance for code). Author revision creates the next round. Three rounds means at most three candidate reviews, not an initial review plus three retries. An explicit `--max-rounds` overrides `profile.json.default_max_rounds`, whose default is three. Do not spend a review round for every search/tool call. Reviewer investigations within a round are bounded by the task's time/cost budget.

Reports are immutable once submitted. Changes after a round starts invalidate that candidate's evaluation; make a new round after recording the previous findings. If evaluation was interrupted before a report or a ready candidate changed, use `invalidate --run ID --reason TEXT` to revoke that round explicitly, then start a fresh round. Invalidation still consumes a round and cannot revive old approval. Gate commands must not modify tracked source. Use read-only formatting checks, not format-in-place commands. Evidence is bound to the commit/hash; changing the work requires fresh evidence.

`finish` returns `ready`, `active` with `needs_work` or `awaiting_evidence`, `blocked`, or `exhausted`. Its `completion` lists missing evidence and blockers. Missing reports/gates/cleanup wait in the same round, even the last round. An existing checker records `blocked`/`not_checked` when execution is unavailable. If the worker itself cannot be started, use `block --run ID --reason TEXT`; the coordinator records a capability blocker without impersonating a checker. Resume the unfinished evaluation when that capability returns. Only a complete failed evaluation exhausts the budget. Finish or explicitly invalidate the evaluation before starting a revision. `deliver --reference URL_OR_PATH` records delivery only from `ready`; implementation also requires `--pr-receipt` from `gh pr view --json url,state,isDraft,headRefOid`, matching an open non-draft PR at the accepted commit. For a partial draft at exhaustion, retain that status and store its reference in run-local notes. `status --run ID` reads state. `pause` prevents subsequent work commands. `resume --reason TEXT [--extra-rounds N]` preserves a paused evaluation or accepted candidate; only an exhausted run requires extra rounds. Resume requires a genuine user instruction; this script does not itself implement human authorization. Delivery/report metadata is bookkeeping, not a security boundary.

The profile and brief are copied at start. Mid-run project configuration edits do not weaken checks for that run. A deliberate change to requirements/profile should start a new run linked to the previous one, rather than silently replace its criteria. Task-specific source/time/output policy lives in the brief, never in global skill files.

## Settings and ownership

`profile.json` is the authority for structured configuration. `profile.md` is domain context only; `test-recipe.md` describes execution steps. The helper consumes checks, gate applicability, default round budget, agentic applicability, and review policy. It snapshots context paths, tracker policy, delivery policy, and `unattended` into run state for the orchestration skill to apply. Those fields do not pretend to automate external actions: the skill reads documents, decides questions versus declared defaults, authorizes tracker actions, and delivers output. Implementation delivery is always an accepted ready PR under the package contract; other output format/location comes from the task.

For a gate-free profile, mark categories inapplicable with reasons and set `no_gate_reason`. Required missing categories block implementation start; an explicitly inapplicable gate can satisfy completion while acceptance/review still apply. Commands execute finite checks with per-attempt logs. Per-run state locks allow independent runs; workspace/named-resource locks prevent conflicting gate execution. `status` is lock-free and observes atomic saved state. Windows uses `msvcrt` locks and process-tree termination; POSIX uses flock/process groups.

Use [worker sessions](workers.md), [task/dependency intake](tasks.md), and [resources](resources.md) when applicable. Use `decision` for consequential user decisions and reversible agent assumptions. Existing v0.1 run evidence is read-only in v0.2: inspect it and start a linked new run instead of rewriting its history. Project profile version remains 1; add new settings through normal setup, preserving context and existing checks.

## Scheduled research

The scheduler invokes the entry skill explicitly. This package does not create schedules or invent delivery channels. Store each automation's prior successful report/cutoff under its own project/task identity. Advance that cutoff only after accepted delivery. Compare with the last successful run, not simply the last attempt. Corrections to earlier claims are reportable developments. If no prior report exists, declare the initial window from the task. Never borrow another project's history. An unanswered material ambiguity becomes a stated assumption, limited conclusion, or blocked result according to impact; do not wait indefinitely for a person in an unattended run.
