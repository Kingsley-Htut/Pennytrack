# PennyTrack architecture

This document describes the code as it is today. If it ever disagrees with the
source, the source is right and this file needs fixing.

## Layers

```text
cli.py        prompts, menu, printed tables         (talks to the user)
  |-- services.py    use cases: add, get, update, delete, search, filter, sort
  |      '-- ExpenseRepository (a Protocol)
  |             ^
  |             '-- storage.py  JsonExpenseRepository  --> expenses.json
  |-- reporting.py   pure report calculations
  '-- export.py      CSV writer                       --> .csv file

models.py (Expense) and validation.py (parsers) are used by every layer.
```

The rules that keep the layers apart:

- The CLI never reads or writes files. Storage goes through the service and
  CSV output goes through `export.py`.
- Services depend on the `ExpenseRepository` protocol, not on JSON, so storage
  can be swapped or faked in tests.
- Reporting calculations return plain data. All formatting lives in `cli.py`.

## Modules

| File | Responsibility |
|---|---|
| `__main__.py` | Entry point for `python -m pennytrack`; calls `cli.main()`. |
| `__init__.py` | Package docstring and `__version__`. |
| `cli.py` | The `Cli` class (menu and forms), table formatting, `build_parser()`, `make_output_safe()` and `main()`. |
| `services.py` | `ExpenseService` (add, get, list, find, update, delete, categories), plus `search_expenses`, `filter_expenses`, `sort_expenses`, `DEFAULT_CATEGORIES` and the `ExpenseRepository` protocol. |
| `storage.py` | `JsonExpenseRepository`, record conversion (`expense_to_dict`, `expense_from_dict`), `default_data_path()` and `StorageError`. |
| `reporting.py` | `summarise()`, `totals_by_category()`, `totals_by_month()` and the `Summary` and `GroupTotal` dataclasses. |
| `export.py` | `export_expenses()`, `resolve_export_path()`, `ExportError` and `ExportFileExistsError`. |
| `models.py` | The frozen `Expense` dataclass and `next_expense_id()`. |
| `validation.py` | `parse_amount`, `parse_date`, `ensure_date`, `require_text`, `validate_expense_id`, `MAX_AMOUNT` and `ValidationError`. |

`export.py` is not part of the original project brief's module list. It was
added so that CSV code is separate from both the CLI and the services.

## Key data structures

`Expense` is a frozen (immutable) dataclass:

| Field | Type | Rules |
|---|---|---|
| `id` | `str` | Looks like `EXP-0001`; at least four digits. |
| `date` | `datetime.date` | A real calendar date (not a `datetime`). |
| `amount` | `Decimal` | Greater than 0, at most 999,999,999.99, exactly two decimal places. |
| `category` | `str` | Not empty after trimming. |
| `description` | `str` | Not empty after trimming. |

An `Expense` validates itself when it is created. Because it is immutable,
"editing" builds a new instance with `dataclasses.replace()`, so every
validation rule runs again.

`Summary` holds count, total, average, minimum and maximum. For an empty set
the count is 0, the total is `0.00` and the rest are `None`. `GroupTotal`
holds a label, a count and a total.

## Data flow: adding an expense

1. `Cli._add` asks the service for the category list. If storage is unreadable
   this fails before the user types anything.
2. Each answer is parsed with the helpers in `validation.py`. A bad answer is
   reported and only that question is asked again.
3. `ExpenseService.add_expense` loads the current list from the repository,
   creates the next ID with `next_expense_id()`, builds a validated `Expense`
   and calls `repository.save()`.
4. `JsonExpenseRepository.save` writes a temporary file in the same folder,
   flushes it to disk and swaps it in with `os.replace`.
5. The CLI prints `Added EXP-0001.`

Every service operation loads from the repository and every change saves back.
The service keeps no copy of the data, so the repository is the single source
of truth, and a failed save changes nothing.

## Storage format

```json
{
  "version": 1,
  "expenses": [
    {
      "id": "EXP-0001",
      "date": "2026-10-03",
      "amount": "45.90",
      "category": "Food",
      "description": "Weekly groceries"
    }
  ]
}
```

Amounts are strings so no precision is lost. Loading is strict: invalid JSON,
an unsupported version, invalid records, missing or unknown fields and
duplicate IDs all raise `StorageError`, and nothing is partly loaded. See
[ADR 0002](decisions/0002-json-storage.md).

## Errors

| Exception | Defined in | Meaning |
|---|---|---|
| `ValidationError` (a `ValueError`) | `validation.py` | Bad user input or a bad stored record. |
| `ExpenseNotFoundError` (a `LookupError`) | `services.py` | No expense has that ID. |
| `StorageError` | `storage.py` | The data file cannot be read, parsed or written. |
| `ExportError` | `export.py` | The CSV cannot be written. `ExportFileExistsError` is a subclass. |

Inside a form, a `ValidationError` from one answer prints `Invalid input: ...`
and asks that question again. Any of the four errors raised by a menu action
prints `Error: ...` and returns to the menu. If the data file is corrupt at
startup, `main()` prints the error to stderr and exits with code 1 without
touching the file.

## Testability

`Cli` receives its input function, output function and "today" function as
parameters (defaulting to `input`, `print` and `datetime.date.today`), so tests
script whole sessions without a keyboard, terminal or real clock. See
[ADR 0001](decisions/0001-cli-interface.md).

## Dependencies

- Runtime: none. Only the Python standard library is used.
- Development: `pytest` and `ruff` (see `requirements-dev.txt`).
- Build: `setuptools`, with the package in `src/pennytrack` and the version
  read from `pennytrack.__version__`.

Module imports flow one way: `cli` imports `export`, `reporting`, `services`,
`storage`, `models` and `validation`; `export` imports `services.sort_expenses`;
`services` and `storage` import `models` and `validation`; `reporting` imports
`models`; `models` imports `validation`.
