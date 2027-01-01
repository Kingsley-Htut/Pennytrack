"""Ask a running website whether it and its databases are well, and how fast.

This is for the operator. It asks two addresses, one after the other (ADR 0049):

- ``/health/live`` says that the website runs. It uses no database.
- ``/health/database`` asks both databases, which wakes them. It needs a key.

Usage:
    python scripts/check_website.py

The website's address and key come from PENNYTRACK_CHECK_ADDRESS and
PENNYTRACK_HEALTH_KEY, or the command asks for them. The key is never shown.
"""

import getpass
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from http.client import HTTPException
from urllib.parse import urlsplit

import certifi

ADDRESS_SETTING = "PENNYTRACK_CHECK_ADDRESS"
KEY_SETTING = "PENNYTRACK_HEALTH_KEY"
# A free host can take a minute to wake up.
LONGEST_WAIT = 120
NAMES = {"database": "main database", "deleted_list": "list of deleted accounts"}


class CheckProblem(Exception):
    """Raised with a message for the operator when something is not well."""


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """Never takes the key to another address."""

    def redirect_request(self, *arguments: object, **options: object) -> None:
        """Follow nothing."""


def read_address(environment: Mapping[str, str]) -> str:
    """Return where the website is, or refuse an address that would show the key."""
    address = environment.get(ADDRESS_SETTING, "").strip()
    address = (address or input("The website's address: ").strip()).rstrip("/")
    parts = urlsplit(address)
    local = parts.scheme == "http" and parts.hostname == "localhost"
    if not (parts.scheme == "https" or local) or not parts.hostname:
        raise CheckProblem("The address must start with https://.")
    if parts.path or parts.query or parts.username:
        raise CheckProblem("Give only the website's own address, without a page.")
    return address


def ask(url: str, key: str = "") -> tuple[int, bytes, float]:
    """Return the status, the answer and the seconds it took."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    asked = urllib.request.Request(url, headers=headers)
    trusted = ssl.create_default_context()
    # A Mac's Python may know no certificate authorities of its own.
    trusted.load_verify_locations(certifi.where())
    secure = urllib.request.HTTPSHandler(context=trusted)
    began = time.monotonic()
    try:
        with urllib.request.build_opener(NoRedirects, secure).open(
            asked, timeout=LONGEST_WAIT
        ) as reply:
            status, body = reply.status, reply.read()
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read()
    except (OSError, HTTPException) as error:
        raise CheckProblem(f"No answer ({type(error).__name__}).") from None
    return status, body, time.monotonic() - began


def check(environment: Mapping[str, str]) -> None:
    """Ask both questions and print the times."""
    address = read_address(environment)
    key = environment.get(KEY_SETTING, "").strip() or getpass.getpass(
        "Its health key (not shown): "
    )
    status, _, seconds = ask(f"{address}/health/live")
    if status != 200:
        raise CheckProblem(f"The website answered {status}.")
    print(f"  ok    the website runs: {seconds:.2f} seconds")
    status, body, seconds = ask(f"{address}/health/database", key.strip())
    if status == 404:
        raise CheckProblem("The website does not know this key.")
    try:
        times = json.loads(body)["milliseconds"]
        answers = {words: times[name] for name, words in NAMES.items()}
    except (ValueError, KeyError, TypeError):
        raise CheckProblem(f"The database check answered {status}.") from None
    for words, spent in answers.items():
        if spent is None:
            print(f"  BAD   the {words} cannot be used")
        else:
            print(f"  ok    the {words} answers: {spent} ms")
    if status != 200 or None in answers.values():
        raise CheckProblem("Something is wrong. The website's log says what kind.")
    print(f"DONE: everything answers. Both databases together: {seconds:.2f} seconds.")


def main(environment: Mapping[str, str] = os.environ) -> int:
    """Return 0 if everything is well."""
    try:
        check(environment)
    except CheckProblem as problem:
        print(f"STOP: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
