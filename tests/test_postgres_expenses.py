"""Expenses in Postgres, beyond what every storage must do (ADR 0039).

``test_repository_contract.py`` checks the shared behaviour. These tests cover
what only the hosted edition has: accounts, requests that overlap, forms that
are sent twice, and the same amounts as SQLite to the cent.
"""

import dataclasses
import datetime
import random
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from conftest import add_account
from postgres import as_operator

from pennytrack.models import NewExpense
from pennytrack.reporting import summarise, totals_by_category, totals_by_month
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack_hosted.postgres_repository import PostgresExpenses
from pennytrack_hosted.request_database import use_account

DAY = datetime.date(2026, 12, 10)
NAMES = ("Food", "FOOD", "Caf\u00e9", "Stra\u00dfe", "STRASSE", "\u98df\u8d39")


def draft(description: str = "Made-up lunch", amount: str = "4.50") -> NewExpense:
    return NewExpense(
        date=DAY, amount=Decimal(amount), category="Food", description=description
    )


def in_one_request(
    address: str, account: uuid.UUID, work: Callable[[PostgresExpenses], object]
) -> object:
    """Do ``work`` in a transaction of its own and save it."""
    with psycopg.connect(address) as connection:
        use_account(connection, account)
        return work(PostgresExpenses(connection, account, for_change=True))


# The same as SQLite


def test_everything_matches_sqlite_to_the_cent(
    postgres_expenses: PostgresExpenses, tmp_path: Path
) -> None:
    rng = random.Random(4)
    edges = (1, 2, 10, 99, 100, 101, 99_999_999_998, 99_999_999_999)
    cents = [*edges, *(rng.randrange(1, 100_000_000_000) for _ in range(1500))]
    drafts = [
        NewExpense(
            date=datetime.date(2024, 1, 1) + datetime.timedelta(rng.randrange(900)),
            amount=Decimal(value) / 100,
            category=rng.choice(NAMES),
            description=f"Made-up {place}",
        )
        for place, value in enumerate(cents)
    ]
    sqlite = SqliteExpenseRepository(tmp_path / "test.db")
    assert postgres_expenses.add_many(drafts) == sqlite.add_many(drafts)
    ours, theirs = postgres_expenses.list_all(), sqlite.list_all()
    assert ours == theirs
    assert [str(e.amount) for e in ours] == [str(e.amount) for e in theirs]
    assert summarise(ours) == summarise(theirs)
    assert totals_by_category(ours) == totals_by_category(theirs)
    assert totals_by_month(ours) == totals_by_month(theirs)
    assert sum(e.amount for e in ours) == Decimal(sum(cents)) / 100


@pytest.mark.parametrize("day", [datetime.date.min, datetime.date.max])
def test_the_first_and_last_days_fit(
    postgres_expenses: PostgresExpenses, day: datetime.date
) -> None:
    added = postgres_expenses.add(dataclasses.replace(draft(), date=day))
    assert postgres_expenses.get(added.id).date == day


def test_a_number_that_cannot_exist_is_not_found(
    postgres_expenses: PostgresExpenses,
) -> None:
    with pytest.raises(ExpenseNotFoundError):
        postgres_expenses.get(f"EXP-{2**63}")


# Accounts


def test_each_account_has_its_own_numbers_and_expenses(hosted_database: str) -> None:
    first, second = add_account(hosted_database), add_account(hosted_database)
    # Without the help of Postgres's rules: the code has to filter as well.
    with psycopg.connect(as_operator(hosted_database)) as connection:
        mine = PostgresExpenses(connection, first, for_change=True)
        theirs = PostgresExpenses(connection, second, for_change=True)
        kept = [mine.add(draft("Mine 1")), mine.add(draft("Mine 2"))]
        other = theirs.add(draft("Theirs"))
        assert other.id == "EXP-0001"
        assert mine.list_all() == kept
        theirs.update(dataclasses.replace(other, description="Changed"))
        theirs.delete("EXP-0001")
        with pytest.raises(ExpenseNotFoundError):
            theirs.get("EXP-0002")
        with pytest.raises(ExpenseNotFoundError):
            theirs.delete("EXP-0002")
        with pytest.raises(ExpenseNotFoundError):
            theirs.update(kept[1])
        assert mine.list_all() == kept


def test_an_unknown_account_cannot_add(hosted_database: str) -> None:
    with pytest.raises(StorageError):
        in_one_request(hosted_database, uuid.uuid4(), lambda s: s.add(draft()))


# Requests that overlap


def test_many_requests_at_once_get_different_numbers(hosted_database: str) -> None:
    account = add_account(hosted_database)
    start = threading.Barrier(12)

    def add(place: int) -> str:
        start.wait(10)
        new = draft(f"Made-up {place}")
        added = in_one_request(hosted_database, account, lambda s: s.add(new).id)
        return str(added)

    with ThreadPoolExecutor(12) as people:
        ids = list(people.map(add, range(12)))
    assert sorted(ids) == [f"EXP-{n:04d}" for n in range(1, 13)]


def test_changes_to_different_fields_are_both_kept(hosted_database: str) -> None:
    account = add_account(hosted_database)
    added = in_one_request(hosted_database, account, lambda s: s.add(draft()))
    first_has_read, second_may_go = threading.Event(), threading.Event()

    def change_amount(storage: PostgresExpenses) -> None:
        expense = storage.get(added.id)
        first_has_read.set()
        # Long enough for the other one to reach the lock and wait there.
        second_may_go.wait(0.5)
        storage.update(dataclasses.replace(expense, amount=Decimal("9.00")))

    def change_words(storage: PostgresExpenses) -> None:
        assert first_has_read.wait(10)
        expense = storage.get(added.id)
        storage.update(dataclasses.replace(expense, description="Made-up dinner"))

    with ThreadPoolExecutor(2) as people:
        works = (change_amount, change_words)
        jobs = [
            people.submit(in_one_request, hosted_database, account, work)
            for work in works
        ]
        for job in jobs:
            job.result(20)
    after = in_one_request(hosted_database, account, lambda s: s.get(added.id))
    assert (after.amount, after.description) == (Decimal("9.00"), "Made-up dinner")


def test_a_stamp_changes_with_every_change_and_with_a_reused_number(
    postgres_expenses: PostgresExpenses,
) -> None:
    added = postgres_expenses.add(draft())
    seen = [postgres_expenses.stamp(added.id)]
    assert postgres_expenses.stamp(added.id) == seen[0]
    postgres_expenses.update(added)
    seen.append(postgres_expenses.stamp(added.id))
    postgres_expenses.delete(added.id)
    again = postgres_expenses.add(draft())
    assert again == added
    seen.append(postgres_expenses.stamp(again.id))
    assert len(set(seen)) == 3


# Forms that are sent twice


def test_a_form_sent_many_times_at_once_adds_one_expense(hosted_database: str) -> None:
    account, code = add_account(hosted_database), uuid.uuid4()
    start = threading.Barrier(8)

    def click(_: int) -> str:
        def work(storage: PostgresExpenses) -> str:
            storage.use_form_code(code)
            return storage.add(draft()).id

        start.wait(10)
        return str(in_one_request(hosted_database, account, work))

    with ThreadPoolExecutor(8) as people:
        assert set(people.map(click, range(8))) == {"EXP-0001"}
    everything = in_one_request(hosted_database, account, lambda s: s.list_all())
    assert len(everything) == 1


def test_a_form_that_was_changed_and_sent_again_is_not_dropped(
    postgres_expenses: PostgresExpenses,
) -> None:
    code = uuid.uuid4()
    for words in ("Breakfast", "Lunch"):
        postgres_expenses.use_form_code(code)
        postgres_expenses.add(draft(words))
    found = [expense.description for expense in postgres_expenses.list_all()]
    assert found == ["Breakfast", "Lunch"]


def test_a_form_s_code_is_used_for_one_expense_only(
    postgres_expenses: PostgresExpenses,
) -> None:
    postgres_expenses.use_form_code(uuid.uuid4())
    assert postgres_expenses.add(draft()).id == "EXP-0001"
    assert postgres_expenses.add(draft()).id == "EXP-0002"


def test_two_accounts_may_use_the_same_code(hosted_database: str) -> None:
    code = uuid.uuid4()
    for _ in range(2):
        account = add_account(hosted_database)

        def work(storage: PostgresExpenses) -> str:
            storage.use_form_code(code)
            return storage.add(draft()).id

        assert in_one_request(hosted_database, account, work) == "EXP-0001"


# Problems


def test_a_failed_import_adds_nothing(
    hosted_database: str,
) -> None:
    account = add_account(hosted_database)
    good = draft()
    # Code that skips the forms' checks: Postgres text cannot hold a NUL.
    bad = dataclasses.replace(good, description="a\x00secret")
    with pytest.raises(StorageError) as caught:
        in_one_request(hosted_database, account, lambda s: s.add_many([good, bad]))
    assert "secret" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert in_one_request(hosted_database, account, lambda s: s.list_all()) == []


def test_ten_thousand_expenses_are_added_as_one_change(
    postgres_expenses: PostgresExpenses,
) -> None:
    added = postgres_expenses.add_many(draft(f"Made-up {n}") for n in range(10_000))
    assert (added[0].id, added[-1].id) == ("EXP-0001", "EXP-10000")
    assert added[1234].description == "Made-up 1234"
