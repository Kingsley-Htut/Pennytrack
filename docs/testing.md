# Testing

## Running the checks

```bash
python -m pytest              # all tests
ruff check .                  # lint
ruff format --check .         # formatting
```

All three must pass before a pull request is merged. To fix formatting
automatically, run `ruff format .`.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull
request. It has three jobs:

- **checks (3.11)** and **checks (3.13)** install `requirements-dev.txt` on
  Ubuntu, start a Postgres 18, and run `ruff check .`, `ruff format --check .`
  and `pytest`.
- **image** builds the hosted edition's container image and runs
  `scripts/check_container_image.py` on it.

`main` accepts a change only through a pull request, and only after all three
jobs have passed on the latest code. Nobody can go around this, the owner
included. The rules are in `.github/rulesets/main.json`. GitHub does not read
that file by itself: the owner applies it with `gh api`, so a change to it has
to be applied again.

## The Postgres tests

Some tests need a real Postgres. `PENNYTRACK_TEST_DATABASE_URL` tells them where
it is, and only a Postgres on this computer is accepted, because the tests make
and remove databases.

```bash
zsh scripts/test_with_postgres.zsh     # every test, with a throwaway Postgres
```

The website's tests use its restricted login, as online. The administrator's
only prepares and looks, and repeats some tests without Postgres's rules, to show
that the code filters by account as well.

It needs Docker Desktop to be open. A plain `pytest` skips these tests and says
why. On GitHub they fail instead when there is no Postgres, so they can never be
skipped there without anyone noticing.

CI does not install the desktop dependencies (`requirements-desktop.txt`:
pywebview, PyObjC and Briefcase), so the tests that need them are skipped
there and run on the owner's Mac (ADR 0027). pytest lists every skipped test
with its reason.

`requirements-dev.txt` pins Ruff to one version, so CI checks formatting with
exactly the Ruff used locally. A newer Ruff can change how code is formatted,
so moving to one is a change of its own: raise the pin, run `ruff format .`,
and commit both together.

## Test layout

Every test file, grouped by the part of PennyTrack it covers. The journey
tests are described in more detail under [Journey tests](#journey-tests).

| Area | Test file | Covers |
|---|---|---|
| Core rules | `tests/test_validation.py` | Amount, date, text and ID parsing and their error cases |
| | `tests/test_control_characters.py` | Control characters refused in typed and imported text at every way in, while stored and 1.0 data are still read |
| | `tests/test_models.py` | `Expense` construction, immutability, normalisation and ID generation |
| | `tests/test_money.py` | Exact conversion between `Decimal` amounts and whole cents |
| | `tests/test_reporting.py` | Summary, category totals and monthly totals |
| | `tests/test_services.py` | Add, get, list, update, delete and categories, including failing saves |
| | `tests/test_queries.py` | Search, filter, sort and the combined `find_expenses` |
| | `tests/test_add_many.py` | Adding many expenses at once: ID assignment and failure handling |
| | `tests/test_package.py` | The package version, and that the CHANGELOG, SECURITY.md and the example output in the docs show the same version |
| | `tests/test_docs_links.py` | Every relative link and image in the Markdown docs leads to a file that exists, and every `#part` to a heading of that file, as GitHub writes heading anchors; links in code are skipped |
| | `tests/test_decision_records.py` | Every decision record is listed once, in order, in `docs/decisions/README.md`, the records are numbered without gaps, the index names the next number, every record has a title and an accepted date, and the 3.1 requirement numbers carry on from 3.0 |
| | `tests/test_requirements_v4.py` | The 4.0 requirements carry on the numbering of 3.1, say that 4.0 is not released, and every security threat names requirements that exist. The 4.0 decision records name only requirements that exist, and the architecture page calls the hosted edition a plan |
| | `tests/test_editions.py` | The Mac edition never imports the hosted one, works without it and does not contain it, and the shared pages name no Mac-only part (ADR 0033) |
| | `tests/test_postgres.py` | A real Postgres 18: how the tests find it, and what it does unlike SQLite (`tests/postgres.py`, `tests/conftest.py`) |
| | `tests/test_migrations_postgres.py` | The Postgres migrations forward, back and forward again with made-up data (`tests/made_up.py`), two operators at once, the operator's command, and the bad rows the tables refuse |
| | `tests/test_hosted_database.py` | The website looks at its database's version: too old, newer, asleep and awake again, and never shows its address |
| | `tests/test_isolation.py` | One account attacks another in every table and every way, and the same attacks must work without the rules. Also the backup login row by row, and 720 requests from 12 members over 4 connections, many of which end badly. A new table fails until it is added here |
| | `tests/test_row_level_security.py` | Postgres keeps accounts apart although every filter is forgotten: with and without an account, writing into another one, switching the rules off, the backup login, and an administrator with limited powers |
| | `tests/test_postgres_storage.py` | Budgets, categories and settings in Postgres: separate accounts, and the same change from many places at once |
| | `tests/test_queries_contract.py` | Postgres and Python get the same 400 random questions and 102 ranges about awkward made-up expenses, and must give the same answers |
| | `tests/test_editions_agree.py` | The same requests to the Mac edition on SQLite and the hosted edition on Postgres: every API answer and the words on every shared page are the same. No hosted page loads every expense |
| | `tests/test_postgres_expenses.py` | Expenses in Postgres: the same as SQLite to the cent, separate accounts, requests that overlap, reused numbers and forms sent twice |
| | `tests/test_hosted_expenses.py` | The hosted expense pages and API with two members: outdated pages, double clicks, another member's expense, and requests that succeed or change nothing |
| | `tests/test_ci_files.py` | Every job on GitHub is required before a merge, nobody can go around the rules, helper actions are named by their exact code, and GitHub and `compose.yaml` use the same Postgres |
| | `tests/test_hosted_settings.py` | The hosted edition names every missing or weak setting, refuses to start and never shows a value |
| | `tests/test_hosted_server.py` | The hosted edition's real server: running requests are finished before a stop, HTTPS is noticed, and it does not start without its settings |
| | `tests/test_container_files.py` | The Dockerfile, compose file and package list: fingerprints, an ordinary user, no secrets, only this computer can connect, and the same versions as the Mac app. Also what the image checker accepts and refuses |
| | `tests/test_hosted_app.py` | The hosted edition: every page closed unless it is public, only its own address, no Mac-only page, path or wording, protected cookies, forms over HTTPS, and errors logged without private details |
| | `tests/test_sign_in.py` | Signing in with a made-up Google that signs real answers (`tests/fake_google.py`): the usual ways, forged, stolen, repeated and unsigned answers, cancelling, trouble at Google or in the database, and a log without anybody's name. No test can reach the internet |
| | `tests/test_sign_in_database.py` | Invitations and Google identities in Postgres: one account for a double click, look-alike addresses, what the website may not read, the locked-down functions, and the operator's command |
| | `tests/test_sessions.py` | Staying signed in and signing out in the browser: copied, planted, changed and made-up codes, a protected cookie, a sleeping database, and one question to the database for each page |
| | `tests/test_sessions_database.py` | Sessions in Postgres: a day without use, a week in any case, a new code every hour with 8 requests at once, lost answers, blocking and unblocking, and what the website may not read |
| | `tests/test_time_zones.py` | The list of time zones: every place can be told apart, older names that browsers send, nothing else is accepted, the day around midnight and when clocks change, and no use of the computer's own list |
| | `tests/test_member_pages.py` | A member's day in every page and in the JSON API, Settings that save both values or neither, the page for a new account, and the account menu, which visitors and the Mac app never have |
| | `tests/test_member_pages_database.py` | Two members on the whole website with real sessions and Postgres: only their own data, 80 requests on four connections, a block that works at the next request, and previews that belong to one member |
| | `tests/test_postgres_drafts.py` | Previewed imports in Postgres: one for each account, once, for an hour, also after a restart, a double click and a failed import. Clearing away reaches only expired ones |
| | `tests/test_break_in.py` | One member attacks another through every page and API address: see [Break-in tests](#break-in-tests). A new address fails until it has an attack |
| | `tests/test_complete_export.py` | The complete export: the whole file, exact totals, odd characters, and how the Mac edition saves or downloads it |
| | `tests/test_complete_export_database.py` | A member's complete export with real sessions: everything of their own, nothing of anybody else's, and no code or fingerprint |
| | `tests/test_complete_import.py` | Reading a complete export that is not trusted: what goes out comes back, about 40 ways to change or damage a file, long texts and invisible characters |
| | `tests/test_import_everything.py` | From a Mac database to a member's account on the whole website: every amount, what is kept or replaced, refusals that change nothing, a double click, and a failure in each part |
| | `tests/test_limits.py` | Limits for each account: long texts everywhere, the last expense that fits, many requests for one last place, and files and exports in any 24 hours |
| | `tests/test_security_events.py` | Security events: what is recorded and what is not, strangers without a name, who sees them, that the website cannot change them, and 90 days |
| | `tests/test_account_deletion.py` | Deleting an account: everything of its own and nothing of anybody else's, each step that can fail, a double click, a list that the website can only add to, and deleting again after a restored copy |
| | `tests/test_health.py` | The two health checks: no database for the host's one, a key for the other, each database named if it cannot be used, and the operator's command, which never gives the key away |
| | `tests/test_hosted_logs.py` | The website's log: one line for each request, database problems by kind only, and nothing that somebody typed, asked for or is |
| | `tests/test_published_image.py` | Publishing the image: only when the owner starts it, only from `main`, checked first, and downloaded by its digest without signing in |
| | `tests/test_made_up_data.py` | Made-up data: any day of a year, only in an account without expenses, once, and removed without touching what somebody added or changed |
| | `tests/test_many_at_once.py` | Many requests at the same moment in one account: imports, numbers, whole changes, every cent and the order of lists. See [Many requests at once](#many-requests-at-once) |
| | `tests/test_hosted_screens.py` | The visitors' screens: contrast, no inline styles or scripts (only files of the website), described pictures, and Google's button as Google's own unchanged file |
| | `tests/test_no_personal_paths.py` | No project file names a real home folder: examples, tests and docs use `/Users/someone` or `/Users/you` (requirements-v3.1 NFR-23) |
| | `tests/test_desktop_dependencies.py` | The desktop extra is macOS only and holds pywebview; Briefcase and the desktop packages stay out of the core dependencies and CI; `requirements-desktop.txt` pins exact versions. Where the desktop dependencies are installed, also that the installed versions match the pins and the window toolkit imports |
| | `tests/test_app_scripts.py` | The build and install scripts (ADR 0029), run against a copy of the project with stand-ins for Briefcase, codesign and the other Mac tools and a temporary Applications folder: a build recorded with its commit and state, every reason to stop before changing anything, a wrong built app; an install, a replacement only after "y" with one previous copy kept, every reason to stop with nothing changed, and that neither writes to the home folder. Also that the scripts never name the data folder, the log, preferences or the Dock, delete only their own folders and repeat no version. The runs need zsh and are skipped where it is not installed |
| | `tests/test_app_packaging.py` | Briefcase's settings for PennyTrack.app (ADR 0025, ADR 0028): one app, the agreed bundle identifier and name, the package as its only source, the committed icon, Apple silicon only, pip's scripts left out of the app, the version from the package, the licence setting, exact versions of exactly the agreed packages that meet the `[project]` ranges and `requirements-desktop.txt`, no Briefcase inside the app, wheels from the ignored `build/wheels`, and Briefcase's folders (`build/`, `dist/`, `logs/`, `.briefcase/`) ignored by git. Where the desktop dependencies are installed, also that the installed versions match the pins |
| | `tests/test_package_release.py` | The release download script (ADR 0032), run against a copy of the project with a stand-in app and stand-ins for codesign, ditto, lipo, otool and the other Mac tools: a release zip and its checksum file, a test package without a tag, every reason to stop with nothing written (dirty project, wrong or missing build, no annotated tag, signature, identifier, version, Intel-only or outside libraries, links outside the app, this Mac's paths, pip's scripts, missing or wrong notices), a zip that does not unpack to the same app, and running again. Also that it never touches the data, the log, preferences or the installed app and repeats no version. The runs need zsh and are skipped where it is not installed |
| | `tests/test_public_files.py` | The public files say what is true: the MIT `LICENSE`, the README and user guide starting with the download, the four first-open pictures in order, macOS's first-open messages quoted the same way in the user guide and the download checklist, the checksum and removal instructions, CONTRIBUTING, SECURITY's private reporting, the issue forms and the changelog (ADR 0030 to ADR 0032) |
| | `tests/test_third_party_notices.py` | `src/pennytrack/THIRD-PARTY-NOTICES.md` lists exactly the packages and versions Briefcase puts in the app, in order, each with its licence and its text, plus Python and Briefcase, and is the file the release script checks |
| Storage | `tests/test_storage_contract.py` | What every storage must do with budgets, categories and settings, run against SQLite and Postgres |
| | `tests/test_repository_contract.py` | The behaviour every repository must share, run against the in-memory fake, JSON, SQLite and Postgres |
| | `tests/test_sqlite_repository.py` | The SQLite expense repository |
| | `tests/test_migrations.py` | The versioned schema, the migration runner and the backup before an upgrade |
| | `tests/test_budget_storage.py` | Storing budgets and custom categories in SQLite |
| | `tests/test_database_problems.py` | A damaged, busy, read-only or vanished database (ADR 0023) |
| | `tests/test_storage.py` | The 1.0 JSON repository: load and save, round trips, corrupt files, safe writes |
| | `tests/test_json_repository_interface.py` | JSON-specific behaviour of the repository interface |
| Moving data in and out | `tests/test_json_migration.py` | The one-time 1.0 JSON to SQLite migration |
| | `tests/test_backups_page.py` | The Backups page (FR-34, FR-35), with a stand-in for the Mac and the real BackupService: the rules and an empty list, "Back up now", every kind newest first, restore links named for screen readers, the confirmation page, a restore with its safety backup, a backup that changed, a damaged backup, only listed backups, a chosen file, cancelling, form tokens, the dashboard's warning about a failed automatic backup and "Back up now" clearing it, Backups only in the app's navigation, browser mode without the page, and how times and sizes are written |
| | `tests/test_import_1_0.py` | The Mac app's 1.0 import (FR-32): the read-only preview and the files it refuses, then the pages with a stand-in open dialog: choosing and cancelling, the found file, importing with both backups and the check table, escaped text, a file changed after the preview, a database that already has expenses, a file that cannot be read, an empty file, a failed import that leaves no backup, form tokens, where the import is offered, and browser mode without it |
| | `tests/test_csv_import.py` | CSV import: planning, formatting, applying and the `import-csv` command |
| | `tests/test_import_backup.py` | The database backup made before an import, keeping the newest 5 |
| | `tests/test_import_service.py` | Applying a planned import |
| | `tests/test_export.py` | CSV bytes, ordering, formula protection, overwrite and temp-file handling |
| | `tests/test_export_download.py` | The export as bytes for downloads, identical to the file export |
| | `tests/test_desktop_pages.py` | The Mac app's own pages (FR-31, FR-37), with a stand-in for the Mac: the welcome page first for a new user, "Start using PennyTrack" remembered in the database and needing its form token, an expense skipping it, Your data with and without a log file, "Show in Finder" for each known file only (anything else refused, the form token, a file that does not exist yet, where it returns), Settings' app sections, and browser mode unchanged |
| | `tests/test_export_in_app.py` | Export in the Mac app (FR-33), with a stand-in save dialog: the suggested name, the same bytes as the download, the banner, one expense, the date range, replacing a file, cancelling, a bad date refused before the dialog, a file that cannot be written, browser mode unchanged, and that the web app never imports the desktop package |
| Budgets, categories and settings | `tests/test_budgets.py` | Budget models and the OK, Approaching and Exceeded calculations |
| | `tests/test_budget_service.py` | Budget use cases with in-memory stand-ins for storage |
| | `tests/test_budget_month.py` | Moving between months with `Month.plus` |
| | `tests/test_category_service.py` | Category use cases with in-memory stand-ins for storage |
| | `tests/test_category_usage.py` | Where each category comes from and how many expenses use it, matched ignoring case |
| | `tests/test_settings.py` | Which currency symbols are accepted, storing them, and how amounts are written with a symbol |
| Menu and commands | `tests/test_cli.py` | Menu flows with scripted input, error handling and an end-to-end run |
| | `tests/test_cli_database.py` | Which database the menu opens, and the 1.0 data check (ADR 0012) |
| | `tests/test_serve.py` | `pennytrack serve`: options, database checks, a busy port and the messages it prints |
| | `tests/test_backup_service.py` | Backups and restore (FR-34, FR-35): names, checks, pruning by kind, automatic once a day, listing all kinds across daylight saving time, refused backups that change nothing, safety backups, older schemas, damaged databases and a restore cut off halfway |
| | `tests/test_database_copy.py` | The shared SQLite copy helpers: the header check, read-only opening and failed copies |
| | `tests/test_lock.py` | The database lock (ADR 0026): holder line, refusal message, release, a holder in another process, a killed holder (stale), odd lock files and folders, no `fcntl`, and the menu, `serve`, `migrate-json` and `import-csv --apply` sharing it while a preview does not |
| | `tests/test_data_folder.py` | Creating `~/.pennytrack/` on first run and reporting the database, 1.0 data and backups folder without opening them (FR-31) |
| | `tests/test_app_log.py` | The app's rotating log file: format, no Terminal output, rotation to five files, starting twice, stopping, errors, and no web or window code loaded by the startup services (FR-36) |
| | `tests/test_hardening.py` | The Mac app's pages in situations a real Mac can produce (Step 21): the data folder removed while the app runs (a clear "missing" message, no new database, Back up now makes nothing), a full disk during Back up now (nothing left behind), another program holding the database during Back up now (it gives up after the 5 second timeout instead of waiting for ever) and during a restore (refused, the file never replaced, no safety backup), and no answer inviting another website to read it (no CORS headers) |
| | `tests/test_serve_ctrl_c.py` | Ctrl+C (a real SIGINT to the test process) stopping `pennytrack serve`'s server: a running request still gets its answer, a second Ctrl+C during the stop does not break it, the port is freed, and Ctrl+C handling is put back afterwards. macOS and Linux only |
| | `tests/test_local_server.py` | The local server on a background thread, as the Mac app uses it, with real HTTP: a free or given port, waiting for the health check (with headers, and timing out), stopping while a connection is idle or a request is running, a request cut off at the timeout, and starting or stopping twice |
| | `tests/test_integration.py` | Whole flows across modules, Ctrl+C during saves and exports, and corrupt data |
| | `tests/test_regression.py` | Edge cases found during hardening: limits, exact sums, dates, case and formula protection |
| Web app and API | `tests/test_web_app.py` | The app factory, configuration, error pages and the health check |
| | `tests/test_app_errors.py` | An unexpected error inside the Mac app: the page and the API point to the log file, and the log gets the kind of error, the route pattern and the places in the code, never the message or the address; `pennytrack serve` keeps the Terminal wording and the full details |
| | `tests/test_web_dependencies.py` | The web dependencies are installed and importable |
| | `tests/test_web_security.py` | The address check, cookie names per port and the security headers (ADR 0021, ADR 0022) |
| | `tests/test_app_icon.py` | The app icon (docs/ui-design.md 13.9): `scripts/make_app_icon.py`'s drawing at points of known colour, smoothed edges, symmetry, the contrast of white on the accent colour, its PNG files and iconset names, the committed 1024 pixel master against the drawing, and that `PennyTrack.icns` holds the 128 to 1024 pixel images as PNGs |
| | `tests/test_desktop_window.py` | The real window's own logic, without pywebview: the menu bar's menus, items, shortcuts and actions (docs/ui-design.md 13.3), the AppKit menu items built from them, the Settings and Show Log File actions, a failing action, when a saved window position counts as off-screen, the save dialog for export (where it starts, the suggested name, cancelling) and the open dialog for the 1.0 import. Where AppKit and pywebview are installed, also the real menu items and the save dialog's options |
| | `tests/test_outside_links.py` | Every link to another website in the templates opens in the default browser (`target="_blank" rel="noopener noreferrer"`, FR-30), and the check itself |
| | `tests/test_launch_secret.py` | The launch secret (ADR 0026): every kind of address refused without the cookie, the one-time start address and its cookie, forms, API, static files and downloads working from the window, racing start requests, browser mode unchanged, and a real server on a free port |
| | `tests/test_journey_desktop.py` | Journeys through the Mac app with the real shell, local server and pages and a fake window (Step 21): back up, change, restore and undo the restore with the safety backup, then reopen on the same data; a damaged backup file refused with nothing changed; 1.0 data found at launch imported from the welcome page, after which the app opens on the dashboard; a second launch while the first is in use; and a clean quit after pages failed |
| | `tests/test_desktop_shell.py` | The Mac app's shell with a fake window and a real local server (ADR 0027): the start address and the dashboard through it, other programs refused, the order of startup, the first run, one automatic backup a day and a failed one, a log that cannot be written, a second launch, another PennyTrack holding the lock, a stale lock, 1.0 data, a data folder that is a file, a damaged database, a server that never answers or cannot open a port, an error in the window, an export from the window through the real server, `python -m pennytrack.desktop`, that only `desktop/window.py` imports pywebview, and the real window's own logic with stand-ins. Where pywebview and PyObjC are installed, also that they have what the window uses |
| | `tests/test_launch_arguments.py` | Launch arguments the app does not know (such as `-psn_0_12345` or `-NSDocumentRevisionsDebugMode YES`) are ignored and named in the log, alone or with `--data-folder`; nothing is logged without them; `--help` still works |
| | `tests/test_app_bundle.py` | How `python -m pennytrack` chooses (ADR 0028): which paths count as inside an app and which do not, the window inside the app with its arguments, the menu everywhere else, `--version` and `python -m pennytrack` unchanged, and that the menu does not load the desktop shell |
| | `tests/test_web_api.py` | The expenses and categories API, CSRF tokens, paging, search, filters and sorting |
| | `tests/test_web_api_budgets_and_files.py` | The budgets, reports, export and import API |
| | `tests/test_web_paging.py` | Splitting results into pages |
| Web pages | `tests/test_web_layout.py` | The shared layout, navigation, home link, banners and components |
| | `tests/test_design_tokens.py` | Colour contrast in both themes, no raw colours in stylesheets, and no inline styles, inline scripts or outside addresses |
| | `tests/test_web_pages_expenses.py` | The expense list, search, filters, sorting, paging, add, edit and delete |
| | `tests/test_web_pages_budgets.py` | The Budgets page, setting and stopping budgets, and the history table |
| | `tests/test_budget_bar.py` | The budget bar measurements |
| | `tests/test_web_dashboard.py` | The dashboard: figures, alerts, the four charts and their tables, and the month choices |
| | `tests/test_charts.py` | Chart measurements, the "other categories" rule, filled-in months and the one-sentence findings |
| | `tests/test_web_pages_reports.py` | The Reports page: date ranges, quick range links, figures, tables and the CSV download link |
| | `tests/test_web_pages_categories.py` | The Categories page: each category's kind and count, links to its expenses, and adding one |
| | `tests/test_web_pages_import_export.py` | The Import / Export page: export, the preview, errors that block an import, duplicate choices and importing once |
| | `tests/test_import_view.py` | The preview's counts, captions and button labels, and the message after an import |
| | `tests/test_import_drafts.py` | The store of previewed imports: one use each, expiry, the limit of 5 for each owner and safe codes |
| | `tests/test_web_pages_settings.py` | The Settings page, `GET` and `PATCH /api/settings`, and the symbol on every page |
| Journeys | `tests/test_journey_upgrade.py` | A 1.0 user moves to 2.0 |
| | `tests/test_journey_import_export.py` | Bringing expenses in from CSV and taking them out again |
| | `tests/test_journey_budgets.py` | Budgets follow every change to spending |
| | `tests/test_journey_everyday.py` | Everyday use of the pages with real security settings |
| | `tests/test_journey_awkward_data.py` | Every page with awkward data |
| | `tests/test_journey_real_server.py` | The real `pennytrack serve` over HTTP |
| Demo data | `tests/test_demo_database.py` | `scripts/make_demo_database.py` and its refusals |

`tests/fakes.py` holds the in-memory stand-ins for storage, and
`tests/helpers.py` the tools many test files share: the app with "today"
fixed, seeding a database, reading CSRF tokens, sending forms and JSON, a free
port and a stand-in for Waitress. A helper needed by more than one file goes
there, not into a copy.

## 3.0 requirements coverage

Where each 3.0 requirement ([requirements-v3.md](requirements-v3.md)) is
checked: by the tests, by the
[manual app checklist](manual-app-checklist.md) (numbers are its sections),
or both. The window, menus, dialogs, Dock and built app cannot be tested
automatically (ADR 0027), so those parts rest on the checklist.

| Requirement | Tests | Checklist |
|---|---|---|
| FR-24 The Mac app | `test_app_packaging.py`, `test_app_bundle.py` | 11 |
| FR-25 Starting the app | `test_desktop_shell.py`, `test_journey_desktop.py` | 2, 10 |
| FR-26 One running copy | `test_lock.py`, `test_desktop_shell.py`, `test_journey_desktop.py` | 8, 13 |
| FR-27 Window size and position | `test_desktop_window.py` | 2, 3 |
| FR-28 Closing and quitting | `test_desktop_shell.py`, `test_journey_desktop.py` | 2, 3 |
| FR-29 Menu bar | `test_desktop_window.py` | 3 |
| FR-30 Links to other sites | `test_outside_links.py` | 5 |
| FR-31 First run and the data folder | `test_data_folder.py`, `test_desktop_pages.py`, `test_desktop_shell.py` | 5 |
| FR-32 Importing 1.0 data in the app | `test_import_1_0.py`, `test_journey_desktop.py` | 6 |
| FR-33 CSV files in the window | `test_export_in_app.py`, `test_web_pages_import_export.py` | 4 |
| FR-34 Backups | `test_backup_service.py`, `test_backups_page.py`, `test_desktop_shell.py` | 7 |
| FR-35 Restore | `test_backup_service.py`, `test_backups_page.py`, `test_journey_desktop.py`, `test_hardening.py` | 7 |
| FR-36 Logs and error windows | `test_app_log.py`, `test_app_errors.py`, `test_desktop_shell.py` | 9, 10 |
| FR-37 Settings and About | `test_desktop_pages.py`, `test_desktop_window.py` | 3, 5 |
| FR-38 Installing, updating and removing | `test_app_scripts.py` | 12 |
| FR-39 Terminal commands in 3.0 | `test_lock.py`, `test_serve.py`, `test_cli.py` | 13 |
| NFR-15 Local server protection | `test_launch_secret.py`, `test_web_security.py`, `test_hardening.py` | 13 |
| NFR-16 Self-contained app | `test_app_packaging.py`, `test_app_bundle.py` | 11 |
| NFR-17 Signing | `test_app_scripts.py` (the build's signature checks, with stand-ins) | 11 |
| NFR-18 Clean shutdown | `test_desktop_shell.py`, `test_local_server.py`, `test_journey_desktop.py` | 2, 13 |
| NFR-19 Architecture | `test_desktop_shell.py` (only the window module imports pywebview), `test_export_in_app.py` (the web app never imports the desktop package) | |
| NFR-20 Mac conventions | `test_desktop_window.py`, `test_web_pages_expenses.py` (delete asks first), `test_backups_page.py` (restore asks first) | 3 |
| NFR-21 Log privacy | `test_app_log.py`, `test_app_errors.py` | 9 |
| NFR-22 Testability | `test_desktop_shell.py` (a fake window and a real local server) | all |

## How the tests are written

- **Unit tests** check one function or class at a time with small, made-up
  expenses.
- **Service and storage tests** cover whole create, view, edit and delete flows,
  for example that changes survive recreating the service and that a corrupt
  data file is never overwritten.
- **CLI tests** run the `Cli` class with scripted input and captured output, and
  check prompts, re-prompting, confirmations and what is printed. One test runs
  `python -m pennytrack` end to end and checks that data persists.
- **Edge cases** include an empty data set, missing or corrupt files, invalid
  dates, zero and negative amounts, amounts at and above the
  maximum, unknown IDs, inclusive date and amount boundaries, and totals that
  would drift with `float`.
- **Failure paths** include tests where saving fails, to prove that a failed
  save changes nothing, and checks that temporary files are cleaned up.

All test data is synthetic. No real financial data is used anywhere.

## Known limitations

- Test coverage is not measured; no coverage tool is configured.
- The tests check the bytes of the CSV file (byte order mark, CRLF line endings,
  formula protection). They do not open the file in Excel or LibreOffice, so
  spreadsheet compatibility needs an occasional manual check.
- Behaviour that depends on operating-system file permissions can differ
  between Windows, macOS and Linux. CI runs on Linux only; the suite is also
  run on macOS before each change is committed. Windows is not tested.
- A few tests check a read-only database. They are skipped when the tests run
  as the root user, because root can write to any file.
- There are no performance tests. The design assumes thousands of records at
  most.
- There is no browser automation (ADR 0020). How pages look in each browser,
  keyboard and screen reader use, and the small JavaScript extras in `app.js`
  are checked by hand with the manual UI checklist,
  `docs/manual-ui-checklist.md`. Its first full run, on 2026-12-19 in Safari
  26.3.1 and Chrome 159, is recorded at the end of that file.
- Nothing drives the real Mac app automatically. The tests run its shell
  with a fake window, and the window, menus, dialogs, Dock, build, install
  and VoiceOver are checked by hand on the Mac with the manual app
  checklist, `docs/manual-app-checklist.md`, whose run log is at the end of
  that file (ADR 0027).
- CI runs on Linux without the desktop dependencies, so the tests that need
  pywebview or PyObjC, and the checks of the installed versions, run only on
  the Mac. The suite is run on the Mac before every commit.

## Hardening tests

- `tests/test_integration.py` crosses module boundaries: a full lifecycle
  across restarts, Ctrl+C during a save, an export and a half-finished form,
  a data path that is a folder, corrupt data, a complete scripted session of
  the real program, and a console that cannot encode non-ASCII text.
- `tests/test_regression.py` pins down specific edge cases: the amount
  ceiling, exact sums, leap days and year boundaries, consistent handling of
  upper and lower case, and CSV formula protection.

Ctrl+C is simulated by making `os.fsync` raise `KeyboardInterrupt` part-way
through a write. The tests then check that the original file is untouched and
that no temporary files are left behind.

## Web tests

`tests/test_web_app.py` covers the web app skeleton with Flask's test client
(`app.test_client()`), which sends requests to the app without starting a
server. Each test builds its own app on a database in pytest's `tmp_path`, so
no test touches `~/.pennytrack`. The tests add a few test-only routes to the
app to check that each kind of error becomes the right status code and format,
and that user text in error pages is escaped.

`tests/test_web_api.py` covers the expenses and categories API through the
test client, including the CSRF token, invalid input, paging, search, filters
and sorting. It stores synthetic expenses directly in the temporary database.
`tests/test_web_paging.py` covers the paging helper on its own.

`tests/test_web_api_budgets_and_files.py` covers budgets, reports, export and
import through the test client, with "today" fixed at 2026-12-17.
`tests/test_import_service.py` covers the shared import steps, and
`tests/test_export_download.py` checks that the download is byte-for-byte the
same as the file export.

## Web page tests

The pages are tested through the same test client, on a temporary database
with "today" fixed at 2026-12-17. They check the HTML the browser receives:
status codes, headings, form values kept after an error, the tables under each
chart, escaping of user text, and that a GET request never changes data.

The page test files are listed under [Test layout](#test-layout).

What a test cannot see, such as how a page looks or how a screen reader reads
it, goes on the manual UI checklist, `docs/manual-ui-checklist.md`
(ADR 0020).

## Server tests

`tests/test_serve.py` covers `pennytrack serve`: its options and their limits,
the database checks before it starts, a busy port, the messages it prints,
and that `pennytrack` with no command still opens the menu. Most tests use a
stand-in for Waitress, so no port is opened. One test runs the real command
in its own process on a free port, requests `/api/health` and the dashboard,
then stops it with SIGINT, as Ctrl+C does. That test runs on macOS and Linux
only.

`tests/test_local_server.py` covers the same server as the Mac app runs it:
started on a background thread on a free port, waited for, used over real
HTTP and stopped. It checks that stopping frees the port, does not wait for
idle connections, lets a running request finish and send its answer, and cuts
off a request that runs past the timeout.

## Break-in tests

`tests/test_break_in.py` uses the whole hosted website on a real Postgres. Sam
is signed in and tries to see or change what is Kim's, once or twice for every
address. `tests/test_isolation.py` does the same with the database alone.

- **The tests find the addresses themselves.** A new page, a new way to use one, or
  a second address for one fails until somebody writes an attack for it.
- **An attack worked** if Kim's rows changed, or if Sam's answer would be different
  without Kim's data. So a total, a count or the next free number may not give
  anything away either, and Kim's expense looks like one that nobody has.
- **Two layers, one at a time.** The attacks run with everything on, with code that
  asks for the wrong account, and with Postgres's rules switched off. None may
  work. With both broken, one must work at every address that shows or changes
  data, or the attacks prove nothing.
- **People who may not come in any more.** After signing out, after a day without
  use and after a block, the browser still has its cookie. Every address that
  needs an account must refuse it.

**To add a page or an API address,** add a line to `FOR_MEMBERS` in that file: the
method, the address, and how somebody would use it to get at another member's data.
If it works without an account, it goes in `FOR_EVERYBODY`. If it shows nothing that
anybody recorded, it goes in `SHOW_NO_DATA` as well.

What these tests do not cover: they do not measure how long an answer takes, and
they do not replace the security review in step 33.

## Many requests at once

`tests/test_many_at_once.py` uses the hosted website on a real Postgres (NFR-32).

- **Known races, one by one.** A test holds one request at the worst moment and lets
  another one in. These do not depend on luck.
- **A crowd.** Eight browsers use one account at the same moment. Each does 20
  things: add, edit, delete, click twice, send an outdated edit, and import good, bad
  and shared files. They write down what the website promised. At the end, every
  description, amount and number must match, and so must the total.
- **Watchers.** Two more browsers look all the time. At every moment, an import is
  there as a whole or not at all, and numbers are unique. Lists are in order, and the
  parts of a report add up to its total.

The crowd does the same things in every run, but the computer decides which request
comes first. So it can find a problem in one run and not in the next. When it finds
one, write a test for exactly that race.

The website has four connections, here as on the host, so at most four requests use
the database at the same moment. The load test in step 32 measures how long people
wait. These tests do not.

## Desktop shell tests

`tests/test_desktop_shell.py` runs the Mac app's shell (`desktop/shell.py`)
with a fake window, as ADR 0027 decided. Everything else is real: the data
folder, the lock, the database, the automatic backup, the app log, and the
local server on a free port, used over HTTP the way the window uses it. HOME
points at a temporary folder, so a mistake cannot reach `~/.pennytrack` or
`~/Library/Logs`. `tests/test_desktop_window.py` checks the window module's
own logic, such as the menu bar, with stand-ins. The four tests that need the
real pywebview and PyObjC are skipped where they are not installed, so they
run on the owner's Mac and are skipped in CI.

What only a person can check, such as the real window, its buttons and the
alerts, is in the manual app checklist, `docs/manual-app-checklist.md`.

## Journey tests

A journey test follows what a person does across several features and checks
that every part agrees: the menu, the pages, the JSON API, the CSV files and
the database (ADR 0020). The journeys keep CSRF protection on, as
`pennytrack serve` does, and send forms the way a browser does: open the
page, take its token, then post the form. "Today" is fixed at 2026-12-17, and
all data is synthetic.

| Test file | Journey |
|---|---|
| `tests/test_journey_upgrade.py` | A 1.0 user runs `pennytrack migrate-json`. The report, the menu, the pages, the API and the reports match the JSON file, which is unchanged. New IDs continue after the highest one, a second run is refused, and the sample file in `examples/` gives the totals shown in `docs/demo.md` |
| `tests/test_journey_import_export.py` | `import-csv` without and with `--apply`, then the web app. A preview imported once through the page, with duplicates skipped or included. One bad row changes nothing in the CLI, the page or the API. An export imports into a new database unchanged |
| `tests/test_journey_budgets.py` | Budgets set through the forms and the API follow every added, edited and deleted expense: OK, Approaching at exactly 80% and at exactly 100%, Exceeded, and back. A later change leaves earlier months alone, and a new category can have a budget before any spending |
| `tests/test_journey_everyday.py` | A category, an expense, an edit, a currency symbol and a delete through the forms. Forms and API changes without a valid token are refused and change nothing. A form opened before a restart asks for a reload |
| `tests/test_journey_awkward_data.py` | Every page with HTML-like text, quotes, accents, formula text, the largest amount, two pages of expenses and a currency symbol that looks like a tag: each page opens, shows user text escaped and has one main heading |
| `tests/test_journey_real_server.py` | The real `pennytrack serve` in its own process, used over HTTP with cookies: a script and a form both save, a change without a token and a request sent to another website's name are both refused, the cookie is named after the port, Ctrl+C stops it, and the data is in the database. macOS and Linux only |

The journeys use the shared tools in `tests/helpers.py`. To run only the
journeys:

```bash
python -m pytest -k journey
```

## Demo data and the manual checklist

`scripts/make_demo_database.py` builds a throwaway database of synthetic
expenses for the manual UI checklist, `docs/manual-ui-checklist.md`. It dates
the data relative to today and shows every state worth checking by eye:
budgets that are OK, Approaching and Exceeded, four pages of expenses, more
categories than a chart shows, and all three kinds of category. It refuses to
write over an existing file or inside `~/.pennytrack`.
`tests/test_demo_database.py` checks those states and the refusals, so the
checklist's data stays right.

```bash
python scripts/make_demo_database.py
python scripts/make_demo_database.py /tmp/other-demo.db --today 2026-12-17
```

The first command writes `/tmp/pennytrack-demo.db`. The second writes
another file, dated as if today were 17 December 2026.

## The download checklist

What a person who downloads PennyTrack sees cannot be tested in CI: it
depends on macOS's Gatekeeper, on Archive Utility and on the person's
account. These checks are run by hand on a Mac before each release
(requirements-v3.1 FR-40 to FR-44, ADR 0032). The messages below are the
ones macOS 26.3.1 showed on the owner's Mac on 22 December 2026; write down
any difference, because the user guide quotes them.

### Making the download to check

Build and package from a clean commit (`docs/installing.md`, "Making the
release download"): `zsh scripts/package_release.zsh --test` before the
release, or the release zip itself, downloaded from the release page in
Safari. To simulate a download on the build Mac, copy the zip and its
`.sha256` file into a new folder that iCloud does not sync (not the Desktop
or Documents when "Desktop & Documents Folders" is on), mark the zip as
downloaded the way a browser does, and open it with Archive Utility, as a
double-click in Finder does:

```bash
xattr -w com.apple.quarantine "0083;$(printf %x "$(date +%s)");Safari;$(uuidgen)" PennyTrack-*.zip
open -a "Archive Utility" PennyTrack-*.zip
```

Quit any PennyTrack that is running first: a second copy would only bring
the running one's window to the front.

### Checks

1. **Checksum.** `shasum -a 256 -c` on the `.sha256` file prints the zip's
   name and `OK`.
2. **Unpacked app.** Archive Utility puts `PennyTrack.app` next to the zip.
   `xattr -p com.apple.quarantine PennyTrack.app` shows the quarantine
   mark, `codesign --verify --deep --verbose PennyTrack.app` says "valid on
   disk" and "satisfies its Designated Requirement", and
   `spctl --assess --type execute PennyTrack.app` says `rejected` (the app
   is not notarised). Unpacked in a folder that iCloud syncs, the app had
   `com.apple.FinderInfo` and a `com.apple.fileprovider` attribute, and the
   `--strict` verification failed with "resource fork, Finder information,
   or similar detritus not allowed" while the plain one passed; write down
   what `--strict` says in a folder iCloud does not sync.
3. **First double-click.** A message "“PennyTrack.app” Not Opened" says
   "Apple could not verify “PennyTrack.app” is free of malware that may harm
   your Mac or compromise your privacy." with the buttons **Done** and
   **Move to Bin**. Click **Done**.
4. **System Settings.** In System Settings > Privacy & Security, the
   Security section shows "“PennyTrack.app” was blocked to protect your
   Mac." with an **Open Anyway** button. Click **Open Anyway**.
5. **Confirm.** A message "Open “PennyTrack.app”?" says "Apple is not able
   to verify that it is free from malware that could harm your Mac or
   compromise your privacy. Don’t open this unless you are certain it is
   from a trustworthy source." with **Move to Bin** (the highlighted button), **Open Anyway** and
   **Done**. Click **Open Anyway** with the mouse.
6. **Approve.** A Privacy & Security prompt asks to approve with an
   administrator's Touch ID or password (**Use Password…**, **Cancel**).
   Approve it. A standard account needs an administrator to do this.
7. **PennyTrack opens** in its window.
8. **Second open.** Quit with Cmd+Q, double-click PennyTrack again: it
   opens with no message.

In a clean macOS user account with no `~/.pennytrack`, before a release,
also: add a synthetic expense, quit, open again and see it; replace the app
with a newer test build as the user guide says and see the expense still
there; and remove the app as the user guide says.

### Run log

| Date | macOS | Download | Checks | Result | Notes |
|---|---|---|---|---|---|
| 2026-12-22 | 26.3.1 (a) | Test package from 67ecbc2, simulated (quarantine set as above, Archive Utility) | 1 to 8 | Pass | Step 7 of 3.1, the owner's account, run twice with a fresh copy, with pictures of the messages in checks 3 to 6. Unpacked on a Desktop synced with iCloud, so check 2's `--strict` verification failed on Finder's `com.apple.FinderInfo` while the plain verification passed; the same zip unpacked with `ditto` passed `--strict` in the packaging script. The clean-account checks were not run (Step 11). |
| 2026-12-22 | 26.3.1 (a) | The v3.1.0 release from GitHub (8fd3381), downloaded with Safari in a new administrator account with no `~/.pennytrack`; then a 3.1.1 test package from c87da83 (a throwaway commit that changed only the version, never pushed), copied from the Mac's Shared folder with the download mark set | 1 to 8 and the clean-account checks except removing | Pass, except the update (see notes) | Step 11 of 3.1, following only the release notes and the user guide. The repository was still private, so the account signed in to GitHub to reach the release page and signed out before downloading. The checksum check printed OK. macOS showed the same four messages as the user guide's pictures. A synthetic expense was still there after quitting and opening again. After updating, the tester reported that About PennyTrack said 3.1.1 and the expense was still there; afterwards `/Applications` still held the released 3.1.0, so the 3.1.1 copy had not replaced the app in Applications. Removing the app was not tried. |

## Retaking the screenshots

The screenshots in `docs/images/` are used by the README and the user guide.
They are all made from the demo database, dated as if today were 17 December
2026, and in light appearance unless the name says dark. The three
`app-*.png` images show the Mac app's window; the others show the pages in
Google Chrome.

### The Mac app's window

`app-dashboard.png`, `app-backups.png` and `app-restore.png` are pictures of
the real window, taken with `screencapture`, which comes with macOS. Set the
Mac to Light in System Settings > Appearance, then in the project folder
make a throwaway demo data folder:

```bash
rm -rf /tmp/pennytrack-shots-app
mkdir -p /tmp/pennytrack-shots-app
python scripts/make_demo_database.py /tmp/pennytrack-shots-app/pennytrack.db --today 2026-12-17
```

Open the app on it in a second Terminal tab:

```bash
python -m pennytrack.desktop --data-folder /tmp/pennytrack-shots-app
```

For each picture, show the page in the window (the Dashboard; Backups, with
the automatic backup made at launch; then Restore on that backup, stopping
at the confirmation page), and in the first tab run the matching line, then
click inside the PennyTrack window. `screencapture` offers every window,
Terminal's too, and highlights the one it will take, so check that it is
PennyTrack's:

```bash
screencapture -i -w -o -x docs/images/app-dashboard.png
screencapture -i -w -o -x docs/images/app-backups.png
screencapture -i -w -o -x docs/images/app-restore.png
```

`-w` takes one window, `-o` leaves out its shadow and `-x` makes no sound.
macOS may ask to let Terminal record the screen. The pictures are taken at
the screen's full resolution; make each at most 1200 pixels wide, so the
repository stays small:

```bash
sips --resampleWidth 1200 docs/images/app-dashboard.png docs/images/app-backups.png docs/images/app-restore.png
```

Press Cancel on the confirmation page and quit the app with Cmd+Q. Open
every picture and look at it before you commit it: the three pictures
first committed in 3.0 showed Terminal instead of the app, and were retaken
in 3.1.

### The pages in Chrome

These are taken with Google Chrome running headless (without a window) on a
Mac. Retake them after a change to how the pages look, then look at every
image before you commit it: a picture of the right size can still show a page
that does not fit.

Make a fresh demo database and start the web app on port 8799 in a second
Terminal tab. The script refuses to overwrite an existing file, so the first
command removes the old demo copy:

```bash
rm -f /tmp/pennytrack-shots.db
python scripts/make_demo_database.py /tmp/pennytrack-shots.db --today 2026-12-17
pennytrack serve --db-file /tmp/pennytrack-shots.db --port 8799
```

Then, in the first tab, from the project folder:

```bash
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BASE="http://127.0.0.1:8799"
"$CHROME" --headless --hide-scrollbars --user-data-dir=/tmp/pennytrack-shots-chrome \
  --blink-settings=preferredColorScheme=1 --window-size=1280,1500 \
  --screenshot="$PWD/docs/images/dashboard.png" \
  "$BASE/?month=2026-12&compare=2026-11&from=2026-06&to=2026-12"
"$CHROME" --headless --hide-scrollbars --user-data-dir=/tmp/pennytrack-shots-chrome \
  --blink-settings=preferredColorScheme=0 --window-size=1280,1500 \
  --screenshot="$PWD/docs/images/dashboard-dark.png" \
  "$BASE/?month=2026-12&compare=2026-11&from=2026-06&to=2026-12"
"$CHROME" --headless --hide-scrollbars --user-data-dir=/tmp/pennytrack-shots-chrome \
  --blink-settings=preferredColorScheme=1 --window-size=1280,1100 \
  --screenshot="$PWD/docs/images/expenses.png" "$BASE/expenses"
"$CHROME" --headless --hide-scrollbars --user-data-dir=/tmp/pennytrack-shots-chrome \
  --blink-settings=preferredColorScheme=1 --window-size=1280,1300 \
  --screenshot="$PWD/docs/images/budgets.png" "$BASE/budgets?month=2026-12"
"$CHROME" --headless --hide-scrollbars --user-data-dir=/tmp/pennytrack-shots-chrome \
  --blink-settings=preferredColorScheme=1 --window-size=500,900 \
  --screenshot="$PWD/docs/images/add-expense-narrow.png" "$BASE/expenses/new"
```

Stop the web app with Ctrl+C when you are done.

- **Ask for light or dark.** Headless Chrome on a Mac follows the Mac's
  appearance, so each command says which to use:
  `preferredColorScheme=1` is light and `0` is dark.
- **Narrow pages are 500 pixels wide.** Below 640 pixels the pages use one
  column, and below 1024 pixels the links are behind the Menu button.
  Headless Chrome on a Mac drew a 390-pixel window wider than 390 pixels and
  cut it off; 500 pixels shows the whole page.
- **The Add expense form shows today's real date**, in your Mac's date format,
  because the form fills in today. The demo data is dated by `--today`.
- `--user-data-dir` keeps the screenshot runs away from your own Chrome
  profile. It can be deleted afterwards.
