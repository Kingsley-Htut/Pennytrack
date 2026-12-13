import datetime
from decimal import Decimal

from pennytrack.models import Expense
from pennytrack.reporting import (
    GroupTotal,
    Summary,
    summarise,
    totals_by_category,
    totals_by_month,
)

D = datetime.date


def make(
    expense_id: str, when: datetime.date, amount: str, category: str = "Food"
) -> Expense:
    return Expense(expense_id, when, Decimal(amount), category, "Sample")


DATA = [
    make("EXP-0001", D(2026, 1, 15), "10.00", "Food"),
    make("EXP-0002", D(2026, 2, 10), "3.50", "Transport"),
    make("EXP-0003", D(2026, 2, 10), "25.00", "Food"),
    make("EXP-0004", D(2026, 3, 1), "100.00", "Housing"),
    make("EXP-0005", D(2025, 12, 31), "3.50", "Entertainment"),
]


# --- summarise ---


def test_summary_of_nothing() -> None:
    summary = summarise([])
    assert summary == Summary(0, Decimal("0.00"), None, None, None)
    assert str(summary.total) == "0.00"


def test_summary_of_one_expense() -> None:
    summary = summarise([make("EXP-0001", D(2026, 1, 1), "45.90")])
    assert summary == Summary(
        1, Decimal("45.90"), Decimal("45.90"), Decimal("45.90"), Decimal("45.90")
    )


def test_summary_of_several_expenses() -> None:
    summary = summarise(DATA)
    assert summary == Summary(
        5, Decimal("142.00"), Decimal("28.40"), Decimal("3.50"), Decimal("100.00")
    )
    assert str(summary.total) == "142.00"
    assert str(summary.average) == "28.40"


def test_totals_are_exact_where_floats_drift() -> None:
    expenses = [make(f"EXP-000{n}", D(2026, 1, 1), "0.10") for n in (1, 2, 3)]
    summary = summarise(expenses)
    assert summary.total == Decimal("0.30")
    assert summary.average == Decimal("0.10")


def test_totals_stay_exact_at_the_largest_allowed_amounts() -> None:
    expenses = [
        make(f"EXP-{n:04d}", D(2026, 1, 1), "999999999.99") for n in range(1, 1001)
    ]
    summary = summarise(expenses)
    assert summary.total == Decimal("999999999990.00")
    assert summary.average == Decimal("999999999.99")
    assert totals_by_category(expenses)[0].total == summary.total


def test_average_rounds_halves_up() -> None:
    # 0.05 / 2 = 0.025 exactly. Half-up gives 0.03; half-even would give 0.02.
    expenses = [
        make("EXP-0001", D(2026, 1, 1), "0.02"),
        make("EXP-0002", D(2026, 1, 1), "0.03"),
    ]
    assert summarise(expenses).average == Decimal("0.03")


def test_average_rounds_down_when_below_half() -> None:
    expenses = [
        make("EXP-0001", D(2026, 1, 1), "10.00"),
        make("EXP-0002", D(2026, 1, 1), "10.00"),
        make("EXP-0003", D(2026, 1, 1), "10.01"),
    ]
    summary = summarise(expenses)
    assert summary.total == Decimal("30.01")
    assert str(summary.average) == "10.00"


def test_summary_accepts_any_iterable_and_ignores_order() -> None:
    assert summarise(e for e in DATA) == summarise(DATA)
    assert summarise(list(reversed(DATA))) == summarise(DATA)


def test_summary_does_not_change_its_input() -> None:
    data = list(DATA)
    summarise(data)
    assert data == DATA


# --- totals_by_category ---


def test_category_totals_of_nothing() -> None:
    assert totals_by_category([]) == []


def test_category_totals_for_one_expense() -> None:
    result = totals_by_category([make("EXP-0001", D(2026, 1, 1), "5.00", "Pets")])
    assert result == [GroupTotal("Pets", 1, Decimal("5.00"))]


def test_category_totals_are_sorted_by_total_then_name() -> None:
    result = totals_by_category(DATA)
    assert result == [
        GroupTotal("Housing", 1, Decimal("100.00")),
        GroupTotal("Food", 2, Decimal("35.00")),
        GroupTotal("Entertainment", 1, Decimal("3.50")),
        GroupTotal("Transport", 1, Decimal("3.50")),
    ]


def test_categories_differing_only_in_case_are_one_group() -> None:
    expenses = [
        make("EXP-0001", D(2026, 1, 1), "4.00", "Food"),
        make("EXP-0002", D(2026, 1, 2), "6.00", "food"),
        make("EXP-0003", D(2026, 1, 3), "1.00", "FOOD"),
    ]
    assert totals_by_category(expenses) == [GroupTotal("Food", 3, Decimal("11.00"))]


def test_group_label_does_not_depend_on_input_order() -> None:
    expenses = [
        make("EXP-0002", D(2026, 1, 2), "6.00", "food"),
        make("EXP-0001", D(2026, 1, 1), "4.00", "Food"),
    ]
    assert totals_by_category(expenses)[0].label == "Food"


def test_category_totals_ignore_input_order_and_leave_input_alone() -> None:
    data = list(DATA)
    assert totals_by_category(reversed(data)) == totals_by_category(DATA)
    assert data == DATA


# --- totals_by_month ---


def test_month_totals_of_nothing() -> None:
    assert totals_by_month([]) == []


def test_month_totals_for_one_expense() -> None:
    result = totals_by_month([make("EXP-0001", D(2026, 7, 4), "9.99")])
    assert result == [GroupTotal("2026-07", 1, Decimal("9.99"))]


def test_month_totals_are_chronological() -> None:
    assert totals_by_month(DATA) == [
        GroupTotal("2025-12", 1, Decimal("3.50")),
        GroupTotal("2026-01", 1, Decimal("10.00")),
        GroupTotal("2026-02", 2, Decimal("28.50")),
        GroupTotal("2026-03", 1, Decimal("100.00")),
    ]


def test_month_boundaries_split_correctly() -> None:
    expenses = [
        make("EXP-0001", D(2026, 1, 31), "1.00"),
        make("EXP-0002", D(2026, 2, 1), "2.00"),
    ]
    assert [g.label for g in totals_by_month(expenses)] == ["2026-01", "2026-02"]


def test_same_month_in_different_years_is_not_merged() -> None:
    expenses = [
        make("EXP-0001", D(2026, 3, 5), "1.00"),
        make("EXP-0002", D(2025, 3, 5), "2.00"),
    ]
    assert [g.label for g in totals_by_month(expenses)] == ["2025-03", "2026-03"]


def test_month_totals_ignore_input_order_and_leave_input_alone() -> None:
    data = list(DATA)
    assert totals_by_month(reversed(data)) == totals_by_month(DATA)
    assert data == DATA


# --- Consistency ---


def test_group_totals_add_up_to_the_overall_total() -> None:
    overall = summarise(DATA).total
    for groups in (totals_by_category(DATA), totals_by_month(DATA)):
        assert sum((g.total for g in groups), Decimal("0.00")) == overall
        assert sum(g.count for g in groups) == len(DATA)
