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
| M1 | 1 | Two edits of one expense that overlap silently undo each other, because reading and saving are separate transactions. It happens on SQLite too. | No | A trial with two overlapping edits | Expenses get a version number (ADR 0034), and an outdated page is refused with both versions shown (issue #129). |
| M2 | 1 | SQLite stores the hidden NUL character, which Postgres text cannot hold. Old data could fail to move. | No | Reading the code, then a trial on SQLite | The Mac import removes them and says how many (ADR 0039). |
| M3 | 4 | With forced row-level security, a migration run by the tables' owner changes 0 rows and gives no error. | No, there was no Postgres | A trial on Postgres 18 | Migrations check how many rows they change (ADR 0035). |
| M4 | 4 | A backup login without a rule for a table saves that table as empty, with no error. | No, there was no Postgres | A trial on Postgres 18 | Backups compare row counts (ADR 0035). |
| M5 | 5 | Every form would fail on the website. Over HTTPS, the form protection needs the browser to say which page sent the form, but PennyTrack's pages told browsers never to say so. On a Mac the pages use plain HTTP, where this is not checked. | No, the tests used HTTP | Reading the library's rules, then a new test over HTTPS | The hosted edition sends `Referrer-Policy: same-origin`. |
| M6 | 5 | Text that is only true on a Mac would be shown online: the footer of every page, three messages and the Settings page. | No | Reading the pages | Each edition supplies its own text. A test reads every hosted page. |
| M7 | 5 | The JSON API would show the server's file paths in its settings and import replies. | No, the tests expected them | Reading the code | Only the local edition adds them. |
| M8 | 6 | The website ignored the host's request to stop and was killed after 10 seconds, which cuts off anyone whose change is being saved. The first program in a container does not stop on that signal unless it says so. | No, on a Mac Ctrl+C stops it | A trial in a container | The signal is treated as Ctrl+C, so the Mac edition's careful stop is reused. |
| M9 | 6 | The server would drop the header that says a visitor used HTTPS, so the website would think every visitor used plain HTTP and skip a form check. | No, not even the tests of step 5, which do not use the real server | Reading the server's rules | The header is let through, and only the app decides to believe it. A test uses the real server. |
| M10 | 4 | People adding expenses at the same time would get the same number: 19 of 200 attempts clashed. SQLite lets one writer in at a time, so this could not happen. | No, no test adds from several places at once | A trial with 20 clients | The account's row is locked while a number is chosen (ADR 0039). |
| M11 | 8 | Postgres's `lower()` treats 325 letters differently from PennyTrack's own rule, so two names could count as one category on a page and as two in the database. | Partly: one test uses a German sharp s, but only with SQLite | A comparison of every letter | Postgres's `casefold()` is used, and a test compares every letter (ADR 0039). |
| M12 | 8 | Postgres sorts names in dictionary order, so "Éclair" would move. | No, no test sorts a name that starts with an accent | A trial | Names are sorted by character code, and a test compares the order with Python's (ADR 0039). |
| M13 | 8 | The number of a deleted newest expense is used again. A tab that still shows the deleted one could overwrite the new one that took its number. On one Mac with one person this hardly matters. | No | Writing down the rules for edits | Every expense has a hidden random ID as well, and saving checks it (issues #128 and #129). |
| M14 | 9 | A website that insists on exactly its own database version could not restart between a migration and the update that follows it, and a free service restarts whenever it sleeps. | No, there was no second version to run | Working through an update step by step | Newer versions are accepted, and older ones refused. |
| M15 | 10 | A form sent twice adds an expense once, but a form that was changed and sent again with the same one-time code would have been dropped while the page said "added". | No | Thinking through the Back button | The code only counts if what the form says is the same. |
| M16 | 10 | If the connection is lost while a change is being saved, the next page would still say "added". SQLite on the same disk has no such moment. | No | Working through a lost connection | The message is taken away, and the page says that the change could not be confirmed. |
| M17 | 10 | The fast way to add many rows (`COPY`) does not work with row-level security, so imports would have broken in step 13. | No | Checking Postgres's rules, then a trial | Rows are added with one `INSERT`. |
| M18 | 11 | The Mac's database itself would accept both "Café" and "CAFÉ" as custom categories, because SQLite ignores upper and lower case only for A to Z. The page refuses the second one, but an old or edited database could hold both, and Postgres cannot. | No, no test asked the database directly | Trying the same names in both | Postgres refuses it, and the Mac import (step 25) has to handle it. |
| M19 | 11 | A connection to Postgres on another computer goes on without encryption, and says nothing, if the server does not offer it. A file on a Mac has no such journey. | No | Reading the connection library's rules | Such a database is always reached encrypted, and the website refuses settings that ask for less. |
| M20 | 12 | Every page loaded all expenses, and the dashboard did so four times. With 10,000 expenses that is an estimated 3 MB for one view, and the free database allows 5 GB a month. | No, no test has that many or measures traffic | Measuring | Postgres answers, and a test fails if a page loads everything (ADR 0040). |
| M21 | 12 | Searching for a hidden NUL character, or opening a page with a number of 20 digits, would be an error in Postgres. In Python both find nothing. | No | Asking both the same odd questions | They still find nothing, and never reach Postgres. |
| M22 | 13 | An administrator with limited powers, as on Neon, locks itself out if it hands over the schema before the tables. | No, the test login is all-powerful, and it worked there | A trial with a login like Neon's | The tables go first, and a test migrates with such a login. |
| M23 | 13 | Once Postgres keeps accounts apart, no test would notice if the code's own filter disappeared. | No, they would all have gone on passing | Thinking about what the tests still prove | Some tests run without the rules on purpose, so both are tested. |
| M24 | 13 | Choosing an expense's number locks the account's row, and Postgres asks for the right to change that row for it. A login that may only read accounts could not add an expense. | No, the test login may do everything | A trial | The login may lock the row, and a rule refuses to change it. |
| M25 | 17 | The rule that ignores capital letters in category names would have let a stranger use an invitation: it calls "strasse@" and "straße@" the same address. | No, there were no addresses | Thinking about who else could match, then a test with look-alike addresses | Addresses ignore capital letters for A to Z only, inside Postgres (ADR 0036). |
| M26 | 17 | The content security policy lets forms go to PennyTrack only, so a sign-in button in a form could be stopped on its way to Google. | No, no page led anywhere else | Reading the policy | The button is a link, and the policy stays as strict as it was. |
| M27 | 17 | The sign-in library waits for Google without a limit. Four requests that hang would stop the whole website. | No, nothing asked another server | Reading the library's code | Every request to Google gives up after 10 seconds, and a test checks it. |
| M28 | 17 | A problem with the certificates that prove who Google is was not recognised as a network problem, so people would have seen the wrong page. | Yes: the test that opens every address met it by accident | An existing test, on a computer without that file | Every network problem leads to the same clear page. No test can reach the internet any more. |
| M29 | 17 | The image check took the public list of certificate authorities for a private key, and would have refused every image. | No, the image had no such file | A rehearsal with the real image | Exactly that one file is allowed. |
| M30 | 18 | Replacing a session's code every hour would sign people out whenever the answer with the new code got lost, or when two tabs asked at once. | No, there were no sessions | Working through a lost answer | The old code works until the new one is used, and only one request can get a new one. A test asks 8 times at once. |
| M31 | 18 | Anybody could keep the free database awake, and use up its hours, by sending made-up session codes. A Mac's file has no such hours. | No | Thinking about the free plan's limits | The cookie is signed, so a made-up code never reaches the database. |
| M32 | 18 | With the database asleep, "Sign out" would have removed only the cookie and said "signed out", while a copied code went on working. | No | Working through a sleeping database | The page says that the person is still signed in, and to try again. |
| M33 | 18 | Somebody who signs in at the very moment they are blocked could have come back to life when they were unblocked. | No | Working through two things at once | Every use of a session checks the block, and unblocking ends all sessions too. |
| M34 | 19 | Import previews were kept in one list of 5 for one person on one Mac. Online, one member's previews would have pushed out another's, and a leaked code would have worked for any member. | No, the tests had one person | Reading the code before opening the pages | A preview belongs to one account, and each account has its own 5. Step 21 moves them to Postgres. |
| M35 | 19 | Chrome calls some places by older names, such as Asia/Calcutta, and the image's list of time zones does not have those. People there could not have used PennyTrack. A Mac has the whole list, so it worked there. | No | Comparing the names of a browser engine with the image | Names and rules come from the pinned `tzdata` package, and a test turns the computer's own list off. |
| M36 | 19 | A page asks for "today" several times. At midnight it could have mixed two days, or two months. | No, the tests stop the clock | Working through midnight | A request asks the clock once. A test moves it while a page is made. |
| M37 | 19 | The header now asks who is signed in, on error pages as well. With the database asleep, the page that explains a problem would have failed itself. | No | Working through a sleeping database | Such a page is shown without the account menu. |
| M38 | 20 | The first break-in tests looked for another member's words in each answer. They would have missed a total or a count that includes other people, and a change that hits another member's expense with the same number. The website had none of these mistakes. | No, on one Mac there is nobody else | Breaking the code in 21 ways, one at a time: 16 protections taken out and 5 mistakes added. 7 were not noticed | Every answer is now compared with the same one without the other member's data. All 21 are noticed. |
| M39 | 21 | When the expenses changed after a preview, PennyTrack refuses the import and shows a new preview. Online, what a refused request did is undone, so that new preview would have been gone before anybody could use it. On a Mac it is in memory, where nothing is undone. | No, the test for this used the Mac's memory | Reading both parts together | That one refusal is saved, and a test imports the new preview. |
| M40 | 21 | Five previews of 5 MiB for each of 50 members could reach 1.25 GiB. The planned free database holds 1 GB. | No, a Mac has room | Working out the largest case | Each account keeps only its newest preview, for an hour. Limits follow in step 27. |
| M41 | 21 | Memory is emptied by a restart, but a database keeps a file until something deletes it. The website sees only one account at a time, so it could not clear away the files of people who never come back. | No | Asking who deletes it | A function with a role of its own deletes everybody's expired previews, and can do nothing else. |
| M42 | 22 | The same file sent to `POST /api/import` several times at once was imported more than once, in 19 of 20 tries. Each request looked for duplicates before the others had saved. On the Import page, an expense added in another tab at that moment became a duplicate without a warning. The Mac app's JSON API has the same mistake, in 10 of 10 tries. | No, no test sent two imports at once | Reading which steps are locked, then sending requests together | An import locks the account before it looks for duplicates. For the Mac app it is a [known limitation](known_limitations.md). |
| M43 | 24 | No text has a limit. The storage took a description of 1,000,000 characters, so counting expenses would not have protected a free database. A category of 5,000 characters is refused with "try again in a minute", which never helps. | No, a Mac has room | Measuring how much space an account needs | Limits agreed in ADR 0043. Step 27 builds them. |
| M44 | 24 | An older test compared two pages that hold a form's token, which has the time in it. It failed whenever a new second began between them. | It was the test itself | It failed once in step 22 | The test leaves the token out and still compares everything else. |
| M45 | 25 | The website's CSV preview said "PennyTrack copies your database next to itself first". That is true only on a Mac. | No, the test that looks for Mac words opened no preview | Reading the template | Each edition says what protects an import, and a test opens the preview. |
| M46 | 25 | A CSV preview and a complete export wait in the same place, so one could have been imported as the other. | No, there was only one kind | Asking what a code can be used for | Migration 0007 adds the kind, and a test tries both ways. |
| M47 | 26 | Removing made-up budgets failed: the website's login had no right to delete a budget, because nothing had needed it. | The new tests, on the first run. The narrow rights of step 13 worked as intended | Running the tests on a real Postgres | It may delete marked budgets only. A rule in Postgres refuses the others. |
| M48 | 27 | Two requests at once could both have taken the last place for a category or a budget. Only adding expenses locked the account. | No, there was no limit | Reading which steps are locked, as in M42 | Both lock the account and count after that. A test holds one request open while another one tries. |
| M49 | 27 | A file that is refused made the website read every expense first, so broken files could use up the monthly traffic. | No, reading a file on a Mac costs nothing | Reading the order of the steps | A use is counted before anything is read, also for a file that is refused. |
| M50 | 29 | Somebody who deleted the account in one browser would have read in another one that "everything you saved is still there". | No, an account could not be deleted | Asking what every other browser shows afterwards | The page now says "unless you deleted your account", and a test deletes from a second browser. |
| M51 | 30 | When the database did not answer, or refused a change, the page said so but the log said nothing. A Mac app has no such log to look at, so nobody had missed it. | No, no test read the log for it | Reading what each error writes | Every database problem is logged, with its kind only. |

## What the existing tests protected

- **Step 5:** separating the shared pages from the Mac-only parts changed 10
  existing files. No existing test was changed, and all of them passed. As an
  extra check, 168 pages and API replies were compared before and after, in
  browser mode and in three states of the Mac app. They were identical, apart
  from random form tokens and file times.
- **Step 6:** no file of the Mac edition was changed. Two tests written for the
  hosted edition in step 5 were updated on purpose, because the website now has
  one more public address, `/health/live`, that says only that it is running.
- **Step 9:** no file of the Mac edition was changed. A few tests from step 6
  were updated on purpose: the Dockerfile now also describes the separate
  migration image, and the website says so when its database does not answer.
- **Step 10:** the shared storage tests ran on Postgres with their checks
  unchanged, and all of them passed. The shared pages changed again for outdated
  edits. The 168 pages and API replies of the Mac edition were compared once more
  and are identical, apart from random form tokens and file times.
- **Step 11:** no file of the Mac edition was changed. The tests of budgets,
  categories and settings only used SQLite, so new shared tests were written on
  today's behaviour first and then run on Postgres. A further test sends the same
  requests to both editions and compares every answer.
- **Step 12:** the shared pages now ask for a part or a total instead of every
  expense. No existing check was removed or weakened, and all passed. The 168 pages
  and API replies of the Mac edition were compared before and after. They are
  the same, apart from random form tokens, file times and the order of the
  words in one header.
- **Step 13:** no file of the Mac edition was changed. The website's Postgres
  tests now use its restricted login. What they check is the same.
- **Step 14:** only tests were added. The attacks found no way from one account
  into another. Each was run without the rules as well, where it worked.
- **Step 17:** no file of the Mac edition was changed. Tests of the hosted edition
  that said "nobody can sign in" were updated on purpose: a visitor now sees the
  front page at `/`, and the steps of signing in are public. Every other page is
  still closed.
- **Step 18:** no file of the Mac edition was changed. The tests that ended at
  "Your account is ready" now end at "You are signed in".
- **Step 19:** the shared pages got a few places where an edition can add something.
  65 pages, files and API replies of the Mac edition were compared before and
  after, and are the same byte for byte, apart from random form tokens. Tests that
  said "the pages are still closed for members" were turned around on purpose. The
  test that every shared page says the same in both editions now leaves out the
  account menu, and compares only the frame of Settings, which each edition has for
  itself.
- **Step 20:** only tests and documents were changed. One member attacked another
  through all 52 ways to use the website, and none worked, also with either of the
  two layers broken. With both broken, one worked at every address that shows or
  changes data.
  Import previews still had one layer only, the code, until step 21.
- **Step 21:** the shared pages now ask the edition where previews are kept. 65 pages,
  files and API replies of the Mac edition were compared before and after, and are
  the same byte for byte, apart from random form tokens. Tests that list every table,
  role and function failed until the new ones were added to them, as intended.
- **Step 22:** the shared import page and API ask the edition to get ready first. The
  Mac edition does nothing there. No existing test was changed, and all passed, apart
  from one failure in one run: an older test compares two pages that hold a form token
  with the time in it, and fails if a new second begins between them. It has nothing to
  do with this step. The code was then broken on purpose in 17 ways that matter, such
  as a missing lock or an amount that is a few cents off. The first version of the new
  tests missed two. An older test noticed one of those, and a new test now notices the
  other.
- **Step 24:** both editions got a new button and a new address, and nothing else on
  the Mac pages changed. Four kinds of tests were updated on purpose: those that list
  every address, database function and version, the one that compares the shared pages
  (the hosted page has one more sentence), the stand-in for the hosted storage, and
  the test of M44. Writing a CSV file now shares its code with the new export, and its
  tests passed without a change. The new code was broken on purpose in 14 ways, one at
  a time, and the tests noticed every one.
- **Step 25:** the Mac pages did not change. The tests that list every address, every
  version and the shared pages were updated on purpose. The new code was broken on
  purpose in 25 ways, one at a time. The first version of the tests missed two, and new
  tests notice both.
- **Step 26:** the dashboard can now show more than one warning. The Mac pages did not
  change. Tests that list every address and version were updated on purpose, and so
  was the one that said "made-up expenses come with a later step". The new code was
  broken on purpose in 16 ways, one at a time, and the tests noticed every one.
- **Step 27:** the Mac pages did not change. No existing check was changed. Tests that
  list every table, function and version got the new ones. The new code was broken on
  purpose in 29 ways, one at a time. The first version of the tests missed the two
  locks of M48, and a new test notices both. One change did no harm, because a rule in
  Postgres still held: the function that clears away notes cannot reach new ones.
- **Step 28:** the Mac pages did not change. One check was changed on purpose: deleting an
  account used to leave none of its rows, and now leaves its security events for 90
  days, with the random ID only. Tests that list tables, functions and versions got the
  new ones. The new code was broken on purpose in 27 ways, one at a time. The first
  version of the tests missed one, and now they notice all of them.
- **Step 29:** the Mac pages did not change. Tests that list every address, setting,
  function and file of the image got the new ones. Two checks were changed on purpose:
  `compose.yaml` now starts two Postgres servers instead of one, and the page about a
  session that ended no longer promises that everything is still there, because the
  account may have been deleted in another browser (M50). The new code was broken on
  purpose in 39 ways, one at a time. The first version of the tests missed nine. The
  one that mattered most: with a login that the rules bind, deleting again after a
  restore could have said that there was nothing to delete. New tests notice all nine.
- **Step 30:** the Mac pages did not change. Two checks were changed on purpose: the real
  server now writes a line for each request between "ready" and "stopped". Tests that
  list every address and setting got the new ones. The new code was broken on purpose in
  38 ways, one at a time. The tests noticed 37. The other one was a query that the
  connection pool makes anyway, so it was taken out.

## To check on the real host

- That Neon allows the database roles in ADR 0035, including the owner, which has
  no password.
- Signing in through the host's HTTPS address, with the live Google project.
- Safari's sign-in over HTTPS. On `localhost` it worked in Chrome and Safari when
  the owner tried it on 2026-12-29.
