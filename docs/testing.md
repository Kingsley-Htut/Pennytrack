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
request. It installs `requirements-dev.txt` on Ubuntu with Python 3.11 and
3.13, then runs `ruff check .`, `ruff format --check .` and `pytest`.

## Test layout

| Test file | Covers |
|---|---|
| `tests/test_validation.py` | Amount, date, text and ID parsing and their error cases |
| `tests/test_models.py` | `Expense` construction, immutability, normalisation and ID generation |
| `tests/test_storage.py` | JSON load and save, round trips, corrupt files, safe writes |
| `tests/test_services.py` | Add, get, list, update, delete and categories, including failing saves |
| `tests/test_queries.py` | Search, filter, sort and the combined `find_expenses` |
| `tests/test_reporting.py` | Summary, category totals and monthly totals |
| `tests/test_export.py` | CSV bytes, ordering, formula protection, overwrite and temp-file handling |
| `tests/test_cli.py` | Menu flows with scripted input, error handling and an end-to-end run |
| `tests/test_package.py` | The package exposes a version |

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
  between Windows, macOS and Linux. CI runs on Linux only.
- There are no performance tests. The design assumes thousands of records at
  most.
- There is no browser automation (ADR 0020). How pages look in each browser,
  keyboard and screen reader use, and the small JavaScript extras in `app.js`
  are checked by hand.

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

| Test file | Covers |
|---|---|
| `tests/test_web_layout.py` | The shared layout, navigation, home link, banners and components |
| `tests/test_design_tokens.py` | Colour contrast in both themes, no raw colours in stylesheets, and no inline styles, inline scripts or outside addresses in any template |
| `tests/test_web_pages_expenses.py` | The expense list, search, filters, sorting, paging, add, edit and delete |
| `tests/test_web_pages_budgets.py` | The Budgets page, setting and stopping budgets, and the history table |
| `tests/test_web_dashboard.py` | The dashboard: figures, alerts, the four charts and their tables, and the month choices |
| `tests/test_web_pages_reports.py` | The Reports page: date ranges, the quick range links, the figures and tables, and the CSV download link |
| `tests/test_web_pages_import_export.py` | The Import / Export page: export with dates, the preview's counts and tables, errors that block an import, the duplicate choices, importing once, and previews that expired or no longer match |
| `tests/test_import_view.py` | The preview's counts, captions and button labels, and the message after an import |
| `tests/test_import_drafts.py` | The store of previewed imports: one use each, expiry, the limit of 5 and safe codes |
| `tests/test_web_pages_categories.py` | The Categories page: each category's kind and expense count, the links to those expenses, and adding a custom category |
| `tests/test_category_usage.py` | Where each category comes from and how many expenses use it, matched ignoring case |
| `tests/test_web_pages_settings.py` | The Settings page, `GET` and `PATCH /api/settings`, and the currency symbol on every page, in banners and in the import preview |
| `tests/test_settings.py` | Which currency symbols are accepted, storing them in SQLite, and how amounts and chart sentences are written with a symbol |
| `tests/test_budget_bar.py` | The budget bar measurements |
| `tests/test_budget_month.py` | Moving between months with `Month.plus` |
| `tests/test_charts.py` | Chart measurements, the "other categories" rule, filled-in months and the one-sentence findings |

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

`tests/helpers.py` holds the tools the journeys share. To run only the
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
