# Migration log: from one Mac to a hosted edition

This log is kept from the first code change of 4.0
([requirements-v4](requirements-v4.md), NFR-42). It lists each problem that
came from turning a one-person program into a website for several people, and
says honestly whether an existing test caught it. The write-up at the end of
4.0 is made from this page.

**None of these problems reached a user. The hosted edition is not released.**

## How to read it

- **Existing test:** would a test written before 4.0 have caught it?
- **Found by:** what did find it.
- A problem is listed even if it was found before its code was written.

## Problems

| # | Step | Problem | Existing test | Found by | What was done |
|---|------|---------|---------------|----------|---------------|
| M1 | 1 | Two edits of one expense that overlap silently undo each other, because reading and saving are separate transactions. It happens on SQLite too. | No | A trial with two overlapping edits | Expenses get a version number (ADR 0034). Built in issue #129. |
| M2 | 1 | SQLite stores the hidden NUL character, which Postgres text cannot hold. Old data could fail to move. | No | Reading the code, then a trial on SQLite | A rule is decided in issue #127. |
| M3 | 4 | With forced row-level security, a migration run by the tables' owner changes 0 rows and gives no error. | No, there was no Postgres | A trial on Postgres 18 | Migrations check how many rows they change (ADR 0035). |
| M4 | 4 | A backup login without a rule for a table saves that table as empty, with no error. | No, there was no Postgres | A trial on Postgres 18 | Backups compare row counts (ADR 0035). |
| M5 | 5 | Every form would fail on the website. Over HTTPS, the form protection needs the browser to say which page sent the form, but PennyTrack's pages told browsers never to say so. On a Mac the pages use plain HTTP, where this is not checked. | No, the tests used HTTP | Reading the library's rules, then a new test over HTTPS | The hosted edition sends `Referrer-Policy: same-origin`. |
| M6 | 5 | Text that is only true on a Mac would be shown online: the footer of every page, three messages and the Settings page. | No | Reading the pages | Each edition supplies its own text. A test reads every hosted page. |
| M7 | 5 | The JSON API would show the server's file paths in its settings and import replies. | No, the tests expected them | Reading the code | Only the local edition adds them. |
| M8 | 6 | The website ignored the host's request to stop and was killed after 10 seconds, which cuts off anyone whose change is being saved. The first program in a container does not stop on that signal unless it says so. | No, on a Mac Ctrl+C stops it | A trial in a container | The signal is treated as Ctrl+C, so the Mac edition's careful stop is reused. |
| M9 | 6 | The server would drop the header that says a visitor used HTTPS, so the website would think every visitor used plain HTTP and skip a form check. | No, not even the tests of step 5, which do not use the real server | Reading the server's rules | The header is let through, and only the app decides to believe it. A test uses the real server. |

## What the existing tests protected

- **Step 5:** separating the shared pages from the Mac-only parts changed 10
  existing files. No existing test was changed, and all of them passed. As an
  extra check, 168 pages and API replies were compared before and after, in
  browser mode and in three states of the Mac app. They were identical, apart
  from random form tokens and file times.
- **Step 6:** no file of the Mac edition was changed. Two tests written for the
  hosted edition in step 5 were updated on purpose, because the website now has
  one more public address, `/health/live`, that says only that it is running.

## To check on the real host

- That Neon allows the database roles in ADR 0035.
- Safari's sign-in, because Safari may not accept secure cookies on
  `localhost`.
