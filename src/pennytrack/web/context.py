"""Per-request access to the repository, services, database path and clock.

Waitress serves requests on several threads, and Python's sqlite3 module
refuses by default to use a connection on another thread. So each request
gets its own repository, kept in ``flask.g`` until the request ends, and
nothing database-related is shared across the whole app.
"""

import datetime
from pathlib import Path

from flask import current_app, g

from pennytrack.budget_service import BudgetService
from pennytrack.category_service import CategoryService
from pennytrack.services import ExpenseService
from pennytrack.sqlite_repository import SqliteExpenseRepository


def database_path() -> Path:
    """Return the path of the app's SQLite database."""
    return current_app.config["DATABASE_PATH"]


def today() -> datetime.date:
    """Return today's date from the app's clock, which tests can fix (NFR-10)."""
    return current_app.config["TODAY"]()


def repository() -> SqliteExpenseRepository:
    """Return this request's repository, opening it on first use."""
    if "repository" not in g:
        g.repository = SqliteExpenseRepository(database_path())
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
