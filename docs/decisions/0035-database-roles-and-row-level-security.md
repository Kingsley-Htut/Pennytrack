# 0035: Database roles and row-level security

## Status

Accepted (2026-12-29)

Related: ADR 0034 (Postgres), requirements-v4 FR-50, NFR-27, NFR-28, NFR-39,
threats T1 to T4 in [security-threats.md](../security-threats.md), issue #123.

## Context

A filter forgotten in the code must not show one member's data to another, so
Postgres itself has to keep accounts apart. Row-level security does this, with
rules stored in the database. It has limits:

- A table's owner is not bound by the rules unless the table also has
  `FORCE ROW LEVEL SECURITY`.
- Superusers and roles with `BYPASSRLS` are never bound by them. Logins made in
  Neon's console, command-line tool or API can bypass them. Logins made with
  SQL cannot, unless they are given that power.
- Sign-in has to look people up before their account is known.

The design below was tried on Postgres 18.7 in a temporary container on Linux,
with made-up data:

- Without an account, the app's login saw no rows and could not add any.
- As one account, reading and changing everything without a filter touched
  only that account's rows. Writing into the other account was refused.
- After the transaction, the same connection had no account set.
- The app's login could not switch the rules off or become the owner.
- 20 clients adding 200 expenses got 200 different numbers while the account's
  row was locked. Without the lock, 19 attempts clashed.

The trial also found two silent traps:

- With `FORCE` on, an update by the owner changed 0 rows and gave no error. A
  migration that changes rows could do nothing and look successful.
- A backup made by a login that is bound by the rules saves a table as empty
  if that table has no rule for backups, again with no error.

## Options considered

- A. **Row-level security with four narrow roles.**
- B. **Row-level security with one app login and one powerful login.** Backups
  could then change data, and sign-in would need access to whole tables.
- C. **One schema or database for each member.** Strong separation, but every
  migration would run about 50 times.
- D. **Filters in the code only.** One forgotten filter leaks data.

## Decision

Option A.

| Role | Can sign in | What it is for |
|------|-------------|----------------|
| `pennytrack_owner` | No | Owns the tables. Migrations act as it. |
| `pennytrack_signin` | No | Owns the few sign-in functions. Its rules reach only accounts, invitations and sessions. |
| `pennytrack_cleaner` | No | Owns the function that deletes expired previews of imports, and reaches nothing else (ADR 0042). |
| `pennytrack_app` | Yes | The running website. Reads and changes only rows of the account that is set. |
| `pennytrack_backup` | Yes | Reads everything and changes nothing. |

- All five are made with SQL and none has `BYPASSRLS`. The host's own
  administrator login only sets up the roles and runs migrations. The website
  never gets its password.
- Every table with private data has row-level security enabled and forced.
- The account is set for one transaction only. When it is missing or empty, the
  rules match no rows.
- The app cannot read the sessions table. It calls functions that answer one
  question each, such as which account a session belongs to. They run with a
  fixed `search_path`, and only the app may call them.
- The tables live in their own schema, not in `public`, where Neon gives its
  administrator logins wide access by default.
- A migration that changes rows checks how many it changed.
- A backup compares the number of rows in every table with the database, and
  fails if they differ.
- A test lists every table and fails if one has no rules and is not on a short
  list of tables without private data.

Built in issue #132, with these details:

- The owner, the website's login and the backup login come with migration 0002.
  `pennytrack_signin` comes with the functions it is for.
- The migration makes the logins without passwords, because the repository is
  public. The operator sets them with `scripts/migrate_database.py logins`.
- `pennytrack_signin` came with migration 0003 (issue #147). It owns three
  functions: `sign_in`, `is_invited` and `create_account`. Migration 0004 (issue
  #148) added `start_session`, `use_session` and `end_session`. Of an account it
  sees only whether it is blocked, and it has no right to any expense. Migration 0011
  lets it delete the account of the present transaction, and no other (ADR 0048).
- The website has no right to the invitations and sessions. It may read the Google address of
  its own account only.
- The website may lock its own account's row while it chooses an expense's
  number, but a rule refuses every change to that row.
- The website refuses to start with a login that could go around the rules.
- The website's login can change its own password. Postgres has no way to
  forbid that. An attacker would have to run their own SQL first.

## Consequences

- A forgotten filter shows nothing that belongs to someone else.
- A new table needs its rules, its backup rule and its tests in the same change.
- The operator can still read everything through the administrator login. The
  website tells members so before they sign up.
- An attacker who can run their own SQL as the app could set another account's
  ID. Values are therefore always passed as parameters, never put into SQL.
- That Neon allows these roles is still to be proven there, before anyone is
  invited.
