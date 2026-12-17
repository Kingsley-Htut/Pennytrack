# 0014: JSON API conventions and CSRF tokens for the API

## Status

Accepted (2026-12-17)

Related: ADR 0013 (web app skeleton), requirements FR-02, FR-22 and NFR-03,
ui-design section 6.4, issue #39.

## Context

ADR 0013 left open how API requests that change data are protected. A browser
lets any website send requests to 127.0.0.1, so without protection a page open
in another tab could add or delete expenses. The HTML forms already carry the
CSRF token from Flask-WTF. The API also needs fixed rules for money, dates,
paging and errors before Steps 20 to 22 build on it.

## Options considered

- A. API requests that change data send the same CSRF token in an
  `X-CSRFToken` header. Scripts get it from `GET /api/csrf-token`.
- B. Exempt the API from the token and require a JSON content type, which a
  plain cross-site form cannot send without the browser asking permission.
- C. Both A and B.

## Decision

- Option A. One protection rule for the whole app. Another website cannot read
  the token, because PennyTrack sends no CORS headers that would allow it. B
  relies on browser behaviour rather than a secret, and C adds rules for little
  extra gain in a single-user local app.
- `POST` and `PATCH` bodies must still be a JSON object, so mistakes get a
  clear message.
- Amounts are strings such as `"12.50"`. A JSON number is refused, because it
  would arrive as a binary float. Dates are `YYYY-MM-DD` strings.
- Unknown, missing and null fields are refused, and the message names them.
- The expense list is paged, 25 per page, with `?page=N` (FR-02, ui-design
  6.4). A page past the end is empty, not an error.
- Creating something returns 201, with a `Location` header for an expense.
  Deleting an expense returns the deleted expense.
- Search, filters and sort call `ExpenseService.find_expenses` unchanged, so
  matching and tie-breaking are the same as in the menu.

## Consequences

- Scripts must fetch a token, keep the session cookie it comes with, and send
  both. A token stops working when the server restarts.
- All CSRF handling is done by Flask-WTF in one place.
- Clients cannot send amounts as JSON numbers. This is deliberate (NFR-01).
