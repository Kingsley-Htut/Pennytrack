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
"""

import re

from flask import Flask, request
from flask.typing import ResponseReturnValue

from pennytrack.web.errors import error_response

# Exactly this computer's two names, with any port or none. ASCII matching
# keeps Unicode look-alike letters out.
_ALLOWED_HOST = re.compile(
    r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", re.ASCII | re.IGNORECASE
)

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


def session_cookie_name(port: int) -> str:
    """Return the session cookie's name for a server on ``port``."""
    return f"pennytrack_{port}"
