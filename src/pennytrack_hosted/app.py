"""Build the hosted edition's web app (ADR 0033)."""

from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue
from werkzeug.middleware.proxy_fix import ProxyFix

from pennytrack.repository import StorageError
from pennytrack.web.edition import Storage
from pennytrack.web.shared_app import build_shared_app
from pennytrack_hosted.account_deletion import DeleteAccount, no_deletion
from pennytrack_hosted.accounts import Accounts, NoAccounts
from pennytrack_hosted.daily_limits import NoteUse, no_limit
from pennytrack_hosted.delete_pages import register_delete_pages
from pennytrack_hosted.edition import HostedEdition
from pennytrack_hosted.everything_pages import register_everything_pages
from pennytrack_hosted.google import Google
from pennytrack_hosted.health import Checks, register_database_check
from pennytrack_hosted.logs import register_request_log
from pennytrack_hosted.made_up_pages import register_made_up_pages
from pennytrack_hosted.member_pages import (
    member_today,
    register_member_pages,
    utc_now,
)
from pennytrack_hosted.security import (
    LIVE_ENDPOINT,
    register_host_check,
    register_hosted_headers,
    register_sign_in_check,
)
from pennytrack_hosted.sessions import Member, NoSessions, Sessions, SessionStore
from pennytrack_hosted.settings import HostedSettings
from pennytrack_hosted.sign_in import register_sign_in, return_address, visitor_pages

# Browsers accept a cookie with this prefix only if it is Secure, for the whole
# website and for this exact host.
SESSION_COOKIE = "__Host-pennytrack"
LIVE_PATH = "/health/live"


def no_storage() -> Storage:
    """Say that nothing is stored, for an app that is built without a database."""
    raise StorageError("PennyTrack has no online storage yet.")


def live() -> ResponseReturnValue:
    """Say that the website is running, without using the database.

    The host asks every few seconds. Using the database here would keep it
    awake and use up its free hours.
    """
    return jsonify(status="ok")


def create_hosted_app(
    settings: HostedSettings,
    config: Mapping[str, Any] | None = None,
    *,
    open_storage: Callable[[], Storage] = no_storage,
    accounts: Accounts | None = None,
    session_store: SessionStore | None = None,
    current_member: Callable[[], Member | None] | None = None,
    note_use: NoteUse = no_limit,
    delete_account: DeleteAccount = no_deletion,
    checks: Checks | None = None,
) -> Flask:
    """Build the website.

    ``open_storage``, ``accounts``, ``session_store``, ``note_use``,
    ``delete_account`` and ``checks`` come from the database. Tests replace them, and
    can say who is signed in with ``current_member``.
    They are arguments, not settings, so nothing in the host's environment can
    open the website by mistake. ``config`` is for tests.
    """
    values: dict[str, Any] = {
        # Fixed, so forms and sign-ins survive the service going to sleep.
        "SECRET_KEY": settings.secret_key,
        "SESSION_COOKIE_NAME": SESSION_COOKIE,
        "SESSION_COOKIE_SECURE": True,
        "SESSION_COOKIE_HTTPONLY": True,
        "NOW": utc_now,
        "TODAY": member_today,
    }
    values.update(config or {})
    sessions = Sessions(settings.secret_key, session_store or NoSessions())
    member = current_member or sessions.member
    guards = (
        register_request_log,
        register_hosted_headers,
        partial(register_host_check, address=settings.address),
        partial(
            register_sign_in_check,
            signed_in=lambda: member() is not None,
            visitors=visitor_pages(sessions),
        ),
    )
    edition = HostedEdition(open_storage, member, note_use)
    app = build_shared_app(edition, values, guards)
    app.add_url_rule(LIVE_PATH, LIVE_ENDPOINT, live)
    register_database_check(app, settings.health_key, checks or {})
    google = Google(
        app,
        settings.google_client_id,
        settings.google_client_secret,
        return_address(settings.address),
    )
    register_sign_in(app, google, accounts or NoAccounts(), sessions)
    register_member_pages(app)
    register_everything_pages(app)
    register_made_up_pages(app)
    register_delete_pages(app, delete_account, sessions, edition.known_member)
    sessions.register(app)
    # The host ends HTTPS and passes requests on with a header that says so.
    # Only that header, from the one proxy in front, is believed.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)  # type: ignore[method-assign]
    return app
