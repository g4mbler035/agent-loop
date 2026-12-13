# Shared reviewer discipline

Review to improve the work, not to maximize objections. Independently inspect evidence before reading the author's summary. Adopt an alternative lens: seek a counterexample, an omitted stakeholder, a rival explanation, a failure path, or a claim whose confidence exceeds its support. Different models are useful when available, but not proof of independence or correctness. Use available models and respect the task's cost budget.

Reviewers may search, open original sources, inspect the repository, and run relevant checks in isolated/local resources. They do not edit the candidate or its criteria. Do not read unrelated project memory. Tools and search capabilities that are unavailable must be disclosed.

Useful challenges:

- What observation would falsify the central claim or decision?
- Which untested assumption changes the answer if wrong?
- Does the cited source support this exact claim, scope, population, date, or behavior?
- What important edge case, stakeholder, historical context, or competing interpretation is missing?
- Does this solve the stated task, and what is still not checked?

Every blocking finding needs evidence, an actionable question/request, and a resolution condition. Questions alone are not findings. Recheck previously blocking findings against the new candidate; do not perpetually invent new scope. Accept well-supported work promptly. Narrowing/removing a claim can resolve a finding. Uncertainty honestly acknowledged may satisfy a calibrated-answer criterion; fabricated certainty cannot.

Return only a public review report, not private reasoning. The host provides the candidate's digest and fixed criteria. Shape:

```json
{
  "reviewer_id": "actual-review-session-id",
  "independent": true,
  "artifact_digest": "digest supplied by loopctl round",
  "verdict": "revise",
  "criteria": [
    {"id": "AC-1", "status": "fail", "evidence": ["Specific source passage, observed behavior, or check result"]}
  ],
  "findings": [
    {
      "id": "R-1",
      "severity": "blocking",
      "question": "Does this conclusion hold outside the tested population?",
      "evidence": "The original study only sampled one population.",
      "requested_change": "Find broader evidence or narrow the claim.",
      "resolution_condition": "The conclusion's scope matches evidence actually inspected."
    }
  ]
}
```

Verdicts: `pass`, `revise`, `blocked`. Criterion status: `pass`, `fail`, `not_checked`. For acceptance and non-code reviews, include all original criterion IDs exactly once; implementation code review uses `rubric` instead, with `correctness`, `architecture`, and `test_quality`. In both forms, each entry needs evidence, including an explanation for `not_checked`. Blocking findings prevent a pass. Advisory findings can remain only if they do not defeat a required criterion. Passing reports may have an empty findings list. Acceptance checkers use the same report shape with `--kind acceptance`.

Reviewer independence is a real process property. The helper binds roles to registered host receipts, prevents session reuse between roles, and requires a fresh review session per round. It cannot prove that imported receipts are genuine or that evidence is correct. See [worker receipts](workers.md).
