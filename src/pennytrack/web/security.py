"""Protection against other websites (ADR 0021).

PennyTrack listens on 127.0.0.1 and has no login (ADR 0019), so only programs
on this computer can connect. A website open in the browser on this computer
is one of them, though. Forms and the API already need a CSRF token, which
another website cannot read (ADR 0013, ADR 0014). This module adds two checks:

- The Host check. Every request names the address it was sent to in its Host
  header. With a trick called DNS rebinding, a website can make its own name
  point at 127.0.0.1, so the browser treats PennyTrack's pages as part of that
  website and lets its scripts read them. Such a request still carries the
  website's name, so every request whose Host is not 127.0.0.1 or localhost
  is refused before anything else runs.
- One session cookie name per port. Browsers share cookies between all the
  ports of an address, so two PennyTracks on different ports would replace
  each other's cookie and reject each other's forms.

It also adds security headers to every response (ADR 0022). They tell the
browser to load and send nothing outside PennyTrack, and never to show
PennyTrack inside another website's page.

The Mac app adds one more check, the launch secret (ADR 0026). None of the
checks above stops another program on this Mac: it can send the right Host
header and read every page. So the app makes a new secret at each launch and
keeps it in memory only. Its window opens the start address, /launch/ and the
secret, once; that sets a cookie holding the secret and goes to the
Dashboard. From then on, every request without that cookie is refused, right
after the Host check. "pennytrack serve" has no secret and works as in 2.0.
"""

import re
import secrets
import threading

from flask import Flask, Response, current_app, redirect, request
from flask.typing import ResponseReturnValue

from pennytrack.web.errors import error_response

# Exactly this computer's two names, with any port or none. ASCII matching
# keeps Unicode look-alike letters out.
_ALLOWED_HOST = re.compile(
    r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", re.ASCII | re.IGNORECASE
)

# Every directive is listed, so "default-src 'none'" blocks anything new
# until it is allowed here on purpose. PennyTrack has no inline scripts or
# styles (tests/test_design_tokens.py), so 'self' is all it needs.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ]
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    # Use the declared file type, never a guess from the content.
    "X-Content-Type-Options": "nosniff",
    # frame-ancestors above does this for current browsers; older ones need it.
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # Other websites cannot keep a handle on a PennyTrack window ...
    "Cross-Origin-Opener-Policy": "same-origin",
    # ... or load PennyTrack's pages and files into their own.
    "Cross-Origin-Resource-Policy": "same-origin",
}

WRONG_ADDRESS_MESSAGE = (
    "PennyTrack only answers requests sent to 127.0.0.1 or localhost. Use the "
    "address that pennytrack serve printed, such as 127.0.0.1:8765."
)


def is_allowed_host(host: str | None) -> bool:
    """Return True when a Host header names this computer as PennyTrack does."""
    return host is not None and _ALLOWED_HOST.fullmatch(host) is not None


def refuse_other_hosts() -> ResponseReturnValue | None:
    """Answer a request sent to any other name with a 400 error."""
    if is_allowed_host(request.headers.get("Host")):
        return None
    return error_response(400, "Wrong address", WRONG_ADDRESS_MESSAGE)


def register_host_check(app: Flask) -> None:
    """Make the Host check the first thing that every request meets.

    Flask runs before-request functions in the order they were registered and
    stops at the first one that answers. So this must be called before
    anything else registers one, such as CSRFProtect.init_app(): a refused
    request then never reaches the CSRF check, a page or the database.
    """
    app.before_request(refuse_other_hosts)


def add_security_headers(response: Response) -> Response:
    """Add PennyTrack's security headers to ``response``."""
    response.headers.update(SECURITY_HEADERS)
    return response


def register_security_headers(app: Flask) -> None:
    """Add the security headers to every response of ``app``.

    After-request functions also run for error pages, refused requests and
    static files, so every response gets the headers.
    """
    app.after_request(add_security_headers)


def session_cookie_name(port: int) -> str:
    """Return the session cookie's name for a server on ``port``."""
    return f"pennytrack_{port}"


# --- The launch secret (ADR 0026) ---

LAUNCH_PATH_PREFIX = "/launch/"
# Where the app keeps its LaunchGate in ``app.extensions``.
LAUNCH_EXTENSION_KEY = "pennytrack_launch_gate"
NOT_THIS_WINDOW_TITLE = "Not this window"
NOT_THIS_WINDOW_MESSAGE = (
    "This PennyTrack only answers its own app window. Open PennyTrack from the "
    "Dock or the Applications folder."
)
# Letters, digits, "-" and "_" can go in an address and a cookie unchanged.
# 32 or more of them are far too many to guess.
_USABLE_SECRET = re.compile(r"[A-Za-z0-9_-]{32,}", re.ASCII)


def new_launch_secret() -> str:
    """Return a new random secret for one launch of the app."""
    # 32 random bytes, written as 43 address-safe characters.
    return secrets.token_urlsafe(32)


def launch_path(secret: str) -> str:
    """Return the start address that the app's window opens first."""
    return f"{LAUNCH_PATH_PREFIX}{secret}"


def launch_cookie_name(port: int) -> str:
    """Return the name of the launch cookie for a server on ``port``.

    One name per port, like the session cookie (ADR 0021), so a browser that
    also has "pennytrack serve" open never mixes the two up.
    """
    return f"pennytrack_launch_{port}"


def launch_cookie_header(port: int, secret: str) -> dict[str, str]:
    """Return the header that carries the launch cookie, for the app's own checks.

    The app passes it to ``LocalServer.wait_until_ready()``, because the
    health check is refused without it too.
    """
    return {"Cookie": f"{launch_cookie_name(port)}={secret}"}


def _same(given: str | None, secret: str) -> bool:
    """Compare ``given`` with ``secret`` in constant time."""
    if given is None:
        return False
    # compare_digest only takes ASCII text, so compare the bytes instead.
    return secrets.compare_digest(given.encode("utf-8"), secret.encode("utf-8"))


class LaunchGate:
    """Holds one launch's secret and whether its start address has been used."""

    def __init__(self, secret: str) -> None:
        self._secret = secret
        self._used = False
        # Waitress answers requests on several threads at once.
        self._lock = threading.Lock()

    def accepts(self, cookie: str | None) -> bool:
        """Return True when a request's launch cookie holds the secret."""
        return _same(cookie, self._secret)

    def redeem(self, given: str) -> bool:
        """Return True the first time the right secret is given, then never again.

        A wrong secret does not use up the start address.
        """
        with self._lock:
            if self._used or not _same(given, self._secret):
                return False
            self._used = True
            return True


def refuse_other_windows() -> ResponseReturnValue | None:
    """Refuse every request that does not come from the app's own window."""
    gate: LaunchGate = current_app.extensions[LAUNCH_EXTENSION_KEY]
    # Waitress sets SERVER_PORT to the port it holds, not to what the client
    # says, so this is the cookie name the start address set.
    name = launch_cookie_name(int(request.environ["SERVER_PORT"]))
    has_cookie = gate.accepts(request.cookies.get(name))
    if request.path.startswith(LAUNCH_PATH_PREFIX):
        if has_cookie:
            # The window opened the start address again, perhaps on Reload.
            return _to_dashboard()
        given = request.path.removeprefix(LAUNCH_PATH_PREFIX)
        if request.method == "GET" and gate.redeem(given):
            response = _to_dashboard()
            # No expiry date, so the cookie ends when the app quits.
            # HttpOnly: page scripts cannot read it. SameSite=Strict: only
            # PennyTrack's own pages send it.
            response.set_cookie(
                name,
                given,
                path="/",
                httponly=True,
                samesite="Strict",
            )
            return response
    elif has_cookie:
        return None
    return error_response(403, NOT_THIS_WINDOW_TITLE, NOT_THIS_WINDOW_MESSAGE)


def _to_dashboard() -> Response:
    """Send the window on to the Dashboard, without caching the start address."""
    response = redirect("/", code=303)
    response.headers["Cache-Control"] = "no-store"
    return response


def register_launch_check(app: Flask) -> None:
    """Turn on the launch secret check when ``LAUNCH_SECRET`` is set.

    Call it right after ``register_host_check()`` and before anything else
    registers a before-request function, so a refused request never reaches
    the CSRF check, a page or the database. Without a secret, as in
    "pennytrack serve", nothing is registered and the app works as in 2.0.
    Raises ValueError for a secret that is too short or not address-safe.
    """
    secret = app.config.get("LAUNCH_SECRET")
    if secret is None:
        return
    if not isinstance(secret, str) or _USABLE_SECRET.fullmatch(secret) is None:
        raise ValueError(
            "LAUNCH_SECRET must be at least 32 letters, digits, '-' or '_'. "
            "Use new_launch_secret()."
        )
    app.extensions[LAUNCH_EXTENSION_KEY] = LaunchGate(secret)
    app.before_request(refuse_other_windows)
