"""What the shared pages need to know about the hosted edition (ADR 0033)."""

import uuid
from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from flask import request, url_for
from flask.typing import ResponseReturnValue

from pennytrack.complete_export import EditionPart, moment
from pennytrack.csv_import import ImportPlan, apply_import
from pennytrack.import_service import ImportResult
from pennytrack.models import Expense
from pennytrack.repository import StorageError
from pennytrack.web.context import repository
from pennytrack.web.downloads import csv_download, json_download
from pennytrack.web.edition import DraftStore, PageParts, PageWarning, Storage
from pennytrack.web.import_drafts import ImportDraft
from pennytrack_hosted import member_pages
from pennytrack_hosted.daily_limits import NoteUse, check_use, no_limit
from pennytrack_hosted.limits import EXPORT, FILE, check_text
from pennytrack_hosted.made_up_pages import made_up_warning
from pennytrack_hosted.postgres_drafts import CSV
from pennytrack_hosted.postgres_storage import AccountDetails
from pennytrack_hosted.request_database import save_after_conflict
from pennytrack_hosted.sessions import Member


@runtime_checkable
class CarefulStorage(Protocol):
    """What the hosted edition's storage can do beyond ``Storage``."""

    def stamp(self, expense_id: str) -> str:
        """Return a text that changes with every change of the expense."""

    def use_form_code(self, code: uuid.UUID) -> None:
        """Let ``add()`` recognise a form that was sent twice."""

    def hold_additions(self) -> None:
        """Make other requests wait before they add to this account."""

    def check_room(self, new: int) -> None:
        """Raise LimitReachedError if ``new`` more expenses do not fit."""


@runtime_checkable
class KeepsDrafts(Protocol):
    """A storage that keeps previewed imports too."""

    def import_drafts(self, kind: str) -> DraftStore:
        """Return where those of one kind are kept."""


@runtime_checkable
class KnowsAccount(Protocol):
    """A storage that knows what is kept about the account itself."""

    def account_details(self) -> AccountDetails:
        """Return who the account belongs to, and its sessions."""


class RememberedDrafts:
    """Previewed imports that are saved with a refusal as well.

    When the expenses changed after a preview, the answer is a refusal with a new
    preview. What a refused request did is undone, but that preview must stay.
    """

    def __init__(self, drafts: DraftStore) -> None:
        self._drafts = drafts

    def store(self, draft: ImportDraft) -> str:
        """Keep a draft, whatever the answer will be."""
        code = self._drafts.store(draft)
        save_after_conflict()
        return code

    def take(self, code: str) -> ImportDraft | None:
        """Remove and return a draft, or None."""
        return self._drafts.take(code)


class HostedEdition:
    """PennyTrack as a website. It never names a file or folder of the server."""

    footer = "This is the hosted edition of PennyTrack. Your data is stored online."
    plain_number_places = "CSV files and the JSON API"
    everything_adds = (
        "It includes your email address, Google account ID, sign-in times and recent "
        "security events."
    )
    expired_form_message = (
        "This form has expired or could not be checked. Please reload the page "
        "and try again."
    )
    preview_gone_message = (
        "This preview is no longer available, so nothing was imported. Only your "
        "newest preview is kept, for an hour, and it can be imported once. Choose "
        "the file again to preview it."
    )
    settings_template = None
    import_template = "hosted/import_everything.html"
    import_promise = "Either every row is imported or none is."

    def __init__(
        self,
        open_storage: Callable[[], Storage],
        current_member: Callable[[], Member | None],
        note_use: NoteUse = no_limit,
    ) -> None:
        self._note_use = note_use
        self._open_storage = open_storage
        self._current_member = current_member

    def _member(self) -> Member | None:
        """Return whose page this is, for its frame.

        The steps of signing in have no menu, so they do not ask. An error page
        about a sleeping database must not fail because of that database.
        """
        if request.blueprint == "sign_in":
            return None
        try:
            return self._current_member()
        except StorageError:
            return None

    def _known_member(self) -> Member:
        """Return the member. Nobody else gets this far (security.py)."""
        member = self._current_member()
        if member is None:
            raise RuntimeError("A page for members was asked for without one.")
        return member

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
        return self._member() is not None

    def start_page(self) -> str | None:
        """Show a new account its own page first."""
        return member_pages.start_page()

    def dashboard_warnings(self) -> tuple[PageWarning, ...]:
        """Ask for the time zone if there is none, and name made-up data."""
        found = (member_pages.time_zone_warning(), made_up_warning())
        return tuple(warning for warning in found if warning is not None)

    def page_parts(self) -> PageParts:
        """Return the coin, the account menu and their style sheet."""
        member = self._member()
        return PageParts(
            brand="hosted/brand.html",
            style=url_for("sign_in.static", filename="hosted.css"),
            account=None if member is None else "hosted/account_menu.html",
            email=None if member is None else member.email,
        )

    def settings_page(self) -> ResponseReturnValue:
        """Answer with the page that also has the time zone and the account."""
        return member_pages.settings_page(self._known_member())

    def import_drafts(self, kind: str = CSV) -> DraftStore:
        """Return this account's previewed import, in Postgres (ADR 0042)."""
        storage = repository()
        if not isinstance(storage, KeepsDrafts):
            raise TypeError("This storage cannot keep a previewed import.")
        return RememberedDrafts(storage.import_drafts(kind))

    def settings_context(self) -> dict[str, Any]:
        """There is nothing to add: the whole page is this edition's own."""
        return {}

    def import_context(self) -> dict[str, Any]:
        """Nothing was sent to the section for a complete export yet."""
        return {
            "everything_file_error": None,
            "everything_problems": (),
            "everything_preview": None,
        }

    def api_settings(self) -> dict[str, str | None]:
        """Name the time zone. The local edition names its database here."""
        return {member_pages.TIME_ZONE: member_pages.member_time_zone()}

    def api_import_result(self, result: ImportResult) -> dict[str, Any]:
        """The local edition names a backup here. There is none."""
        return {}

    def send_export(self, expenses: Sequence[Expense]) -> ResponseReturnValue:
        """Download the file."""
        return csv_download(expenses)

    def complete_export_part(self) -> EditionPart:
        """Add the time zone, and what is kept about the account itself."""
        storage = repository()
        if not isinstance(storage, KnowsAccount):
            raise TypeError("This storage knows nothing about an account.")
        details = storage.account_details()
        account = {
            "email": details.email,
            "google_account_id": details.google_id,
            "created_at": moment(details.created_at),
            "sessions": [
                {
                    "signed_in_at": moment(session.signed_in_at),
                    "last_used_at": moment(session.last_used_at),
                    "ends_at": moment(session.ends_at),
                }
                for session in details.sessions
            ],
            "security_events": [
                {"event": event.kind, "happened_at": moment(event.happened_at)}
                for event in details.events
            ],
        }
        zone = {member_pages.TIME_ZONE: member_pages.member_time_zone()}
        return EditionPart("web", zone, account)

    def send_everything(self, content: bytes, name: str) -> ResponseReturnValue:
        """Download the file. Nothing is written on the server."""
        return json_download(content, name)

    def begin_file(self) -> None:
        """Count a file that somebody wants checked, also if it is refused."""
        check_use(self._note_use, FILE)

    def begin_export(self) -> None:
        """Count an export."""
        check_use(self._note_use, EXPORT)

    def check_text(self, field: str, text: str) -> None:
        """Refuse a category or a description that is too long to keep."""
        check_text(field, text)

    def check_room(self, storage: Storage, new: int) -> None:
        """Say how many expenses still fit, if these do not."""
        if isinstance(storage, CarefulStorage):
            storage.check_room(new)

    def begin_import(self, storage: Storage) -> None:
        """Let nobody add an expense between the check and the save.

        Otherwise the same file sent twice at once would be imported twice: each
        request would find no duplicates yet.
        """
        if isinstance(storage, CarefulStorage):
            storage.hold_additions()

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
