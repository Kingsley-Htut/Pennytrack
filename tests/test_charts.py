"""Tests for the dashboard chart data and findings (ADR 0016, Step 24)."""

import datetime
from decimal import Decimal

import pytest

from pennytrack.budgets import AlertLevel, Month
from pennytrack.reporting import GroupTotal
from pennytrack.validation import ValidationError
from pennytrack.web.charts import (
    MAX_MONTHS,
    attention_finding,
    bars,
    category_finding,
    compared,
    comparison_finding,
    month_dates,
    month_span,
    monthly_totals,
    trend_finding,
    with_other,
)
from pennytrack.web.formatting import format_amount, month_label

DECEMBER = Month(2026, 12)
NOVEMBER = Month(2026, 11)


def group(label: str, total: str, count: int = 1) -> GroupTotal:
    return GroupTotal(label, count, Decimal(total))


# Formatting -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "text"),
    [("0.00", "0.00"), ("4.5", "4.50"), ("1234.50", "1,234.50"), ("-10.00", "-10.00")],
)
def test_amounts_have_two_places_and_separators(amount: str, text: str) -> None:
    assert format_amount(Decimal(amount)) == text


def test_months_are_written_in_words() -> None:
    assert month_label(Month(2026, 1)) == "January 2026"
    assert month_label(DECEMBER) == "December 2026"


# Months -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("month", "first", "last"),
    [
        (Month(2026, 12), "2026-12-01", "2026-12-31"),
        (Month(2028, 2), "2028-02-01", "2028-02-29"),
        (Month(2027, 2), "2027-02-01", "2027-02-28"),
        (Month(9999, 12), "9999-12-01", "9999-12-31"),
    ],
)
def test_month_dates_cover_the_whole_month(month: Month, first: str, last: str) -> None:
    assert month_dates(month) == (
        datetime.date.fromisoformat(first),
        datetime.date.fromisoformat(last),
    )


def test_month_span_lists_every_month_across_a_year_end() -> None:
    span = month_span(Month(2026, 11), Month(2027, 2))
    assert [str(month) for month in span] == [
        "2026-11",
        "2026-12",
        "2027-01",
        "2027-02",
    ]


def test_month_span_of_one_month() -> None:
    assert month_span(DECEMBER, DECEMBER) == [DECEMBER]


def test_month_span_allows_exactly_the_limit() -> None:
    assert len(month_span(Month(2025, 1), Month(2026, 12))) == MAX_MONTHS == 24


def test_month_span_refuses_one_month_more_than_the_limit() -> None:
    with pytest.raises(ValidationError, match="Choose 24 months or fewer"):
        month_span(Month(2024, 12), Month(2026, 12))


def test_month_span_refuses_a_backwards_range() -> None:
    with pytest.raises(ValidationError, match="first month cannot be after the last"):
        month_span(DECEMBER, NOVEMBER)


def test_monthly_totals_fill_empty_months_with_zero() -> None:
    groups = [group("2026-10", "5.00"), group("2026-12", "7.50", 2)]
    result = monthly_totals(groups, month_span(Month(2026, 10), DECEMBER))
    assert result == [
        GroupTotal("October 2026", 1, Decimal("5.00")),
        GroupTotal("November 2026", 0, Decimal("0.00")),
        GroupTotal("December 2026", 2, Decimal("7.50")),
    ]


def test_monthly_totals_ignore_months_outside_the_span() -> None:
    result = monthly_totals([group("2025-01", "99.00")], [DECEMBER])
    assert result == [GroupTotal("December 2026", 0, Decimal("0.00"))]


# Bars ---------------------------------------------------------------------------


def test_six_groups_or_fewer_are_kept_as_they_are() -> None:
    groups = [group(f"C{n}", f"{10 - n}.00") for n in range(6)]
    assert with_other(groups) == groups


def test_more_than_six_groups_keep_five_and_add_up_the_rest() -> None:
    groups = [group(f"C{n}", f"{10 - n}.00") for n in range(8)]
    result = with_other(groups)
    assert [g.label for g in result] == [
        "C0",
        "C1",
        "C2",
        "C3",
        "C4",
        "3 other categories",
    ]
    assert result[-1] == GroupTotal("3 other categories", 3, Decimal("12.00"))


def test_the_rest_is_never_confused_with_a_category_called_other() -> None:
    groups = [group(name, "1.00") for name in "ABCDEF"] + [group("Other", "1.00")]
    assert with_other(groups)[-1].label == "2 other categories"


def test_the_largest_bar_fills_the_width_and_others_are_in_proportion() -> None:
    result = bars(
        [group("Rent", "640.00"), group("Food", "412.50"), group("Tea", "0.01")]
    )
    assert [(bar.label, bar.width) for bar in result] == [
        ("Rent", "100.00"),
        ("Food", "64.45"),
        ("Tea", "0.00"),
    ]
    assert result[1].total == Decimal("412.50")


def test_bars_for_nothing_but_zero_are_all_empty() -> None:
    result = bars([group("January 2026", "0.00", 0), group("February 2026", "0.00", 0)])
    assert [bar.width for bar in result] == ["0.00", "0.00"]
    assert bars([]) == []


# Comparing two months ----------------------------------------------------------


def test_compared_months_share_one_scale_and_match_categories_ignoring_case() -> None:
    december = [group("Food", "400.00"), group("Transport", "100.00")]
    november = [group("food", "800.00"), group("Rent", "200.00")]
    result = compared(december, november)
    assert [row.label for row in result] == ["Food", "Rent", "Transport"]
    food = result[0]
    assert (food.first.width, food.second.width) == ("50.00", "100.00")
    assert food.change == Decimal("-400.00")
    assert (result[1].first.total, result[1].second.width) == (Decimal("0.00"), "25.00")


def test_compared_months_group_the_smallest_categories() -> None:
    december = [group(f"C{n}", f"{10 - n}.00") for n in range(7)]
    rows = compared(december, [])
    assert len(rows) == 6
    assert rows[-1].label == "2 other categories"
    assert rows[-1].first.total == Decimal("9.00")


def test_without_a_limit_every_category_is_kept() -> None:
    december = [group(f"C{n}", f"{10 - n}.00") for n in range(7)]
    assert len(compared(december, [], limit=None)) == 7


def test_comparing_two_empty_months_gives_no_rows() -> None:
    assert compared([], []) == []


# Findings ----------------------------------------------------------------------


def test_category_finding_names_the_largest() -> None:
    groups = [group("Rent", "640.00"), group("Food", "412.50")]
    assert category_finding(groups, Decimal("1052.50"), DECEMBER) == (
        "Rent was the largest category in December 2026: 640.00 of 1,052.50 spent."
    )


def test_category_finding_for_an_empty_month() -> None:
    assert category_finding([], Decimal("0.00"), DECEMBER) == (
        "Nothing recorded for December 2026."
    )


def test_trend_finding_names_the_first_highest_month() -> None:
    totals = [
        group("October 2026", "50.00"),
        group("November 2026", "80.00"),
        group("December 2026", "80.00"),
    ]
    assert trend_finding(totals) == (
        "210.00 spent from October 2026 to December 2026. "
        "The highest month was November 2026, at 80.00."
    )


def test_trend_finding_for_one_month_and_for_nothing() -> None:
    assert trend_finding([group("December 2026", "5.00")]).startswith(
        "5.00 spent in December 2026."
    )
    empty = [group("November 2026", "0.00", 0), group("December 2026", "0.00", 0)]
    assert trend_finding(empty) == "No expenses from November 2026 to December 2026."


@pytest.mark.parametrize(
    ("spent", "other", "ending"),
    [
        ("150.00", "100.00", "50.00 more than in November 2026."),
        ("100.00", "150.00", "50.00 less than in November 2026."),
        ("100.00", "100.00", "the same as in November 2026."),
    ],
)
def test_comparison_finding(spent: str, other: str, ending: str) -> None:
    text = comparison_finding(DECEMBER, Decimal(spent), NOVEMBER, Decimal(other))
    assert text == f"December 2026: {format_amount(Decimal(spent))} spent, {ending}"


OK, NEAR, OVER = AlertLevel.OK, AlertLevel.APPROACHING, AlertLevel.EXCEEDED


@pytest.mark.parametrize(
    ("levels", "text"),
    [
        ([], "No budgets apply in December 2026."),
        ([OK], "The only budget is within its limit in December 2026."),
        ([OK, OK], "All 2 budgets are within their limits in December 2026."),
        ([NEAR], "1 of 1 budget needs attention in December 2026."),
        ([OK, NEAR, OVER], "2 of 3 budgets need attention in December 2026."),
    ],
)
def test_attention_finding(levels: list[AlertLevel], text: str) -> None:
    assert attention_finding(levels, DECEMBER) == text
