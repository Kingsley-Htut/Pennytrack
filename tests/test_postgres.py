"""The tests reach a real Postgres 18, and what it does unlike SQLite.

The storage itself comes in later steps of 4.0. These are the facts that its
design rests on (docs/migration-log.md, ADR 0034).
"""

import subprocess
import sys
import unicodedata
from pathlib import Path

import psycopg
import pytest
from postgres import (
    URL_SETTING,
    PostgresMissingError,
    UnsafePostgresError,
    temporary_database,
    test_server,
)

ROOT = Path(__file__).resolve().parents[1]
LARGEST_AMOUNT = 99_999_999_999
# How the hosted edition compares and sorts names (ADR 0039).
FOLD = 'casefold({} COLLATE "pg_unicode_fast")'


# Finding the Postgres


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_postgres_on_this_computer_is_accepted(host: str) -> None:
    url = f"postgresql://postgres:made-up@{host}:5432/postgres"
    assert test_server({URL_SETTING: url}) == url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://owner:made-up@db.example.neon.tech/main",
        "postgresql://owner:made-up@localhost.evil.example/main",
        "postgresql://owner:made-up@localhost,db.example/main",
        "postgresql://owner:made-up@localhost/main?hostaddr=203.0.113.5",
        "postgresql:///main",
    ],
)
def test_a_postgres_elsewhere_is_refused_without_its_password(url: str) -> None:
    with pytest.raises(UnsafePostgresError) as caught:
        test_server({URL_SETTING: url})
    assert "made-up" not in str(caught.value)


@pytest.mark.parametrize("environment", [{}, {URL_SETTING: " "}])
def test_a_missing_postgres_is_noticed(environment: dict[str, str]) -> None:
    with pytest.raises(PostgresMissingError):
        test_server(environment)


@pytest.mark.parametrize(
    ("github", "code", "words"),
    [("true", 1, "must run on GitHub"), ("", 0, "1 skipped")],
)
def test_without_postgres_github_fails_and_a_mac_skips(
    github: str, code: int, words: str
) -> None:
    name = f"{Path(__file__).name}::test_the_server_is_postgres_18"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", name],
        cwd=ROOT / "tests",
        env={"PATH": "/usr/bin:/bin", "GITHUB_ACTIONS": github},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == code, done.stdout
    assert words in done.stdout


# What Postgres does


def test_the_server_is_postgres_18(postgres_database: str) -> None:
    with psycopg.connect(postgres_database) as connection:
        assert connection.info.server_version // 10_000 == 18


def test_every_test_gets_its_own_database(postgres_server: str) -> None:
    with temporary_database(postgres_server) as first:
        with temporary_database(postgres_server) as second:
            with psycopg.connect(first) as connection:
                connection.execute("CREATE TABLE only_here (id integer)")
            with psycopg.connect(second) as connection:
                row = connection.execute("SELECT to_regclass('only_here')").fetchone()
    assert row == (None,)
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(first)


def test_the_largest_amount_needs_a_bigint(postgres_database: str) -> None:
    with psycopg.connect(postgres_database, autocommit=True) as connection:
        connection.execute("CREATE TABLE amounts (big bigint, small integer)")
        connection.execute("INSERT INTO amounts (big) VALUES (%s)", [LARGEST_AMOUNT])
        assert connection.execute("SELECT big FROM amounts").fetchone() == (
            LARGEST_AMOUNT,
        )
        with pytest.raises(psycopg.errors.NumericValueOutOfRange):
            connection.execute(
                "INSERT INTO amounts (small) VALUES (%s)", [LARGEST_AMOUNT]
            )


def test_text_keeps_its_accents_but_cannot_hold_a_nul(postgres_database: str) -> None:
    with psycopg.connect(postgres_database, autocommit=True) as connection:
        connection.execute("CREATE TABLE words (word text)")
        for word in ("Caf\u00e9", "\u98df\u8d39", "\U0001f600"):
            row = connection.execute(
                "INSERT INTO words VALUES (%s) RETURNING word", [word]
            ).fetchone()
            assert row == (word,)
        with pytest.raises(psycopg.DataError):
            connection.execute("INSERT INTO words VALUES (%s)", ["a\x00b"])


def test_names_are_compared_exactly_as_python_compares_them(
    postgres_database: str,
) -> None:
    letters = "chr(code)"
    query = f"""
        SELECT code, {FOLD.format(letters)}
        FROM generate_series(1, 1114111) AS code
        WHERE code NOT BETWEEN 55296 AND 57343
          AND {FOLD.format(letters)} <> {letters}
    """
    with psycopg.connect(postgres_database) as connection:
        folded = {chr(code): form for code, form in connection.execute(query)}
    # Postgres knows some letters that are newer than this Python's tables.
    known = {
        letter: form
        for letter, form in folded.items()
        if not unicodedata.category(letter) == "Cn"
    }
    everything = map(chr, (*range(1, 0xD800), *range(0xE000, 0x110000)))
    expected = {
        letter: letter.casefold()
        for letter in everything
        if letter.casefold() != letter
    }
    assert len(expected) > 1000
    assert known == expected


def test_names_are_sorted_exactly_as_python_sorts_them(postgres_database: str) -> None:
    names = ["zoo", "\u00c9clair", "Caf\u00e9", "apple", "STRASSE", "\u98df\u8d39"]
    names += [
        "Stra\u00dfe",
        "\u00d1and\u00fa",
        "banana",
        "CAF\u00c9",
        "\u039f\u0394\u039f\u03a3",
    ]
    query = f"""
        SELECT name FROM unnest(%s::text[]) WITH ORDINALITY AS given (name, place)
        ORDER BY {FOLD.format("name")} COLLATE "C", place
    """
    with psycopg.connect(postgres_database) as connection:
        rows = connection.execute(query, [names]).fetchall()
    assert [name for (name,) in rows] == sorted(names, key=str.casefold)
