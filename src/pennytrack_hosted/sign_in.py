"""The front page, and signing in and out, by invitation only (ADR 0036).

Someone presses the button, proves at Google who they are and comes back. If
they have an account they are done. If they have an invitation, they first read
what is stored, and an account is made only when they agree. In between, who
they are is kept in their own browser, in the signed session cookie, for a short
time. PennyTrack stores nothing about people who change their mind.

Whoever is let in gets a session (sessions.py). The pages for expenses are still
closed, so for now a member sees who they are and can sign out.
"""

import time
from collections.abc import Callable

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
from pennytrack_hosted.sessions import Sessions

NAME = "sign_in"
CALLBACK_PATH = "/sign-in/callback"
MAC_APP_URL = "https://github.com/Kingsley-Htut/Pennytrack"
# How long somebody may take to read what is stored.
READING_SECONDS = 15 * 60

# A key in the cookie for forms and messages. It never says who is signed in.
_NEWCOMER = "newcomer"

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
ENDED: Message = (
    401,
    "Welcome back",
    "You were signed out. That usually happens after a day without PennyTrack, and "
    "after a week in any case. Everything you saved is still there.",
    "A form you had not sent was not saved.",
)
SIGNED_OUT: Message = (
    200,
    "You are signed out",
    "Nobody can open your PennyTrack in this browser now.",
    "You may still be signed in to Google. On a shared computer, sign out there too.",
)
NOT_SIGNED_OUT: Message = (
    503,
    "You are still signed in",
    "PennyTrack could not reach its database, so it could not sign you out.",
    "Wait a minute, go back and choose Sign out again.",
)
BLOCKED: Message = (
    403,
    "Your access has been stopped",
    "Google confirmed who you are, but this account may not sign in at the moment. "
    "Its data has not been deleted.",
    "Ask the person who runs PennyTrack.",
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
    # Signing in again helps with everything except these two.
    button = message not in (NOT_SIGNED_OUT, BLOCKED)
    page = render_template(
        "hosted/message.html", title=title, what=what, advice=advice, button=button
    )
    return page, status


def closed_pages(
    sessions: Sessions,
) -> tuple[Callable[[], ResponseReturnValue], Callable[[], ResponseReturnValue]]:
    """Return what to show at the website's own address, and instead of any other
    page, while the pages for expenses are closed.
    """

    def home() -> ResponseReturnValue:
        # Whoever was reading what is stored and comes here changed their mind.
        session.pop(_NEWCOMER, None)
        try:
            member = sessions.member()
        except StorageError:
            return show_message(NOT_READY)
        if member is not None:
            return render_template("hosted/member.html", email=member.email)
        if sessions.has_ended():
            return show_message(ENDED)
        return render_template("hosted/front.html", mac_app_url=MAC_APP_URL)

    def other_page() -> ResponseReturnValue:
        try:
            member = sessions.member()
        except StorageError:
            return show_message(NOT_READY)
        if member is not None:
            return redirect(url_for("pages.dashboard"), code=303)
        return show_message(ENDED if sessions.has_ended() else SIGN_IN_FIRST)

    return home, other_page


def register_sign_in(
    app: Flask, google: Google, accounts: Accounts, sessions: Sessions
) -> None:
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
            invited = account is None and accounts.is_invited(person.email)
            allowed = account is not None and sessions.sign_in(account)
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
            return to_home_page() if allowed else show_message(BLOCKED)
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
            allowed = account is not None and sessions.sign_in(account)
        except StorageError:
            return show_message(NOT_READY)
        session.clear()
        if account is None:
            # It was removed or ran out while the page was open.
            return no_invitation(person)
        return to_home_page() if allowed else show_message(BLOCKED)

    @pages.post("/sign-out")
    def sign_out() -> ResponseReturnValue:
        try:
            sessions.sign_out()
        except StorageError:
            return show_message(NOT_SIGNED_OUT)
        session.clear()
        return redirect(url_for(f"{NAME}.signed_out"), code=303)

    @pages.get("/signed-out")
    def signed_out() -> ResponseReturnValue:
        # Someone who is signed in must not read here that they are not.
        try:
            member = sessions.member()
        except StorageError:
            return show_message(NOT_READY)
        if member is not None:
            return redirect(url_for("pages.dashboard"), code=303)
        return show_message(SIGNED_OUT)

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


def to_home_page() -> Response:
    """Go on to the website's own address, now as a member.

    Going to another address takes Google's one-time code out of the browser's
    address bar, and reloading the page does not send a form again.
    """
    return redirect(url_for("pages.dashboard"), code=303)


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
