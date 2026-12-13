# Workers and hosts

A **host** is the harness a worker runs in: `native` (a subagent of your own session), `codex` (Codex CLI), `claude` (Claude Code CLI), `t3` (a T3 Code thread). The model is a separate choice inside the host.

## Choosing the reviewer

`settings` shows `review.routing`, a map from author host to reviewer host. Default: `claude → codex`, `codex → claude`. Set your own in `~/.agent-loop/defaults.json` (template: `templates/defaults.json`) or per project under `review` in `profile.json`. Hosts without an adapter (Copilot, Cursor) can appear in routing as authors; their reviewer is then launched or run natively by you.

Enforcement is opt-in: `review.require_different_host: true` refuses a review whose registered host equals the author's; `require_different_model: true` does the same for observed models. Leave them off where you cannot register workers.

## Launching CLI workers

```sh
python LOOPCTL --project PROJECT worker-launch --run ID --role review --prompt packet.md [--host claude|codex] [--model M] [--timeout 900]
```

Without `--host`, a review or acceptance worker takes the routed host for the run's author. The helper runs the CLI synchronously in the run's workspace, saves its output and session under `.loop/runs/ID/workers/`, and registers it. Read `result.txt` there, validate the JSON report, and submit it with `review`.

| Host | Command | Reviewer / checker | Author |
|---|---|---|---|
| codex | `codex exec --json --ephemeral` | `--sandbox read-only` | `--sandbox workspace-write` |
| claude | `claude -p --output-format json --no-session-persistence` | read/search/Bash allowed; Edit/Write denied | `--permission-mode acceptEdits` |

Extra flags per host: `hosts.HOST.extra_args` in defaults or profile. A read-only Codex sandbox can block integration checks; give the acceptance checker a host that can run them. Model calls are billed to your subscription or API account.

## Native and other sessions

Native subagents need no receipt: give each a distinct session name and use it as `reviewer_id` / `--author`. To record one anyway, save the host's returned JSON and import it: `worker --role R --host native|claude|t3 --receipt FILE` (`task_name` or `session_id`; Claude `session_id` and `modelUsage`; T3 `id`/`threadId`). One session never serves two roles.

Receipts make the process auditable; local files can be forged, and a captured ID says nothing about the quality of the work.
