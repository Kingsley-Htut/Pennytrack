"""What the shared pages need to know about the hosted edition (ADR 0033)."""

import uuid
from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from flask.typing import ResponseReturnValue

from pennytrack.csv_import import ImportPlan, apply_import
from pennytrack.import_service import ImportResult
from pennytrack.models import Expense
from pennytrack.web.downloads import csv_download
from pennytrack.web.edition import PageWarning, Storage


@runtime_checkable
class CarefulStorage(Protocol):
    """What the hosted edition's storage can do beyond ``Storage``."""

    def stamp(self, expense_id: str) -> str:
        """Return a text that changes with every change of the expense."""

    def use_form_code(self, code: uuid.UUID) -> None:
        """Let ``add()`` recognise a form that was sent twice."""


class HostedEdition:
    """PennyTrack as a website. It never names a file or folder of the server."""

    footer = "This is the hosted edition of PennyTrack. Your data is stored online."
    plain_number_places = "CSV files and the JSON API"
    expired_form_message = (
        "This form has expired or could not be checked. Please reload the page "
        "and try again."
    )
    preview_gone_message = (
        "This preview is no longer available, so nothing was imported. A preview "
        "can be imported once, within an hour. Choose the file again to preview it."
    )
    settings_template = None
    import_template = None

    def __init__(
        self, open_storage: Callable[[], Storage], signed_in: Callable[[], bool]
    ) -> None:
        self._open_storage = open_storage
        self._signed_in = signed_in

    def open_storage(self) -> Storage:
        """Return the storage for one request."""
        return self._open_storage()

    def server_error_message(self) -> str:
        """Say what to do, without naming a log that a member cannot see."""
        return "PennyTrack ran into an unexpected problem. Go back and try again."

    def logs_errors_privately(self) -> bool:
        """Always: the host keeps the log, and it must hold no expense data."""
        return True

    def shows_navigation(self) -> bool:
        """Only to someone who can open the pages it links to."""
        return self._signed_in()

    def start_page(self) -> str | None:
        """There is no page before the dashboard."""
        return None

    def dashboard_warning(self) -> PageWarning | None:
        """There is nothing to warn about."""
        return None

    def settings_context(self) -> dict[str, Any]:
        """There are no extra settings sections yet."""
        return {}

    def import_context(self) -> dict[str, Any]:
        """There is no extra import section."""
        return {}

    def api_settings(self) -> dict[str, str]:
        """The local edition names its database here. A website must not."""
        return {}

    def api_import_result(self, result: ImportResult) -> dict[str, Any]:
        """The local edition names a backup here. There is none."""
        return {}

    def send_export(self, expenses: Sequence[Expense]) -> ResponseReturnValue:
        """Download the file."""
        return csv_download(expenses)

    def import_expenses(
        self, storage: Storage, plan: ImportPlan, *, include_duplicates: bool
    ) -> ImportResult:
        """Save every row or none.

        There is no database file to copy first, unlike on a Mac. The preview,
        and saving in one change, are what protect the member's data.
        """
        if not plan.to_import(include_duplicates=include_duplicates):
            return ImportResult((), None)
        added = apply_import(storage, plan, include_duplicates=include_duplicates)
        return ImportResult(tuple(added), None)

    def checks_versions(self) -> bool:
        """True: a script may send the version that it last saw."""
        return True

    def new_form_code(self) -> str | None:
        """Return a random code, so a double click adds one expense."""
        return str(uuid.uuid4())

    def use_form_code(self, storage: Storage, code: str) -> None:
        """Pass the form's code on. Anything that is not a code is ignored."""
        if isinstance(storage, CarefulStorage):
            try:
                storage.use_form_code(uuid.UUID(code))
            except ValueError:
                return

    def expense_stamp(self, storage: Storage, expense_id: str) -> str | None:
        """Return the stamp, so that an outdated page is noticed."""
        if isinstance(storage, CarefulStorage):
            return storage.stamp(expense_id)
        return None
