"""Tests for the shared layout, navigation and components (Steps 21 to 25c)."""

from pathlib import Path

import pytest
from flask import Flask, flash, render_template_string
from flask.testing import FlaskClient

from pennytrack.web import create_app
from pennytrack.web.navigation import NAVIGATION, page_url

# chr(33) is the exclamation mark. It is kept out of the source so this file
# can be pasted into zsh, where history expansion would change it.
DOCTYPE = "<" + chr(33) + "doctype html>"

PAGE = """{% extends "base.html" %}
{% block title %}{{ heading }}{% endblock %}
{% block content %}<h1>{{ heading }}</h1>{% endblock %}"""


def build_app(tmp_path: Path) -> Flask:
    """Build a test app on a temporary database."""
    return create_app(tmp_path / "test.db", {"TESTING": True})


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return build_app(tmp_path)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def test_navigation_order_matches_the_design() -> None:
    labels = [label for _endpoint, label in NAVIGATION]
    assert labels == [
        "Dashboard",
        "Expenses",
        "Budgets",
        "Reports",
        "Categories",
        "Import / Export",
        "Backups",
        "Settings",
    ]


def test_page_url_is_none_until_a_page_is_built(app: Flask) -> None:
    with app.test_request_context():
        assert page_url("pages.expenses") == "/expenses"
        assert page_url("pages.no_such_page") is None


def test_pages_use_the_shared_layout(client: FlaskClient) -> None:
    response = client.get("/expenses")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert body.startswith(DOCTYPE)
    assert '<html lang="en">' in body
    assert "<title>Expenses - PennyTrack</title>" in body
    assert '<main id="main" class="page" tabindex="-1">' in body
    assert body.count("<h1>") == 1


def test_skip_link_is_the_first_focusable_element(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    first_link = body.index("<a ")
    assert body[first_link:].startswith('<a class="skip-link" href="#main">')


def test_layout_has_the_landmarks(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    for landmark in ("<header", '<nav class="site-nav" aria-label="Main">', "<main"):
        assert landmark in body
    assert "<footer" in body


def test_navigation_shows_only_pages_that_exist(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    assert "Expenses</a>" in body
    assert body.count('<a href="/budgets">Budgets</a>') == 2
    assert body.count('<a href="/">Dashboard</a>') == 2
    assert body.count('<a href="/reports">Reports</a>') == 2
    assert body.count('<a href="/categories">Categories</a>') == 2
    assert body.count('<a href="/import-export">Import / Export</a>') == 2
    assert body.count('<a href="/settings">Settings</a>') == 2


def test_current_page_is_marked_in_both_menus(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    assert body.count('<a href="/expenses" aria-current="page">Expenses</a>') == 2
    assert body.count('aria-current="page"') == 2


def test_header_has_add_expense_and_a_home_link(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    assert 'href="/expenses/new">Add expense</a>' in body
    # The dashboard exists since Step 24, so the name links home.
    assert '<a class="brand" href="/">PennyTrack</a>' in body
    assert '<span class="brand">' not in body


def test_error_page_uses_the_layout_and_offers_pages(client: FlaskClient) -> None:
    response = client.get("/no-such-page")
    body = response.get_data(as_text=True)
    assert response.status_code == 404
    assert body.startswith(DOCTYPE)
    assert "<title>Page not found (404) - PennyTrack</title>" in body
    assert "Where to go next" in body
    assert '<li><a href="/expenses">Expenses</a></li>' in body
    assert 'class="skip-link"' in body


def test_every_address_in_the_page_is_local(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]


# Python 3.12 calls JavaScript text/javascript; 3.11 may say application/javascript.
JAVASCRIPT = ("text/javascript", "application/javascript")


@pytest.mark.parametrize(
    ("path", "mimetypes"),
    [
        ("/static/css/tokens.css", ("text/css",)),
        ("/static/css/base.css", ("text/css",)),
        ("/static/css/components.css", ("text/css",)),
        ("/static/js/app.js", JAVASCRIPT),
    ],
)
def test_static_files_are_served(
    client: FlaskClient, path: str, mimetypes: tuple[str, ...]
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.mimetype in mimetypes
    response.close()


def test_layout_links_every_stylesheet_and_the_script(client: FlaskClient) -> None:
    body = client.get("/expenses").get_data(as_text=True)
    for name in ("tokens.css", "base.css", "components.css"):
        assert f'<link rel="stylesheet" href="/static/css/{name}">' in body
    assert '<script src="/static/js/app.js" defer></script>' in body


@pytest.mark.parametrize(
    ("category", "role", "css_class"),
    [
        ("success", "status", "banner-success"),
        ("message", "status", "banner-success"),
        ("error", "alert", "banner-error"),
    ],
)
def test_flashed_messages_show_as_banners(
    app: Flask, category: str, role: str, css_class: str
) -> None:
    @app.get("/flash")
    def flash_then_render() -> str:
        flash("<b>Expense EXP-0007 added</b>", category)
        return render_template_string(PAGE, heading="Flash")

    body = app.test_client().get("/flash").get_data(as_text=True)
    assert f'<div class="banner {css_class}" role="{role}">' in body
    assert "&lt;b&gt;Expense EXP-0007 added&lt;/b&gt;" in body
    assert 'aria-hidden="true"' in body


def render_component(app: Flask, source: str, **values: object) -> str:
    """Render a snippet of template source inside a request."""
    with app.test_request_context():
        return render_template_string(source, **values)


def test_empty_state_shows_the_message_and_action(app: Flask) -> None:
    source = (
        '{% from "components.html" import empty_state %}'
        "{{ empty_state(message, url, label) }}"
    )
    html = render_component(
        app, source, message="No expenses yet.", url="/expenses/new", label="Add"
    )
    assert "<p>No expenses yet.</p>" in html
    assert '<a class="button button-secondary" href="/expenses/new">' in html


def test_empty_state_without_an_action_has_no_button(app: Flask) -> None:
    source = (
        '{% from "components.html" import empty_state %}{{ empty_state("Nothing.") }}'
    )
    html = render_component(app, source)
    assert "<p>Nothing.</p>" in html
    assert "<a " not in html


def test_error_summary_links_each_problem_to_its_field(app: Flask) -> None:
    source = (
        '{% from "components.html" import error_summary %}{{ error_summary(errors) }}'
    )
    errors = [("amount", "Enter an amount."), ("date", "Enter a <date>.")]
    html = render_component(app, source, errors=errors)
    assert 'role="alert"' in html
    assert "data-error-summary" in html
    assert '<a href="#amount">Enter an amount.</a>' in html
    assert '<a href="#date">Enter a &lt;date&gt;.</a>' in html


def test_error_summary_is_empty_without_errors(app: Flask) -> None:
    source = '{% from "components.html" import error_summary %}{{ error_summary([]) }}'
    assert render_component(app, source).strip() == ""


FIELD = """{% from "components.html" import field %}
{% call(described_by) field("amount", "Amount", error, hint) %}
<input id="amount" aria-describedby="{{ described_by }}">
{% endcall %}"""


def test_field_links_its_label_hint_and_error(app: Flask) -> None:
    html = render_component(app, FIELD, error="Enter an amount.", hint="Like 12.50")
    assert '<div class="field field-invalid">' in html
    assert '<label class="label" for="amount">Amount</label>' in html
    assert '<span class="hint" id="amount-hint">Like 12.50</span>' in html
    assert 'id="amount-error"' in html
    assert 'aria-describedby="amount-hint amount-error"' in html


def test_field_without_hint_or_error_describes_nothing(app: Flask) -> None:
    html = render_component(app, FIELD, error=None, hint=None)
    assert '<div class="field">' in html
    assert 'aria-describedby=""' in html
    assert "field-error" not in html


def test_scroll_table_is_a_labelled_focusable_region(app: Flask) -> None:
    source = (
        '{% from "components.html" import scroll_table %}'
        '{% call scroll_table("Expenses") %}<table></table>{% endcall %}'
    )
    html = render_component(app, source)
    assert 'role="region" aria-label="Expenses" tabindex="0"' in html
    assert "<table></table>" in html


@pytest.mark.parametrize("name", ["tick", "warning", "cross"])
def test_icons_are_hidden_from_screen_readers(app: Flask, name: str) -> None:
    source = '{% from "components.html" import icon %}{{ icon(name) }}'
    html = render_component(app, source, name=name)
    assert 'aria-hidden="true" focusable="false"' in html
    assert "<path" in html or "<circle" in html


def test_error_pages_never_open_the_database(client: FlaskClient, tmp_path) -> None:
    client.get("/no-such-page")
    assert not (tmp_path / "test.db").exists()


def test_every_page_links_the_tab_icon(client: FlaskClient) -> None:
    html = client.get("/expenses").get_data(as_text=True)
    assert '<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">' in html


def test_the_tab_icon_is_served_where_browsers_look(client: FlaskClient) -> None:
    response = client.get("/favicon.ico")
    icon = response.get_data()
    assert response.status_code == 200
    assert response.mimetype.startswith("image/")
    # An ICO file holding three PNG images: 16, 32 and 48 pixels.
    assert icon[:6] == bytes([0, 0, 1, 0, 3, 0])
    assert icon.count(b"\x89PNG") == 3
    assert [icon[6 + 16 * n] for n in range(3)] == [16, 32, 48]
