"""Regression tests for bugs fixed or edge cases found during hardening."""

import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.export import export_expenses
from pennytrack.models import Expense, id_number
from pennytrack.reporting import summarise, totals_by_category, totals_by_month
from pennytrack.services import filter_expenses, search_expenses
from pennytrack.storage import JsonExpenseRepository
from pennytrack.validation import ValidationError, parse_amount

D = datetime.date
CEILING = "999999999.99"


def make(
    expense_id: str,
    when: datetime.date,
    amount: str,
    category: str = "Food",
    text: str = "Sample",
) -> Expense:
    return Expense(expense_id, when, Decimal(amount), category, text)


# --- Amount ceiling ---


def test_amount_at_the_ceiling_is_accepted() -> None:
    assert parse_amount(CEILING) == Decimal(CEILING)


@pytest.mark.parametrize("raw", ["1000000000.00", "1000000000", "9999999999.99"])
def test_amount_above_the_ceiling_is_rejected(raw: str) -> None:
    with pytest.raises(ValidationError):
        parse_amount(raw)


def test_expense_above_the_ceiling_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make("EXP-0001", D(2026, 1, 1), "1000000000.00")


def test_largest_amount_survives_storage_and_export(tmp_path: Path) -> None:
    expense = make("EXP-0001", D(2026, 1, 1), CEILING)
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([expense])
    assert repo.load() == [expense]
    out = tmp_path / "out.csv"
    export_expenses(out, repo.load())
    assert CEILING in out.read_text(encoding="utf-8-sig")


# --- Exact arithmetic ---


def test_a_thousand_small_amounts_add_up_exactly() -> None:
    expenses = [make(f"EXP-{n:04d}", D(2026, 1, 1), "0.10") for n in range(1, 1001)]
    summary = summarise(expenses)
    assert summary.total == Decimal("100.00")
    assert summary.average == Decimal("0.10")


# --- Dates ---


def test_leap_day_belongs_to_february() -> None:
    expenses = [
        make("EXP-0001", D(2024, 2, 29), "1.00"),
        make("EXP-0002", D(2024, 3, 1), "2.00"),
    ]
    assert [g.label for g in totals_by_month(expenses)] == ["2024-02", "2024-03"]


def test_year_boundary_is_inclusive_on_both_sides() -> None:
    expenses = [
        make("EXP-0001", D(2025, 12, 31), "1.00"),
        make("EXP-0002", D(2026, 1, 1), "2.00"),
        make("EXP-0003", D(2026, 1, 2), "3.00"),
    ]
    result = filter_expenses(expenses, start=D(2025, 12, 31), end=D(2026, 1, 1))
    assert [e.id for e in result] == ["EXP-0001", "EXP-0002"]


# --- Consistency ---


def test_case_differences_are_handled_consistently() -> None:
    data = [
        make("EXP-0001", D(2026, 1, 1), "4.00", "Food"),
        make("EXP-0002", D(2026, 1, 2), "6.00", "food"),
    ]
    assert len(search_expenses(data, "FOOD")) == 2
    assert len(filter_expenses(data, category="fOOd")) == 2
    assert [group.count for group in totals_by_category(data)] == [2]


def test_formula_text_is_stored_unchanged_but_exported_safely(tmp_path: Path) -> None:
    expense = make("EXP-0001", D(2026, 1, 1), "5.00", text="=1+1")
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([expense])
    assert repo.load()[0].description == "=1+1"
    out = tmp_path / "out.csv"
    export_expenses(out, repo.load())
    assert "'=1+1" in out.read_text(encoding="utf-8-sig")


# --- The shared ID sort key ---


def test_id_number_returns_the_numeric_part() -> None:
    assert id_number(make("EXP-0042", D(2026, 1, 1), "1.00")) == 42


def test_id_number_orders_numerically_not_alphabetically() -> None:
    low = make("EXP-9999", D(2026, 1, 1), "1.00")
    high = make("EXP-10000", D(2026, 1, 1), "1.00")
    assert id_number(low) < id_number(high)
    assert low.id > high.id  # plain text order would get this wrong
