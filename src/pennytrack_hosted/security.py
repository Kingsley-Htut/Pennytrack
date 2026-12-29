"""Who may reach the hosted edition's pages (requirements-v4 FR-47, FR-50).

Two checks run before anything else, in this order:

- The Host check refuses every address except the website's own.
- The sign-in check refuses every page that is not on the short public list.
  A new page is therefore closed until someone opens it on purpose.
"""

from collections.abc import Callable

from flask import Flask, Response, request
from flask.typing import ResponseReturnValue

from pennytrack.web.errors import error_response, wants_json

# Says only that the website is running (app.py).
LIVE_ENDPOINT = "live"
# Files that are the same for everybody, so a browser may keep them.
SHARED_ENDPOINTS = frozenset({"static", "favicon", "sign_in.static", LIVE_ENDPOINT})
# The only addresses that work without signing in: those files, and the steps of
# signing in itself.
PUBLIC_ENDPOINTS = SHARED_ENDPOINTS | {
    "sign_in.start",
    "sign_in.callback",
    "sign_in.new_account",
    "sign_in.create_account",
    "sign_in.sign_out",
    "sign_in.signed_out",
}
# A visitor sees the front page here, and a member the dashboard.
HOME_ENDPOINT = "pages.dashboard"

# On top of the headers that both editions send (pennytrack.web.security).
HOSTED_HEADERS = {
    # Browsers use HTTPS only for the next year.
    "Strict-Transport-Security": "max-age=31536000",
    # Over HTTPS, the form protection checks that a form came from this
    # website, so pages must name themselves to it. Others still learn nothing.
    "Referrer-Policy": "same-origin",
}

WRONG_ADDRESS_MESSAGE = "PennyTrack does not answer at this address."
SIGN_IN_TITLE = "Sign-in needed"
SIGN_IN_MESSAGE = (
    "This page is only for people with an account. Open PennyTrack in your browser "
    "and sign in first."
)


def nobody() -> bool:
    """Say that nobody may use the pages for expenses, which a later step opens."""
    return False


def register_hosted_headers(app: Flask) -> None:
    """Add the hosted edition's headers to every response.

    Register it before the shared headers. Flask runs these functions in
    reverse order, so this one has the last word.
    """

    @app.after_request
    def add_headers(response: Response) -> Response:
        response.headers.update(HOSTED_HEADERS)
        if request.endpoint not in SHARED_ENDPOINTS:
            # Keep people's data out of the browser's cache, which others who
            # use the same computer could read.
            response.headers["Cache-Control"] = "no-store"
        return response


def register_host_check(app: Flask, address: str) -> None:
    """Refuse every request that was not sent to ``address``.

    The sign of life is the one exception: a host may ask for it by a number
    or a name of its own, and it says nothing about anyone.
    """

    @app.before_request
    def refuse_other_addresses() -> ResponseReturnValue | None:
        if request.endpoint == LIVE_ENDPOINT:
            return None
        if request.headers.get("Host", "").lower() == address:
            return None
        return error_response(400, "Wrong address", WRONG_ADDRESS_MESSAGE)


def register_sign_in_check(
    app: Flask,
    signed_in: Callable[[], bool],
    front_page: Callable[[], ResponseReturnValue],
    visitor_page: Callable[[], ResponseReturnValue],
) -> None:
    """Refuse every page that is not public unless ``signed_in()`` is true.

    A visitor gets ``front_page()`` at the website's own address, and
    ``visitor_page()`` instead of any other page.
    """

    @app.before_request
    def refuse_visitors() -> ResponseReturnValue | None:
        # Without an endpoint there is no such page, and Flask says so.
        if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS:
            return None
        if signed_in():
            return None
        if wants_json():
            return error_response(401, SIGN_IN_TITLE, SIGN_IN_MESSAGE)
        if request.endpoint == HOME_ENDPOINT and request.method in ("GET", "HEAD"):
            return front_page()
        return visitor_page()
