# 0047: Security events are recorded in Postgres for 90 days

## Status

Accepted (2026-12-31)

Related: ADR 0035 (rules in Postgres), ADR 0036 (sign-in and sessions), ADR 0043 (the
complete export), ADR 0046 (daily limits), requirements-v4 NFR-36 and NFR-37.

## Context

A member should be able to notice that somebody else used the account, and the operator
that something is wrong. The page before signing up promises that sign-in records are
erased after 90 days. The host sleeps, so nothing can run at fixed times. The repository
is public, so no database password belongs on GitHub.

## Options considered

What is recorded:

- A. **What matters for an account's security.** Created, signed in and out, refused
  because it is blocked, blocked and unblocked, exported, imported everything, deleted.
- B. Every change of an expense as well. That would be a second record of private lives.

People without an invitation:

- C. **One number for each day.** Nobody can fill the database with tries, and nothing
  about them is kept.
- D. Each try.

Who sees them:

- E. **Members their own, in Settings and in the complete export. The operator all of
  them, with a command.**
- F. Only the operator.

How old ones go:

- G. **With the next event of anybody, and later with each backup.**
- H. A job on GitHub. More exact, but it needs a database password there.

## Decision

Options A, C, E and G, with migration 0010.

- An event holds a time, a kind and the random account ID. No address, no network
  address, no browser and nothing about expenses.
- The functions for signing in write their own events, so the website cannot forget them.
  They keep their names and answers, so a website that was not updated yet goes on
  working.
- The website may read its account's events and add two kinds, `exported` and
  `imported_everything`. It cannot choose the time, change or delete one.
- An export is recorded before the file is sent. So a copy never leaves unnoticed, but an
  export that then fails is recorded too.
- Events do not refer to the account in Postgres, so they outlive it. After an account is
  deleted, the random ID leads to nobody.
- When a member signs in again in the same browser, the old session ends without an
  event, because nobody signed out.
- `scripts/hosted_invite.zsh events` shows the newest 50 with account IDs, and how many
  strangers were refused in the last 7 days.

## Consequences

- If nothing happens for a while, old events stay until the next one.
- A session that runs out is no event.
- Google confirms who somebody is. A wrong password or a stolen Google account is not
  seen here.
- The operator can change the tables with the administrator's login. This record does not
  protect against the operator, as the security threats say.
