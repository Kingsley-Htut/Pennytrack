"""Previewed imports in Postgres: one each, once, for an hour (FR-53, ADR 0042)."""

import io
import re
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import add_account
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from postgres import as_operator
from test_member_pages_database import descriptions, send
from test_sign_in import BASE, create, get, new_browser, settings_for, sign_in
from werkzeug.test import TestResponse

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.repository import StorageError
from pennytrack.web.context import repository
from pennytrack.web.import_drafts import ImportDraft
from pennytrack_hosted.__main__ import build_website
from pennytrack_hosted.postgres_drafts import PostgresDrafts
from pennytrack_hosted.request_database import save_after_conflict, use_account

DRAFT = ImportDraft("date,amount,category,description\r\n", "bank.csv", 3, (2, 5))
HEADER = "date,amount,category,description\n"
REFUSED = psycopg.errors.InsufficientPrivilege


@pytest.fixture
def operator(hosted_database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(as_operator(hosted_database), autocommit=True) as connection:
        yield connection


class Person:
    """One account. Every call is a request of its own that is saved."""

    def __init__(self, database: str) -> None:
        self.database = database
        self.account = add_account(database)

    def store(self, draft: ImportDraft = DRAFT) -> str:
        with psycopg.connect(self.database) as connection:
            use_account(connection, self.account)
            return PostgresDrafts(connection, self.account).store(draft)

    def take(self, code: str, account: uuid.UUID | None = None) -> ImportDraft | None:
        with psycopg.connect(self.database) as connection:
            use_account(connection, self.account)
            return PostgresDrafts(connection, account or self.account).take(code)


@pytest.fixture
def sam(hosted_database: str) -> Person:
    return Person(hosted_database)


@pytest.fixture
def kim(hosted_database: str) -> Person:
    return Person(hosted_database)


def pass_time(operator: psycopg.Connection, time: str) -> None:
    operator.execute(
        "UPDATE pennytrack.import_previews SET expires_at = expires_at - %s::interval",
        [time],
    )


def owners(operator: psycopg.Connection) -> set[uuid.UUID]:
    rows = operator.execute("SELECT account_id FROM pennytrack.import_previews")
    return {account for (account,) in rows}


# The store


def test_a_draft_comes_back_exactly_and_once(sam: Person) -> None:
    code = sam.store()
    assert re.fullmatch(r"[A-Za-z0-9_-]{32}", code)
    assert sam.take(code) == DRAFT
    assert sam.take(code) is None


@pytest.mark.parametrize("code", ["", "not-a-code", "\0", "x" * 10_000])
def test_an_unknown_code_gives_nothing(sam: Person, code: str) -> None:
    kept = sam.store()
    assert sam.take(code) is None
    assert sam.take(kept) == DRAFT


def test_only_the_newest_is_kept(sam: Person, operator: psycopg.Connection) -> None:
    old = sam.store()
    newer = ImportDraft("other text", "new.csv", 1, ())
    code = sam.store(newer)
    assert owners(operator) == {sam.account}
    assert sam.take(old) is None
    assert sam.take(code) == newer


def test_it_lasts_an_hour(sam: Person, operator: psycopg.Connection) -> None:
    code = sam.store()
    pass_time(operator, "59 minutes")
    assert sam.take(code) == DRAFT
    code = sam.store()
    pass_time(operator, "1 hour")
    assert sam.take(code) is None


def test_it_belongs_to_one_account(sam: Person, kim: Person) -> None:
    code = sam.store()
    kims = kim.store()
    assert kim.take(code) is None
    # Not even if the code asks for the wrong account.
    assert kim.take(code, sam.account) is None
    # Neither try used it up, and nobody's preview replaced another's.
    assert sam.take(code) == DRAFT
    assert kim.take(kims) == DRAFT


def test_a_draft_cannot_be_stored_for_somebody_else(
    hosted_database: str, sam: Person, kim: Person
) -> None:
    with (
        psycopg.connect(hosted_database) as connection,
        pytest.raises(StorageError, match="Nothing was changed"),
    ):
        use_account(connection, kim.account)
        PostgresDrafts(connection, sam.account).store(DRAFT)


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        ("a\0b.csv", "ab.csv"),
        ("\ud800.csv", "?.csv"),
        ("\u98df\u8d39.csv", "\u98df\u8d39.csv"),
        ("x" * 300, "x" * 255),
    ],
)
def test_odd_file_names_and_texts_are_no_problem(
    sam: Person, name: str, kept: str
) -> None:
    text = "Caf\u00e9 \0 \u98df\u8d39\r\n"
    found = sam.take(sam.store(ImportDraft(text, name, 0, ())))
    assert found == ImportDraft(text, kept, 0, ())


def test_the_largest_file_fits(sam: Person) -> None:
    draft = ImportDraft("x" * MAX_IMPORT_BYTES, "big.csv", 1, tuple(range(200_000)))
    assert sam.take(sam.store(draft)) == draft


def test_two_previews_at_once_leave_one(
    sam: Person, operator: psycopg.Connection
) -> None:
    with ThreadPoolExecutor(8) as crowd:
        codes = list(crowd.map(lambda _: sam.store(), range(8)))
    assert owners(operator) == {sam.account}
    assert [sam.take(code) for code in codes].count(DRAFT) == 1


# Clearing away


def test_a_new_preview_clears_away_everybody_s_old_ones(
    hosted_database: str, sam: Person, kim: Person, operator: psycopg.Connection
) -> None:
    away = Person(hosted_database)
    away.store()
    pass_time(operator, "1 hour")
    kims = kim.store()
    assert owners(operator) == {kim.account}
    sam.store()
    assert owners(operator) == {kim.account, sam.account}
    assert kim.take(kims) == DRAFT


def test_the_cleaner_sees_nothing_and_deletes_only_old_ones(
    sam: Person, kim: Person, operator: psycopg.Connection
) -> None:
    sam.store()
    pass_time(operator, "1 hour")
    kim.store()
    assert owners(operator) == {kim.account}
    sam.store()
    operator.execute("SET ROLE pennytrack_cleaner")
    # Even without a WHERE, and even its owner's own rules bind it.
    assert operator.execute("DELETE FROM pennytrack.import_previews").rowcount == 0
    for query in (
        "SELECT content FROM pennytrack.import_previews",
        "SELECT account_id FROM pennytrack.import_previews",
        "UPDATE pennytrack.import_previews SET expires_at = now()",
        "SELECT count(description) FROM pennytrack.expenses",
        "CREATE TABLE pennytrack.made_up ()",
    ):
        with pytest.raises(REFUSED):
            operator.execute(query)


# On the website


@pytest.fixture
def site(hosted_database: str) -> Iterator[Flask]:
    app, database = build_website(settings_for(hosted_database))
    yield app
    database.close()


def copy_to(app: Flask, browser: FlaskClient) -> FlaskClient:
    """Return a browser with the same cookies, for another start of the website."""
    other = new_browser(app)
    for cookie in browser._cookies.values():
        other.set_cookie(cookie.key, cookie.value, domain=cookie.domain, secure=True)
    return other


@pytest.fixture
def browser(
    site: Flask, google: FakeGoogle, operator: psycopg.Connection
) -> FlaskClient:
    """Sam's browser, signed in to a new account."""
    operator.execute(
        "INSERT INTO pennytrack.invitations (email, expires_at) "
        "VALUES ('sam@example.com', now() + interval '1 day')"
    )
    browser = new_browser(site)
    sign_in(browser, google)
    assert create(browser).status_code == 303
    return browser


def preview(browser: FlaskClient, *words: str) -> str:
    rows = "".join(f"2026-12-02,3.50,Food,{word}\n" for word in words)
    file = (io.BytesIO((HEADER + rows).encode()), "made-up.csv")
    return code_in(send(browser, "/import-export/preview", file=file))


def code_in(page: TestResponse) -> str:
    found = re.search(r'name="draft" value="([^"]+)"', page.text)
    assert found is not None
    return found[1]


def confirm(browser: FlaskClient, code: str) -> TestResponse:
    return send(browser, "/import-export/import", draft=code)


def test_a_preview_survives_a_restart(
    hosted_database: str, browser: FlaskClient
) -> None:
    code = preview(browser, "Snack")
    app, database = build_website(settings_for(hosted_database))
    after = copy_to(app, browser)
    assert confirm(after, code).status_code == 302
    assert descriptions(after) == ["Snack"]
    again = confirm(after, code)
    assert again.status_code == 400
    assert "Only your newest preview is kept, for an hour" in again.text
    assert descriptions(after) == ["Snack"]
    database.close()


def test_the_new_preview_after_a_change_can_be_imported(
    browser: FlaskClient,
) -> None:
    """What a refused request did is undone, but not the preview it shows."""
    code = preview(browser, "Snack", "Tram")
    form = {"date": "2026-12-02", "amount": "3.50", "category": "Food"}
    send(browser, "/expenses/new", **form, description="Tram")
    changed = confirm(browser, code)
    assert changed.status_code == 409
    assert "Your expenses changed after the preview" in changed.text
    assert descriptions(browser) == ["Tram"]
    assert confirm(browser, code).status_code == 400
    assert confirm(browser, code_in(changed)).status_code == 302
    assert descriptions(browser) == ["Snack", "Tram"]


def test_an_import_that_fails_can_be_tried_again(
    browser: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = preview(browser, "Snack")

    def fail(*arguments: object, **options: object) -> None:
        raise StorageError("Made-up database trouble.")

    with monkeypatch.context() as patch:
        patch.setattr("pennytrack_hosted.edition.apply_import", fail)
        assert confirm(browser, code).status_code == 503
    assert descriptions(browser) == []
    assert confirm(browser, code).status_code == 302
    assert descriptions(browser) == ["Snack"]


def test_a_double_click_imports_once(site: Flask, browser: FlaskClient) -> None:
    code = preview(browser, "Snack")
    token = get(browser, "/api/csrf-token").get_json()["csrf_token"]
    copies = [copy_to(site, browser) for _ in range(6)]

    def press(copy: FlaskClient) -> int:
        form = {"csrf_token": token, "draft": code}
        return copy.post("/import-export/import", data=form, base_url=BASE).status_code

    with ThreadPoolExecutor(6) as crowd:
        assert sorted(crowd.map(press, copies)) == [302] + [400] * 5
    assert descriptions(browser) == ["Snack"]


@pytest.mark.parametrize(
    ("status", "asked", "saved"),
    [
        (200, False, True),
        (409, False, False),
        (409, True, True),
        (400, True, False),
        (503, True, False),
    ],
)
def test_only_a_conflict_that_asks_for_it_is_saved(
    site: Flask,
    google: FakeGoogle,
    request: pytest.FixtureRequest,
    status: int,
    asked: bool,
    saved: bool,
) -> None:
    def page() -> tuple[str, int]:
        repository().save_setting("made-up", "yes")
        if asked:
            save_after_conflict()
        return "Made-up", status

    site.add_url_rule("/made-up", "made_up", page, methods=["POST"])
    site.add_url_rule("/look", "look", lambda: str(repository().get_setting("made-up")))
    browser = request.getfixturevalue("browser")
    assert send(browser, "/made-up").status_code == status
    assert get(browser, "/look").text == ("yes" if saved else "None")


def test_a_file_with_errors_is_not_kept(
    browser: FlaskClient, operator: psycopg.Connection
) -> None:
    file = (io.BytesIO((HEADER + "nonsense,1,Food,x\n").encode()), "made-up.csv")
    reply = send(browser, "/import-export/preview", file=file)
    assert reply.status_code == 200
    assert owners(operator) == set()
