# PennyTrack JSON API

The JSON API is part of PennyTrack's local web app. It is only reachable from
your own computer, and it has no login, because PennyTrack is for a single
local user. In the Mac app only the app's own window can use it (ADR 0026), so
scripts use the API through `pennytrack serve`. It covers expenses, categories, budgets, reports, settings, CSV
export and CSV import. Design decisions: ADR 0013, ADR 0014, ADR 0015 and
ADR 0018.

## Conventions

- Requests and replies are JSON, except CSV import (a file upload) and CSV
  export (a file download). `POST` and `PATCH` JSON bodies must be a JSON
  object sent with `Content-Type: application/json`.
- Amounts are strings with at most two decimal places, such as `"12.50"`. A
  JSON number such as `12.5` is refused, because it would arrive as an inexact
  binary float.
- Dates are `YYYY-MM-DD` strings. Months are `YYYY-MM` strings.
- Unknown, missing and null fields are refused with a message that names them.
- Errors look like this:

      {"error": {"status": 404, "title": "Expense not found", "message": "No expense with ID EXP-0099."}}

  400 means invalid input, 404 an unknown expense or address, 405 a method the
  address does not accept, 413 a request that is too large, 503 a database
  problem and 500 an unexpected fault.
- Requests must be sent to `127.0.0.1` or `localhost`, with any port. A
  request with any other name in its `Host` header gets a 400 error titled
  "Wrong address". This stops other websites from reading the API through
  DNS rebinding (ADR 0021).
- In the Mac app, every request also needs the launch cookie that its window
  gets at start. Without it the API answers 403 "Not this window"
  (ADR 0026). `pennytrack serve` has no launch cookie.

## The CSRF token

Every `POST`, `PATCH` and `DELETE` must send a token in an `X-CSRFToken`
header, together with the session cookie that came with the token. Get both
from `GET /api/csrf-token`, which replies `{"csrf_token": "..."}`. Under
`pennytrack serve`, the cookie is named `pennytrack_` followed by the port,
such as `pennytrack_8765`. A token
stops working when the server restarts. A request with a missing or old token
gets a 400 error that asks you to reload; fetch a new token and try again.

## Endpoints

| Method and address | Does | Success |
| --- | --- | --- |
| `GET /api/health` | Checks the app can read its database | 200 |
| `GET /api/csrf-token` | Gives a CSRF token | 200 |
| `GET /api/expenses` | Lists expenses (see below) | 200 |
| `POST /api/expenses` | Adds an expense. All four fields are required. | 201, with a `Location` header |
| `GET /api/expenses/EXP-0001` | Returns one expense | 200 |
| `PATCH /api/expenses/EXP-0001` | Changes only the fields sent | 200 |
| `DELETE /api/expenses/EXP-0001` | Deletes an expense and returns it | 200 |
| `GET /api/categories` | Lists categories, sorted ignoring case | 200 |
| `POST /api/categories` | Adds a custom category: `{"name": "Pets"}` | 201 |
| `GET /api/budgets` | Budget status for a month | 200 |
| `GET /api/budgets/changes` | Every stored budget change, oldest month first | 200 |
| `POST /api/budgets` | Sets a budget from a month onward | 200 |
| `POST /api/budgets/stop` | Stops a budget from a month onward | 200 |
| `GET /api/reports` | Summary, category totals and monthly totals | 200 |
| `GET /api/export` | Downloads expenses as a CSV file | 200 |
| `POST /api/import/preview` | Checks a CSV file and saves nothing | 200 |
| `POST /api/import` | Imports a CSV file | 200 |
| `GET /api/settings` | The currency symbol, the database file and the version | 200 |
| `PATCH /api/settings` | Changes the currency symbol: `{"currency_symbol": "AUD"}` | 200 |

An expense looks like this:

    {"id": "EXP-0001", "date": "2026-12-17", "amount": "12.50", "category": "Food", "description": "Lunch"}

## Listing expenses

All query parameters are optional. Empty values are ignored.

| Parameter | Meaning |
| --- | --- |
| `q` | Text search on ID, description or category |
| `start`, `end` | Date range, inclusive, `YYYY-MM-DD` |
| `category` | One category, compared ignoring case |
| `min`, `max` | Amount range, inclusive |
| `sort` | `date` (default) or `amount` |
| `order` | `asc` (default) or `desc` |
| `page` | Page number, from 1. 25 expenses per page. |

The reply holds one page:

    {"expenses": [...], "page": 1, "per_page": 25, "total": 30, "pages": 2}

A page past the end has an empty `expenses` list.

## Budgets

Set a budget with `POST /api/budgets`:

    {"category": "Food", "amount": "300.00", "effective_from": "2026-12"}

`category` is always required. Use `null` for the overall monthly budget.
`effective_from` is optional and defaults to the current month. Earlier months
keep their old amounts, and setting the same budget for the same month again
replaces that month's amount.

Stop a budget with `POST /api/budgets/stop`, for example
`{"category": "Food", "effective_from": "2027-01"}`. This is refused if that
budget is not running in that month.

`GET /api/budgets?month=2026-12` (default: the current month) replies:

    {"month": "2026-12", "budgets": [{"category": null, "amount": "500.00", "spent": "110.00", "remaining": "390.00", "percent_used": 22, "status": "OK"}]}

`status` is `OK`, `Approaching` or `Exceeded`, worked out from the exact
amounts (requirements section 5). `percent_used` is rounded down and is for
display only. `remaining` is negative when a budget is exceeded.

## Reports

`GET /api/reports` takes optional `start` and `end` dates and replies:

    {"summary": {"count": 3, "total": "160.00", "average": "53.33", "minimum": "30.00", "maximum": "80.00"},
     "by_category": [{"category": "Food", "count": 2, "total": "130.00"}],
     "by_month": [{"month": "2026-12", "count": 2, "total": "110.00"}]}

With no expenses, `average`, `minimum` and `maximum` are `null`.

## Export

`GET /api/export` takes optional `start` and `end` dates and downloads
`pennytrack-export.csv`. The file is the same as the menu's export: UTF-8 with
a byte order mark, the columns `id,date,amount,category,description`, and rows
ordered by date, then ID. Nothing is written on the server.

## Import

Send the file as `multipart/form-data` in a field named `file`. It must be
UTF-8 and at most 5 MiB. The columns are `date`, `amount`, `category` and
`description` in any order; an `id` column is ignored.

1. `POST /api/import/preview` checks every row and saves nothing. It replies
   with counts (`rows_read`, `new`, `duplicates`), `can_import`, every invalid
   row in `errors` (with its row number and reason), and every valid row in
   `rows`, with `duplicate_of` set for duplicates.
2. `POST /api/import` saves the file. Duplicates are skipped unless you also
   send the form field `include_duplicates=true`. One invalid row blocks the
   whole import with a 400 error, and nothing is saved.

Before saving, PennyTrack backs up the database next to itself, for example
`pennytrack.db.pre-import-0001.bak`, and keeps the newest five such backups.
The reply is:

    {"imported": 2, "ids": ["EXP-0001", "EXP-0002"], "backup": "/path/to/pennytrack.db.pre-import-0001.bak"}

When there is nothing to import, `imported` is 0 and `backup` is `null`.

## Settings

`GET /api/settings` replies:

    {"currency_symbol": "$", "database": "/path/to/pennytrack.db", "version": "3.1.0"}

`PATCH /api/settings` with `{"currency_symbol": "AUD"}` changes the symbol and
replies with the same object. The symbol is trimmed and must be 1 to 5
characters, with no digits or spaces. Only `currency_symbol` can be changed.
The symbol is for display on the web pages only: amounts in the API, in CSV
files and in the terminal menu stay plain numbers (ADR 0018).

## Trying it with curl

Start the web app with `pennytrack serve`, then use a second Terminal window.
The examples use the default address, `http://127.0.0.1:8765`.

Reading needs no token:

    curl http://127.0.0.1:8765/api/health
    curl "http://127.0.0.1:8765/api/expenses?category=food&sort=amount&order=desc"

A change needs the CSRF token and the session cookie that comes with it. This
saves the cookie in `cookies.txt` and the token in `TOKEN`:

    TOKEN=$(curl -s -c cookies.txt http://127.0.0.1:8765/api/csrf-token | python3 -c "import json, sys; print(json.load(sys.stdin)['csrf_token'])")

Then send both with the request:

    curl -b cookies.txt -H "X-CSRFToken: $TOKEN" -H "Content-Type: application/json" \
      -d '{"date": "2026-12-17", "amount": "12.50", "category": "Food", "description": "Lunch"}' \
      http://127.0.0.1:8765/api/expenses

The reply is the new expense with its ID. Delete `cookies.txt` when you are
done. After PennyTrack restarts, fetch a new token.
