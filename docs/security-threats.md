# Security threats for the hosted edition

**Status:** Planned for 4.0. The hosted edition does not exist yet, so nothing
on this page is a claim about working software. [SECURITY.md](../SECURITY.md)
describes the released Mac app.

This page lists what could go wrong with the hosted edition, what will protect
against it, and what it will not protect against. The requirements are in
[requirements-v4.md](requirements-v4.md).

## What needs protecting

- Members' expenses, budgets, categories, settings and previewed files
- Google account IDs, email addresses and invitations
- Sessions, which would let someone act as a member
- The service's own secrets: its key, its database logins and its Google
  sign-in secret
- Backups, which hold all of the members' data

## Threats

| # | What could go wrong | Protection | Requirements |
|---|---------------------|------------|--------------|
| T1 | A member reads or changes another member's data, for example by changing an expense number in the address | Row-level security in Postgres, a restricted login, the same "not found" answer, break-in tests for every route | FR-50, NFR-27, NFR-28 |
| T2 | The code forgets to filter by account | Postgres applies the rule itself, and shows nothing when no account is set | NFR-27 |
| T3 | A reused database connection carries one member's identity into another's request | The account is set inside each transaction and ends with it | NFR-27, NFR-32 |
| T4 | Someone steals or guesses a session | Random IDs stored only as hashes, protected cookies, a new ID at sign-in and every hour, expiry after a day without use, immediate sign-out, and a command that blocks an account | FR-49, NFR-29 |
| T5 | A faked or replayed answer from Google signs someone in | State, nonce, PKCE and the exact return address are checked | FR-48, NFR-29 |
| T6 | Someone without an invitation gets an account | Only invited addresses can create one, and the check is made by PennyTrack, not by Google | FR-48 |
| T7 | Another website makes a member's browser change data | Forgery tokens, `SameSite` cookies and the existing content security policy | NFR-29 |
| T8 | A harmful or huge file is uploaded | Size limits, strict checks, a preview, and all-or-nothing imports | FR-53, FR-55, FR-58 |
| T9 | Text typed by a member runs as code or as a query | Pages escape all text, and values reach the database only as parameters | FR-50 |
| T10 | Secrets or private data reach Git, logs, errors or screenshots | Secrets live only in the host's settings, logs leave out private details, and files are checked before each commit | NFR-37 |
| T11 | One member or a script uses up the free allowance | Limits per account and on uploads. Reaching a hosting limit pauses the service. | FR-58, NFR-38 |
| T12 | Data is lost, or a deleted account returns with a restored backup | Encrypted backups, a tested restore, and a separate list of deleted accounts | FR-56, NFR-39 |
| T13 | A database change damages data | A backup first, a tested way back, and a rehearsal on made-up data | NFR-30 |
| T14 | A package PennyTrack uses has a security hole | Exact versions, few packages, and a check before each release | NFR-43 |

## What it will not protect against

- **A compromised Google account.** Whoever controls it can sign in.
- **An address with a former owner.** For an address that is not at Gmail, Google
  confirms that somebody proved it once. An invitation should therefore go to an
  address whose owner the operator knows.
- **A compromised host or database provider.** Render and Neon run the service
  and hold its data.
- **The operator.** The owner can read what members store. PennyTrack does not
  encrypt expenses in a way that hides them from the operator.
- **A compromised device.** Someone using a member's unlocked computer can use
  their session.
- **Two small leftovers in the database.** Somebody who can already run their own
  SQL with the website's login could see about how many expenses there are in
  all, but not whose or what they say, and could make temporary tables. T9
  keeps members from running SQL.
- **An outage.** The service runs on free plans. It can sleep, pause or stop,
  and changes made since the last backup could be lost.
