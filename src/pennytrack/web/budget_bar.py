"""Measurements for the budget bar (docs/ui-design.md 6.6, ADR 0007).

A template macro draws the bar as inline SVG. This module only works out where
each part goes, so the geometry is tested without any HTML. Positions are on a
0 to 100 scale, the width of the bar's viewBox, and are returned as text with
two decimal places, ready for SVG attributes. Decimal is used so the result is
the same on every computer.
"""

from dataclasses import dataclass
from decimal import Decimal

from pennytrack.budgets import APPROACHING_FROM, BudgetStatus

SCALE = Decimal(100)
_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class BudgetBar:
    """Where each part of one budget bar is drawn.

    ``fill`` is the width of the spending up to the budget. ``over_start`` and
    ``over_width`` place the hatched overspend, and are None when the budget is
    not exceeded. ``marks`` are the positions of 80% and 100% of the budget.
    """

    fill: str
    over_start: str | None
    over_width: str | None
    marks: tuple[str, str]


def _position(value: Decimal) -> Decimal:
    return value.quantize(_PLACES)


def budget_bar(status: BudgetStatus) -> BudgetBar:
    """Measure the bar for one budget in one month.

    Up to the budget, the whole track stands for the budget amount. Once the
    budget is exceeded, the track stands for the amount spent instead: the bar
    is full, the 100% mark moves left, and the part after it is the overspend.
    """
    if status.spent > status.amount:
        end = _position(status.amount * SCALE / status.spent)
        return BudgetBar(
            fill=str(end),
            over_start=str(end),
            over_width=str(SCALE - end),
            marks=(str(_position(end * APPROACHING_FROM)), str(end)),
        )
    return BudgetBar(
        fill=str(_position(status.spent * SCALE / status.amount)),
        over_start=None,
        over_width=None,
        marks=(str(_position(SCALE * APPROACHING_FROM)), str(_position(SCALE))),
    )
