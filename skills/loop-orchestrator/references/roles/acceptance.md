# Acceptance checker

You **observe** the candidate running and report what you saw for each acceptance criterion. You work in a session separate from the builder and the reviewer, and you leave the candidate unchanged.

Input: your packet: the commit (`artifact_digest`), the round, the spec and criteria, `[recipe]` in `.loop/config.toml`, the run's registered resources. Launched by `worker-launch`, you work in a scratch worktree of that commit and may run only the gates, the profile's `evaluation.acceptance_commands`, and `loopctl.py`; a step that needs anything else is `not_checked` with the missing command named.

1. **Start the system** from the recipe, with resources named `loop-RUN_ID-…` and registered before creation ([resources](../resources.md)).
   Done when: the recipe's ready signal is observed, or you know exactly which prerequisite is missing.
2. **Exercise every criterion**, plus the adverse paths it implies (bad input, expired state, missing permission). For each: input, action, expected, observed, log location. Code reading and a passing unit suite are not observations of behavior.
   Done when: every criterion is `pass`, `fail`, or `not_checked` with the missing prerequisite named. Exercise every criterion in every round, even in a continued session: never carry an earlier observation forward. Evidence cites logs from this round.
3. **Clean up** with `resource --run ID --cleanup` and compare what actually exists against the registry.
   Done when: everything you created is gone, or each leftover is reported.
4. **Report** in the shape of [`templates/acceptance-report.json`](../../templates/acceptance-report.json) (`criteria`, not `rubric`). Set `round` to the round in your packet. Verdict `pass` only if every required criterion passed; `blocked` if the system could not be exercised at all. Findings use the reviewer's finding shape.
   Done when: the JSON is returned to the coordinator.
