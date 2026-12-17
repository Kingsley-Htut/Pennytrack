"""The site navigation shared by every page (docs/ui-design.md, section 3).

Pages are added one step at a time (Steps 22 to 25), so the navigation only
lists pages whose routes exist. A link never leads to a missing page.
"""

from dataclasses import dataclass

from flask import Flask, current_app, request, url_for

NAVIGATION = (
    ("pages.dashboard", "Dashboard"),
    ("pages.expenses", "Expenses"),
    ("pages.budgets", "Budgets"),
    ("pages.reports", "Reports"),
    ("pages.categories", "Categories"),
    ("pages.import_export", "Import / Export"),
    ("pages.settings", "Settings"),
)
HOME_ENDPOINT = "pages.dashboard"
ADD_EXPENSE_ENDPOINT = "pages.new_expense"


@dataclass(frozen=True)
class NavLink:
    """One link in the main navigation."""

    label: str
    url: str
    current: bool


def page_url(endpoint: str) -> str | None:
    """Return the address of a page, or None while that page is not built."""
    if endpoint not in current_app.view_functions:
        return None
    return url_for(endpoint)


def navigation_links() -> list[NavLink]:
    """Return links to the pages that exist, in the agreed order."""
    links = []
    for endpoint, label in NAVIGATION:
        url = page_url(endpoint)
        if url is not None:
            links.append(NavLink(label, url, current=request.endpoint == endpoint))
    return links


def navigation_context() -> dict[str, object]:
    """Give every template the navigation, home link and Add expense link."""
    return {
        "navigation": navigation_links(),
        "home_url": page_url(HOME_ENDPOINT),
        "add_expense_url": page_url(ADD_EXPENSE_ENDPOINT),
    }


def register_navigation(app: Flask) -> None:
    """Make the navigation available to every template that ``app`` renders."""
    app.context_processor(navigation_context)
