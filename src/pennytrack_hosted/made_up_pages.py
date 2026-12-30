"""Add made-up data to look around, and remove it again (FR-57, ADR 0045)."""

from flask import Blueprint, Flask, flash, redirect, render_template, url_for
from flask.typing import ResponseReturnValue

from pennytrack.web.context import repository, today
from pennytrack.web.edition import PageWarning
from pennytrack.web.import_view import counted
from pennytrack_hosted.made_up_data import made_up_budgets, made_up_expenses
from pennytrack_hosted.postgres_storage import MadeUp, PostgresStorage

NAME = "made_up"
ADDED = "Made-up data was added. You can remove it at any time."
THERE_ALREADY = "The made-up data is there already."
NOT_EMPTY = (
    "Made-up data can be added only to an account without expenses, so that it never "
    "mixes with your own. Nothing was added."
)
NONE_THERE = "There is no made-up data to remove."
WARNING = "Some of this is made-up data."


def made_up() -> MadeUp:
    """Count the made-up data. Another storage, as in some tests, has none."""
    storage = repository()
    return storage.made_up() if isinstance(storage, PostgresStorage) else MadeUp()


def storage() -> PostgresStorage:
    """Return this request's storage, which has to be the real one."""
    found = repository()
    if not isinstance(found, PostgresStorage):
        raise TypeError("This storage cannot hold made-up data.")
    return found


def in_words(found: MadeUp) -> str:
    """Say how much it is, such as "98 expenses and 5 budget changes"."""
    parts = []
    if found.expenses:
        parts.append(counted(found.expenses, "expense"))
    if found.budget_changes:
        parts.append(counted(found.budget_changes, "budget change"))
    return " and ".join(parts)


def made_up_warning() -> PageWarning | None:
    """Say on the dashboard that there is made-up data."""
    if not made_up():
        return None
    return PageWarning(WARNING, url_for("made_up.ask"), "Remove it")


def register_made_up_pages(app: Flask) -> None:
    """Add the three ways to use it to ``app``. Only members can."""
    pages = Blueprint(NAME, __name__, url_prefix="/made-up-data")

    @pages.post("/add")
    def add() -> ResponseReturnValue:
        """Fill an account without expenses."""
        day = today()
        expenses, budgets = list(made_up_expenses(day)), made_up_budgets(day)
        if storage().add_made_up(expenses, budgets):
            flash(ADDED, "success")
        elif made_up():
            # A double click, or another tab.
            flash(THERE_ALREADY, "success")
        else:
            flash(NOT_EMPTY, "error")
        return redirect(url_for("pages.dashboard"), code=303)

    @pages.get("/remove")
    def ask() -> ResponseReturnValue:
        """Say what will be deleted before it is."""
        found = made_up()
        if not found:
            flash(NONE_THERE, "success")
            return redirect(url_for("pages.settings"), code=303)
        return render_template("hosted/remove_made_up.html", what=in_words(found))

    @pages.post("/remove")
    def remove() -> ResponseReturnValue:
        """Delete the made-up data."""
        found = storage().remove_made_up()
        gone = f"The made-up data is gone: {in_words(found)}."
        flash(gone if found else NONE_THERE, "success")
        return redirect(url_for("pages.dashboard"), code=303)

    app.register_blueprint(pages)
