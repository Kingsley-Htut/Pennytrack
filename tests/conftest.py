"""Fixtures that several test files share."""

import importlib.util
import os
import secrets
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from urllib.parse import urlsplit

import psycopg
import pytest
import requests
from fake_google import FakeGoogle
from postgres import (
    APP_LOGIN,
    HOW_TO_RUN,
    PostgresMissingError,
    as_operator,
    on_github,
    signed_in_as,
    temporary_database,
    test_server,
)

from pennytrack_hosted.postgres_repository import PostgresExpenses
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

APP_PASSWORD = secrets.token_hex(24)
BACKUP_PASSWORD = secrets.token_hex(24)
LIST_PASSWORD = secrets.token_hex(24)


@pytest.fixture(scope="session")
def postgres_server() -> str:
    """The Postgres to test with. Missing, it skips here but fails on GitHub."""
    try:
        return test_server(os.environ)
    except PostgresMissingError as error:
        if on_github(os.environ):
            pytest.fail(f"The Postgres tests must run on GitHub. {error}")
        pytest.skip(HOW_TO_RUN)


@pytest.fixture
def postgres_database(postgres_server: str) -> Iterator[str]:
    """The address of an empty database that only this test uses."""
    with temporary_database(postgres_server) as address:
        yield address


@pytest.fixture(scope="session")
def migrated_template(postgres_server: str) -> Iterator[str]:
    """The name of a database with the newest tables, to copy from."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "migrate_database.py"
    spec = importlib.util.spec_from_file_location("migrate_database", path)
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    with temporary_database(postgres_server) as address:
        tool.forward(address)
        given = {
            "PENNYTRACK_NEW_APP_PASSWORD": APP_PASSWORD,
            "PENNYTRACK_NEW_BACKUP_PASSWORD": BACKUP_PASSWORD,
        }
        assert tool.main(["logins"], {tool.URL_SETTING: address, **given}) == 0
        yield urlsplit(address).path.removeprefix("/")


def load_list_tool() -> ModuleType:
    """Return scripts/deleted_accounts.py, which is not a package."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "deleted_accounts.py"
    spec = importlib.util.spec_from_file_location("deleted_accounts", path)
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


@pytest.fixture
def deleted_list(postgres_server: str) -> Iterator[str]:
    """The address of an empty list of deleted accounts, for the website's login."""
    tool = load_list_tool()
    with temporary_database(postgres_server) as address:
        given = {tool.LIST_SETTING: address, tool.PASSWORD_SETTING: LIST_PASSWORD}
        assert tool.main(["set-up"], given) == 0
        yield signed_in_as(address, tool.LOGIN, LIST_PASSWORD)


@pytest.fixture
def hosted_database(postgres_server: str, migrated_template: str) -> Iterator[str]:
    """The address of a database with PennyTrack's tables and nothing in them.

    It is for the website's restricted login, as online. ``as_operator`` gives
    the administrator's address.
    """
    with temporary_database(postgres_server, migrated_template) as address:
        yield signed_in_as(address, APP_LOGIN, APP_PASSWORD)


def add_account(address: str) -> uuid.UUID:
    """Add an account and return its ID. The website itself may not."""
    with psycopg.connect(as_operator(address)) as connection:
        row = connection.execute(
            "INSERT INTO pennytrack.accounts DEFAULT VALUES RETURNING id"
        ).fetchone()
    assert row is not None
    return row[0]


@pytest.fixture
def postgres_expenses(hosted_database: str) -> Iterator[PostgresExpenses]:
    """The expenses of a new account, inside one open transaction."""
    account = add_account(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        use_account(connection, account)
        yield PostgresExpenses(connection, account, for_change=True)


@pytest.fixture
def postgres_storage(hosted_database: str) -> Iterator[PostgresStorage]:
    """Everything of a new account, inside one open transaction."""
    account = add_account(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        use_account(connection, account)
        yield PostgresStorage(connection, account, for_change=True)


@pytest.fixture(autouse=True)
def no_internet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail a test that would ask the real Google."""

    def refuse(*arguments: object, **options: object) -> None:
        raise AssertionError("A test tried to reach the internet.")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", refuse)


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    """The made-up Google. No request of this test can reach the internet."""
    fake = FakeGoogle()

    def send(
        adapter: object, request: requests.PreparedRequest, **options: object
    ) -> requests.Response:
        return fake.send(request, **options)

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return fake
