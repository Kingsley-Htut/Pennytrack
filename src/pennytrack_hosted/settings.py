"""The hosted edition's settings, read from the host's environment.

They are never read from a file, which could end up in Git. A missing or weak
setting stops the website from starting. The message names the setting and says
what is wrong, but never shows its value, because logs are not private.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

import psycopg
from psycopg import conninfo

from pennytrack_hosted.database import ENCRYPTED_MODES, is_nearby

ADDRESS = "PENNYTRACK_ADDRESS"
SECRET_KEY = "PENNYTRACK_SECRET_KEY"
DATABASE_URL = "PENNYTRACK_DATABASE_URL"
DELETED_LIST_URL = "PENNYTRACK_DELETED_LIST_URL"
HEALTH_KEY = "PENNYTRACK_HEALTH_KEY"
GOOGLE_CLIENT_ID = "PENNYTRACK_GOOGLE_CLIENT_ID"
GOOGLE_CLIENT_SECRET = "PENNYTRACK_GOOGLE_CLIENT_SECRET"
# The host names this one itself, so it has no PENNYTRACK_ in front.
PORT = "PORT"
DEFAULT_PORT = 8000

# A host name with an optional port, such as "example.com" or "localhost:8000".
_ADDRESS = re.compile(
    r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*"
    r"(?::[0-9]{1,5})?",
    re.ASCII,
)
_DATABASE_SCHEMES = ("postgresql://", "postgres://")
_GOOGLE_CLIENT_ID = re.compile(r"[\w-]+\.apps\.googleusercontent\.com", re.ASCII)
# Google chooses this secret. The check only catches a wrong or cut-off value.
_GOOGLE_CLIENT_SECRET = re.compile(r"[\w-]{20,200}", re.ASCII)
MIN_SECRET_LENGTH = 32
# A random key of 32 characters has far more. This catches keys such as
# "aaaa...", not every weak one.
MIN_DIFFERENT_CHARACTERS = 10


class SettingsError(Exception):
    """Raised when the website must not start with the settings it was given."""


@dataclass(frozen=True)
class HostedSettings:
    """What the website needs from its host. Secrets stay out of ``repr()``."""

    address: str
    secret_key: str = field(repr=False)
    database_url: str = field(repr=False)
    google_client_id: str
    google_client_secret: str = field(repr=False)
    deleted_list_url: str = field(repr=False)
    health_key: str = field(repr=False)


def _address_problem(value: str) -> str | None:
    if _ADDRESS.fullmatch(value.lower()) is None:
        return "must be a host name only, without https:// or a path"
    return None


def _secret_problem(value: str) -> str | None:
    if len(value) < MIN_SECRET_LENGTH:
        return f"must have at least {MIN_SECRET_LENGTH} characters"
    if len(set(value)) < MIN_DIFFERENT_CHARACTERS:
        return "is too easy to guess; use a long random value"
    return None


def _database_problem(value: str) -> str | None:
    if not value.startswith(_DATABASE_SCHEMES):
        return "must start with postgresql://"
    try:
        mode = conninfo.conninfo_to_dict(value).get("sslmode")
        nearby = is_nearby(value)
    except psycopg.Error:
        return "cannot be read"
    if mode is not None and mode not in ENCRYPTED_MODES and not nearby:
        return "must not turn off encryption for a database on another computer"
    return None


def _google_id_problem(value: str) -> str | None:
    if _GOOGLE_CLIENT_ID.fullmatch(value) is None:
        return "must end with .apps.googleusercontent.com"
    return None


def _google_secret_problem(value: str) -> str | None:
    if _GOOGLE_CLIENT_SECRET.fullmatch(value) is None:
        return "does not look like a client secret from Google"
    return None


_CHECKS = {
    ADDRESS: _address_problem,
    SECRET_KEY: _secret_problem,
    DATABASE_URL: _database_problem,
    DELETED_LIST_URL: _database_problem,
    HEALTH_KEY: _secret_problem,
    GOOGLE_CLIENT_ID: _google_id_problem,
    GOOGLE_CLIENT_SECRET: _google_secret_problem,
}


def _same_server(one: str, other: str) -> bool:
    """Say whether two addresses lead to one server, through Neon's pool or not."""
    hosts = [
        str(conninfo.conninfo_to_dict(url).get("host") or "").lower()
        for url in (one, other)
    ]
    return hosts[0].replace("-pooler.", ".") == hosts[1].replace("-pooler.", ".")


def read_settings(environment: Mapping[str, str]) -> HostedSettings:
    """Return the settings, or raise SettingsError naming every problem."""
    values = {name: environment.get(name, "").strip() for name in _CHECKS}
    problems = []
    for name, find_problem in _CHECKS.items():
        problem = find_problem(values[name]) if values[name] else "is missing"
        if problem is not None:
            problems.append(f"{name} {problem}.")
    if not problems and _same_server(values[DATABASE_URL], values[DELETED_LIST_URL]):
        # Restoring that server would take the list back in time as well.
        problems.append(f"{DELETED_LIST_URL} must not be the main database's server.")
    if values[HEALTH_KEY] and values[HEALTH_KEY] == values[SECRET_KEY]:
        # The operator's computer has this one, and the other one signs every cookie.
        problems.append(f"{HEALTH_KEY} must not be the same as {SECRET_KEY}.")
    if problems:
        raise SettingsError("PennyTrack cannot start. " + " ".join(problems))
    return HostedSettings(
        address=values[ADDRESS].lower(),
        secret_key=values[SECRET_KEY],
        database_url=values[DATABASE_URL],
        google_client_id=values[GOOGLE_CLIENT_ID],
        google_client_secret=values[GOOGLE_CLIENT_SECRET],
        deleted_list_url=values[DELETED_LIST_URL],
        health_key=values[HEALTH_KEY],
    )


def read_port(environment: Mapping[str, str]) -> int:
    """Return the port to listen on, or raise SettingsError."""
    text = environment.get(PORT, "").strip()
    if not text:
        return DEFAULT_PORT
    if re.fullmatch(r"[0-9]{1,5}", text, re.ASCII) and 1 <= int(text) <= 65535:
        return int(text)
    raise SettingsError(
        f"PennyTrack cannot start. {PORT} must be a number from 1 to 65535."
    )
