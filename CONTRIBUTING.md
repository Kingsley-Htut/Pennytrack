# Contributing to PennyTrack

Thank you for your interest. PennyTrack is a small project kept by one
person, Kingsley Htut, in their spare time. Issues and pull requests are
welcome, but there is no promise of a reply time, and any pull request may
be declined (ADR 0031).

## Reporting a problem

Open a [new issue](https://github.com/Kingsley-Htut/Pennytrack/issues/new/choose)
and choose **Bug report**. It asks for your macOS version, your PennyTrack
version (PennyTrack > About PennyTrack) and, if you can, PennyTrack's log
file (Help > Show Log File in Finder). The log holds events and errors,
never your expenses, but its folder paths show your Mac account name:
replace the name before you paste the log.

Never paste expense data, a database, a backup, an export or a screenshot
of your own expenses into an issue: issues are public.

Security problems are different: please report them privately, as
[SECURITY.md](SECURITY.md) explains, not in an issue.

## Suggesting an idea

Open a [new issue](https://github.com/Kingsley-Htut/Pennytrack/issues/new/choose)
and choose **Idea**. Say what you would like PennyTrack to do and why. Some
ideas are out of scope on purpose, such as accounts, syncing and online
services; [known limitations](docs/known_limitations.md) lists them.

## Pull requests

- Open an issue first and wait for a reply, so no work is wasted on a change
  that will not be accepted.
- Keep the change small and focused, with tests and documentation, and make
  sure the checks below pass.
- Contributions are accepted under the [MIT licence](LICENSE), the same as
  the rest of PennyTrack.
- The owner may decline any pull request, or take a different approach.

The rest of this page is for people changing the code.

## Local setup

Fork the repository on GitHub, then clone your fork (replace `YOUR-NAME`
with your GitHub user name):

```bash
git clone https://github.com/YOUR-NAME/Pennytrack.git
cd Pennytrack
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
```

You need Python 3.11 or newer.

To work on the Mac app, on a Mac, install the desktop tools as well:
pywebview for the window and Briefcase to build the app (ADR 0024, ADR 0025).

```bash
python -m pip install -r requirements-desktop.txt
```

`requirements-desktop.txt` includes everything in `requirements-dev.txt`, so
this one command is enough. CI does not install it (ADR 0027).

## Making a change

1. Open an issue describing the bug or idea, and wait for a reply before
   starting work (see [Pull requests](#pull-requests)).
2. In your fork, create a focused branch from `main` named
   `<area>/<issue>-<slug>`, for example `fix/44-backup-message` or
   `docs/45-csv-guide`.
3. Make the smallest complete change, with tests, and update the
   documentation in the same change when behaviour, setup or design
   changes. Do not include unrelated changes.
4. Run the checks (below), push the branch to your fork and open a pull
   request into `main`. Say what changed and why, and write `Closes #N` for
   its issue.
5. GitHub Actions runs the checks on your pull request. The owner reviews
   it and, if it is accepted, squash-merges it.

## Checks

```bash
python -m pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same checks, some tests with a real Postgres (see
[docs/testing.md](docs/testing.md#the-postgres-tests)), and a check of the
container image. All of them must pass before a merge. Use `ruff format .` to fix formatting.
`requirements-dev.txt` pins Ruff, so everyone formats code the same way. To
move to a newer Ruff, raise the pin and reformat in one pull request of its
own.

## Style

- Follow the existing layers (see `docs/architecture.md`): the web routes and
  the menu only read input, call a service and show the result; services hold
  the use cases; reporting, budgets and validation are pure; the repository
  hides SQLite. No SQL outside the repository and migrations, and no business
  rules in templates.
- Use parameterised SQL only, and a new versioned migration for any schema
  change.
- Use `Decimal` for money, never `float`.
- Add type hints and short docstrings; keep functions focused.
- Add tests for normal, invalid and edge cases.
- Avoid new dependencies unless there is a strong reason. A new dependency
  needs a one-line reason in `pyproject.toml` and must work on Python 3.11
  and 3.13.
- Pages must stay accessible: labelled fields, visible focus, a word and a
  shape for every status, no inline styles or scripts, and nothing loaded
  from other websites. Run the relevant parts of
  `docs/manual-ui-checklist.md` after a change to how pages look or behave.
- Record a significant design choice as a new architecture decision record
  (`docs/decisions/README.md` explains how).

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

## Data and privacy

Never commit real expense data, databases, backups, exports, credentials or
`.env` files. Use only synthetic data, such as the files in `examples/` and the
demo database from `scripts/make_demo_database.py`. Screenshots must show
synthetic data only.
