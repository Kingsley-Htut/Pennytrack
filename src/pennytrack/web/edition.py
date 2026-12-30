"""What differs between the editions that show PennyTrack's pages (ADR 0033).

Where this fits: the shared pages, the JSON API and the error handlers ask the
current edition for the few things that depend on where PennyTrack runs: its
storage, its wording and its extra page sections. ``LocalEdition`` (the Mac app
and ``pennytrack serve``) is in ``web/local_edition.py``. The hosted edition is
in the separate ``pennytrack_hosted`` package, which this package never imports.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from flask import current_app
from flask.typing import ResponseReturnValue

from pennytrack.complete_export import EditionPart
from pennytrack.csv_import import ImportPlan
from pennytrack.import_service import ImportResult
from pennytrack.models import Expense
from pennytrack.repository import (
    BudgetRepository,
    CategoryRepository,
    ExpenseRepository,
    SettingsRepository,
)
from pennytrack.web.import_drafts import ImportDraft

EDITION_EXTENSION_KEY = "pennytrack_edition"


class Storage(
    ExpenseRepository,
    BudgetRepository,
    CategoryRepository,
    SettingsRepository,
    Protocol,
):
    """Everything one request needs from storage."""


@dataclass(frozen=True)
class PageWarning:
    """A warning above a page, with a link that helps."""

    message: str
    url: str
    link_text: str


@dataclass(frozen=True)
class PageParts:
    """What an edition adds to the frame of every page.

    ``brand`` and ``account`` are templates for the header, and ``style`` is the
    address of a style sheet. ``account`` is None for someone without one.
    """

    brand: str
    style: str
    account: str | None
    email: str | None


class DraftStore(Protocol):
    """Keeps previewed imports until they are imported or too old (ADR 0017)."""

    def store(self, draft: ImportDraft) -> str:
        """Keep a draft and return its one-time code."""

    def take(self, code: str) -> ImportDraft | None:
        """Remove and return a draft, or None if there is none for ``code``."""


class Edition(Protocol):
    """What the shared pages need to know about where PennyTrack runs."""

    # Shown at the bottom of every page.
    footer: str
    # Where amounts stay plain numbers, for the Settings page's explanation.
    plain_number_places: str
    # Shown when a form's token could not be checked.
    expired_form_message: str
    # Shown when a previewed import is gone.
    preview_gone_message: str
    # What the complete export holds here besides a person's own records, or None.
    everything_adds: str | None
    # What protects the data during an import, above the Import buttons.
    import_promise: str
    # Extra sections for two pages, or None for none.
    settings_template: str | None
    import_template: str | None

    def open_storage(self) -> Storage:
        """Return the storage for one request."""

    def server_error_message(self) -> str:
        """Say what to do after an unexpected error."""

    def logs_errors_privately(self) -> bool:
        """True when a logged error must leave out its message."""

    def shows_navigation(self) -> bool:
        """True when the pages may show the main navigation."""

    def start_page(self) -> str | None:
        """Return the address to open before the dashboard, or None."""

    def dashboard_warnings(self) -> tuple[PageWarning, ...]:
        """Return the warnings for the top of the dashboard."""

    def page_parts(self) -> PageParts | None:
        """Return what this edition adds to every page's frame, or None."""

    def settings_page(self) -> ResponseReturnValue | None:
        """Answer for the Settings page, or None for the shared one."""

    def import_drafts(self, kind: str = "csv") -> DraftStore:
        """Return where the previewed imports of this request's person are."""

    def settings_context(self) -> dict[str, Any]:
        """Return the values that ``settings_template`` needs."""

    def import_context(self) -> dict[str, Any]:
        """Return the values that ``import_template`` needs."""

    def api_settings(self) -> dict[str, str | None]:
        """Return what the JSON API's settings add for information."""

    def api_import_result(self, result: ImportResult) -> dict[str, Any]:
        """Return what the JSON API adds to the reply about an import."""

    def send_export(self, expenses: Sequence[Expense]) -> ResponseReturnValue:
        """Give the person their expenses as CSV, or raise ExportError."""

    def complete_export_part(self) -> EditionPart:
        """Return what the complete export holds only in this edition."""

    def send_everything(self, content: bytes, name: str) -> ResponseReturnValue:
        """Give the person the complete export, or raise ExportError."""

    def begin_file(self) -> None:
        """Count a file that somebody wants checked, or raise LimitReachedError.

        A page calls this, and ``begin_export()``, before it reads anything.
        """

    def begin_export(self) -> None:
        """Count an export, or raise LimitReachedError."""

    def check_text(self, field: str, text: str) -> None:
        """Refuse a "Category" or "Description" that this edition cannot keep."""

    def check_room(self, storage: Storage, new: int) -> None:
        """Raise LimitReachedError if ``new`` more expenses do not fit."""

    def begin_import(self, storage: Storage) -> None:
        """Get ready before a file is compared with the stored expenses."""

    def import_expenses(
        self, storage: Storage, plan: ImportPlan, *, include_duplicates: bool
    ) -> ImportResult:
        """Save a planned import: every row or none."""

    def checks_versions(self) -> bool:
        """True when the JSON API accepts the version of an expense."""

    def new_form_code(self) -> str | None:
        """Return a one-time code for a form that adds something, or None."""

    def use_form_code(self, storage: Storage, code: str) -> None:
        """Let ``storage`` recognise a form that was sent twice."""

    def expense_stamp(self, storage: Storage, expense_id: str) -> str | None:
        """Return a text that changes with every change of an expense.

        None means that this edition does not look for outdated pages.
        """


def edition() -> Edition:
    """Return the edition of the app that is handling this request."""
    return current_app.extensions[EDITION_EXTENSION_KEY]
