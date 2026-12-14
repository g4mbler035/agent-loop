# Workers and hosts

A **host** is the harness a worker runs in: `native` (a subagent of your own session), `codex` (Codex CLI), `claude` (Claude Code CLI), `t3` (a T3 Code thread). The model is a separate choice inside the host.

## Choosing the reviewer

`settings` shows `review.routing`, a map from author host to reviewer host. Default: `claude → codex`, `codex → claude`. Set your own in `~/.agent-loop/config.toml` (template: [`templates/global.toml`](../templates/global.toml)) or per project under `review` in `.loop/config.toml`. Hosts without an adapter (`copilot`, `cursor`, any lowercase name) can be passed to `--author-host` and appear in routing as authors; their reviewer is launched on claude or codex, or run natively by you.

Enforcement is opt-in: `review.require_different_host: true` refuses a review whose registered host equals the author's; `require_different_model: true` does the same for observed models. Leave them off where you cannot register workers.

## Launching CLI workers

```sh
python LOOPCTL --project PROJECT worker-launch --feature NAME --role review --prompt packet.md [--host claude|codex] [--model M] [--timeout 900]
```

Without `--host`, a review or acceptance worker takes the routed host for the author's harness: the run's `--author-host`, or a registered author's host. A native author has no harness of its own, so `--author-host` names the parent's (a Claude Code subagent is `claude`); when it is unknown, `worker-launch` refuses instead of guessing.

The helper runs the CLI synchronously, saves its output and session under the run's `workers/` folder, and registers it. `evaluate` does this for both evaluators and imports their reports; with `worker-launch` alone, submit `result.txt` with `review --normalize`. Sessions persist: the next round resumes the role's session (`codex exec resume ID`, `claude --resume ID`); the final review and `--fresh` start a new one, and a failed resume falls back to a fresh session with the full packet. Code evaluators run in a **stable scratch worktree**, `.loop/worktrees/.scratch/NAME-ROLE`, reset to each candidate (`checkout --detach`, `reset --hard`, `clean -fdx`, then `scratch_copy` and `scratch_setup`), so a resumed session finds the same folder. It is removed on delivery, cancel, or sweep. Evaluators can read only their packet's folder, not `.loop/`. A launch that leaves the candidate workspace changed, or changes a watched ref, is rejected.

| Access | Who | Codex | Claude Code |
|---|---|---|---|
| author | builder, researcher | `--sandbox workspace-write` in the workspace | `--permission-mode acceptEdits`, Edit/Write/Bash |
| scratch | code reviewer, acceptance checker | `--sandbox workspace-write` in the scratch worktree (no network) | `--permission-mode dontAsk`; allowed: read/search tools, read-only git, `git checkout/stash/apply/revert --no-commit`, the profile's check commands; denied: Edit, Write, commit, push, remote, gh, rm |
| read | non-code reviewer | `--sandbox read-only` | `dontAsk`; read/search tools and read-only git |

`worker-launch` holds the run lock only to prepare and to register, so a reviewer and a checker for one run can launch in parallel. A candidate submitted while a worker runs voids that worker's output.

A failed launch reports the host's own error text. When that text shows the account has no usage, credits, or rate budget left, the error JSON carries `"reason": "worker_unavailable"`, so automation can branch without parsing prose. A model set as `--model M` in `hosts.HOST.extra_args` is recorded on the worker (`model_source: requested`) when the host's output does not name one.

Every launch gets read access to its packet's folder only (Claude `--add-dir`), not to `.loop/`. After a code evaluator, the helper compares every ref of the repository except remote-tracking refs and `evaluation.ignore_refs` globs with the state before the launch, because worktree removal does not undo ref changes. A new unknown namespace fails until the user lists it.

### Preparing evaluators: `evaluation` in config.toml

```json
"evaluation": {
  "scratch_copy": [".env"],
  "scratch_setup": [["npm", "ci"]],
  "acceptance_launch": true,
  "acceptance_commands": [["docker", "compose"], ["curl"], ["npm", "run", "start"]],
  "acceptance_network": true
}
```

- `scratch_copy`: untracked files or folders copied from the workspace into each scratch worktree (config, `.env`). Copying `node_modules` or `.venv` works but is slow; prefer setup.
- `scratch_setup`: argv commands the helper runs in the scratch worktree before the launch, with network, logs in the worker folder. A failure aborts the launch.
- `acceptance_launch`: allows launching the acceptance checker. It needs `acceptance_commands`, the argv prefixes it may run besides the gates and `loopctl.py` (to register and clean resources). Codex gets `.loop/` writable and, with `acceptance_network`, network. Without this section, run the checker as a native subagent. The Claude allowlist is a guardrail on top of the disposable worktree, not a sandbox: a check command can still do whatever that command does. Extra flags per host: `hosts.HOST.extra_args` in the global or project config. Model calls are billed to your subscription or API account. The observed model is read from the host's output (Claude: the `modelUsage` entry with the most output).

## Native and other sessions

Native subagents need no receipt: give each a distinct session name and use it as `reviewer_id` / `--author`. To record one anyway, save the host's returned JSON and import it: `worker --role R --host native|claude|t3 --receipt FILE` (`task_name` or `session_id`; Claude `session_id` and `modelUsage`; T3 `id`/`threadId`). One session never serves two roles.

Receipts make the process auditable; local files can be forged, and a captured ID says nothing about the quality of the work.
