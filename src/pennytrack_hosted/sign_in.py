"""The front page and signing in with Google, by invitation only (ADR 0036).

Someone presses the button, proves at Google who they are and comes back. If
they have an account they are done. If they have an invitation, they first read
what is stored, and an account is made only when they agree. In between, who
they are is kept in their own browser, in the signed session cookie, for a short
time. PennyTrack stores nothing about people who change their mind.

Nobody stays signed in yet: a later step of 4.0 adds sessions.
"""

import time

from flask import (
    Blueprint,
    Flask,
    current_app,
    redirect,
    render_template,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue
from werkzeug.wrappers import Response

from pennytrack.repository import StorageError
from pennytrack_hosted.accounts import Accounts
from pennytrack_hosted.google import (
    Google,
    GoogleIdentity,
    SignInCancelledError,
    SignInExpiredError,
    SignInFailedError,
)

NAME = "sign_in"
CALLBACK_PATH = "/sign-in/callback"
MAC_APP_URL = "https://github.com/Kingsley-Htut/Pennytrack"
# How long somebody may take to read what is stored.
READING_SECONDS = 15 * 60

# Keys in the session cookie.
_NEWCOMER = "newcomer"
_READY = "account_ready"

# (status, title, what happened, what to do)
Message = tuple[int, str, str, str]
CANCELLED: Message = (
    200,
    "You did not sign in",
    "You cancelled at Google. Nothing was saved.",
    "You can try again whenever you like.",
)
EXPIRED: Message = (
    400,
    "Please sign in again",
    "This attempt took too long, was already used or began in another browser. "
    "Nothing was saved.",
    "Start again with the button below. Your browser must accept cookies.",
)
FAILED: Message = (
    502,
    "Google could not sign you in",
    "PennyTrack got no usable answer from Google. Nothing was saved.",
    "Wait a minute, then try again.",
)
NOT_READY: Message = (
    503,
    "PennyTrack is not ready yet",
    "Its database does not answer. It may only be waking up.",
    "Wait a minute, then sign in again.",
)
SIGN_IN_FIRST: Message = (
    401,
    "Sign in first",
    "This page is only for people with an account.",
    "PennyTrack is a private beta, so you need an invitation.",
)


def return_address(address: str) -> str:
    """Return the one address that Google may send people back to.

    It is made from the settings, never from the request, so nobody can change
    it. Only a developer's own computer goes without HTTPS.
    """
    local = address.partition(":")[0] == "localhost"
    return f"{'http' if local else 'https'}://{address}{CALLBACK_PATH}"


def show_message(message: Message) -> ResponseReturnValue:
    """Show one of the messages above on a card, with the button to try again."""
    status, title, what, advice = message
    page = render_template("hosted/message.html", title=title, what=what, advice=advice)
    return page, status


def front_page() -> ResponseReturnValue:
    """Show the page for people who are not signed in.

    Whoever was reading what is stored and comes here has changed their mind.
    """
    session.pop(_NEWCOMER, None)
    return render_template("hosted/front.html", mac_app_url=MAC_APP_URL)


def visitor_page() -> ResponseReturnValue:
    """Tell a visitor that a page needs an account."""
    return show_message(SIGN_IN_FIRST)


def register_sign_in(app: Flask, google: Google, accounts: Accounts) -> None:
    """Add the addresses for signing in to ``app``."""
    pages = Blueprint(
        NAME,
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/hosted-static",
    )

    @pages.get("/sign-in")
    def start() -> ResponseReturnValue:
        try:
            return google.send()
        except SignInFailedError as error:
            return failed(error)

    @pages.get(CALLBACK_PATH)
    def callback() -> ResponseReturnValue:
        try:
            person = google.read_answer()
            account = accounts.sign_in(person.google_id, person.email)
            invited = account is not None or accounts.is_invited(person.email)
        except SignInCancelledError:
            return show_message(CANCELLED)
        except SignInExpiredError:
            return show_message(EXPIRED)
        except SignInFailedError as error:
            return failed(error)
        except StorageError:
            return show_message(NOT_READY)
        # Nothing from before is carried over to a person who is now known.
        session.clear()
        if account is not None:
            return to_ready_page()
        if not invited:
            return no_invitation(person)
        remember(person)
        return redirect(url_for(f"{NAME}.new_account"), code=303)

    @pages.get("/sign-in/new-account")
    def new_account() -> ResponseReturnValue:
        person = newcomer()
        if person is None:
            return show_message(EXPIRED)
        return render_template("hosted/new_account.html", email=person.email)

    @pages.post("/sign-in/new-account")
    def create_account() -> ResponseReturnValue:
        person = newcomer()
        if person is None:
            return show_message(EXPIRED)
        try:
            account = accounts.create(person.google_id, person.email)
        except StorageError:
            return show_message(NOT_READY)
        session.clear()
        if account is None:
            # It was removed or ran out while the page was open.
            return no_invitation(person)
        return to_ready_page()

    @pages.get("/sign-in/ready")
    def ready() -> ResponseReturnValue:
        # Shown once, and only to the person it is about.
        if not session.pop(_READY, False):
            return redirect(url_for("pages.dashboard"), code=303)
        return render_template("hosted/ready.html")

    app.register_blueprint(pages)


def no_invitation(person: GoogleIdentity) -> ResponseReturnValue:
    """Say which address has no invitation, so another one can be tried."""
    page = render_template(
        "hosted/no_invitation.html", email=person.email, mac_app_url=MAC_APP_URL
    )
    return page, 403


def failed(error: SignInFailedError) -> ResponseReturnValue:
    """Log the kind of problem, never who it was, and show the message."""
    current_app.logger.warning("Signing in failed: %s", error.reason)
    return show_message(FAILED)


def to_ready_page() -> Response:
    """Go on to the page that says the account is there.

    Going to another address takes Google's one-time code out of the browser's
    address bar, and reloading the page does not send a form again.
    """
    session[_READY] = True
    return redirect(url_for(f"{NAME}.ready"), code=303)


def remember(person: GoogleIdentity) -> None:
    """Keep who somebody is in their own browser while they read."""
    until = int(time.time()) + READING_SECONDS
    session[_NEWCOMER] = [person.google_id, person.email, until]


def newcomer() -> GoogleIdentity | None:
    """Return who is reading what is stored, or None if that was too long ago."""
    kept = session.get(_NEWCOMER)
    if kept is None:
        return None
    google_id, email, until = kept
    if time.time() >= until:
        session.pop(_NEWCOMER)
        return None
    return GoogleIdentity(google_id, email)
