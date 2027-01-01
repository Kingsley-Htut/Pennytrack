"""The front page, and signing in and out, by invitation only (ADR 0036).

Someone presses the button, proves at Google who they are and comes back. If
they have an account they are done. If they have an invitation, they first read
what is stored, and an account is made only when they agree. In between, who
they are is kept in their own browser, in the signed session cookie, for a short
time. PennyTrack stores nothing about people who change their mind.

Whoever is let in gets a session (sessions.py) and goes on to the dashboard.
"""

import time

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
from werkzeug.wrappers import Response

from pennytrack.repository import StorageError
from pennytrack.validation import ValidationError
from pennytrack_hosted.accounts import Accounts
from pennytrack_hosted.google import (
    Google,
    GoogleIdentity,
    SignInCancelledError,
    SignInExpiredError,
    SignInFailedError,
)
from pennytrack_hosted.member_pages import TIME_ZONE, parse_time_zone
from pennytrack_hosted.security import VisitorPages
from pennytrack_hosted.sessions import Sessions
from pennytrack_hosted.time_zones import time_zones

NAME = "sign_in"
CALLBACK_PATH = "/sign-in/callback"
MAC_APP_URL = "https://github.com/Kingsley-Htut/Pennytrack"
# How long somebody may take to read what is stored.
READING_SECONDS = 15 * 60

# A key in the cookie for forms and messages. It never says who is signed in.
_NEWCOMER = "newcomer"
# Another one, for the page after an account was deleted. It names nobody.
FAREWELL = "farewell"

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
WAKING: Message = (
    503,
    "PennyTrack is not ready yet",
    "It may be waking up after a quiet time, or it is busy.",
    "Try again in a minute. If you were saving something, it was not saved.",
)
ENDED: Message = (
    401,
    "Welcome back",
    "You were signed out. That usually happens after a day without PennyTrack, and "
    "after a week in any case. Everything you saved is still there, unless you "
    "deleted your account.",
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
DELETED: Message = (
    200,
    "Your account is deleted",
    "Your expenses, budgets, categories and settings are gone, and you are signed out "
    "in every browser. Backups are erased within 30 days.",
    "PennyTrack no longer knows your Google account. Thank you for trying it.",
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
    # Signing in again helps with everything except these.
    button = message not in (NOT_SIGNED_OUT, BLOCKED, DELETED, WAKING)
    page = render_template(
        "hosted/message.html",
        title=title,
        what=what,
        advice=advice,
        button=button,
        # A form cannot be sent again from here, so only a page is offered.
        again=request.path if message is WAKING and request.method == "GET" else None,
    )
    return page, status


def visitor_pages(sessions: Sessions) -> VisitorPages:
    """Return the pages for people who are not signed in."""

    def front() -> ResponseReturnValue:
        # Whoever was reading what is stored and comes here changed their mind.
        session.pop(_NEWCOMER, None)
        if sessions.has_ended():
            return show_message(ENDED)
        return render_template("hosted/front.html", mac_app_url=MAC_APP_URL)

    def other() -> ResponseReturnValue:
        return show_message(ENDED if sessions.has_ended() else SIGN_IN_FIRST)

    def not_ready() -> ResponseReturnValue:
        return show_message(WAKING)

    return VisitorPages(front, other, not_ready)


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
        return ask_newcomer(person)

    @pages.post("/sign-in/new-account")
    def create_account() -> ResponseReturnValue:
        person = newcomer()
        if person is None:
            return show_message(EXPIRED)
        chosen = request.form.get(TIME_ZONE, "")
        try:
            zone = parse_time_zone(chosen)
        except ValidationError as error:
            return ask_newcomer(person, chosen, str(error))
        try:
            account = accounts.create(person.google_id, person.email)
            allowed = account is not None and sessions.sign_in(account)
        except StorageError:
            return show_message(NOT_READY)
        session.clear()
        if account is None:
            # It was removed or ran out while the page was open.
            return no_invitation(person)
        if not allowed:
            return show_message(BLOCKED)
        try:
            accounts.save_setting(account, TIME_ZONE, zone)
        except StorageError:
            # The account is there and works. Its pages ask for the time zone.
            current_app.logger.warning("A new account's time zone was not saved.")
        return to_home_page()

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

    @pages.get("/account-deleted")
    def account_deleted() -> ResponseReturnValue:
        # Only right after it happened. Anybody else would read something untrue.
        if session.pop(FAREWELL, None) is None:
            return redirect(url_for("pages.dashboard"), code=303)
        return show_message(DELETED)

    app.register_blueprint(pages)


def ask_newcomer(
    person: GoogleIdentity, zone: str = "", error: str | None = None
) -> ResponseReturnValue:
    """Show what is stored and ask for the time zone, before making an account."""
    page = render_template(
        "hosted/new_account.html",
        email=person.email,
        time_zones=time_zones(),
        zone=zone,
        error=error,
        error_list=[(TIME_ZONE, error)] if error else [],
    )
    return page, 400 if error else 200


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
