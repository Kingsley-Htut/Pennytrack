"""The site navigation shared by every page (docs/ui-design.md, section 3).

The navigation only lists pages whose routes exist, so a link never leads to
a missing page, even in an app built without some pages. Backups is listed
only in the Mac app (docs/ui-design.md, section 13.4).
"""

from dataclasses import dataclass

from flask import Flask, current_app, request, url_for

from pennytrack.web.desktop import in_app
from pennytrack.web.edition import edition

NAVIGATION = (
    ("pages.dashboard", "Dashboard"),
    ("pages.expenses", "Expenses"),
    ("pages.budgets", "Budgets"),
    ("pages.reports", "Reports"),
    ("pages.categories", "Categories"),
    ("pages.import_export", "Import / Export"),
    ("backups.backups_page", "Backups"),
    ("pages.settings", "Settings"),
)
# Pages that only the Mac app shows.
APP_ONLY = frozenset({"backups.backups_page"})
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
        if endpoint in APP_ONLY and not in_app():
            continue
        url = page_url(endpoint)
        if url is not None:
            links.append(NavLink(label, url, current=request.endpoint == endpoint))
    return links


def navigation_context() -> dict[str, object]:
    """Give every template the navigation, the links in the header, what the
    edition adds to the page's frame, and the footer.
    """
    footer, parts = edition().footer, edition().page_parts()
    if not edition().shows_navigation():
        return {
            "navigation": [],
            "home_url": None,
            "add_expense_url": None,
            "footer": footer,
            "parts": parts,
        }
    return {
        "navigation": navigation_links(),
        "home_url": page_url(HOME_ENDPOINT),
        "add_expense_url": page_url(ADD_EXPENSE_ENDPOINT),
        "footer": footer,
        "parts": parts,
    }


def register_navigation(app: Flask) -> None:
    """Make the navigation available to every template that ``app`` renders."""
    app.context_processor(navigation_context)
