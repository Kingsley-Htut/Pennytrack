"""Tests for the budget bar measurements (ui-design 6.6, Step 23)."""

from decimal import Decimal

import pytest

from pennytrack.budgets import BudgetStatus
from pennytrack.web.budget_bar import BudgetBar, budget_bar


def bar(amount: str, spent: str) -> BudgetBar:
    return budget_bar(BudgetStatus("Food", Decimal(amount), Decimal(spent)))


@pytest.mark.parametrize(
    ("amount", "spent", "fill"),
    [
        ("500.00", "0.00", "0.00"),
        ("500.00", "412.50", "82.50"),
        ("200.00", "160.00", "80.00"),
        ("200.00", "200.00", "100.00"),
        ("3.00", "1.00", "33.33"),
    ],
)
def test_within_the_budget_the_track_is_the_budget(
    amount: str, spent: str, fill: str
) -> None:
    result = bar(amount, spent)
    assert result.fill == fill
    assert result.over_start is None
    assert result.over_width is None
    assert result.marks == ("80.00", "100.00")


def test_overspend_fills_the_track_and_moves_the_budget_mark() -> None:
    # 150 of 210 is 71.428...%, so the budget ends at 71.43.
    result = bar("150.00", "210.00")
    assert result.fill == "71.43"
    assert result.over_start == "71.43"
    assert result.over_width == "28.57"
    assert result.marks == ("57.14", "71.43")


def test_one_cent_over_still_shows_an_overspend() -> None:
    result = bar("200.00", "200.01")
    assert result.over_width is not None
    assert Decimal(result.fill) + Decimal(result.over_width) == 100


def test_a_huge_overspend_stays_inside_the_track() -> None:
    result = bar("0.01", "999999999.99")
    assert result.fill == "0.00"
    assert result.over_width == "100.00"
    assert result.marks == ("0.00", "0.00")


def test_parts_always_add_up_to_the_whole_track() -> None:
    for spent in ("100.01", "123.45", "333.33", "999.99"):
        result = bar("100.00", spent)
        assert result.over_width is not None
        assert Decimal(result.fill) + Decimal(result.over_width) == 100
