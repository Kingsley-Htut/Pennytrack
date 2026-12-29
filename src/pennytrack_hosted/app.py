"""Build the hosted edition's web app (ADR 0033)."""

import datetime
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue
from werkzeug.middleware.proxy_fix import ProxyFix

from pennytrack.repository import StorageError
from pennytrack.web.edition import Storage
from pennytrack.web.shared_app import build_shared_app
from pennytrack_hosted.edition import HostedEdition
from pennytrack_hosted.security import (
    LIVE_ENDPOINT,
    nobody,
    register_host_check,
    register_hosted_headers,
    register_sign_in_check,
)
from pennytrack_hosted.settings import HostedSettings

# Browsers accept a cookie with this prefix only if it is Secure, for the whole
# website and for this exact host.
SESSION_COOKIE = "__Host-pennytrack"
LIVE_PATH = "/health/live"


def no_storage() -> Storage:
    """Say that nothing is stored, for an app that is built without a database."""
    raise StorageError("PennyTrack has no online storage yet.")


def utc_today() -> datetime.date:
    """Return today's date in UTC. A later step gives each account a time zone."""
    return datetime.datetime.now(datetime.UTC).date()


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
    signed_in: Callable[[], bool] = nobody,
) -> Flask:
    """Build the website.

    ``open_storage`` comes from ``RequestDatabase``, and ``signed_in`` from a
    later step. Tests replace both. They are arguments, not settings, so nothing
    in the host's environment can open the website by mistake. ``config`` is for
    tests.
    """
    values: dict[str, Any] = {
        # Fixed, so forms and sign-ins survive the service going to sleep.
        "SECRET_KEY": settings.secret_key,
        "SESSION_COOKIE_NAME": SESSION_COOKIE,
        "SESSION_COOKIE_SECURE": True,
        "SESSION_COOKIE_HTTPONLY": True,
        "TODAY": utc_today,
    }
    values.update(config or {})
    guards = (
        register_hosted_headers,
        partial(register_host_check, address=settings.address),
        partial(register_sign_in_check, signed_in=signed_in),
    )
    app = build_shared_app(HostedEdition(open_storage, signed_in), values, guards)
    app.add_url_rule(LIVE_PATH, LIVE_ENDPOINT, live)
    # The host ends HTTPS and passes requests on with a header that says so.
    # Only that header, from the one proxy in front, is believed.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)  # type: ignore[method-assign]
    return app
