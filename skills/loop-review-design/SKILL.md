---
name: loop-review-design
description: Independently challenge a proposed design against requirements, constraints, architecture, alternatives, and decision status. Used by design loops or explicit design review requests.
---

Apply [shared reviewer discipline](../loop-orchestrator/references/review.md). Read the task, current design bundle, applicable accepted ADRs, and fixed criteria. Verify relevant facts rather than asking the designer to guess.

Look for contradictory requirements, omitted stakeholders/failure modes, hidden coupling, excessive scope, and choices whose operational cost is unexplained. Compare plausible alternatives; ask which requirement makes the selected approach preferable. Check that architecture views agree with each other and with system boundaries. Distinguish reversible implementation details from consequential commitments.

Challenge assumptions with concrete scenarios. A user decision recorded as proposed must not be represented as accepted. Do not reopen settled preferences without new evidence of a conflict. Return actionable findings in the shared report shape. A good design can be simple; document volume is not a quality metric.
