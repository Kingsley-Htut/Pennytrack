# 0003: Use Decimal for money

## Status

Accepted

## Context

PennyTrack stores and sums money. Binary floating point cannot represent most
decimal fractions exactly (`0.1 + 0.2 != 0.3`), so repeated arithmetic drifts.

## Alternatives considered

- **float**: simple, but inexact. Rejected.
- **Integer cents**: exact, but every input, output and report needs
  conversion, which is easy to get wrong and hides the data from readers.
- **Decimal**: exact decimal arithmetic in the standard library.

## Decision

Use `decimal.Decimal` for all money. Amounts are parsed from strings, never
from floats. They must be positive, with at most two decimal places, and are
normalised to two places. Amounts are stored in JSON as decimal strings.
Values with more precision are rejected rather than silently rounded.

## Consequences

- Sums and averages are exact.
- Callers must pass strings or `Decimal`, never `float`.
- Single currency with two decimal places only; currencies with other minor
  units are out of scope for v1.0.
