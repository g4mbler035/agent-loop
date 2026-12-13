# Worker sessions

Prefer native host subagents when available. Register the actual returned host receipt with:

```sh
python "$LOOPCTL" --project "$PROJECT" worker --run RUN_ID --role author --host native --receipt /path/to/host-receipt.json
```

The native adapter accepts the returned `task_name`; Claude JSON accepts `session_id`; T3 accepts `id`/`threadId` in the top object or `thread`; Codex JSONL reads a single `thread.started.thread_id`. Save actual tool output, not a hand-invented session. The same session cannot serve different roles. Review uses a fresh session each round. Acceptance and author sessions may continue their respective work across rounds.

For a locally installed/authenticated Codex CLI, the helper can launch and capture a worker directly:

```sh
python "$LOOPCTL" --project "$PROJECT" worker-launch --run RUN_ID --role review --prompt /path/to/reviewer-packet.md --model MODEL_ID --timeout 900
```

This executes `codex exec --json --ephemeral` with read-only sandbox for reviewers/checkers and workspace-write for authors, captures output and the actual session ID, and registers it. Model calls incur normal provider usage. Read-only sandbox may prevent some integration checks: prefer native sessions with appropriate scoped tools when required. CLI sandbox support depends on the installed host/platform, independently of this helper's OS support. There is no daemon or scheduler.

The coordinator reads the returned output, validates public JSON reports, and submits them. The launcher is synchronous; externally stop the worker if the user pauses while it runs. Timeout terminates its process tree. Failed launches retain diagnostic logs and do not fabricate successful workers.

For Claude, inspect local help and use `claude -p --output-format json --model MODEL_ID` with appropriate host permissions; import its returned session receipt. For T3, inspect `t3 thread start/send/show/list --help` and available MCP tool schemas, then capture actual thread metadata. Capabilities and JSON vary by host version. Source: [T3 outside agents](https://t3.codes/docs/outside-agents). The orchestrator remains the owner of the loop across hosts.

Set `review.require_different_model:true` only when the host provides observed model metadata for both author and reviewer. `--model` records requested intent separately; the helper does not invent an observed model when Codex events omit it. A strict policy blocks without evidence. Model diversity is recommended when available and within budget, but independent sessions remain required either way.

Receipts improve auditability; local imported files can be forged. Even captured IDs do not prove quality or truthful evidence. Process review and actual observations remain necessary. This is not cryptographic attestation or enforcement against a malicious coordinator.
