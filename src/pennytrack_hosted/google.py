"""Ask Google who somebody is (ADR 0036).

Authlib does the protocol: a random state and nonce for every attempt, PKCE,
and the checks of Google's signed answer. This module sets it up strictly, and
turns its answer into the two facts that PennyTrack keeps. Google's tokens are
never stored.
"""

import re
from dataclasses import dataclass
from typing import Any

from authlib.common.errors import AuthlibBaseError
from authlib.integrations.flask_client import OAuth, OAuthError
from flask import Flask
from flask.typing import ResponseReturnValue
from joserfc.errors import JoseError

ISSUER = "https://accounts.google.com"
DISCOVERY = f"{ISSUER}/.well-known/openid-configuration"
# Who somebody is and their address. Nothing else is asked for.
SCOPE = "openid email"
# Every problem with the network is an OSError, those of "requests" included. A
# request to Google that hangs would block one of the few threads.
TIMEOUT_SECONDS = 10
# Clocks may differ by this much when a signed answer's times are checked.
CLOCK_SECONDS = 60

# The same limits as the database (migration 0003).
_GOOGLE_ID = re.compile(r"[!-~]{1,255}", re.ASCII)
_EMAIL = re.compile(r"[^\s@\x00-\x1f\x7f]+@[^\s@\x00-\x1f\x7f]+")
LONGEST_EMAIL = 254


class SignInCancelledError(Exception):
    """Raised when the person said no at Google."""


class SignInExpiredError(Exception):
    """Raised when the answer does not belong to an attempt of this browser."""


class SignInFailedError(Exception):
    """Raised when Google cannot be reached or its answer is not good enough.

    ``reason`` is the kind of problem, without anything about the person.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class GoogleIdentity:
    """Who somebody is, as Google signed it."""

    google_id: str
    email: str


class Google:
    """Sends people to Google and reads the answer they bring back."""

    def __init__(
        self, app: Flask, client_id: str, client_secret: str, return_address: str
    ) -> None:
        self._return_address = return_address
        self._client: Any = OAuth(app).register(
            "google",
            client_id=client_id,
            client_secret=client_secret,
            server_metadata_url=DISCOVERY,
            issuer=ISSUER,
            client_kwargs={
                "scope": SCOPE,
                "code_challenge_method": "S256",
                "default_timeout": TIMEOUT_SECONDS,
            },
        )

    def send(self) -> ResponseReturnValue:
        """Send the browser to Google, or raise SignInFailedError.

        Google always asks which account to use, so someone with several can
        choose the invited one.
        """
        try:
            return self._client.authorize_redirect(
                self._return_address, prompt="select_account"
            )
        except (AuthlibBaseError, OSError, ValueError) as error:
            raise SignInFailedError(type(error).__name__) from None

    def read_answer(self) -> GoogleIdentity:
        """Return who came back in this request, or raise one of the errors above.

        Nothing from an exception's own text is passed on, because it can hold
        what Google, or an attacker, put into the address.
        """
        try:
            token = self._client.authorize_access_token(leeway=CLOCK_SECONDS)
        except OAuthError as error:
            if error.error == "access_denied":
                raise SignInCancelledError from None
            if error.error == "mismatching_state":
                raise SignInExpiredError from None
            raise SignInFailedError(type(error).__name__) from None
        except (AuthlibBaseError, JoseError, OSError, ValueError) as error:
            raise SignInFailedError(type(error).__name__) from None
        return read_identity(token.get("userinfo"))


def read_identity(claims: Any) -> GoogleIdentity:
    """Return the identity from Google's signed claims, or refuse them.

    ``claims`` is None when the answer had no signed part. An address that
    Google has not checked could belong to somebody else.
    """
    if not claims:
        raise SignInFailedError("NoSignedAnswer")
    google_id, email = claims.get("sub"), claims.get("email")
    if not isinstance(google_id, str) or _GOOGLE_ID.fullmatch(google_id) is None:
        raise SignInFailedError("NoGoogleId")
    if claims.get("email_verified") is not True:
        raise SignInFailedError("AddressNotVerified")
    if (
        not isinstance(email, str)
        or len(email) > LONGEST_EMAIL
        or _EMAIL.fullmatch(email) is None
    ):
        raise SignInFailedError("NoAddress")
    return GoogleIdentity(google_id, email)
