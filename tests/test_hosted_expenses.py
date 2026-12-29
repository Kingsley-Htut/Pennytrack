"""The hosted edition's expense pages and API on Postgres (FR-50, FR-52).

Two members use the real pages. Who is signed in is said by a cookie that only
these tests know, because sign-in is built later. Budgets, categories and
settings come with the next step, so they are empty here.
"""

import datetime
import re
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from html import unescape

import psycopg
import pytest
from conftest import add_account
from flask import Flask, request
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from pennytrack.budgets import BudgetChange
from pennytrack.web.context import expense_service, repository
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.postgres_repository import PostgresExpenses
from pennytrack_hosted.request_database import (
    BUSY,
    NOT_CONFIRMED,
    RequestDatabase,
)
from pennytrack_hosted.settings import HostedSettings

ADDRESS = "pennytrack.example"
BASE = f"https://{ADDRESS}"
SETTINGS = HostedSettings(
    ADDRESS, "0123456789abcdefghijklmnopqrstuv", "postgresql://db.example/pennytrack"
)
EXPENSE = {
    "date": "2026-12-10",
    "amount": "45.90",
    "category": "Food",
    "description": "Weekly groceries",
}


class ExpensesOnly(PostgresExpenses):
    """Postgres expenses, with nothing else stored yet."""

    def list_budget_changes(self) -> list[BudgetChange]:
        return []

    def save_budget_change(self, change: BudgetChange) -> None:
        raise NotImplementedError

    def list_custom_categories(self) -> list[str]:
        return []

    def add_custom_category(self, name: str) -> None:
        raise NotImplementedError

    def get_setting(self, key: str) -> str | None:
        return None

    def save_setting(self, key: str, value: str) -> None:
        raise NotImplementedError


def build(address: str) -> tuple[Flask, RequestDatabase]:
    """Build the website on the database at ``address``."""
    database = RequestDatabase(
        address, ExpensesOnly, lambda: uuid.UUID(request.cookies["test-member"])
    )
    app = create_hosted_app(
        SETTINGS,
        {"WTF_CSRF_ENABLED": False},
        open_storage=database.open_storage,
        signed_in=lambda: "test-member" in request.cookies,
    )
    database.register(app)
    return app, database


@pytest.fixture
def site(hosted_database: str) -> Iterator[Flask]:
    app, database = build(hosted_database)
    yield app
    database.close()


class Member:
    """Somebody's browser."""

    def __init__(self, app: Flask, account: uuid.UUID) -> None:
        self.client: FlaskClient = app.test_client()
        self.client.set_cookie("test-member", str(account), domain=ADDRESS)

    def get(self, path: str) -> TestResponse:
        return self.client.get(path, base_url=BASE)

    def send(self, path: str, **fields: str) -> TestResponse:
        return self.client.post(path, data=fields, base_url=BASE)

    def api(self, method: str, path: str, **options: object) -> TestResponse:
        return self.client.open(path, method=method, base_url=BASE, **options)

    def descriptions(self) -> list[str]:
        found = self.api("GET", "/api/expenses?sort=date&order=asc").get_json()
        return sorted(item["description"] for item in found["expenses"])


@pytest.fixture
def member(site: Flask, hosted_database: str) -> Member:
    return Member(site, add_account(hosted_database))


@pytest.fixture
def stranger(site: Flask, hosted_database: str) -> Member:
    return Member(site, add_account(hosted_database))


def hidden(reply: TestResponse, name: str) -> str:
    """Return the value of a hidden field of a page."""
    found = re.search(rf'name="{name}" value="([^"]*)"', reply.text)
    assert found is not None, name
    return unescape(found.group(1))


def add(member: Member, **changes: str) -> None:
    reply = member.api("POST", "/api/expenses", json={**EXPENSE, **changes})
    assert reply.status_code == 201


# Everyday use


def test_adding_editing_and_deleting(member: Member) -> None:
    code = hidden(member.get("/expenses/new"), "form_code")
    reply = member.send("/expenses/new", **EXPENSE, form_code=code)
    assert reply.status_code == 302
    assert "Expense EXP-0001 added." in member.get("/expenses").text
    stamp = hidden(member.get("/expenses/EXP-0001/edit"), "stamp")
    changed = {**EXPENSE, "description": "Groceries"}
    reply = member.send("/expenses/EXP-0001/edit", **changed, stamp=stamp)
    assert reply.status_code == 302
    assert member.descriptions() == ["Groceries"]
    stamp = hidden(member.get("/expenses/EXP-0001/delete"), "stamp")
    assert member.send("/expenses/EXP-0001/delete", stamp=stamp).status_code == 302
    assert member.descriptions() == []


def test_a_form_with_a_mistake_keeps_its_code_and_stamp(member: Member) -> None:
    code = hidden(member.get("/expenses/new"), "form_code")
    wrong = {**EXPENSE, "amount": "a lot"}
    reply = member.send("/expenses/new", **wrong, form_code=code)
    assert reply.status_code == 400
    assert hidden(reply, "form_code") == code
    add(member)
    stamp = hidden(member.get("/expenses/EXP-0001/edit"), "stamp")
    reply = member.send("/expenses/EXP-0001/edit", **wrong, stamp=stamp)
    assert reply.status_code == 400
    assert hidden(reply, "stamp") == stamp


# Another member's expenses


def test_another_member_s_expense_looks_like_one_that_does_not_exist(
    member: Member, stranger: Member
) -> None:
    add(member)
    add(member, description="Second")
    add(stranger, description="Theirs")
    stamp = hidden(member.get("/expenses/EXP-0002/edit"), "stamp")
    tries = (
        ("GET", "/expenses/{}/edit", {}),
        ("POST", "/expenses/{}/edit", {"data": {**EXPENSE, "stamp": stamp}}),
        ("GET", "/expenses/{}/delete", {}),
        ("POST", "/expenses/{}/delete", {"data": {"stamp": stamp}}),
        ("GET", "/api/expenses/{}", {}),
        ("PATCH", "/api/expenses/{}", {"json": {"amount": "1.00"}}),
        ("DELETE", "/api/expenses/{}", {}),
    )
    for method, path, options in tries:
        real = stranger.api(method, path.format("EXP-0002"), **options)
        none = stranger.api(method, path.format("EXP-0777"), **options)
        assert real.status_code == none.status_code == 404, (method, path)
        same = re.sub(r'(form_code" value=")[^"]*', r"\1", real.text)
        other = re.sub(r'(form_code" value=")[^"]*', r"\1", none.text)
        assert same.replace("EXP-0002", "EXP-0777") == other, (method, path)
    assert member.descriptions() == ["Second", "Weekly groceries"]
    assert stranger.descriptions() == ["Theirs"]


# Two tabs


def open_two_tabs(member: Member) -> str:
    """Open an edit page, and change the expense in another tab after that."""
    add(member)
    old = hidden(member.get("/expenses/EXP-0001/edit"), "stamp")
    reply = member.api("PATCH", "/api/expenses/EXP-0001", json={"amount": "48.00"})
    assert reply.status_code == 200
    return old


def test_an_outdated_edit_shows_both_versions_and_saves_nothing(
    member: Member,
) -> None:
    old = open_two_tabs(member)
    typed = {**EXPENSE, "description": "Groceries <b>"}
    reply = member.send("/expenses/EXP-0001/edit", **typed, stamp=old)
    assert reply.status_code == 409
    page = " ".join(unescape(reply.text).split())
    assert (
        "This expense was changed after you opened it, so your changes were not "
        "saved. Choose which version to keep." in page
    )
    assert "<td>48.00</td> <td>45.90 <strong>(different)</strong></td>" in page
    assert "Groceries &lt;b&gt;" in reply.text
    assert page.count("(different)") == 2
    assert member.descriptions() == ["Weekly groceries"]
    # "Save what I typed" sends the same words with the new stamp.
    new = hidden(reply, "stamp")
    assert new != old
    fields = {name: hidden(reply, name) for name in EXPENSE}
    assert fields == typed
    again = member.send("/expenses/EXP-0001/edit", **fields, stamp=new)
    assert again.status_code == 302
    assert member.descriptions() == ["Groceries <b>"]


@pytest.mark.parametrize("stamp", [None, "", "nonsense"])
def test_a_form_without_a_good_stamp_is_treated_as_outdated(
    member: Member, stamp: str | None
) -> None:
    add(member)
    sent = {} if stamp is None else {"stamp": stamp}
    changed = {**EXPENSE, "description": "Lost"}
    for path in ("edit", "delete"):
        reply = member.send(f"/expenses/EXP-0001/{path}", **changed, **sent)
        assert reply.status_code == 409
    assert member.descriptions() == ["Weekly groceries"]


def test_the_same_amount_written_another_way_is_not_different(member: Member) -> None:
    old = open_two_tabs(member)
    typed = {**EXPENSE, "amount": " 48 "}
    reply = member.send("/expenses/EXP-0001/edit", **typed, stamp=old)
    assert "(different)" not in reply.text


def test_an_edit_of_a_deleted_expense_can_be_added_as_a_new_one(
    member: Member,
) -> None:
    add(member)
    stamp = hidden(member.get("/expenses/EXP-0001/edit"), "stamp")
    member.api("DELETE", "/api/expenses/EXP-0001")
    typed = {**EXPENSE, "description": "Still wanted"}
    reply = member.send("/expenses/EXP-0001/edit", **typed, stamp=stamp)
    assert reply.status_code == 404
    assert "This expense was deleted after you opened it" in reply.text
    assert "Add it as a new expense" in reply.text
    assert 'value="Still wanted"' in reply.text
    assert member.descriptions() == []
    code = hidden(reply, "form_code")
    assert member.send("/expenses/new", **typed, form_code=code).status_code == 302
    assert member.descriptions() == ["Still wanted"]


def test_an_old_tab_never_touches_a_new_expense_with_the_same_number(
    member: Member,
) -> None:
    add(member)
    stamp = hidden(member.get("/expenses/EXP-0001/edit"), "stamp")
    member.api("DELETE", "/api/expenses/EXP-0001")
    add(member)  # The same number, the same words and the same version number.
    typed = {**EXPENSE, "description": "From the old tab"}
    edit = member.send("/expenses/EXP-0001/edit", **typed, stamp=stamp)
    delete = member.send("/expenses/EXP-0001/delete", stamp=stamp)
    assert (edit.status_code, delete.status_code) == (409, 409)
    assert member.descriptions() == ["Weekly groceries"]


def test_a_changed_expense_is_shown_again_instead_of_deleted(member: Member) -> None:
    add(member)
    old = hidden(member.get("/expenses/EXP-0001/delete"), "stamp")
    member.api("PATCH", "/api/expenses/EXP-0001", json={"amount": "48.00"})
    reply = member.send("/expenses/EXP-0001/delete", stamp=old)
    assert reply.status_code == 409
    assert "so it was not deleted" in reply.text
    assert "$48.00" in reply.text
    new = hidden(reply, "stamp")
    assert member.send("/expenses/EXP-0001/delete", stamp=new).status_code == 302
    assert member.descriptions() == []


def test_add_clicked_many_times_adds_one_expense(site: Flask, member: Member) -> None:
    code = hidden(member.get("/expenses/new"), "form_code")
    cookie = member.client.get_cookie("test-member", domain=ADDRESS)
    assert cookie is not None
    start = threading.Barrier(4)

    def click(_: int) -> int:
        tab = Member(site, uuid.UUID(cookie.value))
        start.wait(10)
        return tab.send("/expenses/new", **EXPENSE, form_code=code).status_code

    with ThreadPoolExecutor(4) as clicks:
        assert list(clicks.map(click, range(4))) == [302] * 4
    assert member.descriptions() == ["Weekly groceries"]


# The JSON API


def test_the_api_keeps_changes_to_different_fields(member: Member) -> None:
    add(member)
    path = "/api/expenses/EXP-0001"
    member.api("PATCH", path, json={"amount": "48.00"})
    member.api("PATCH", path, json={"description": "Groceries"})
    after = member.api("GET", path).get_json()
    assert (after["amount"], after["description"]) == ("48.00", "Groceries")


def test_the_api_refuses_an_outdated_version(member: Member) -> None:
    add(member)
    path = "/api/expenses/EXP-0001"
    old = member.api("GET", path).get_json()["version"]
    listed = member.api("GET", "/api/expenses").get_json()["expenses"][0]
    assert listed["version"] == old
    body = {"amount": "48.00", "version": old}
    new = member.api("PATCH", path, json=body).get_json()["version"]
    assert new != old
    for reply in (
        member.api("PATCH", path, json=body),
        member.api("PATCH", path, json={"amount": "1.00", "version": 7}),
        member.api("DELETE", f"{path}?version={old}"),
    ):
        assert reply.status_code == 409
        assert reply.get_json()["error"]["title"] == "Expense changed"
    assert member.api("GET", path).get_json()["amount"] == "48.00"
    assert member.api("DELETE", f"{path}?version={new}").status_code == 200


# Each request succeeds or changes nothing


def test_an_error_after_saving_undoes_everything(
    site: Flask, member: Member, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("Made-up problem")

    monkeypatch.setattr("pennytrack.web.pages.flash", broken)
    reply = member.send("/expenses/new", **EXPENSE)
    assert reply.status_code == 500
    monkeypatch.undo()
    assert member.descriptions() == []


def test_a_page_that_only_shows_something_cannot_change_anything(
    site: Flask, hosted_database: str
) -> None:
    account = add_account(hosted_database)
    app, database = build(hosted_database)

    def sneaky() -> str:
        day = datetime.date(2026, 12, 10)
        expense_service().add_expense(day, Decimal("1.00"), "Food", "Sneaky")
        return "added"

    app.add_url_rule("/sneaky", "sneaky", sneaky)
    visitor = Member(app, account)
    assert visitor.get("/sneaky").status_code == 503
    assert visitor.descriptions() == []
    database.close()


def test_a_save_that_fails_at_the_end_does_not_claim_success(
    member: Member, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit = psycopg.Connection.commit

    def lost(connection: psycopg.Connection) -> None:
        # Only a transaction that changed something has a number.
        query = "SELECT pg_current_xact_id_if_assigned() IS NULL"
        if connection.execute(query).fetchone() == (True,):
            return commit(connection)
        connection.rollback()
        raise psycopg.OperationalError("made-up: the connection was lost")

    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Connection, "commit", lost)
        reply = member.send("/expenses/new", **EXPENSE)
    assert reply.status_code == 503
    assert NOT_CONFIRMED in reply.text
    assert "added." not in reply.text
    assert "added." not in member.get("/expenses").text
    assert member.descriptions() == []


def test_a_lost_connection_is_replaced(
    member: Member, hosted_database: str, site: Flask
) -> None:
    add(member)
    with psycopg.connect(hosted_database, autocommit=True) as admin:
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
    assert member.descriptions() == ["Weekly groceries"]


def test_too_many_requests_get_a_clear_message(
    hosted_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pennytrack_hosted.request_database.WAIT_SECONDS", 0.2)
    monkeypatch.setattr("pennytrack_hosted.request_database.MOST_CONNECTIONS", 1)
    account = add_account(hosted_database)
    app, database = build(hosted_database)
    held, done = threading.Event(), threading.Event()

    def slow() -> str:
        repository().list_all()
        held.set()
        done.wait(10)
        return "finished"

    app.add_url_rule("/slow", "slow", slow)
    with ThreadPoolExecutor(1) as other:
        waiting = other.submit(Member(app, account).get, "/slow")
        assert held.wait(10)
        reply = Member(app, account).get("/api/expenses")
        done.set()
        assert waiting.result(10).status_code == 200
    assert reply.status_code == 503
    assert reply.get_json()["error"]["message"] == BUSY
    assert Member(app, account).get("/api/expenses").status_code == 200
    database.close()


def test_the_pool_s_log_never_names_the_database(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, database = build("postgresql://app:made-up-password@127.0.0.1:1/none")
    reply = Member(app, uuid.uuid4()).get("/api/expenses")
    assert reply.status_code == 503
    assert "127.0.0.1" not in caplog.text + reply.text
    database.close()
