"""Everything stays correct when many requests arrive together (NFR-32).

First the races that were looked for one by one. Then a crowd that adds, edits,
deletes and imports in one account at the same moment, while others watch. The
crowd's own record of what the website promised must match what is stored.
"""

import datetime
import io
import random
import threading
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TypeVar

import psycopg
import pytest
from conftest import add_account
from flask import Flask
from test_hosted_expenses import EXPENSE, Member, build, hidden
from werkzeug.test import TestResponse

from pennytrack.csv_import import ImportPlan, plan_import
from pennytrack.models import NewExpense
from pennytrack.queries import queries_of
from pennytrack.web.context import repository
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

T = TypeVar("T")
HEADER = "date,amount,category,description\n"
DAY = datetime.date(2026, 12, 10)
SNACK = NewExpense(DAY, Decimal("3.50"), "Food", "Snack")
ONE_SNACK = "2026-12-10,3.50,Food,Snack\n"


@dataclass
class Household:
    """One account that can be opened in any number of browsers."""

    app: Flask
    database: str
    account: uuid.UUID

    def browser(self) -> Member:
        return Member(self.app, self.account)

    def descriptions(self) -> list[str]:
        return self.browser().descriptions()


@pytest.fixture
def home(hosted_database: str) -> Iterator[Household]:
    app, database = build(hosted_database)
    yield Household(app, hosted_database, add_account(hosted_database))
    database.close()


def together(people: int, work: Callable[[int], T]) -> list[T]:
    """Let everybody start at the same moment, and return what each one got."""
    start = threading.Barrier(people)

    def one(person: int) -> T:
        start.wait(20)
        return work(person)

    with ThreadPoolExecutor(people) as crowd:
        return list(crowd.map(one, range(people)))


def file_with(rows: str) -> dict[str, object]:
    return {"file": (io.BytesIO((HEADER + rows).encode()), "made-up.csv")}


def import_by_api(browser: Member, rows: str) -> TestResponse:
    return browser.api("POST", "/api/import", data=file_with(rows))


def preview(browser: Member, rows: str) -> str:
    """Preview a file on the page and return its one-time code."""
    page = browser.api("POST", "/import-export/preview", data=file_with(rows))
    return hidden(page, "draft")


# Importing: nobody may add anything between the check and the save


def test_the_same_file_at_once_is_imported_once(home: Household) -> None:
    for turn in range(5):
        rows = "".join(f"2026-12-02,1.0{n},Food,Row {turn}-{n}\n" for n in range(5))

        def send(_: int, rows: str = rows) -> int:
            return int(import_by_api(home.browser(), rows).get_json()["imported"])

        assert sorted(together(4, send)) == [0, 0, 0, 5]
    assert len(set(home.descriptions())) == len(home.descriptions()) == 25


@pytest.mark.parametrize("way", ["page", "api"])
def test_an_expense_cannot_slip_in_after_the_check(
    home: Household, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    """Another tab adds the same expense while the file is being compared."""
    browser = home.browser()
    code = preview(browser, ONE_SNACK)
    snack = {**EXPENSE, "amount": "3.50", "description": "Snack"}
    with ThreadPoolExecutor(1) as other_tab:
        adding = []

        def slow_check(*arguments: object) -> ImportPlan:
            plan = plan_import(*arguments)
            adding.append(
                other_tab.submit(
                    home.browser().api, "POST", "/api/expenses", json=snack
                )
            )
            with pytest.raises(TimeoutError):
                adding[0].result(0.5)
            return plan

        module = "pages" if way == "page" else "api"
        monkeypatch.setattr(f"pennytrack.web.{module}.plan_import", slow_check)
        if way == "page":
            reply = browser.send("/import-export/import", draft=code)
        else:
            reply = import_by_api(browser, ONE_SNACK)
        assert reply.status_code == (302 if way == "page" else 200)
        # The other tab had to wait, so it added its expense after the import.
        assert adding[0].result(20).get_json()["id"] == "EXP-0002"
    assert home.descriptions() == ["Snack", "Snack"]


def test_an_import_waits_for_an_expense_that_is_being_added(home: Household) -> None:
    """The import then sees it, and asks again instead of adding a duplicate."""
    code = preview(home.browser(), ONE_SNACK)
    with ThreadPoolExecutor(1) as other_tab:
        with psycopg.connect(home.database) as connection:
            use_account(connection, home.account)
            PostgresStorage(connection, home.account, for_change=True).add(SNACK)
            importing = other_tab.submit(
                home.browser().send, "/import-export/import", draft=code
            )
            with pytest.raises(TimeoutError):
                importing.result(0.5)
        reply = importing.result(20)
    assert reply.status_code == 409
    assert "Your expenses changed after the preview" in reply.text
    assert home.descriptions() == ["Snack"]


def test_previews_and_imports_at_once_never_block_each_other(home: Household) -> None:
    """Both use the account's one preview. In the wrong order they would hang."""
    for turn in range(10):
        code = preview(home.browser(), f"2026-12-02,1.00,Food,Old {turn}\n")

        def work(person: int, code: str = code, turn: int = turn) -> int:
            if person % 2:
                rows = f"2026-12-02,1.00,Food,New {turn}-{person}\n"
                data = file_with(rows)
                page = home.browser().api("POST", "/import-export/preview", data=data)
            else:
                page = home.browser().send("/import-export/import", draft=code)
            return page.status_code

        replies = together(4, work)
        assert replies[1::2] == [200, 200]
        # Imported once, or replaced by a newer preview before that.
        assert sorted(replies[::2]) in ([302, 400], [400, 400])
        assert home.descriptions().count(f"Old {turn}") == replies[::2].count(302)


def test_many_rows_at_once_get_different_numbers(home: Household) -> None:
    """The storage alone keeps numbers apart, without the website's own lock."""

    def add(_: int) -> list[str]:
        with psycopg.connect(home.database) as connection:
            use_account(connection, home.account)
            storage = PostgresStorage(connection, home.account, for_change=True)
            return [expense.id for expense in storage.add_many([SNACK] * 50)]

    batches = together(6, add)
    numbers = [f"EXP-{n:04d}" for n in range(1, 301)]
    assert sorted(number for batch in batches for number in batch) == numbers
    # Each import has its numbers in one piece.
    assert all(batch[0] in numbers[::50] for batch in batches)


# Reading: one page shows one moment


def test_a_page_never_mixes_two_moments(home: Household) -> None:
    """A page asks several questions. Something may be added between two of them."""

    def add() -> int:
        return home.browser().api("POST", "/api/expenses", json=EXPENSE).status_code

    def look() -> list[int]:
        expenses = queries_of(repository())
        before = expenses.count()
        with ThreadPoolExecutor(1) as other_tab:
            assert other_tab.submit(add).result(20) == 201
        return [before, expenses.report().summary.count]

    home.app.add_url_rule("/look", "look", look)
    assert home.browser().get("/look").get_json() == [0, 0]
    assert home.browser().get("/look").get_json() == [1, 1]


# The crowd

PEOPLE = 8
WATCHERS = 2
TURNS = 20
SHARED = "Shared jar"
BATCH = 7
COMMON = "".join(f"2026-12-05,0.10,Gifts,Common {n}\n" for n in range(BATCH))


@dataclass
class Record:
    """What the website promised to one person."""

    # The expenses that must exist at the end: description and amount.
    kept: dict[str, Decimal] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)
    cents_in_the_jar: int = 0
    common_rows: int = 0
    refused: int = 0
    done: Counter[str] = field(default_factory=Counter)


class Person:
    """Does random things, the same ones in every run, and writes them down."""

    def __init__(self, home: Household, number: int) -> None:
        self.browser = home.browser()
        self.number = number
        self.luck = random.Random(number)
        self.record = Record()

    def act(self) -> Record:
        actions = (
            self.add,
            self.add_with_a_double_click,
            self.edit,
            self.delete,
            self.put_a_cent_in_the_jar,
            self.import_a_file,
            self.import_a_bad_file,
            self.import_the_common_file,
        )
        for turn in range(TURNS):
            # Everybody does everything at least once.
            action = actions[turn] if turn < len(actions) else self.luck.choice(actions)
            action(f"{self.number}-{turn}")
            self.record.done[action.__name__] += 1
        return self.record

    def amount(self) -> Decimal:
        # Few different amounts, so that the order often depends on the number.
        return Decimal(self.luck.choice(("0.01", "0.10", "0.29", "999999999.99")))

    def add(self, name: str) -> None:
        amount = self.amount()
        body = {**EXPENSE, "amount": str(amount), "description": name}
        reply = self.browser.api("POST", "/api/expenses", json=body)
        assert reply.status_code == 201, reply.text
        self.record.kept[name] = amount
        self.record.ids[name] = reply.get_json()["id"]

    def add_with_a_double_click(self, name: str) -> None:
        code = hidden(self.browser.get("/expenses/new"), "form_code")
        form = {**EXPENSE, "amount": "0.10", "description": name, "form_code": code}
        for _ in range(2):
            assert self.browser.send("/expenses/new", **form).status_code == 302
        self.record.kept[name] = Decimal("0.10")

    def edit(self, name: str) -> None:
        self.add(name)
        amount = self.amount()
        path = f"/api/expenses/{self.record.ids[name]}"
        reply = self.browser.api("PATCH", path, json={"amount": str(amount)})
        assert reply.get_json()["description"] == name
        self.record.kept[name] = amount

    def delete(self, name: str) -> None:
        self.add(name)
        path = f"/api/expenses/{self.record.ids.pop(name)}"
        assert self.browser.api("DELETE", path).get_json()["description"] == name
        del self.record.kept[name]

    def put_a_cent_in_the_jar(self, _: str) -> None:
        """Everybody edits the same expense. An outdated edit must be refused."""
        path = "/api/expenses/EXP-0001"
        jar = self.browser.api("GET", path).get_json()
        more = str(Decimal(jar["amount"]) + Decimal("0.01"))
        body = {"amount": more, "version": jar["version"]}
        reply = self.browser.api("PATCH", path, json=body)
        assert reply.status_code in (200, 409), reply.text
        self.record.cents_in_the_jar += reply.status_code == 200
        self.record.refused += reply.status_code == 409

    def import_a_file(self, name: str) -> None:
        names = [f"{name} row {n}" for n in range(BATCH)]
        rows = "".join(f"2026-12-04,0.29,Travel,{row}\n" for row in names)
        reply = import_by_api(self.browser, rows)
        assert reply.get_json()["imported"] == BATCH, reply.text
        self.record.kept |= dict.fromkeys(names, Decimal("0.29"))

    def import_a_bad_file(self, name: str) -> None:
        rows = f"2026-12-04,0.29,Travel,{name} bad\nnonsense,1,Food,{name} bad\n"
        assert import_by_api(self.browser, rows).status_code == 400

    def import_the_common_file(self, _: str) -> None:
        reply = import_by_api(self.browser, COMMON)
        assert reply.status_code == 200, reply.text
        self.record.common_rows += reply.get_json()["imported"]


def exported(browser: Member) -> list[tuple[str, Decimal, str]]:
    """Return the ID, amount and description of everything, from one moment."""
    text = browser.get("/api/export").data.decode("utf-8-sig")
    lines = [line.split(",") for line in text.splitlines()[1:]]
    return [(line[0], Decimal(line[2]), line[4]) for line in lines]


def in_order(expenses: list[dict[str, str]]) -> bool:
    """Say whether a list sorted by amount is in the one right order."""
    keys = [(Decimal(item["amount"]), item["id"]) for item in expenses]
    return keys == sorted(set(keys))


def watch(browser: Member, finished: threading.Event) -> int:
    """Look again and again. What is seen must be right at every moment."""
    looks = 0
    while not finished.is_set() or looks == 0:
        everything = exported(browser)
        assert len({number for number, _, _ in everything}) == len(everything)
        # An import is there as a whole or not at all.
        batches = Counter(
            name.partition(" row ")[0] for _, _, name in everything if " row " in name
        )
        assert set(batches.values()) <= {BATCH}
        assert not any("bad" in name for _, _, name in everything)
        page = browser.get("/api/expenses?sort=amount&order=asc").get_json()
        assert in_order(page["expenses"])
        assert len(page["expenses"]) == min(page["total"], page["per_page"])
        report = browser.get("/api/reports").get_json()
        total = Decimal(report["summary"]["total"])
        for part in ("by_category", "by_month"):
            assert sum(Decimal(row["total"]) for row in report[part]) == total
        looks += 1
    return looks


def test_a_crowd_leaves_exactly_what_was_promised(home: Household) -> None:
    owner = home.browser()
    jar = {**EXPENSE, "amount": "1.00", "description": SHARED}
    assert owner.api("POST", "/api/expenses", json=jar).get_json()["id"] == "EXP-0001"
    finished = threading.Event()
    people = [Person(home, number) for number in range(PEOPLE)]
    with ThreadPoolExecutor(WATCHERS) as others:
        looking = [
            others.submit(watch, home.browser(), finished) for _ in range(WATCHERS)
        ]
        try:
            records = together(PEOPLE, lambda number: people[number].act())
        finally:
            finished.set()
        assert all(look.result(30) for look in looking)

    done = sum((record.done for record in records), Counter())
    assert done.total() == PEOPLE * TURNS and len(done) == 8
    promised = {SHARED: Decimal("1.00")}
    promised[SHARED] += sum(r.cents_in_the_jar for r in records) * Decimal("0.01")
    tries = sum(r.cents_in_the_jar + r.refused for r in records)
    assert tries == done["put_a_cent_in_the_jar"]
    # One person imported the common file. Everybody else had only duplicates.
    assert sorted(r.common_rows for r in records) == [0] * (PEOPLE - 1) + [BATCH]
    promised |= {f"Common {n}": Decimal("0.10") for n in range(BATCH)}
    for record in records:
        promised |= record.kept

    stored = exported(owner)
    assert sorted((name, amount) for _, amount, name in stored) == sorted(
        promised.items()
    )
    numbers = {name: number for number, _, name in stored}
    assert len(set(numbers.values())) == len(stored)
    for record in records:
        assert record.ids.items() <= numbers.items()
    total = Decimal(owner.get("/api/reports").get_json()["summary"]["total"])
    assert total == sum(promised.values())
    assert_pages_fit_together(owner, stored)


def assert_pages_fit_together(
    owner: Member, stored: list[tuple[str, Decimal, str]]
) -> None:
    """Go through every page of the list: each expense once, in the right order."""
    listed: list[dict[str, str]] = []
    pages = 1
    while pages:
        number = len(listed) // 25 + 1
        path = f"/api/expenses?sort=amount&order=asc&page={number}"
        page = owner.get(path).get_json()
        listed += page["expenses"]
        pages = page["pages"] - number
    assert in_order(listed)
    assert {item["id"] for item in listed} == {number for number, _, _ in stored}
    assert len(listed) == len(stored)
