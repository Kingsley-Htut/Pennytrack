"""The complete export of a member, with real sessions and Postgres (FR-54)."""

import json
import uuid

import psycopg
import pytest
from conftest import add_account
from flask import Flask
from flask.testing import FlaskClient
from test_member_pages_database import operator, people, send, site
from test_sign_in import get

from pennytrack.repository import StorageError
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

__all__ = ["operator", "people", "site"]

EVERYTHING = "/import-export/everything"


def everything(browser: FlaskClient) -> dict:
    reply = get(browser, EVERYTHING)
    assert reply.status_code == 200
    return json.loads(reply.data)


def test_a_member_gets_everything_of_their_own(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam = people["sam"]
    send(sam, "/categories", name="Hobby")
    send(sam, "/budgets/set", budget="overall", month="2026-12", amount="400.00")
    send(sam, "/settings", currency_symbol="\u20ac", time_zone="Asia/Tokyo")
    file = everything(sam)
    assert file["made_by"].endswith(" (web)")
    assert file["summary"] == {
        "expenses": 1,
        "total": "5.00",
        "budget_changes": 1,
        "custom_categories": 1,
    }
    assert file["expenses"][0]["description"] == "Made-up by sam"
    assert file["custom_categories"] == ["Hobby"]
    assert file["budget_changes"] == [
        {"category": None, "from": "2026-12", "amount": "400.00"}
    ]
    assert file["settings"] == {
        "currency_symbol": "\u20ac",
        "time_zone": "Asia/Tokyo",
    }
    account = file["account"]
    assert (account["email"], account["google_account_id"]) == ("sam@example.com", "0")
    row = operator.execute(
        "SELECT to_char(a.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SSZ'),"
        " encode(s.code_hash, 'hex'), s.id::text, a.id::text"
        " FROM pennytrack.accounts a"
        " JOIN pennytrack.google_identities i ON i.account_id = a.id"
        " JOIN pennytrack.sessions s ON s.account_id = a.id"
        " WHERE i.email = 'sam@example.com'"
    ).fetchall()
    ((created, *never_shown),) = row
    assert account["created_at"] == created
    (session,) = account["sessions"]
    assert session.keys() == {"signed_in_at", "last_used_at", "ends_at"}
    assert session["signed_in_at"][:10] < session["ends_at"][:10]
    # Codes, fingerprints and internal numbers stay inside, and so does Kim.
    text = get(sam, EVERYTHING).text
    cookies = [cookie.value for cookie in sam._cookies.values()]
    for secret in (*never_shown, *cookies, "kim@example.com", "Made-up by kim"):
        assert secret not in text


def test_the_page_and_settings_offer_it(people: dict[str, FlaskClient]) -> None:
    for path in ("/import-export", "/settings"):
        page = get(people["sam"], path).text
        assert f'href="{EVERYTHING}">Download everything</a>' in page
    page = get(people["sam"], "/import-export").text
    assert "It includes your email address, Google account ID" in page


def test_it_is_not_kept_by_the_browser_and_needs_a_member(
    site: Flask, people: dict[str, FlaskClient]
) -> None:
    reply = get(people["sam"], EVERYTHING)
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.headers["Content-Disposition"].startswith("attachment; ")
    visitor = site.test_client()
    refused = get(visitor, EVERYTHING)
    assert refused.status_code != 200
    assert b"pennytrack-complete-export" not in refused.data


def sessions_of(connection: psycopg.Connection) -> int:
    row = connection.execute(
        "SELECT count(*) FROM pennytrack.own_sessions()"
    ).fetchone()
    assert row is not None
    return int(row[0])


def test_the_function_answers_only_for_the_present_account(
    hosted_database: str, people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    rows = operator.execute(
        "SELECT account_id FROM pennytrack.google_identities ORDER BY google_id"
    ).fetchall()
    ((sam,), (kim,)) = rows
    operator.execute(
        "INSERT INTO pennytrack.sessions (account_id, code_hash, ends_at) "
        "VALUES (%s, sha256('made-up'), now() + interval '1 day')",
        [kim],
    )
    for account, count in ((sam, 1), (kim, 2), (uuid.uuid4(), 0)):
        with psycopg.connect(hosted_database) as website:
            use_account(website, account)
            assert sessions_of(website) == count
    with psycopg.connect(hosted_database) as website:
        assert sessions_of(website) == 0


def test_an_account_without_an_identity_is_an_error(hosted_database: str) -> None:
    """An incomplete file must not look complete."""
    account = add_account(hosted_database)
    with psycopg.connect(hosted_database) as website:
        use_account(website, account)
        storage = PostgresStorage(website, account, for_change=False)
        with pytest.raises(StorageError):
            storage.account_details()
