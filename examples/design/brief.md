# Offline mode for the notes app

## Goal
Decide how the notes app works without a network connection, and record the
decisions as ADRs before anything is built.

## Scope
- In: local storage choice, sync and conflict strategy, what the UI shows offline.
- Out: end-to-end encryption, sharing between users.

## Inputs
Current architecture `docs/architecture.md`; usage data showing 30% of sessions
start on mobile.

## Decisions
Filled in during the design loop; each starts as proposed.

## Open questions
- Is last-write-wins acceptable for notes edited on two devices?
- Maximum offline storage per device?

## Output
`.loop/features/offline-mode/`: requirements, C4 context and container views,
ADRs, implementation outline, and `criteria.json` for the implementation run.
