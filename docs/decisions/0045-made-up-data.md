# 0045: Made-up data is marked when it is added

## Status

Accepted (2026-12-30)

Related: ADR 0035 (rules in Postgres), ADR 0044 (importing everything),
requirements-v4 FR-57.

## Context

Somebody who looks at PennyTrack for the first time sees empty pages. A member can fill
the account with made-up data and take it away again. Neither may touch anything of
their own.

## Options considered

What is added:

- A. **Expenses and a few budgets.** The dashboard and the budgets have something to
  show.
- B. Expenses only.

When:

- C. **Only in an account without expenses.** Made-up amounts never slip into totals that
  somebody relies on.
- D. At any time.

What happens to a made-up expense or budget that somebody changes:

- E. **It becomes their own.** Nothing that somebody typed is deleted.
- F. It is removed with the others.

## Decision

Options A, C and E, online only.

- Migration 0008 adds a mark, `made_up`, to expenses and budget changes. It is set when a
  row is added and taken away by every change. A row is never recognised by its text: a
  member may really buy "Weekly groceries".
- The 98 expenses and 5 budget changes are dated relative to the member's day. The script
  for a demo database uses the same expenses. Budgets are added only if there are none.
- The dashboard says that there is made-up data. Before removing it, a page says how
  much will be deleted.
- Until now, the website had no right to delete a budget. It gets it for marked ones
  only: a restrictive rule in Postgres refuses every other, whatever the code asks.

## Consequences

- An export holds made-up data without the mark. After an import it counts as the
  member's own.
- A file with everything cannot be imported while there are made-up expenses. The page
  says so.
- An import of a CSV file, or an expense added by hand, may come next to made-up data.
  Totals then include both, and the dashboard says so.
- Going back before migration 0008 keeps the rows and loses the marks.
