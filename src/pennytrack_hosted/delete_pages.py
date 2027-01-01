"""The page where a member deletes their account (FR-56, ADR 0048)."""

from collections.abc import Callable

from flask import (
    Blueprint,
    Flask,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue

from pennytrack.web.context import budget_service, expense_queries, repository
from pennytrack.web.import_view import counted
from pennytrack_hosted.account_deletion import (
    DeleteAccount,
    NotConfirmedError,
    NotDeletedError,
)
from pennytrack_hosted.sessions import Member, Sessions
from pennytrack_hosted.sign_in import FAREWELL

NAME = "leaving"
WRONG_ADDRESS = "Type the address of this account exactly as it is shown."
NOT_DELETED = {
    "title": "Your account was not deleted",
    "what": "PennyTrack could not finish every step, so it changed nothing. "
    "Everything is still there.",
    "advice": "Wait a minute, then try again.",
}
NOT_CONFIRMED = {
    "title": "PennyTrack is not sure",
    "what": "The database did not confirm that your account was deleted.",
    "advice": "Try again in a minute. If you are asked to sign in, it was deleted.",
}


def contents() -> str:
    """Say what the account holds, such as "2 expenses and 1 budget change"."""
    categories = len(repository().list_custom_categories())
    parts = [
        counted(number, name)
        for number, name in (
            (expense_queries().count(), "expense"),
            (len(budget_service().list_changes()), "budget change"),
        )
        if number
    ]
    if categories:
        name = "category" if categories == 1 else "categories"
        parts.append(f"{categories} {name} of your own")
    return ", ".join(parts[:-2] + [" and ".join(parts[-2:])])


def register_delete_pages(
    app: Flask,
    delete_account: DeleteAccount,
    sessions: Sessions,
    known_member: Callable[[], Member],
) -> None:
    """Add the page and its button to ``app``. Only members can open them."""
    pages = Blueprint(NAME, __name__)

    def ask(error: str | None = None, typed: str = "") -> ResponseReturnValue:
        page = render_template(
            "hosted/delete_account.html",
            email=known_member().email,
            what=contents(),
            error=error,
            typed=typed,
            error_list=[("email", error)] if error else [],
        )
        return page, 400 if error else 200

    @pages.get("/settings/delete-account")
    def question() -> ResponseReturnValue:
        """Say what will be deleted, before it is."""
        return ask()

    @pages.post("/settings/delete-account")
    def delete() -> ResponseReturnValue:
        """Delete the account, if the person typed its address."""
        typed = request.form.get("email", "")
        if typed.strip().lower() != known_member().email.lower():
            return ask(WRONG_ADDRESS, typed)
        try:
            delete_account()
        except NotDeletedError as error:
            current_app.logger.warning("An account was not deleted: %s.", error)
            return failed(NOT_DELETED)
        except NotConfirmedError:
            current_app.logger.warning("Deleting an account was not confirmed.")
            return failed(NOT_CONFIRMED)
        # Postgres has ended every session. This browser forgets its code too.
        sessions.forget()
        session.clear()
        session[FAREWELL] = True
        return redirect(url_for("sign_in.account_deleted"), code=303)

    def failed(message: dict[str, str]) -> ResponseReturnValue:
        again = url_for(f"{NAME}.question")
        return render_template("hosted/message.html", again=again, **message), 503

    app.register_blueprint(pages)
