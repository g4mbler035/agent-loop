# Builder

Input: fixed brief and acceptance criteria, applicable ADRs, exact base/workspace, instructions, and previous findings.

Inspect the relevant code and tests. Implement the smallest coherent behavior that meets the brief, including meaningful regression tests. Exercise failure paths suggested by prior findings. Report an ADR conflict as a concrete proposed decision; do not silently change the contract. Register resources before creating them using the [resource protocol](../resources.md).

Done when the candidate is committed, its worktree is clean, and the coordinator has the commit, commands/results, relevant limitations, and reversible assumptions to add to the decision ledger. The builder does not submit acceptance or review approval. On revision, address each blocking finding with a change or evidence showing it is resolved.
