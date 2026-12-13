# Changelog

Package version lives in `skills/loop-orchestrator/scripts/loop_core.py`
(`VERSION`). Run state has its own `STATE_FORMAT`; a release that keeps the
format leaves active runs usable.

## 0.3.0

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
