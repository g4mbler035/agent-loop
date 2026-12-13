# Changelog

Package version lives in `skills/loop-orchestrator/scripts/loop_core.py`
(`VERSION`). Run state has its own `STATE_FORMAT`; a release that keeps the
format leaves active runs usable.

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
