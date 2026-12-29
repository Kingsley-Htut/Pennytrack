"""A made-up Google that answers PennyTrack's requests without the internet.

It checks what the real one checks: the client's secret, the exact return
address, PKCE, and that a code is used once. A test can change its signed answer
to see whether PennyTrack notices.
"""

import base64
import hashlib
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from joserfc import jwt
from joserfc.jwk import RSAKey
from made_up_google import CLIENT_ID, CLIENT_SECRET

ISSUER = "https://accounts.google.com"
KEY = RSAKey.generate_key(2048, {"kid": "made-up-1"})
OTHER_KEY = RSAKey.generate_key(2048, {"kid": "made-up-1"})


class FakeGoogle:
    """Google's side of one test."""

    def __init__(self) -> None:
        self.google_id = "1000000000001"
        self.email = "sam@example.com"
        self.asked: list[str] = []
        self.timeouts: list[Any] = []
        # What a test may change.
        self.claims: dict[str, Any] = {}
        self.missing: set[str] = set()
        self.key = KEY
        self.algorithm = "RS256"
        self.issuer = ISSUER
        self.broken: Exception | None = None
        self.status = 200
        self.with_signed_answer = True
        self._codes: dict[str, dict[str, str]] = {}

    def agree(self, address: str) -> str:
        """Do what a person does at Google. Return where Google sends them."""
        parts = urlsplit(address)
        assert parts.netloc == "accounts.google.com"
        asked = {name: values[0] for name, values in parse_qs(parts.query).items()}
        assert asked["client_id"] == CLIENT_ID
        code = secrets.token_urlsafe(16)
        self._codes[code] = asked
        return f"{asked['redirect_uri']}?state={asked['state']}&code={code}"

    def send(
        self, request: requests.PreparedRequest, **options: Any
    ) -> requests.Response:
        """Answer one request, in place of the network."""
        assert request.url is not None
        self.asked.append(request.url)
        self.timeouts.append(options.get("timeout"))
        if self.broken is not None:
            raise self.broken
        path = urlsplit(request.url).path
        if path == "/.well-known/openid-configuration":
            return self._reply(
                {
                    "issuer": self.issuer,
                    "authorization_endpoint": f"{ISSUER}/o/oauth2/v2/auth",
                    "token_endpoint": "https://oauth2.googleapis.com/token",
                    "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
                    "id_token_signing_alg_values_supported": ["RS256"],
                }
            )
        if path == "/oauth2/v3/certs":
            return self._reply({"keys": [KEY.as_dict(private=False)]})
        assert path == "/token", request.url
        return self._token(request)

    def _token(self, request: requests.PreparedRequest) -> requests.Response:
        body = request.body
        text = body.decode() if isinstance(body, bytes) else str(body)
        form = {name: values[0] for name, values in parse_qs(text).items()}
        credentials = f"{CLIENT_ID}:{CLIENT_SECRET}".encode()
        expected = f"Basic {base64.b64encode(credentials).decode()}"
        asked = self._codes.pop(form.get("code", ""), None)
        proof = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
        if (
            asked is None
            or request.headers.get("Authorization") != expected
            or form["redirect_uri"] != asked["redirect_uri"]
            or asked["code_challenge_method"] != "S256"
            or base64.urlsafe_b64encode(proof).decode().rstrip("=")
            != asked["code_challenge"]
        ):
            return self._reply({"error": "invalid_grant"}, 400)
        answer = {"access_token": "made-up-token", "token_type": "Bearer"}
        if self.with_signed_answer:
            answer["id_token"] = self._sign(asked["nonce"])
        return self._reply(answer, self.status)

    def _sign(self, nonce: str) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": self.google_id,
            "email": self.email,
            "email_verified": True,
            "nonce": nonce,
            "iat": now,
            "exp": now + 3600,
            **self.claims,
        }
        kept = {name: v for name, v in claims.items() if name not in self.missing}
        if self.algorithm == "none":
            parts = ({"alg": "none", "kid": "made-up-1"}, kept)
            coded = [
                base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")
                for part in parts
            ]
            return ".".join([*coded, ""])
        header = {"alg": self.algorithm, "kid": "made-up-1"}
        return jwt.encode(header, kept, self.key)

    @staticmethod
    def _reply(body: dict[str, Any], status: int = 200) -> requests.Response:
        reply = requests.Response()
        reply.status_code = status
        reply._content = json.dumps(body).encode()
        reply.headers["Content-Type"] = "application/json"
        return reply
