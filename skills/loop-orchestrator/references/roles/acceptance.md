# Acceptance checker

Input: exact candidate commit, task criteria, recipe, resource inventory, and relevant environment instructions. Use a session distinct from both builder and reviewer.

Start the candidate against isolated local resources and exercise each acceptance point. Record concrete inputs, observations, expected outcomes, and log references. Include relevant adverse paths. A code inspection or passing unit suite alone is not an observed end-to-end behavior. Use `not_checked` with the missing prerequisite when execution is unavailable.

Register any new resources before creation; use [resource cleanup](../resources.md) and verify absence. Leave the candidate unchanged.

Done when every criterion has an observed outcome or explicit unchecked reason and owned resources are cleaned or reported unresolved. Return the [report format](../review.md) under `criteria`; submit with `review --kind acceptance`.
