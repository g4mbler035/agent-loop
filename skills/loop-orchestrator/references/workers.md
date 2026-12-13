# Workers and hosts

A **host** is the harness a worker runs in: `native` (a subagent of your own session), `codex` (Codex CLI), `claude` (Claude Code CLI), `t3` (a T3 Code thread). The model is a separate choice inside the host.

## Choosing the reviewer

`settings` shows `review.routing`, a map from author host to reviewer host. Default: `claude → codex`, `codex → claude`. Set your own in `~/.agent-loop/defaults.json` (template: [`templates/defaults.json`](../templates/defaults.json)) or per project under `review` in `profile.json`. Hosts without an adapter (Copilot, Cursor) can appear in routing as authors; their reviewer is then launched or run natively by you.

Enforcement is opt-in: `review.require_different_host: true` refuses a review whose registered host equals the author's; `require_different_model: true` does the same for observed models. Leave them off where you cannot register workers.

## Launching CLI workers

```sh
python LOOPCTL --project PROJECT worker-launch --run ID --role review --prompt packet.md [--host claude|codex] [--model M] [--timeout 900]
```

Without `--host`, a review or acceptance worker takes the routed host for the author's harness: the run's `--author-host`, or a registered author's host. A native author has no harness of its own, so `--author-host` names the parent's (a Claude Code subagent is `claude`); when it is unknown, `worker-launch` refuses instead of guessing.

The helper runs the CLI synchronously, saves its output and session under `.loop/runs/ID/workers/`, and registers it. Read `result.txt` there, validate the JSON report, and submit it with `review`. Code evaluators run in a **scratch worktree**: a detached worktree of the candidate commit, created for the launch and removed after it. A launch that leaves the candidate workspace changed is rejected.

| Access | Who | Codex | Claude Code |
|---|---|---|---|
| author | builder, researcher | `--sandbox workspace-write` in the workspace | `--permission-mode acceptEdits`, Edit/Write/Bash |
| scratch | code reviewer, acceptance checker | `--sandbox workspace-write` in the scratch worktree (no network) | `--permission-mode dontAsk`; allowed: read/search tools, read-only git, `git checkout/stash/apply/revert --no-commit`, the profile's check commands; denied: Edit, Write, commit, push, remote, gh, rm |
| read | non-code reviewer | `--sandbox read-only` | `dontAsk`; read/search tools and read-only git |

Every launch also gets read access to `.loop/` (Claude `--add-dir`). The Claude allowlist is a guardrail on top of the disposable worktree, not a sandbox: a check command can still do whatever that command does. Extra flags per host: `hosts.HOST.extra_args` in defaults or profile. Model calls are billed to your subscription or API account. The observed model is read from the host's output (Claude: the `modelUsage` entry with the most output).

## Native and other sessions

Native subagents need no receipt: give each a distinct session name and use it as `reviewer_id` / `--author`. To record one anyway, save the host's returned JSON and import it: `worker --role R --host native|claude|t3 --receipt FILE` (`task_name` or `session_id`; Claude `session_id` and `modelUsage`; T3 `id`/`threadId`). One session never serves two roles.

Receipts make the process auditable; local files can be forged, and a captured ID says nothing about the quality of the work.
