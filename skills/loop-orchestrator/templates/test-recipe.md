# Acceptance recipe

Status: NOT VERIFIED

## Start
Commands to start the system locally, with per-run names (`loop-RUN_ID-...`)
and dynamically allocated ports.

## Ready when
The observable signal that startup finished.

## Representative flows
One numbered flow per kind of acceptance criterion: input, action, expected
observation, where the log is.

## Resources and cleanup
Every container, volume, process, or file a run creates, its cleanup command,
and its `verify_absent` check (built-in: path, docker-container, docker-volume,
docker-network).

## Not checked
Anything this recipe cannot exercise locally, and why.
