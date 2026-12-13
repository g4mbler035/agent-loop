# Resources and cleanup

Everything a run creates — containers, volumes, networks, processes, scratch files — is **owned** by that run and named `loop-RUN_ID-…`. Use per-run names, isolated volumes, and dynamically allocated ports. Shared environments stay read-only unless the task authorizes changes. Prune only what you own, by exact name.

1. **Register before creating.** Write a spec ([`templates/resource.json`](../templates/resource.json)) and run `resource --run ID --spec FILE`:

   ```json
   {"name": "loop-RUN_ID-db", "cleanup": ["docker", "rm", "-f", "loop-RUN_ID-db"], "verify_absent": "docker-container"}
   ```

   `cleanup` is an argv that removes the resource and succeeds even if creation failed. `verify_absent` is a built-in kind (`path`, `docker-container`, `docker-volume`, `docker-network`) or your own argv that exits 0 when the resource is gone. For `path`, the check looks in the run's workspace; add `"path": "relative/path"` when it differs from `name`. Docker kinds report `not_checked` (never "gone") when docker is not on PATH.
   Done when: the resource appears in `status` → `resources` as `owned`.
2. **Clean up.** After acceptance, on failure, or on cancellation: `resource --run ID --cleanup`. It runs cleanup then the absence check and marks each resource `cleaned` only if both pass; it works on paused, blocked, and exhausted runs.
   Done when: every resource is `cleaned`. `finish` waits for this; a `cleanup_failed` resource is reported to the user with its log.

The registry knows only what was registered. The acceptance checker compares what actually exists (`docker ps -a`, the scratch folder) against it.

Gate checks that share something outside the run declare `"resources": ["shared-test-db"]` in `.loop/config.toml`; checks naming the same lock in one project run one at a time, failing fast with a busy message to retry. Per-run resources avoid the contention entirely.
