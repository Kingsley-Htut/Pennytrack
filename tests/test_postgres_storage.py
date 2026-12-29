"""Budgets, categories and settings in Postgres: what SQLite cannot show.

``test_storage_contract.py`` has what both must do. These tests are about
several accounts, and about requests that arrive at the same moment.
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import TypeVar

import psycopg
import pytest
from conftest import add_account
from postgres import as_operator

from pennytrack.budgets import BudgetChange, Month
from pennytrack.repository import StorageError
from pennytrack.validation import ValidationError
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

T = TypeVar("T")
DECEMBER = Month.parse("2026-12")


def in_one_request(
    url: str, account: uuid.UUID, work: Callable[[PostgresStorage], T]
) -> T:
    """Do ``work`` in one transaction and save it."""
    with psycopg.connect(url) as connection:
        use_account(connection, account)
        return work(PostgresStorage(connection, account, for_change=True))


def all_at_once(
    url: str, account: uuid.UUID, works: list[Callable[[PostgresStorage], T]]
) -> list[T | Exception]:
    """Do every work in its own transaction, all at the same moment."""
    start = threading.Barrier(len(works))

    def one(work: Callable[[PostgresStorage], T]) -> T | Exception:
        start.wait(10)
        try:
            return in_one_request(url, account, work)
        except (StorageError, ValidationError) as error:
            return error

    with ThreadPoolExecutor(len(works)) as people:
        return list(people.map(one, works))


def food(amount: str) -> BudgetChange:
    return BudgetChange("Food", DECEMBER, Decimal(amount))


def test_accounts_do_not_see_or_change_each_other(hosted_database: str) -> None:
    ana, ben = add_account(hosted_database), add_account(hosted_database)

    def fill(storage: PostgresStorage) -> None:
        storage.save_budget_change(food("10.00"))
        storage.add_custom_category("Pets")
        storage.save_setting("currency_symbol", "\u20ac")

    in_one_request(hosted_database, ana, fill)
    # Without the help of Postgres's rules: the code has to filter as well.
    hosted_database = as_operator(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        bens = PostgresStorage(connection, ben, for_change=True)
        assert bens.list_budget_changes() == []
        assert bens.list_custom_categories() == []
        assert bens.get_setting("currency_symbol") is None
        # The same names are free for him, and hers stay as they are.
        bens.save_budget_change(food("99.00"))
        bens.add_custom_category("Pets")
        bens.save_setting("currency_symbol", "\u00a3")
    with psycopg.connect(hosted_database) as connection:
        anas = PostgresStorage(connection, ana, for_change=False)
        assert anas.list_budget_changes() == [food("10.00")]
        assert anas.list_custom_categories() == ["Pets"]
        assert anas.get_setting("currency_symbol") == "\u20ac"


def test_the_same_category_at_once_is_added_once(hosted_database: str) -> None:
    account = add_account(hosted_database)
    names = ["Caf\u00e9", "CAF\u00c9", "caf\u00e9"] * 4
    results = all_at_once(
        hosted_database,
        account,
        [lambda s, name=name: s.add_custom_category(name) for name in names],
    )
    refused = [str(result) for result in results if result is not None]
    assert len(refused) == len(names) - 1
    assert all(message.endswith("already exists.") for message in refused)
    stored = in_one_request(
        hosted_database, account, lambda s: s.list_custom_categories()
    )
    assert len(stored) == 1


def test_the_same_budget_at_once_is_kept_once(hosted_database: str) -> None:
    account = add_account(hosted_database)
    changes = [food(f"{n}.00") for n in range(1, 7)]
    changes += [BudgetChange(None, DECEMBER, Decimal(n)) for n in range(1, 7)]
    results = all_at_once(
        hosted_database,
        account,
        [lambda s, item=item: s.save_budget_change(item) for item in changes],
    )
    assert results == [None] * 12
    stored = in_one_request(hosted_database, account, lambda s: s.list_budget_changes())
    assert sorted(item.category or "" for item in stored) == ["", "Food"]
    assert all(item in changes for item in stored)


def test_the_same_setting_at_once_is_kept_once(hosted_database: str) -> None:
    account = add_account(hosted_database)
    results = all_at_once(
        hosted_database,
        account,
        [lambda s, n=n: s.save_setting("made-up", str(n)) for n in range(8)],
    )
    assert results == [None] * 8
    stored = in_one_request(
        hosted_database, account, lambda s: s.get_setting("made-up")
    )
    assert stored in {str(n) for n in range(8)}


@pytest.mark.parametrize(
    "work",
    [
        lambda s: s.save_budget_change(food("1.00")),
        lambda s: s.add_custom_category("Pets"),
        lambda s: s.save_setting("made-up", "x"),
    ],
)
def test_an_unknown_account_cannot_save(
    hosted_database: str, work: Callable[[PostgresStorage], None]
) -> None:
    with pytest.raises(StorageError) as caught:
        in_one_request(hosted_database, uuid.uuid4(), work)
    assert "pennytrack." not in str(caught.value)
