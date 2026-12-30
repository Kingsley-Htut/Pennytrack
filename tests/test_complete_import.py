"""Reading a complete export that somebody uploads: it is never trusted (FR-55)."""

import copy
import datetime
import json
from collections.abc import Callable
from decimal import Decimal

import pytest

from pennytrack.budgets import BudgetChange, Month
from pennytrack.complete_export import EditionPart, complete_export
from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.models import Expense
from pennytrack_hosted import complete_import
from pennytrack_hosted.complete_import import (
    DAMAGED,
    MOST_PROBLEMS,
    NOT_OURS,
    TOO_LARGE,
    TOO_NEW,
    ImportRefusedError,
    decode,
    read_everything,
)

DAY = datetime.date(2026, 12, 28)
NOW = datetime.datetime(2026, 12, 30, 10, tzinfo=datetime.UTC)
EXPENSES = (
    Expense("EXP-0002", DAY, Decimal("3.50"), "Food", "Made-up snack"),
    Expense(
        "EXP-0007", DAY, Decimal("999999999.99"), "\u98df\u8d39", "\U0001f370 =1+1"
    ),
)
BUDGETS = (
    BudgetChange(None, Month(2026, 1), Decimal("400.00")),
    BudgetChange("Food", Month(2026, 2), None),
)


def exported(
    expenses: tuple[Expense, ...] = EXPENSES,
    budgets: tuple[BudgetChange, ...] = BUDGETS,
    names: tuple[str, ...] = ("Hobby",),
    part: EditionPart | None = None,
) -> str:
    return complete_export(
        expenses,
        budgets,
        names,
        {"currency_symbol": "\u20ac"},
        version="4.0.0",
        made_at=NOW,
        part=part or EditionPart("Mac"),
    ).decode()


def changed(change: Callable[[dict], object], text: str | None = None) -> str:
    """Return a file that somebody has changed."""
    document = json.loads(text or exported())
    change(document)
    return json.dumps(document)


def problem(text: str) -> ImportRefusedError:
    with pytest.raises(ImportRefusedError) as caught:
        read_everything(text)
    return caught.value


# Files that PennyTrack made


@pytest.mark.parametrize(
    "part",
    [
        EditionPart("Mac"),
        EditionPart("web", {"time_zone": "Asia/Tokyo"}, {"email": "sam@example.com"}),
        EditionPart("web", {"time_zone": None}, {"anything": ["later", {"on": 1}]}),
    ],
)
def test_what_goes_out_comes_back(part: EditionPart) -> None:
    data = read_everything(exported(part=part))
    assert data.expenses == EXPENSES
    assert data.budget_changes == BUDGETS
    assert data.custom_categories == ("Hobby",)
    assert data.currency_symbol == "\u20ac"
    assert data.total == Decimal("1000000003.49")
    assert (data.hidden_characters, data.combined_categories) == (0, ())


def test_an_empty_export_is_read() -> None:
    data = read_everything(exported((), (), ()))
    assert (data.expenses, data.total) == ((), Decimal("0.00"))


def test_expenses_come_in_the_order_of_their_numbers() -> None:
    big = Expense("EXP-10000", DAY, Decimal("1.00"), "Food", "Late")
    small = Expense("EXP-9999", DAY, Decimal("1.00"), "Food", "Early")
    found = read_everything(exported((big, small))).expenses
    assert found == (small, big)


def test_invisible_characters_are_counted_and_left_out() -> None:
    odd = Expense("EXP-0001", DAY, Decimal("1.00"), "Fo\0od", "T\0ea\0\tcup")
    data = read_everything(exported((odd,), (), ("Hob\0by",)))
    assert data.expenses[0].category == "Food"
    # Other characters of older data can be stored, so they stay.
    assert data.expenses[0].description == "Tea\tcup"
    assert data.custom_categories == ("Hobby",)
    assert data.hidden_characters == 4


def test_categories_in_two_spellings_become_one() -> None:
    names = ("Caf\u00e9", "Hobby", "CAF\u00c9", "caf\u00c9")
    data = read_everything(exported(names=names))
    assert data.custom_categories == ("Caf\u00e9", "Hobby")
    assert data.combined_categories == ("CAF\u00c9", "caf\u00c9")


# Texts that are too long, or empty


def test_long_and_empty_texts_are_listed() -> None:
    expenses = (
        Expense("EXP-0001", DAY, Decimal("1.00"), "Food", "x" * 201),
        Expense("EXP-0002", DAY, Decimal("1.00"), "y" * 51, "\0"),
        Expense("EXP-0003", DAY, Decimal("1.00"), "y" * 50, "x" * 200),
    )
    budget = BudgetChange("z" * 51, Month(2026, 12), Decimal("1.00"))
    error = problem(exported(expenses, (budget,), ("w" * 51,)))
    assert error.problems == (
        "EXP-0001: the description has 201 characters. At most 200 are possible "
        "online.",
        "EXP-0002: the category has 51 characters. At most 50 are possible online.",
        "EXP-0002: the description is empty.",
        "Budget from 2026-12: the category has 51 characters. At most 50 are "
        "possible online.",
        "Your categories: the name has 51 characters. At most 50 are possible online.",
    )
    assert "corrected in PennyTrack" in str(error)


def test_a_long_list_of_problems_is_cut() -> None:
    many = tuple(
        Expense(f"EXP-{n:04d}", DAY, Decimal("1.00"), "Food", "x" * 201)
        for n in range(1, 200)
    )
    assert len(problem(exported(many)).problems) == MOST_PROBLEMS


@pytest.mark.parametrize(
    ("limit", "words"),
    [
        ("MAX_EXPENSES", "2 expenses. An account online can have 1."),
        ("MAX_BUDGET_CHANGES", "2 budget changes. An account online can have 1."),
        ("MAX_CUSTOM_CATEGORIES", "2 custom categories. An account online can have 1."),
    ],
)
def test_too_many_of_anything_is_refused(
    monkeypatch: pytest.MonkeyPatch, limit: str, words: str
) -> None:
    monkeypatch.setattr(complete_import, limit, 1)
    assert words in str(problem(exported(names=("One", "Two"))))


# Files that are something else, damaged or planted


@pytest.mark.parametrize(
    "text",
    [
        "",
        "date,amount,category,description\n",
        "[]",
        "null",
        "{}",
        '{"format": "something else"}',
        exported()[:-20],
        exported() + "{}",
        '{"format": "pennytrack-complete-export", "format": "x"}',
        "[" * 100_000,
        '{"format": ' + "9" * 5_000 + "}",
        '{"format": NaN}',
    ],
)
def test_another_file_is_refused(text: str) -> None:
    assert str(problem(text)) == NOT_OURS


def test_a_name_that_comes_twice_is_refused() -> None:
    """Programs differ in which one they take, so nobody could be sure."""
    twice = exported().replace('"amount": "3.50"', '"amount": "9.00", "amount": "3.50"')
    assert json.loads(twice) == json.loads(exported())
    assert str(problem(twice)) == NOT_OURS


def test_a_newer_file_is_named_as_one() -> None:
    newer = changed(lambda d: d.update(version=2, something_new=[]))
    assert str(problem(newer)) == TOO_NEW


def first(name: str, **values: object) -> Callable[[dict], object]:
    return lambda document: document[name][0].update(values)


CHANGES: dict[str, Callable[[dict], object]] = {
    "version as text": lambda d: d.update(version="1"),
    "version as true": lambda d: d.update(version=True),
    "version nought": lambda d: d.update(version=0),
    "a part is missing": lambda d: d.pop("settings"),
    "an unknown part": lambda d: d.update(more=1),
    "expenses are no list": lambda d: d.update(expenses={}),
    "an expense is no object": lambda d: d["expenses"].append("EXP-0009"),
    "a field is missing": lambda d: d["expenses"][0].pop("date"),
    "an unknown field": first("expenses", account_id="somebody"),
    "amount as a number": first("expenses", amount=3.5),
    "amount changed": first("expenses", amount="3.51"),
    "amount with one decimal": first("expenses", amount="3.5"),
    "amount with three decimals": first("expenses", amount="3.500"),
    "amount in other digits": first("expenses", amount="\u0663.50"),
    "amount negative": first("expenses", amount="-3.50"),
    "amount nought": first("expenses", amount="0.00"),
    "amount too large": first("expenses", amount="1000000000.00"),
    "amount as infinity": first("expenses", amount="Infinity"),
    "no such day": first("expenses", date="2026-02-30"),
    "day as a number": first("expenses", date=20261228),
    "number nought": first("expenses", id="EXP-0000"),
    "number too large": first("expenses", id="EXP-1000000000"),
    "number is something else": first("expenses", id="'; DROP TABLE"),
    "the same number twice": first("expenses", id="EXP-0007"),
    "the same number written differently": first("expenses", id="EXP-00007"),
    "description is empty of type": first("expenses", description=None),
    "half a character": first("expenses", description="\ud800"),
    "an expense is gone": lambda d: d["expenses"].pop(),
    "a budget is gone": lambda d: d["budget_changes"].pop(),
    "a category is gone": lambda d: d["custom_categories"].pop(),
    "the summary has more": lambda d: d["summary"].update(more=1),
    "the summary is no object": lambda d: d.update(summary=2),
    "the total is another one": lambda d: d["summary"].update(total="0.01"),
    "no such month": first("budget_changes", **{"from": "2026-13"}),
    "a budget of nought": first("budget_changes", amount="0.00"),
    "a budget as a number": first("budget_changes", amount=400),
    "a category is a number": lambda d: d.update(custom_categories=[1]),
    "a symbol with digits": lambda d: d["settings"].update(currency_symbol="12"),
    "an unknown setting": lambda d: d["settings"].update(is_admin=True),
    "no symbol": lambda d: d["settings"].pop("currency_symbol"),
}


@pytest.mark.parametrize("name", CHANGES)
def test_a_changed_file_is_refused(name: str) -> None:
    assert str(problem(changed(CHANGES[name]))) == DAMAGED


def test_the_same_budget_twice_is_refused() -> None:
    def twice(document: dict) -> None:
        again = copy.deepcopy(document["budget_changes"][1])
        document["budget_changes"].append({**again, "category": "FOOD"})
        document["summary"]["budget_changes"] += 1

    assert str(problem(changed(twice))) == DAMAGED


# The bytes


def test_only_utf_8_of_a_sensible_size_is_read() -> None:
    assert decode(b"\xef\xbb\xbf{}") == "{}"
    for content, words in (
        (b"\xff\xfe{", NOT_OURS),
        (b" " * (MAX_IMPORT_BYTES + 1), TOO_LARGE),
    ):
        with pytest.raises(ImportRefusedError) as caught:
            decode(content)
        assert str(caught.value) == words
