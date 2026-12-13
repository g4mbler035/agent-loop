# Resources and cleanup

Prefer local containers or temporary directories. Give each owned resource a `loop-RUN_ID-` prefix, unique container/Compose project names, isolated volumes, and dynamically allocated ports. Never use global prune or shared service resets. Shared environments remain read-only unless the task specifically authorizes changes.

Before creation, register ownership with `resource --run ID --spec FILE`:

```json
{"name":"loop-RUN_ID-db","cleanup":["docker","rm","-f","loop-RUN_ID-db"],"verify_absent":["python","/absolute/project/scripts/assert_container_absent.py","loop-RUN_ID-db"]}
```

This is a shape example: discover/provide the actual project verifier. Cleanup and verification must each exit zero on success. Make cleanup idempotent, including when creation failed. Verify identity and ownership before deletion. The helper executes configured argv; a name prefix does not prove a destructive command is safe. Include all processes, containers, volumes, files, and reservations the run creates. Caller-selected task commands need the same scope review as gate commands.

Use `resource --run ID --cleanup` after acceptance and on failures/cancellation. It remains available for paused, blocked, and exhausted runs. The helper runs cleanup then absence verification, stores logs, and marks each resource cleaned only if both pass. `finish` waits for outstanding cleanup. If the process itself crashes, resume from its registry and retry cleanup. The registry cannot discover forgotten resources: the checker compares actual created resource identities against it.

Gate commands may declare `resources:["shared-test-db"]` for project-local exclusive locks. Different worktrees can run concurrently; checks in the same workspace or using the same declared resource serialize by failing fast with a busy diagnostic and can be retried. These locks coordinate this helper within one canonical project, not unrelated programs/projects. Prefer per-run resources to eliminate shared contention. Timeouts stop the check's process tree; detached containers require the cleanup registry.
