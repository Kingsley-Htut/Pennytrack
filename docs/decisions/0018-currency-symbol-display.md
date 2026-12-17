# 0018: How the currency symbol is shown

## Status

Accepted (2026-12-17)

Related: ADR 0003 (Decimal money), ADR 0004 (CSV export), ADR 0008 (SQLite
schema and the settings table), ADR 0014 (API conventions), requirements FR-21
and FR-22, issue #42.

## Context

FR-21 asks for one currency symbol, such as `$`, `€`, `£` or `AUD`, that
changes how amounts are shown but never converts them. Migration 1 already
stores `currency_symbol` = `$` in the `settings` table (ADR 0008), but nothing
read it. Three questions needed an answer: where the symbol appears, how an
amount is written with it, and which symbols are accepted.

## Options considered

Where it appears:

- A. On every amount on the web pages: tables, cards, chart sentences, budget
  labels, banners and the import preview.
- B. Once per page, as a note such as "Amounts in $".

How it is written:

- A. Always before the number, with fixed spacing rules.
- B. Before or after the number, as another setting.

Which symbols are accepted:

- A. 1 to 5 characters, with no digits and no spaces.
- B. Any text up to 10 characters.

## Decision

Option A for all three.

- The symbol goes before the number. A symbol with a letter in it, such as
  `AUD`, `R$` or `kr.`, is followed by a space; others are not:
  `$1,234.50`, `€1,234.50`, `AUD 1,234.50`. The minus sign comes first:
  `-$12.50`. The dashboard's change column keeps its plus sign: `+$112.50`.
- `pennytrack.web.formatting.format_amount(amount, symbol)` writes every
  amount. The pages read the symbol once per request and pass it to the
  `amount` template filter and to the chart sentences, so the formatting
  functions stay pure.
- The symbol appears only where an amount is shown to be read. Fields you type
  into, CSV files, the JSON API and the terminal menu keep plain numbers, so
  files, scripts and the 1.0 menu do not change.
- A symbol is trimmed and must be 1 to 5 characters, with no digits (they
  would read as part of the amount), spaces or invisible characters.
- The JSON API gains `GET /api/settings` and `PATCH /api/settings`, because
  FR-22 says the API offers everything the pages do.

## Consequences

- Every page that shows amounts reads one row from the `settings` table per
  request.
- Symbols that are normally written after the number, such as `kr` in
  Sweden, are still shown before it. This is a known limitation.
- Amounts still always have two decimal places (ADR 0003), whatever the
  symbol.
- Tests that check exact amount text include the default `$`.
