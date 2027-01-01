# 0048: Deleted accounts are listed in a database of their own

## Status

Accepted (2027-01-01)

Related: ADR 0035 (roles), ADR 0036 (sessions), ADR 0038 (Render and Neon), ADR 0047
(security events), requirements-v4 FR-56 and NFR-39.

## Context

A member can delete their account, and everything goes at once. A backup still has it,
though, so a restore would bring it back. PennyTrack promises that it is then deleted
again. For that it must know who was deleted, and a restore must not take that knowledge
back in time. It cannot be only on the operator's Mac, because people delete accounts
while that is off.

## Options considered

- A. **A small list in a second, separate Neon project.** Always up to date, and nothing
  that happens to the main database reaches it. One more address and password.
- B. A second database in the same project. Neon goes back in time with every database of
  a branch together, so the list could go back as well.
- C. In the main database, and copied to the Mac with each backup. If the main database
  is lost, so are the deletions since the last backup.

## Decision

Option A.

- The list holds a random account ID and a time. Nothing else, and no name or address.
- The website's login for it can call one function, which adds an ID. It cannot read,
  change or empty the list, and the website refuses a login that could.
- The website refuses to start if both addresses lead to the same server.
- An entry is kept for 90 days, longer than any backup (30 days). Each new one clears
  away old ones, and so does looking at the list.

Deleting, in this order:

1. The person reads what will be deleted and types their email address.
2. Postgres deletes the account and everything that refers to it, and waits. The function
   takes no account ID: it deletes the account of its transaction, and a rule keeps its
   role from reaching another one (migration 0011).
3. The ID goes on the list, which is saved at once.
4. The deletion is saved.

If step 2 or 3 fails, nothing is deleted and the page says so. So nobody is deleted
without being on the list. If step 4 gets no answer, the page says that it is not sure.

After a restore, and before the website opens, the operator runs
`scripts/deleted_accounts.py again`. It shows how many accounts are back and asks before
it deletes them. An account that was used after the time on the list is kept and named,
because its deletion failed at step 4.

## Consequences

- If the list does not answer, nobody can delete their account until it does.
- The website looks at the list only when somebody deletes an account, not when it
  starts. A wrong address or password is noticed then, so step 35 tries it on the host.
- After a failure at step 4, a restore of an older backup does not show that the account
  was still used. It would then be deleted, as its member had asked.
- Security events stay for 90 days, with the random ID only (ADR 0047). An unused
  invitation for the same address is deleted as well.
- Somebody whose access was stopped cannot open the page. They have to ask the operator,
  who has no command for that yet.
- Two free projects have to stay within their limits instead of one.
