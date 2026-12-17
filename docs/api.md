# PennyTrack JSON API

The JSON API is part of PennyTrack's local web app. It is only reachable from
your own computer, and it has no login, because PennyTrack 2.0 is for a single
local user. This page covers expenses and categories. Budgets, reports, import
and export are added in Step 20. Design decisions: ADR 0013 and ADR 0014.

## Conventions

- Requests and replies are JSON. `POST` and `PATCH` bodies must be a JSON
  object sent with `Content-Type: application/json`.
- Amounts are strings with at most two decimal places, such as `"12.50"`. A
  JSON number such as `12.5` is refused, because it would arrive as an inexact
  binary float.
- Dates are `YYYY-MM-DD` strings.
- Unknown, missing and null fields are refused with a message that names them.
- Errors look like this:

      {"error": {"status": 404, "title": "Not found", "message": "No expense with ID EXP-0099."}}

  400 means invalid input, 404 an unknown expense or address, 405 a method the
  address does not accept, 503 a database problem and 500 an unexpected fault.

## The CSRF token

Every `POST`, `PATCH` and `DELETE` must send a token in an `X-CSRFToken`
header, together with the session cookie that came with the token. Get both
from `GET /api/csrf-token`, which replies `{"csrf_token": "..."}`. A token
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
