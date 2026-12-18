"""Journey: budgets follow every change to spending (FR-13 to FR-18).

Budgets are set through the forms and the API, expenses are added, edited
and deleted through both, and the status must move with them: OK, then
Approaching at exactly 80% and at exactly 100%, then Exceeded, and back
again. The Budgets page, the dashboard and /api/budgets must always agree.
"Today" is 2026-12-17 and CSRF protection is on. All data is synthetic.
"""

from pathlib import Path
from typing import Any

from flask.testing import FlaskClient
from helpers import add_expense, api_post, browser, follow, submit, text

DECEMBER = "2026-12"


def budget(client: FlaskClient, category: str | None, month: str = DECEMBER) -> Any:
    """Return one budget's status in a month from the API, or None."""
    reply = client.get(f"/api/budgets?month={month}").get_json()
    found = [item for item in reply["budgets"] if item["category"] == category]
    return found[0] if found else None


def food(client: FlaskClient) -> tuple[str, int, str]:
    status = budget(client, "Food")
    return status["spent"], status["percent_used"], status["status"]


def set_budget_form(client: FlaskClient, budget_value: str, amount: str, month: str):
    fields = {"budget": budget_value, "amount": amount, "month": month}
    return submit(client, "/budgets/set", fields)


def edit_form(client: FlaskClient, expense_id: str, fields: dict[str, str]):
    return submit(client, f"/expenses/{expense_id}/edit", fields)


def delete_form(client: FlaskClient, expense_id: str):
    return submit(client, f"/expenses/{expense_id}/delete", {})


def test_the_status_moves_with_every_change_to_spending(tmp_path: Path) -> None:
    client = browser(tmp_path / "test.db")
    page = follow(client, set_budget_form(client, "category:Food", "200.00", DECEMBER))
    assert "The Food budget is set to $200.00 from December 2026." in page
    overall = api_post(client, "/api/budgets", {"category": None, "amount": "1000.00"})
    assert overall.get_json()["effective_from"] == DECEMBER
    assert food(client) == ("0.00", 0, "OK")

    add_expense(client, "2026-12-03", "159.99", "Food", "Groceries")
    assert food(client) == ("159.99", 79, "OK")

    gum = add_expense(client, "2026-12-04", "0.01", "Food", "Gum")
    assert food(client) == ("160.00", 80, "Approaching")

    # Categories match ignoring case.
    snacks = add_expense(client, "2026-12-05", "40.00", "food", "Snacks")
    assert food(client) == ("200.00", 100, "Approaching")

    # Spending in another month does not count.
    add_expense(client, "2026-11-30", "500.00", "Food", "Last month")
    assert food(client) == ("200.00", 100, "Approaching")

    changed = {
        "date": "2026-12-04",
        "amount": "0.02",
        "category": "Food",
        "description": "Gum",
    }
    assert edit_form(client, gum, changed).status_code == 302
    assert food(client) == ("200.01", 100, "Exceeded")

    budgets_page = text(client.get(f"/budgets?month={DECEMBER}"))
    assert "Exceeded" in budgets_page
    assert "$200.01 of $200.00 (100%), $0.01 over" in budgets_page
    dashboard = text(client.get("/"))
    assert "1 of 2 budgets needs attention in December 2026." in dashboard
    assert "$200.01 of $200.00 (100%), $0.01 over" in dashboard

    # Every expense in the month counts toward the overall budget.
    assert budget(client, None)["spent"] == "200.01"
    assert budget(client, None)["status"] == "OK"

    assert delete_form(client, snacks).status_code == 302
    assert food(client) == ("160.01", 80, "Approaching")
    assert delete_form(client, gum).status_code == 302
    assert food(client) == ("159.99", 79, "OK")
    dashboard = text(client.get("/"))
    assert "All 2 budgets are within their limits in December 2026." in dashboard


def test_a_later_change_leaves_earlier_months_alone(tmp_path: Path) -> None:
    client = browser(tmp_path / "test.db")
    api_post(client, "/api/budgets", {"category": "Food", "amount": "200.00"})
    add_expense(client, "2026-12-10", "170.00", "Food", "Groceries")
    assert food(client) == ("170.00", 85, "Approaching")

    page = follow(client, set_budget_form(client, "category:Food", "150.00", "2027-01"))
    assert "The Food budget is set to $150.00 from January 2027." in page
    assert food(client) == ("170.00", 85, "Approaching")
    january = budget(client, "Food", "2027-01")
    assert (january["amount"], january["spent"], january["status"]) == (
        "150.00",
        "0.00",
        "OK",
    )
    assert "$170.00 of $200.00 (85%), $30.00 left" in text(
        client.get(f"/budgets?month={DECEMBER}")
    )

    stop = {"budget": "category:Food", "month": "2027-02"}
    page = follow(client, submit(client, "/budgets/stop", stop))
    assert "The Food budget is stopped from February 2027." in page
    assert budget(client, "Food", "2027-02") is None
    assert budget(client, "Food", "2027-01")["amount"] == "150.00"
    assert food(client) == ("170.00", 85, "Approaching")
    changes = client.get("/api/budgets/changes").get_json()["changes"]
    assert [(c["effective_from"], c["amount"]) for c in changes] == [
        (DECEMBER, "200.00"),
        ("2027-01", "150.00"),
        ("2027-02", None),
    ]

    # Stopping a budget that is not running is refused, and nothing changes.
    again = submit(
        client, "/budgets/stop", {"budget": "category:Food", "month": "2027-03"}
    )
    assert again.status_code == 400
    assert "There is no &#39;Food&#39; budget in 2027-03 to stop." in text(again)
    assert len(client.get("/api/budgets/changes").get_json()["changes"]) == 3


def test_a_new_category_can_have_a_budget_before_any_spending(tmp_path: Path) -> None:
    client = browser(tmp_path / "test.db")
    page = follow(client, submit(client, "/categories", {"name": "Pets"}))
    assert "The category Pets was added." in page

    set_budget_form(client, "category:Pets", "80.00", DECEMBER)
    assert budget(client, "Pets")["status"] == "OK"
    assert "$0.00 of $80.00 (0%), $80.00 left" in text(client.get("/budgets"))

    expense = {
        "date": "2026-12-12",
        "amount": "72.50",
        "category": "pets",
        "description": "Vet visit",
    }
    page = follow(client, submit(client, "/expenses/new", expense))
    assert "Expense EXP-0001 added." in page
    assert (budget(client, "Pets")["spent"], budget(client, "Pets")["status"]) == (
        "72.50",
        "Approaching",
    )
    assert "1 of 1 budget needs attention in December 2026." in text(client.get("/"))
