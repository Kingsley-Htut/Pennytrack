"""Helpers shared by the test files (ADR 0020, issue #46).

They were first written for the journey tests, which follow what a person
does across several features: the web app with "today" fixed, a test client
that keeps cookies like a browser, the CSRF token that a page or the API
hands out, and short ways to send forms and JSON. The page, API and serve
tests use them too, instead of keeping their own copies. Every helper works
on a database in pytest's ``tmp_path``, so nothing here can reach
~/.pennytrack.

The journeys keep CSRF protection on, as it is in "pennytrack serve", so
every change they send carries a real token.
"""

import io
import re
import socket
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack.web.server import HOST

TODAY = date(2026, 12, 17)
CSV_HEADER = "date,amount,category,description\r\n"

_FORM_TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')
_DRAFT_CODE = re.compile(r'name="draft" value="([^"]+)"')


def build_app(database: Path, **settings: object) -> Flask:
    """Build the web app on ``database``, with today fixed at 2026-12-17."""
    config = {"TESTING": True, "TODAY": lambda: TODAY}
    return create_app(database, {**config, **settings})


def browser(database: Path) -> FlaskClient:
    """Return a test client that keeps its cookies between requests."""
    return build_app(database).test_client()


def text(response: TestResponse) -> str:
    """Return the body of a response as text."""
    return response.get_data(as_text=True)


def form_token(body: str) -> str:
    """Return the CSRF token from the first form in a page."""
    match = _FORM_TOKEN.search(body)
    assert match is not None, "the page has no form token"
    return match.group(1)


def draft_code(body: str) -> str:
    """Return the one-time code of an import preview."""
    match = _DRAFT_CODE.search(body)
    assert match is not None, "the page has no import code"
    return match.group(1)


def submit(
    client: FlaskClient,
    url: str,
    fields: Mapping[str, Any],
    *,
    form_page: str | None = None,
) -> TestResponse:
    """Send a form as a browser does: open its page, then post with the token.

    ``form_page`` is the page that shows the form, when it is not ``url``.
    """
    opened = client.get(form_page or url)
    assert opened.status_code == 200, f"{form_page or url} gave {opened.status_code}"
    return client.post(url, data={**fields, "csrf_token": form_token(text(opened))})


def follow(client: FlaskClient, response: TestResponse) -> str:
    """Follow a redirect after a form and return the page it leads to."""
    assert response.status_code == 302, text(response)
    return text(client.get(response.headers["Location"]))


def preview_file(
    client: FlaskClient, content: bytes, name: str = "expenses.csv"
) -> TestResponse:
    """Upload a CSV file on the Import / Export page to preview it."""
    token = form_token(text(client.get("/import-export")))
    data = {"file": (io.BytesIO(content), name), "csrf_token": token}
    return client.post("/import-export/preview", data=data)


def api_headers(client: FlaskClient) -> dict[str, str]:
    """Return the header that lets a script change data through the API."""
    token = client.get("/api/csrf-token").get_json()["csrf_token"]
    return {"X-CSRFToken": token}


def api_post(client: FlaskClient, url: str, body: Mapping[str, Any]) -> TestResponse:
    """Send JSON to the API with the CSRF token."""
    return client.post(url, json=dict(body), headers=api_headers(client))


def api_patch(client: FlaskClient, url: str, body: Mapping[str, Any]) -> TestResponse:
    """Change part of an item through the API with the CSRF token."""
    return client.patch(url, json=dict(body), headers=api_headers(client))


def add_expense(
    client: FlaskClient, day: str, amount: str, category: str, description: str
) -> str:
    """Add an expense through the API and return its new ID."""
    body = {
        "date": day,
        "amount": amount,
        "category": category,
        "description": description,
    }
    response = api_post(client, "/api/expenses", body)
    assert response.status_code == 201, text(response)
    return response.get_json()["id"]


def seed(database: Path, rows: Iterable[tuple[str, str, str, str]]) -> None:
    """Store synthetic expenses directly, as EXP-0001, EXP-0002 and so on."""
    SqliteExpenseRepository(database).add_many(
        NewExpense(
            date=date.fromisoformat(day),
            amount=Decimal(amount),
            category=category,
            description=description,
        )
        for day, amount, category, description in rows
    )


def stored(database: Path) -> list[tuple[str, str, str, str, str]]:
    """Return what the database holds, as text, ordered by ID."""
    return [
        (
            expense.id,
            expense.date.isoformat(),
            f"{expense.amount:.2f}",
            expense.category,
            expense.description,
        )
        for expense in SqliteExpenseRepository(database).list_all()
    ]


def csv_file(*rows: str) -> bytes:
    """Return a CSV file with the import header and the given rows."""
    return (CSV_HEADER + "".join(f"{row}\r\n" for row in rows)).encode("utf-8")


def import_backups(database: Path) -> list[str]:
    """Return the names of the backups made before imports, oldest first."""
    pattern = f"{database.name}.pre-import-*.bak"
    return sorted(path.name for path in database.parent.glob(pattern))


def free_port() -> int:
    """Return a port on 127.0.0.1 that is free right now."""
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


class FakeTaskDispatcher:
    """Stands in for Waitress's worker threads, which it has none of."""

    def shutdown(self, cancel_pending: bool = True, timeout: float = 5) -> bool:
        return True


class FakeServer:
    """Stands in for Waitress. Its run() returns at once, like after Ctrl+C."""

    def __init__(self, app: Flask, port: int) -> None:
        self.app = app
        self.effective_port = port
        self.served = False
        self.closed = False
        self.task_dispatcher = FakeTaskDispatcher()

    def run(self) -> None:
        self.served = True

    def close(self) -> None:
        self.closed = True
