"""Import a complete export: preview it, then confirm (FR-55, ADR 0044)."""

from dataclasses import dataclass
from decimal import Decimal

from flask import Blueprint, Flask, flash, redirect, request, url_for
from flask.typing import ResponseReturnValue

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.repository import LimitReachedError
from pennytrack.web.context import currency_symbol, repository
from pennytrack.web.edition import edition
from pennytrack.web.formatting import format_amount
from pennytrack.web.import_drafts import ImportDraft
from pennytrack.web.import_view import ImportCount, counted, file_label, noun
from pennytrack.web.pages import render_import_export
from pennytrack_hosted.complete_import import (
    Everything,
    ImportRefusedError,
    budget_key,
    decode,
    read_everything,
)
from pennytrack_hosted.limits import MAX_BUDGET_CHANGES, MAX_CUSTOM_CATEGORIES
from pennytrack_hosted.postgres_storage import PostgresStorage

NAME = "everything"
CHOOSE_FILE = 'Choose a file that "Download everything" made.'
NOT_EMPTY = (
    "This works only in an account without expenses, so that every expense keeps its "
    "number. Yours has {}. Nothing was imported."
)
CHANGED = (
    "Your account changed after the preview, so nothing was imported. Check this new "
    "preview, then choose again."
)
NOTHING_IN_IT = "There is nothing in this file to import."


@dataclass(frozen=True)
class Meeting:
    """How a file goes together with what the account has already."""

    replaced_budgets: int
    other_budgets: int
    known_categories: int
    other_categories: int

    def numbers(self) -> tuple[int, ...]:
        """Return what the preview showed, to notice a later change."""
        return (
            self.replaced_budgets,
            self.other_budgets,
            self.known_categories,
            self.other_categories,
        )


@dataclass(frozen=True)
class EverythingPreview:
    """A checked file as the page shows it."""

    file_name: str
    counts: tuple[ImportCount, ...]
    notes: tuple[str, ...]
    code: str


def storage() -> PostgresStorage:
    """Return this request's storage, which has to be the real one."""
    found = repository()
    if not isinstance(found, PostgresStorage):
        raise TypeError("This storage cannot import a complete export.")
    return found


def meet(data: Everything) -> Meeting:
    """Compare a file with the budgets and categories of the account."""
    stored = {budget_key(change) for change in storage().list_budget_changes()}
    coming = {budget_key(change) for change in data.budget_changes}
    names = {name.casefold() for name in storage().list_custom_categories()}
    new_names = {name.casefold() for name in data.custom_categories}
    if len(stored | coming) > MAX_BUDGET_CHANGES:
        raise ImportRefusedError(
            "Together with the budget changes you have, there would be more than "
            f"{MAX_BUDGET_CHANGES:,}."
        )
    if len(names | new_names) > MAX_CUSTOM_CATEGORIES:
        raise ImportRefusedError(
            "Together with the categories you have, there would be more than "
            f"{MAX_CUSTOM_CATEGORIES}."
        )
    return Meeting(
        len(stored & coming),
        len(stored - coming),
        len(names & new_names),
        len(names - new_names),
    )


def notes(data: Everything, meeting: Meeting) -> tuple[str, ...]:
    """Say everything that is not simply copied."""
    found = []
    symbol = currency_symbol()
    if data.currency_symbol != symbol:
        found.append(
            f"Your currency symbol changes from {symbol} to {data.currency_symbol}. "
            "Amounts are not converted."
        )
    if meeting.replaced_budgets:
        number = counted(meeting.replaced_budgets, "budget change")
        found.append(f"{number} of yours {_is(meeting.replaced_budgets)} replaced.")
    if meeting.other_budgets:
        number = counted(meeting.other_budgets, "other budget change")
        found.append(f"{number} of yours {_stays(meeting.other_budgets)}.")
    if meeting.known_categories:
        words = "category" if meeting.known_categories == 1 else "categories"
        found.append(f"You have {meeting.known_categories:,} {words} of these already.")
    if data.combined_categories:
        names = ", ".join(data.combined_categories)
        found.append(
            "These categories are already in the file in another spelling, so the "
            f"first one is kept: {names}."
        )
    if data.hidden_characters:
        number = counted(data.hidden_characters, "invisible character")
        verb = _is(data.hidden_characters)
        found.append(f"{number} that cannot be stored {verb} left out.")
    found.append("Your time zone stays as it is.")
    return tuple(found)


def _is(count: int) -> str:
    return "is" if count == 1 else "are"


def _stays(count: int) -> str:
    return "stays" if count == 1 else "stay"


def counts(data: Everything) -> tuple[ImportCount, ...]:
    """Return the figures above the preview."""
    expenses, budgets = len(data.expenses), len(data.budget_changes)
    categories = len(data.custom_categories)
    return (
        ImportCount(f"{expenses:,}", noun(expenses, "expense")),
        ImportCount(format_amount(data.total, data.currency_symbol), "in total"),
        ImportCount(f"{budgets:,}", noun(budgets, "budget change")),
        ImportCount(
            f"{categories:,}",
            "custom category" if categories == 1 else "custom categories",
        ),
    )


def show_preview(
    text: str, file_name: str, data: Everything, meeting: Meeting
) -> EverythingPreview:
    """Keep the file until it is confirmed, and describe it."""
    draft = ImportDraft(text, file_name, len(data.expenses), meeting.numbers())
    code = edition().import_drafts(NAME).store(draft)
    return EverythingPreview(file_name, counts(data), notes(data, meeting), code)


def refuse(message: str, status: int, *problems: str) -> ResponseReturnValue:
    """Show the page with what is wrong. Nothing was changed."""
    page = render_import_export(
        more_errors=[("everything-file", message)],
        everything_file_error=message,
        everything_problems=problems,
    )
    return page, status


def not_empty() -> str | None:
    """Return why this account cannot import everything, or None."""
    count = storage().count()
    if not count:
        return None
    made_up = storage().made_up().expenses
    hint = f" Of these, {made_up:,} {_is(made_up)} made up: remove them in Settings."
    return NOT_EMPTY.format(counted(count, "expense")) + (hint if made_up else "")


def success(count: int, total: Decimal, symbol: str) -> str:
    """Say what arrived."""
    return (
        f"Everything was imported: {counted(count, 'expense')}, "
        f"{format_amount(total, symbol)} in total."
    )


def register_everything_pages(app: Flask) -> None:
    """Add the two addresses to ``app``. Only members can use them."""
    pages = Blueprint(NAME, __name__, url_prefix="/import-export/everything")

    @pages.post("/preview")
    def preview() -> ResponseReturnValue:
        """Check a file and show what importing it would do."""
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return refuse(CHOOSE_FILE, 400)
        try:
            # One byte past the limit, so that a file that is too large is noticed.
            text = decode(upload.stream.read(MAX_IMPORT_BYTES + 1))
            edition().begin_file()
            problem = not_empty()
            if problem is not None:
                return refuse(problem, 409)
            data = read_everything(text)
            if not (data.expenses or data.budget_changes or data.custom_categories):
                return refuse(NOTHING_IN_IT, 400)
            meeting = meet(data)
        except ImportRefusedError as error:
            return refuse(str(error), 400, *error.problems)
        except LimitReachedError as error:
            return refuse(str(error), 429)
        found = show_preview(text, file_label(upload.filename), data, meeting)
        return render_import_export(everything_preview=found)

    @pages.post("/import")
    def confirm() -> ResponseReturnValue:
        """Import a previewed file: everything or nothing."""
        draft = edition().import_drafts(NAME).take(request.form.get("draft", ""))
        if draft is None:
            return render_import_export(notice=edition().preview_gone_message), 400
        # The same order as for a CSV file: first the preview, then the account.
        storage().hold_additions()
        problem = not_empty()
        if problem is not None:
            return refuse(problem, 409)
        data = read_everything(draft.text)
        meeting = meet(data)
        if meeting.numbers() != draft.duplicate_rows:
            found = show_preview(draft.text, draft.file_name, data, meeting)
            page = render_import_export(notice=CHANGED, everything_preview=found)
            return page, 409
        storage().import_everything(data)
        storage().note_event("imported_everything")
        message = success(len(data.expenses), data.total, data.currency_symbol)
        flash(message, "success")
        return redirect(url_for("pages.expenses"))

    app.register_blueprint(pages)
