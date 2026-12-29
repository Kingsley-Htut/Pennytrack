"""Fixtures that several test files share."""

import importlib.util
import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from postgres import (
    HOW_TO_RUN,
    PostgresMissingError,
    on_github,
    temporary_database,
    test_server,
)

from pennytrack_hosted.postgres_repository import PostgresExpenses
from pennytrack_hosted.postgres_storage import PostgresStorage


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
        yield urlsplit(address).path.removeprefix("/")


@pytest.fixture
def hosted_database(postgres_server: str, migrated_template: str) -> Iterator[str]:
    """The address of a database with PennyTrack's tables and nothing in them."""
    with temporary_database(postgres_server, migrated_template) as address:
        yield address


def add_account(address: str) -> uuid.UUID:
    """Add an account and return its ID."""
    with psycopg.connect(address) as connection:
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
        yield PostgresExpenses(connection, account, for_change=True)


@pytest.fixture
def postgres_storage(hosted_database: str) -> Iterator[PostgresStorage]:
    """Everything of a new account, inside one open transaction."""
    account = add_account(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        yield PostgresStorage(connection, account, for_change=True)
