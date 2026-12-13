# Contributing to PennyTrack

Thanks for your interest. PennyTrack is a small learning project, so changes
are kept small and reviewable.

## Local setup

```bash
git clone https://github.com/Kingsley-Htut/Pennytrack.git
cd Pennytrack
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
```

You need Python 3.11 or newer.

## Workflow

1. Open an issue describing the feature or bug, with context, scope and
   acceptance criteria.
2. Create a focused branch from `main`, for example `feat/json-storage`,
   `fix/invalid-date-handling` or `docs/user-guide`.
3. Make the smallest complete change, with tests.
4. Run the checks (below), then push and open a pull request into `main`.
5. Merge only when the checks pass and the diff has been reviewed.

Keep `main` in a working state.

## Checks

```bash
python -m pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same checks. Use `ruff format .` to fix formatting.

## Style

- Follow the existing layers: the CLI does not touch files, services hold the
  use cases, reporting is pure, and storage hides the file format.
- Use `Decimal` for money, never `float`.
- Add type hints and short docstrings; keep functions focused.
- Add tests for normal, invalid and edge cases.
- Avoid new dependencies unless there is a strong reason.

## Commit messages

Use a conventional prefix, an imperative description, and no vague messages
such as "updates" or "final code".

```text
feat: add monthly expense summaries
fix: reject invalid transaction dates
test: cover corrupted JSON storage
docs: explain local data directory
refactor: separate report calculations from CLI
chore: configure Ruff and GitHub Actions
```

## Pull requests

A pull request should explain what changed and why, stay within the agreed
scope, update the documentation when behaviour changes, and pass CI. Do not
include unrelated changes.

## Data and privacy

Never commit real expense data, exports, credentials or `.env` files. Use only
synthetic data, such as the files in `examples/`.
