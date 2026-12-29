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


_CHECKS = {
    ADDRESS: _address_problem,
    SECRET_KEY: _secret_problem,
    DATABASE_URL: _database_problem,
}


def read_settings(environment: Mapping[str, str]) -> HostedSettings:
    """Return the settings, or raise SettingsError naming every problem."""
    values = {name: environment.get(name, "").strip() for name in _CHECKS}
    problems = []
    for name, find_problem in _CHECKS.items():
        problem = find_problem(values[name]) if values[name] else "is missing"
        if problem is not None:
            problems.append(f"{name} {problem}.")
    if problems:
        raise SettingsError("PennyTrack cannot start. " + " ".join(problems))
    return HostedSettings(
        address=values[ADDRESS].lower(),
        secret_key=values[SECRET_KEY],
        database_url=values[DATABASE_URL],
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
