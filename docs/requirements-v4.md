# PennyTrack 4.0 Requirements

**Status:** Accepted
**Confirmed with the project owner:** 2026-12-29
**Release:** v4.0.0 (GitHub milestone v4.0.0)
**Builds on:** [requirements-v3.1.md](requirements-v3.1.md). That document
remains the record of 3.1 and still applies to the Mac app, except where this
document says otherwise.

This document describes what 4.0 adds. **4.0 is being built and is not
released. There is no hosted PennyTrack to use yet.**

## 1. Purpose

PennyTrack 3.1 works for one person on one Mac. 4.0 adds a **hosted edition**:
a website where invited people sign in with Google, each with their own private
data. The Postgres database itself keeps accounts apart, so a filter forgotten
in the code cannot show one person's expenses to another.

It is also a portfolio project. It shows how multi-user security can be added
to an existing program without losing what its tests protect, so each claim
needs a test or a recorded measurement.

The Mac app stays local. It still needs no account and no internet connection.

## 2. Users and context

- **Visitor:** anyone who opens the website without an invitation. They see
  only a public page about PennyTrack.
- **Member:** an invited person with an account. One account is one person.
- **Operator:** the project owner, who runs the service and manages
  invitations from the terminal. The operator can technically read what
  members store, and the website says so before they sign up.
- **Mac user:** unchanged from 3.1.

The service is designed for about 50 accounts with up to 10,000 expenses each,
at no cost. It is a **beta**. Members may enter real expenses only after a
full restore from a backup has passed. Until then it holds made-up data only.

## 3. Terms

- **Hosted edition:** the website. **Mac edition:** PennyTrack.app,
  `pennytrack serve` and the terminal menu.
- **Row-level security:** rules stored in Postgres that decide which rows a
  request can see or change.
- **Break-in test:** a test that signs in as one account and tries to read or
  change another account's data.
- **Session:** the record that keeps a member signed in.
- **Cold start:** the wait while a sleeping service wakes up.

## 4. Functional requirements

### 4.1 Kept from 3.1

FR-01 to FR-46 stay for the Mac edition. The hosted edition keeps the same
expense, category, budget, report, CSV and settings features. It leaves out
the pages for Mac folders, backups, restoring a database and the 1.0 import.

### 4.2 New in 4.0

#### FR-47 Two editions

- The hosted edition answers only requests sent to its own address. The Mac
  edition keeps its rule of 127.0.0.1 and localhost.
- The hosted edition refuses to start if its secret key or database address
  is missing.
- Pages that make sense only on a Mac do not exist in the hosted edition.

#### FR-48 Signing in by invitation

*Story:* As an invited person, I sign in with Google and get my own account.

- Google is the only way to sign in. PennyTrack stores no passwords.
- Only an invited email address can create an account. After that, the account
  is recognised by Google's permanent account ID, not by its email address.
- Someone without an invitation is told so clearly, and no account is made.
- Cancelling or failing to sign in leads to a clear page with a way back.
- Before an account is made, the person can read what is stored, where, for
  how long and who can read it.

#### FR-49 Staying signed in and signing out

- A session expires, renews while it is used, and ends at once when the
  member signs out, loses access or deletes their account.
- An expired session leads to the sign-in page with an explanation.

#### FR-50 A private account

*Story:* As a member, I see and change only my own data.

- Expenses, categories, budgets, settings and previewed imports belong to one
  account. Names and expense numbers are unique within an account.
- Asking for another account's expense gives the same "not found" answer as
  asking for one that does not exist.
- The JSON API works only with a signed-in session. Otherwise it answers with
  a 401 error in its usual format.

#### FR-51 The right day

- Each account has a time zone, and "today" and "this month" follow it.

#### FR-52 Editing in two places

*Story:* As a member with two tabs open, I never lose a change silently.

- Saving an expense that changed since it was opened is refused with a clear
  message, and nothing is overwritten.
- Sending a form twice by double-clicking does not add an expense twice.

#### FR-53 Importing CSV files online

- A previewed import survives the service going to sleep. It belongs to one
  account, can be used once, and expires.
- An import saves every row or none.

#### FR-54 Complete export

*Story:* As a member or a Mac user, I can take everything with me.

- One download holds everything PennyTrack stores about the person: expenses,
  budgets, categories and settings and, in the hosted edition, account details
  and security events.
- The Mac app has the same export for its expenses, budgets, categories and
  settings. The CSV export stays as it is.

#### FR-55 Moving from the Mac app

*Story:* As a Mac user with an invitation, I bring my data to the website.

- The website reads the Mac app's complete export, shows a preview, and
  imports only after confirmation.
- The number of items and the total amount match the Mac app exactly.
- The file is treated as untrusted. One that is damaged, too large or not
  from PennyTrack is refused and changes nothing.
- It is a one-time copy. There is no sync.

#### FR-56 Deleting an account

*Story:* As a member, I can leave and take my data away.

- Deleting asks for confirmation, then removes the account and all its data
  from the live service at once.
- The page says that backups expire within 30 days, and that a deleted account
  is deleted again if a backup is ever restored.
- If the deletion cannot be noted for that, nothing is deleted, and the page says so.

#### FR-57 Demo data

- A member can add made-up expenses and later remove them. Neither changes any
  other expense.

#### FR-58 Limits per account

- Each account has limits, so one person cannot use up the free allowance.
- Reaching one shows a message that names the limit and what to do.

#### FR-59 Clear screens for every state

- There is a clear page or message for a visitor without an invitation, a new
  account with no data, a reached limit, a lost connection, and a service that
  is starting or paused.

## 5. Non-functional requirements

### 5.1 Kept from 3.1

NFR-01 to NFR-26 stay for the Mac edition. The rules on exact money,
all-or-nothing changes, predictable ordering and safe text apply to both.

### 5.2 New in 4.0

| ID | Area | Requirement |
|----|------|-------------|
| NFR-27 | Isolation | Every table with private data has row-level security, also for its owner. The app's login does not own the tables and cannot bypass the rules. A query without its account filter still returns only that account's rows. With no account set, private tables return nothing and refuse changes. |
| NFR-28 | Break-in tests | Tests try to read and change another account's data through every route. They find the routes themselves and fail for a route without a test. A required GitHub check runs them on real Postgres. Removing a rule makes them fail. |
| NFR-29 | Sign-in safety | State, nonce, PKCE and the exact return address are checked. Google's tokens are not stored. Session IDs are new at each sign-in and stored only as hashes. Cookies are `Secure`, `HttpOnly` and `SameSite=Lax`. |
| NFR-30 | Migrations | Every database change runs forward and backward on realistic made-up data. One is rehearsed on the deployed database while it holds made-up data. A backup comes first. |
| NFR-31 | Same results on Postgres | Postgres storage passes the shared storage tests unchanged. Every amount matches SQLite to the cent. The differences that cause bugs are documented. |
| NFR-32 | Many requests at once | Exact money, all-or-nothing changes, unique expense numbers and predictable ordering hold when many requests arrive together. |
| NFR-33 | One image | The same `linux/amd64` container image, identified by its digest, runs locally, in the load test and on the host. |
| NFR-34 | Load test | The p50, p95 and p99 response times are recorded for growing numbers of simultaneous users, with the point where it slows down and why. Results are labelled as measured on the owner's Mac, emulated and not in production, with the limits used. |
| NFR-35 | Cold start | The wait after sleeping is measured on the real host, for the app and the database separately. The way of handling it and its drawback are recorded. |
| NFR-36 | Audit trail | Security events are recorded without expense details and removed after 90 days. After an account is deleted, its events keep only a random ID. |
| NFR-37 | Privacy | Expense details, email addresses and tokens never appear in logs, errors, screenshots or Git. PennyTrack asks Google only for basic identity details. |
| NFR-38 | No cost | No hosting account has a payment card. Reaching a limit pauses the service and never leads to a bill. |
| NFR-39 | Backups | Encrypted backups are kept outside the repository and expire within 30 days. A full restore is tested, and it deletes removed accounts again before the service reopens. |
| NFR-40 | Accessibility | Every new screen meets WCAG 2.2 AA and works with only a keyboard and with VoiceOver. |
| NFR-41 | The Mac edition keeps working | It opens 3.1 data, needs no account or internet, and runs without the hosted edition's packages. |
| NFR-42 | Honest record | A migration log is kept from the first change. The write-up says what broke, what the tests caught and what they missed, and matches the log. |
| NFR-43 | Packages | Each package has a one-line reason, an exact version, a suitable licence and support for Python 3.11 and 3.13. Packages are checked for known security problems before a release. |

## 6. Security threats

[security-threats.md](security-threats.md) lists what could go wrong, what
protects against it and what the service does not protect against.

## 7. Out of scope for 4.0

Shared or household accounts, sync between the Mac app and the website, bank
connections, other ways to sign in, email, payments, phone apps, a separate
front end, signing out on every device at once, access tokens for the API, a
custom domain and an admin page.

## 8. Definition of done

- Every requirement above has a test or a linked record.
- Every required GitHub check passes, and removing a row-level security rule
  makes the break-in tests fail.
- A full restore works, and deleted accounts stay deleted afterwards.
- No hosting account has a payment card.
- Mac app 4.0 opens 3.1 data and runs without the hosted edition's packages.
- Real expenses are allowed only after the restore passes, and the website
  says it is a beta.

## 9. Rules confirmed with the project owner (2026-12-29)

| Question | Decision |
|----------|----------|
| Editions | One repository, two editions. The Mac app is not replaced. |
| Storage | Postgres behind the existing storage interfaces. |
| Hosting | Render and Neon free plans in Singapore. |
| Sign-in | Google only, by invitation. |
| Real data | Allowed as a beta, after the restore test. |
| Version | The hosted edition and the Mac app are both 4.0. |
| Deadline | None. The first milestone is proven sign-in and isolation. |

The design choices behind these are recorded in
[decisions/](decisions/README.md) as they are made.
