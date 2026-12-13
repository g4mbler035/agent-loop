# Changelog

Package version lives in `skills/loop-orchestrator/scripts/loop_core.py`
(`VERSION`). Run state has its own `STATE_FORMAT`; a release that keeps the
format leaves active runs usable.

## 0.4.0

Rounds that converge, one config file, and cleanup after merge. From a
six-round pilot (24 real defects) and the design review on issue #6.

- **Config in TOML.** `~/.agent-loop/config.toml` (global) and
  `.loop/config.toml` (project) replace `defaults.json`, `profile.json`,
  `profile.md` and `test-recipe.md` (`[context] notes`, `[recipe]`). Read with
  the standard library's `tomllib`; no dependencies. `settings` shows each value
  with its layer: built-in, global, project, feature, flag. `convert` moves a
  0.3 project and keeps backups in `.loop/backup-0.3/`.
- **Features own their runs.** A feature folder holds `spec.md` (was
  `brief.md`) and `feature.toml` (criteria, `max_rounds`, overrides). Its run
  lives in `features/NAME/run/`; earlier runs move to `history/`. Commands take
  `--feature NAME`. `--spec`/`--spec-text` replace `--brief`/`--brief-text`,
  which stay as aliases for this release.
- **Worktrees inside the project.** `worktree --feature NAME` creates
  `.loop/worktrees/NAME` from `origin/<base_branch>`. `sweep` removes the
  worktree and branches of a merged PR. `cancel` (user-only) deletes the
  worktree, run and branch and keeps the spec.
- **Sessions continue.** Builder, reviewer and checker keep one session for the
  whole implementation run (`codex exec resume`, `claude --resume`), in a
  stable scratch checkout per role. Later rounds get a delta packet and report
  only what breaks something outside the fix. A failed resume falls back to a
  fresh session with the full packet.
- **Final review.** After a failed round, a passing round gets one review by a
  session that has not reviewed the run. If it fails, that reviewer continues
  and no second final review follows. A round-1 pass is ready at once.
- **Design checkpoint.** A blocking finding with a `design_concern`, or a new
  blocking finding in a file the last fix changed, stops the run at
  `checkpoint`; the user answers `continue`, `redesign` or `narrow`.
- **Follow-ups and acceptance.** Findings name `fails` and `files`, and may
  propose `follow_up`; only the user `defer`s. `accept` delivers an unfinished
  run with open findings, labelled, after a green gate.
- **Budget.** A red gate spends no review round; `max_red_gates` in a row
  block the run. A blocked verdict spends no round.
- **Coordinator commands and token budget.** `evaluate` launches both
  evaluators in parallel, imports their reports and finishes. `round-packet`
  writes packets from state. `decision --file`, `label`, and `review
  --normalize` (fails closed on unknown severities, never changes a verdict).
  Commands print a short summary; `--full` prints the state. Evaluators read
  only their packet, not `.loop/`.
- **Fixes.** The ref guard watches every ref except remote-tracking refs and
  `evaluation.ignore_refs`. `review --host` records a declared reviewer
  harness. `base_branch` is detected. `created_by_run` checks are pending at
  baseline; `changed_only` lint checks get `{files}`. Setup lists only
  instruction files that exist.
- **Not yet piloted live:** continued sessions with real Codex and Claude
  resumes, the checkpoint triggers, and the token savings are tested with
  synthetic runs only. Reports are not yet constrained by the CLIs' JSON-schema
  flags.
- Cleanup touches only what the run owns: `worktree` records the worktree and
  branch it created, `cancel` removes only those, scratch removal uses exact
  paths, `sweep` deletes a branch only at the tip it inspected, and `convert`
  refuses to overwrite newer files.
- `STATE_FORMAT` is 2. Runs started on 0.3 are read-only; start a new run.

## 0.3.1

- Review log: after every `finish` the coordinator records one line per
  finding (what changed, real error or not) and a closing Reviewer value line
  ([`templates/review-log.md`](skills/loop-orchestrator/templates/review-log.md)).
- `worker-launch` failures show the host's own error text instead of pointing
  at stderr.log; out-of-usage failures carry `reason: worker_unavailable`.
- The model set in `hosts.HOST.extra_args` is recorded on the worker when the
  host's output does not name one (Codex never does).

## 0.3.0

Review fixes before release:

- Gates and workers find `.cmd` shims (`npm`, npm-installed `claude`) on Windows.
- Launched code evaluators run in a disposable worktree of the candidate
  commit; Claude evaluators use `dontAsk` with an allowlist (no commit, push,
  gh, rm, Edit, Write); a launch that changes the candidate is rejected.
- Built-in absence checks fail closed without docker and look in the run's
  workspace.
- A red gate decides the round without waiting for evaluators.
- `waive` records the user's acceptance of a criterion that cannot be checked
  here; `finish` re-judges the same candidate.
- `completion.notes`: red gate, waivers, whether review was cross-harness.
- Routing refuses (instead of silently skipping) when the author's harness is
  unknown; `start` warns. Claude's main model is the usage entry with most output.
- loop-run asks before pushing a draft PR for unfinished work.
- Skills link package files instead of naming bare paths; default criteria per
  mode ship in `templates/criteria-{design,research,learning}.json` and can be
  passed to `--criteria`. The validator rejects bare package paths.
- `settings --init` creates personal defaults; `AGENT_LOOP_HOME` names a folder.
- loop-learn evaluates the session record after coaching, not the materials
  before it.
- Profile `evaluation` section: `scratch_copy` and `scratch_setup` prepare the
  scratch worktree; `acceptance_launch` with `acceptance_commands` (and
  optional `acceptance_network`) lets a launched checker start the system and
  clean resources. Without it, launching a checker is refused.
- Evaluators cannot write refs (`git stash` and `checkout` removed from the
  allowlist); the helper compares all refs before and after.
- `worker-launch` releases the run lock while the worker runs: reviewer and
  checker launch in parallel.
- `waive` only for criteria every current report marks `not_checked`, never on
  unattended runs; the PR body lists waivers and the reviewer's harness.
- Default design criteria are generic; `--author-host` accepts any harness
  name; `settings` outside a project creates no `.loop/`.


- **Lighter protocol.** `submit` freezes the candidate and runs gates in one
  call. `start` takes `--feature DIR` (from loop-design), or `--brief-text` and
  repeatable `--criterion` for small tasks. `review --report -` reads stdin.
  Worker receipts are optional; registered workers are still checked.
- **Reviewer routing.** Personal defaults in `~/.agent-loop/defaults.json`
  (author host → reviewer host, default Claude ↔ Codex). `worker-launch`
  launches Codex or Claude Code reviewers and picks the host from routing.
  `require_different_host` / `require_different_model` policies.
- **Delivery beyond GitHub.** `deliver --receipt` accepts gh JSON or a generic
  `{url, open, draft, head_commit}`; `delivery.implementation: branch` for repos
  without a forge.
- **State format** separate from package version; v0.2 runs continue.
- **Privacy.** Shared mode excludes `.loop/tasks/`; `validate` repairs Git
  excludes. Multi-repo plans use relative project paths; shared plans refuse
  absolute ones.
- **Cleanup verifiers.** Built-in `verify_absent`: path, docker-container,
  docker-volume, docker-network (`loopctl absent`).
- **Checker and reviewer** must be distinct sessions even without receipts.
  `finish` lists each blocking finding.
- **Structure.** `loopctl.py` split into core, schema, checks, workers, tasks.
  Templates for profile, recipe, brief, criteria, reports, receipts, plan,
  resource, defaults, and PR body. One example per mode.
- **Skills.** Every entry skill uses numbered steps with "done when". One
  reviewer file replaces four; `runtime.md` is a state and command table.

## 0.2.0

Windows support, per-run locks, gate-free profiles, builder/checker/reviewer
roles, ready-for-review PRs, GitHub/Linear intake, multi-repo plan, resource
cleanup registry, installer repair and uninstall.

## 0.1.0

First version: ten skills, local profiles, bounded review rounds.
