# Invitation expiry

## Goal
Team admins invite people by link. Links currently never expire, so an old
link leaked in chat still grants access. Invitations should expire.

## Scope
- In: expiry on accept, configurable lifetime, clear error for expired links.
- Out: revoking links manually, email reminders.

## Inputs
- Source task: GitHub issue (example) `https://github.com/example/app/issues/42`.
- Accepted ADR: `docs/adr/0007-invitations-in-postgres.md`.

## Decisions
| Decision | Owner | Status |
|---|---|---|
| Default lifetime 7 days, set by `INVITE_TTL_DAYS` | user | accepted |
| Check expiry at accept time, no background job | agent | accepted |

## Open questions
None.

## Output
A ready-for-review PR at the accepted commit.
