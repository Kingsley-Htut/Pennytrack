"""Fixtures that several test files share."""

import os
from collections.abc import Iterator

import pytest
from postgres import (
    HOW_TO_RUN,
    PostgresMissingError,
    on_github,
    temporary_database,
    test_server,
)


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
