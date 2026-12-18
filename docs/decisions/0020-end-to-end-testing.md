# 0020: End-to-end tests without a browser driver

## Status

Accepted (2026-12-18)

Related: ADR 0005 (Flask with server-rendered pages), ADR 0013 (web app
skeleton and CSRF), ADR 0019 (`pennytrack serve`), requirements NFR-03,
NFR-05 and NFR-10, issue #43.

## Context

By Step 26 every part of PennyTrack 2.0 had its own tests: 1,333 of them,
each checking one page, one API route or one module. No test followed what a
person actually does across several features, such as migrating 1.0 data and
then using budgets, or exporting from one database and importing into
another. Most page tests also switched CSRF protection off, so the forms
were rarely tested the way `pennytrack serve` runs them.

The project rules ask for integration tests, for UI behaviour to be tested
"where practical and a manual checklist where not", for dependencies to be
few and justified, and for tests that are deterministic and never touch
real data. The pages are rendered on the server and work without
JavaScript. `app.js` only adds three small extras: focus on the error
summary, a busy label on the buttons of the import forms, and resetting
those buttons after the Back button.

## Options considered

- A. Journey tests through Flask's test client with CSRF on, the CLI through
  `main()`, and one test against the real Waitress server using Python's own
  `urllib`. What a test cannot see goes on a manual checklist.
- B. Add Playwright and drive a real Chromium browser.
- C. Add Selenium with a matching ChromeDriver.

## Decision

Option A.

- The journeys live in `tests/test_journey_*.py`, one file per journey:
  upgrading from 1.0, import and export, budgets, everyday use, awkward data,
  and the real server. Each follows a person's steps across features and
  checks that the menu, the pages, the JSON API, the CSV files and the
  database agree.
- They keep CSRF protection on, as `pennytrack serve` does. Forms are sent
  the way a browser sends them: open the page, take its token, post the form.
- Their shared tools are in `tests/helpers.py`. The older test files keep
  their own copies of the same helpers until the Step 30 review.
- The real-server journey starts `python -m pennytrack serve` in its own
  process on a free port, talks to it with cookies, and stops it with SIGINT,
  as Ctrl+C does. Like the existing server test, it runs on macOS and Linux
  only.
- Every journey uses synthetic data in pytest's temporary folders.
- How pages look, keyboard and screen reader use, zoom, narrow screens, light
  and dark mode, and the three JavaScript extras are checked by hand with
  the manual UI checklist (Step 27b).

## Consequences

- No new dependency and no browser download. The 68 journey tests add about
  a second to a test run, and CI is unchanged.
- The JavaScript extras are not tested automatically. If `app.js` grows
  beyond small extras, this decision should be revisited.
- Rendering differences between Safari, Chrome and Firefox are found only by
  the manual checklist.
- A journey test can fail because of a change anywhere along its path. The
  focused tests for each part still show where the problem is.
