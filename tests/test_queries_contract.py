"""Postgres and Python give the same answers about many expenses (ADR 0040).

Python's calculations, which the Mac app uses, decide what is right. Postgres
is asked the same random questions about the same awkward made-up expenses.
A failure names the question. The seed is fixed, so it can be repeated.
"""

import datetime
import random
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from conftest import add_account
from postgres import as_operator

from pennytrack.models import NewExpense
from pennytrack.money import from_cents
from pennytrack.queries import (
    CategoryCount,
    ExpenseQueries,
    ExpenseQuestion,
    FoundExpenses,
    LoadedQueries,
    queries_of,
)
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.validation import ValidationError
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

SEED = 131
QUESTIONS = 400
CATEGORIES = (
    "Food FOOD food Caf\u00e9 CAF\u00c9 Stra\u00dfe STRASSE \u98df\u8d39 \u00c9clair "
    "\u0130stanbul 100% a_b "
    "Transport \u03a3\u0391\u03a3 \u03c3\u03b1\u03c2 \ufb01ne FINE"
).split()
WORDS = (
    "tram 50% under_score back\\slash \u1e9e STRASSE \u00dcn\u00ef \u0130 final\u03c2 "
    "\U0001f389 e\u0301 EXP-0012 quote' \ufb02at %s"
).split()
TEXTS = (
    "strasse ss \u00df % _ \\ ' i\u0307 \u0130 \u03c3 \u03c2 exp-00 EXP-0012 -0012 "
    "\u00e9 \u00c9 fi \ufb01 \U0001f389 e 0 - %s nothing-has-this"
).split()
LIMITS = [Decimal(n) for n in ("0.01", "0.015", "1.00", "49.995", "50.00", "1E+30")]


def made_up_expenses(rng: random.Random, many: int) -> list[NewExpense]:
    """Expenses with repeated dates and amounts, so that ties matter."""
    return [
        NewExpense(
            date=datetime.date(2025, 11, 1) + datetime.timedelta(rng.randrange(500)),
            amount=from_cents(
                rng.choice([1, 99_999_999_999, 5000, 4999, rng.randrange(1, 20_000)])
            ),
            category=rng.choice(CATEGORIES),
            description=" ".join(rng.sample(WORDS, 3)),
        )
        for _ in range(many)
    ]


def random_question(rng: random.Random) -> ExpenseQuestion:
    """A question with some of the possible limits."""

    def maybe(values: list) -> object:
        return rng.choice([None, rng.choice(values)])

    low, high = maybe(LIMITS), maybe(LIMITS)
    if low is not None and high is not None and low > high:
        low, high = high, low
    return ExpenseQuestion(
        text=maybe([*TEXTS, " Tram ", "50% \u1e9e"]),
        start=maybe([datetime.date(2026, 2, 28), datetime.date.min]),
        end=maybe([datetime.date(2026, 12, 31), datetime.date.max]),
        category=rng.choice([None, None, None, *CATEGORIES, " food ", "Nowhere"]),
        min_amount=low,
        max_amount=high,
        sort_by=rng.choice(["date", "amount"]),
        descending=rng.random() < 0.5,
    )


@pytest.fixture(params=["restricted login", "without the rules"])
def storage(
    request: pytest.FixtureRequest, hosted_database: str
) -> Iterator[PostgresStorage]:
    """An account with awkward expenses, next to another one that has more.

    It is asked as the website asks, and once more as the administrator, whom
    Postgres's rules do not stop. So the code's own filter is tested too.
    """
    rng = random.Random(SEED)
    mine, other = add_account(hosted_database), add_account(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        use_account(connection, mine)
        storage = PostgresStorage(connection, mine, for_change=True)
        storage.add_many(made_up_expenses(rng, 600))
        # Gaps, and numbers whose order is not the order of the dates.
        for number in rng.sample(range(1, 600), 40):
            storage.delete(f"EXP-{number:04d}")
        use_account(connection, other)
        neighbour = PostgresStorage(connection, other, for_change=True)
        neighbour.add_many(made_up_expenses(rng, 700))
    if request.param == "without the rules":
        hosted_database = as_operator(hosted_database)
    with psycopg.connect(hosted_database) as connection:
        use_account(connection, mine)
        yield PostgresStorage(connection, mine, for_change=False)


def test_the_same_random_questions_get_the_same_pages(
    storage: PostgresStorage,
) -> None:
    rng, python = random.Random(SEED), LoadedQueries(storage)
    matches = 0
    for _ in range(QUESTIONS):
        question = random_question(rng)
        part = {"skip": rng.choice([0, 0, 1, 25, 590]), "most": rng.choice([1, 25])}
        answer = storage.find(question, **part)
        assert answer == python.find(question, **part), (question, part)
        matches += answer.total > 0
    # The questions are only worth something if many of them find something.
    assert matches > QUESTIONS / 3


def test_every_range_has_the_same_figures(storage: PostgresStorage) -> None:
    rng, python = random.Random(SEED), LoadedQueries(storage)
    first = datetime.date(2025, 10, 1)
    ranges = [(None, None), (datetime.date.min, datetime.date.max)]
    for _ in range(100):
        days = sorted(rng.randrange(600) for _ in range(2))
        start, end = (first + datetime.timedelta(day) for day in days)
        ranges.append(rng.choice([(start, end), (start, None), (None, end)]))
    for start, end in ranges:
        assert storage.report(start, end) == python.report(start, end), (start, end)


def test_the_counts_are_the_same(storage: PostgresStorage) -> None:
    python = LoadedQueries(storage)
    assert storage.category_counts() == python.category_counts()
    assert storage.count() == python.count() == 560


@pytest.fixture(params=["sqlite", "postgres"])
def queries(request: pytest.FixtureRequest, tmp_path: Path) -> ExpenseQueries:
    """What answers for an empty storage of each edition."""
    if request.param == "postgres":
        found = queries_of(request.getfixturevalue("postgres_storage"))
        assert isinstance(found, PostgresStorage)
        return found
    found = queries_of(SqliteExpenseRepository(tmp_path / "test.db"))
    assert isinstance(found, LoadedQueries)
    return found


def test_no_expenses_give_empty_answers(queries: ExpenseQueries) -> None:
    question = ExpenseQuestion()
    assert queries.find(question, skip=0, most=25) == FoundExpenses((), 0)
    report = queries.report()
    assert (report.summary.count, str(report.summary.total)) == (0, "0.00")
    assert (report.summary.average, report.categories, report.months) == (None, [], [])
    assert queries.category_counts() == []
    assert queries.count() == 0


@pytest.mark.parametrize(
    "question",
    [
        ExpenseQuestion(text="a\x00b"),
        ExpenseQuestion(text="\ud800"),
        ExpenseQuestion(category="a\x00b"),
        ExpenseQuestion(category="\ud800"),
        ExpenseQuestion(min_amount=Decimal("1E+999999")),
        ExpenseQuestion(max_amount=Decimal(-5)),
    ],
)
def test_what_nothing_can_match_finds_nothing(
    queries: ExpenseQueries, question: ExpenseQuestion
) -> None:
    add_one(queries)
    assert queries.find(question, skip=0, most=25) == FoundExpenses((), 0)


def test_a_page_far_past_the_end_is_empty(queries: ExpenseQueries) -> None:
    add_one(queries)
    assert queries.find(ExpenseQuestion(), skip=10**30, most=25) == FoundExpenses((), 1)


def test_an_average_is_rounded_half_up(queries: ExpenseQueries) -> None:
    for cents in (1, 2):
        add_one(queries, cents)
    report = queries.report()
    assert str(report.summary.average) == "0.02"
    assert queries.category_counts() == [CategoryCount("Food", 2)]


def add_one(queries: ExpenseQueries, cents: int = 100) -> None:
    repository = getattr(queries, "_repository", queries)
    day = datetime.date(2026, 12, 29)
    repository.add(NewExpense(day, from_cents(cents), "Food", "Made-up lunch"))


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"text": " "}, "Search text"),
        ({"category": ""}, "Category"),
        ({"sort_by": "description"}, "Sort field"),
        ({"min_amount": Decimal(2), "max_amount": Decimal(1)}, "minimum amount"),
        ({"min_amount": Decimal("NaN")}, "finite"),
        (
            {"start": datetime.date(2026, 2, 1), "end": datetime.date(2026, 1, 1)},
            "start date",
        ),
    ],
)
def test_a_question_that_makes_no_sense_is_refused(fields: dict, problem: str) -> None:
    with pytest.raises(ValidationError, match=problem):
        ExpenseQuestion(**fields)
