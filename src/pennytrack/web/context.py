"""Per-request access to the repository, services, database path and clock.

Waitress serves requests on several threads, and Python's sqlite3 module
refuses by default to use a connection on another thread. So each request
gets its own repository, kept in ``flask.g`` until the request ends, and
nothing database-related is shared across the whole app. The one shared thing
is the store of previewed imports (ADR 0017), which guards itself with a lock.
"""

import datetime
from pathlib import Path

from flask import current_app, g

from pennytrack.budget_service import BudgetService
from pennytrack.category_service import CategoryService
from pennytrack.services import ExpenseService
from pennytrack.settings_service import SettingsService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts


def database_path() -> Path:
    """Return the path of the app's SQLite database."""
    return current_app.config["DATABASE_PATH"]


def today() -> datetime.date:
    """Return today's date from the app's clock, which tests can fix (NFR-10)."""
    return current_app.config["TODAY"]()


def repository() -> SqliteExpenseRepository:
    """Return this request's repository, opening it on first use.

    Under "pennytrack serve", CREATE_MISSING_DATABASE is False: the database
    was made before the server started, so a missing one is reported and
    never replaced by an empty one (ADR 0023).
    """
    if "repository" not in g:
        create = current_app.config["CREATE_MISSING_DATABASE"]
        g.repository = SqliteExpenseRepository(database_path(), create=create)
    return g.repository


def expense_service() -> ExpenseService:
    """Return an expense service on this request's repository."""
    return ExpenseService(repository())


def category_service() -> CategoryService:
    """Return a category service on this request's repository."""
    store = repository()
    return CategoryService(store, store)


def budget_service() -> BudgetService:
    """Return a budget service on this request's repository."""
    store = repository()
    return BudgetService(store, store)


def settings_service() -> SettingsService:
    """Return a settings service on this request's repository."""
    return SettingsService(repository())


def currency_symbol() -> str:
    """Return the currency symbol, read once per request (ADR 0018)."""
    if "currency_symbol" not in g:
        g.currency_symbol = settings_service().currency_symbol()
    return g.currency_symbol


def import_drafts() -> ImportDrafts:
    """Return the app's store of previewed imports (ADR 0017)."""
    return current_app.extensions[EXTENSION_KEY]
