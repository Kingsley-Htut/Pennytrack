"""The website looks at its database's version before it uses it (ADR 0037)."""

import importlib.util
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import conninfo

from pennytrack.repository import StorageError
from pennytrack_hosted.database import (
    REQUIRED_VERSION,
    DatabaseUnreachableError,
    DatabaseVersionError,
    VersionCheck,
    encrypted,
    read_version,
)
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase
from pennytrack_hosted.settings import ADDRESS, DATABASE_URL, PORT, SECRET_KEY

NOWHERE = "postgresql://app:made-up-password@127.0.0.1:1/none"


def set_version(url: str, version: str | None) -> None:
    """Give an empty database a version table that says ``version``."""
    with psycopg.connect(url) as connection:
        connection.execute("CREATE SCHEMA IF NOT EXISTS pennytrack")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS pennytrack.schema_version (version_num text)"
        )
        connection.execute("DELETE FROM pennytrack.schema_version")
        if version is not None:
            connection.execute(
                "INSERT INTO pennytrack.schema_version VALUES (%s)", [version]
            )


def test_an_empty_database_is_too_old(postgres_database: str) -> None:
    assert read_version(postgres_database) == 0
    with pytest.raises(DatabaseVersionError, match="is at version 0"):
        VersionCheck(postgres_database).run()
    set_version(postgres_database, None)
    with pytest.raises(DatabaseVersionError):
        VersionCheck(postgres_database).run()


@pytest.mark.parametrize("more", [0, 1, 9])
def test_the_needed_version_and_newer_ones_are_good(
    postgres_database: str, more: int
) -> None:
    set_version(postgres_database, f"{REQUIRED_VERSION + more:04d}")
    VersionCheck(postgres_database).run()


def test_the_real_migrations_make_the_database_good(postgres_database: str) -> None:
    path = Path(__file__).resolve().parents[1] / "scripts" / "migrate_database.py"
    spec = importlib.util.spec_from_file_location("migrate_database", path)
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.forward(postgres_database)
    VersionCheck(postgres_database).run()


def test_a_good_database_is_looked_at_once(postgres_database: str) -> None:
    set_version(postgres_database, f"{REQUIRED_VERSION:04d}")
    check = VersionCheck(postgres_database)
    check.run()
    set_version(postgres_database, "0000")
    check.run()


def test_a_database_that_wakes_up_is_accepted_later(postgres_database: str) -> None:
    check = VersionCheck(postgres_database)
    with pytest.raises(StorageError, match="try again in a minute"):
        check.before_use()
    set_version(postgres_database, f"{REQUIRED_VERSION:04d}")
    check.before_use()


def test_a_database_that_does_not_answer_is_named_without_its_address() -> None:
    with pytest.raises(DatabaseUnreachableError) as caught:
        VersionCheck(NOWHERE).run()
    assert caught.value.__cause__ is None
    assert "made-up-password" not in str(caught.value)
    with pytest.raises(StorageError) as shown:
        VersionCheck(NOWHERE).before_use()
    assert "127.0.0.1" not in str(shown.value)


def free_port() -> int:
    """Return a port that is free now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def start(url: str, port: int) -> subprocess.Popen:
    """Start the website as its container does."""
    settings = {
        ADDRESS: "pennytrack.example",
        SECRET_KEY: "0123456789abcdefghijklmnopqrstuv",
        DATABASE_URL: url,
        PORT: str(port),
    }
    return subprocess.Popen(
        [sys.executable, "-m", "pennytrack_hosted"],
        env={**os.environ, **settings},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_the_website_does_not_start_with_an_old_database(
    postgres_database: str,
) -> None:
    with start(postgres_database, free_port()) as process:
        try:
            output, _ = process.communicate(timeout=30)
        finally:
            # Otherwise a website that wrongly starts would run for ever.
            process.kill()
    assert process.returncode == 1
    assert "PennyTrack cannot start. The database is at version 0" in output


def test_the_website_starts_while_its_database_sleeps() -> None:
    port = free_port()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with start(NOWHERE, port) as process:
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    url = f"http://127.0.0.1:{port}/health/live"
                    assert opener.open(url, timeout=5).status == 200
                    break
                except OSError:
                    assert time.monotonic() < deadline, "The website did not start."
                    time.sleep(0.1)
            process.send_signal(signal.SIGTERM)
            output, _ = process.communicate(timeout=20)
        finally:
            process.kill()
    assert process.returncode == 0
    assert "starts without it for now" in output
    assert "made-up-password" not in output


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://app@db.example/pennytrack",
        "postgresql://app@db.example/pennytrack?sslmode=prefer",
        "postgresql://app@203.0.113.5/pennytrack",
        "postgresql://app@db/pennytrack?hostaddr=203.0.113.5",
        "postgresql://app@db,db.example/pennytrack",
    ],
)
def test_a_database_elsewhere_is_always_reached_encrypted(url: str) -> None:
    assert conninfo.conninfo_to_dict(encrypted(url))["sslmode"] == "require"


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://app@db/pennytrack",
        "postgresql://app@localhost:5432/pennytrack",
        "postgresql://app@127.0.0.1/pennytrack",
        "postgresql://app@db.example/pennytrack?sslmode=verify-full",
    ],
)
def test_a_nearby_or_encrypted_address_stays_as_it_is(url: str) -> None:
    assert encrypted(url) == url


def test_a_database_without_encryption_is_refused(postgres_database: str) -> None:
    # The test server has none, which a database elsewhere must never get by with.
    url = f"{postgres_database}?sslmode=require"
    with pytest.raises(DatabaseUnreachableError):
        read_version(url)


def test_every_connection_of_the_website_is_encrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    def connect(url: str, **options: object) -> None:
        asked.append(url)
        raise psycopg.OperationalError

    monkeypatch.setattr(psycopg, "connect", connect)
    database = RequestDatabase(
        "postgresql://app@db.example/pennytrack", PostgresStorage, uuid.uuid4
    )
    with pytest.raises(DatabaseUnreachableError):
        database.check.run()
    for url in (*asked, database._pool.conninfo):
        assert conninfo.conninfo_to_dict(url)["sslmode"] == "require"
    assert len(asked) == 1
