"""Budget use cases: set, stop, list and report budgets (FR-14 to FR-17).

Where this fits: the web pages and the JSON API call this service. Every
calculation lives in budgets.py and all storage goes through the repository
interfaces, so there is no SQL and no budget arithmetic here.
"""

from decimal import Decimal

from pennytrack.budgets import (
    BudgetChange,
    BudgetStatus,
    Month,
    budgets_in_effect,
    statuses_from_totals,
)
from pennytrack.queries import queries_of
from pennytrack.repository import BudgetRepository, ExpenseRepository
from pennytrack.validation import ValidationError


def _same_budget(first: str | None, second: str | None) -> bool:
    """Say whether two categories name the same budget (None is overall)."""
    if first is None or second is None:
        return first is None and second is None
    return first.casefold() == second.casefold()


def _describe(category: str | None) -> str:
    return "overall" if category is None else f"'{category}'"


class BudgetService:
    """Manage budget changes and report their status for a month."""

    def __init__(self, expenses: ExpenseRepository, budgets: BudgetRepository) -> None:
        self._expenses = expenses
        self._budgets = budgets

    def set_budget(
        self, category: str | None, amount: Decimal, effective_from: Month
    ) -> BudgetChange:
        """Set a budget amount from a month onward.

        A category of None is the overall budget. Setting the same budget for
        the same month again replaces that month's change. Earlier months keep
        their old amounts.
        """
        change = BudgetChange(category, effective_from, amount)
        self._budgets.save_budget_change(change)
        return change

    def stop_budget(self, category: str | None, effective_from: Month) -> BudgetChange:
        """Stop a budget from a month onward.

        Refused when no such budget is running in that month, so a typo cannot
        pass silently.
        """
        change = BudgetChange(category, effective_from, None)
        running = budgets_in_effect(self._budgets.list_budget_changes(), effective_from)
        if not any(_same_budget(item.category, change.category) for item in running):
            raise ValidationError(
                f"There is no {_describe(change.category)} budget in "
                f"{effective_from} to stop."
            )
        self._budgets.save_budget_change(change)
        return change

    def list_changes(self) -> list[BudgetChange]:
        """Return every stored budget change, oldest month first."""
        return self._budgets.list_budget_changes()

    def statuses(self, month: Month) -> list[BudgetStatus]:
        """Return the status of every budget that applies in the month."""
        spent = queries_of(self._expenses).report(month.first_day, month.last_day)
        return statuses_from_totals(
            self._budgets.list_budget_changes(),
            spent.summary.total,
            spent.categories,
            month,
        )
