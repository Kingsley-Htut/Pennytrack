"""Tests for the web app skeleton: factory, configuration, errors, health."""

import io
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.exceptions import BadRequest

from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.validation import ValidationError
from pennytrack.web import create_app
from pennytrack.web.context import (
    budget_service,
    category_service,
    expense_service,
    repository,
)
from pennytrack.web.errors import SERVER_ERROR_MESSAGE

FAILURES = {
    "invalid": (ValidationError("Amount must be greater than zero."), 400),
    "missing": (ExpenseNotFoundError("EXP-0042"), 404),
    "storage": (StorageError("The database is locked."), 503),
    "crash": (RuntimeError("secret internal detail"), 500),
    "script": (ValidationError("<script>alert(1)</script>"), 400),
}


def raiser(error: Exception):
    """Return a view function that raises ``error``."""

    def view():
        raise error

    return view


def build_app(tmp_path: Path, **settings: object) -> Flask:
    """Build a test app on a temporary database, with test-only routes."""
    config = {"TESTING": True, "PROPAGATE_EXCEPTIONS": False, **settings}
    app = create_app(tmp_path / "test.db", config)
    for prefix, label in (("/api/test", "api"), ("/test", "page")):
        for name, (error, _status) in FAILURES.items():
            app.add_url_rule(
                f"{prefix}/{name}", endpoint=f"{label}_{name}", view_func=raiser(error)
            )
        app.add_url_rule(
            f"{prefix}/form",
            endpoint=f"{label}_form",
            view_func=lambda: "saved",
            methods=["POST"],
        )
    return app


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return build_app(tmp_path)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def test_app_uses_the_given_database_path(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    assert app.config["DATABASE_PATH"] == tmp_path / "test.db"


def test_creating_the_app_does_not_create_the_database(tmp_path: Path) -> None:
    build_app(tmp_path)
    assert not (tmp_path / "test.db").exists()


def test_each_start_gets_a_new_random_secret_key(tmp_path: Path) -> None:
    first = build_app(tmp_path).config["SECRET_KEY"]
    second = build_app(tmp_path).config["SECRET_KEY"]
    assert len(first) == 64
    assert len({first, second}) == 2


def test_csrf_tokens_last_for_the_session(app: Flask) -> None:
    assert app.config["WTF_CSRF_TIME_LIMIT"] is None


def test_health_check_reports_ok(client: FlaskClient, tmp_path: Path) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    assert (tmp_path / "test.db").exists()


class BrokenCategories:
    def list_categories(self) -> list[str]:
        raise StorageError("The database is locked.")


def test_health_check_reports_a_database_problem(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pennytrack.web.api.category_service", BrokenCategories)
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.get_json()["error"]["message"] == "The database is locked."


@pytest.mark.parametrize("name", ["invalid", "missing", "storage"])
def test_api_errors_are_json_with_the_right_status(
    client: FlaskClient, name: str
) -> None:
    error, status = FAILURES[name]
    response = client.get(f"/api/test/{name}")
    assert response.status_code == status
    assert response.is_json
    body = response.get_json()["error"]
    assert body["status"] == status
    assert body["message"] == str(error)


@pytest.mark.parametrize("name", ["invalid", "missing", "storage"])
def test_page_errors_are_html_with_the_right_status(
    client: FlaskClient, name: str
) -> None:
    _error, status = FAILURES[name]
    response = client.get(f"/test/{name}")
    assert response.status_code == status
    assert response.mimetype == "text/html"


def test_page_error_shows_the_message(client: FlaskClient) -> None:
    body = client.get("/test/invalid").get_data(as_text=True)
    assert "Amount must be greater than zero." in body


def test_page_errors_escape_user_text(client: FlaskClient) -> None:
    body = client.get("/test/script").get_data(as_text=True)
    assert "<script>" not in body
    assert "&lt;script&gt;" in body


@pytest.mark.parametrize("path", ["/api/test/crash", "/test/crash"])
def test_unexpected_errors_hide_internal_details(
    client: FlaskClient, path: str
) -> None:
    response = client.get(path)
    body = response.get_data(as_text=True)
    assert response.status_code == 500
    assert SERVER_ERROR_MESSAGE in body
    assert "secret internal detail" not in body


def test_unknown_api_address_gives_a_json_404(client: FlaskClient) -> None:
    response = client.get("/api/no-such-thing")
    assert response.status_code == 404
    assert response.get_json()["error"]["status"] == 404


def test_unknown_page_gives_an_html_404(client: FlaskClient) -> None:
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert response.mimetype == "text/html"
    assert "<h1>Page not found</h1>" in response.get_data(as_text=True)


def test_wrong_method_gives_405_with_allowed_methods(tmp_path: Path) -> None:
    client = build_app(tmp_path, WTF_CSRF_ENABLED=False).test_client()
    response = client.post("/api/health")
    assert response.status_code == 405
    assert response.get_json()["error"]["status"] == 405
    assert "GET" in response.headers["Allow"]


@pytest.mark.parametrize("path", ["/api/test/form", "/test/form"])
def test_form_without_a_valid_token_asks_for_a_reload(
    client: FlaskClient, path: str
) -> None:
    response = client.post(path, data={"amount": "1.00"})
    assert response.status_code == 400
    assert "reload the page" in response.get_data(as_text=True)


def test_form_is_accepted_when_csrf_is_off(tmp_path: Path) -> None:
    client = build_app(tmp_path, WTF_CSRF_ENABLED=False).test_client()
    assert client.post("/test/form").get_data(as_text=True) == "saved"


def test_each_request_gets_its_own_repository(app: Flask, tmp_path: Path) -> None:
    with app.test_request_context():
        first = repository()
        assert repository() is first
        assert first.path.resolve() == (tmp_path / "test.db").resolve()
    with app.test_request_context():
        assert repository() is not first


def test_services_work_on_the_app_database(app: Flask) -> None:
    with app.test_request_context():
        assert expense_service().list_expenses() == []
        assert budget_service().list_changes() == []
        assert "Food" in category_service().list_categories()


# --- Error wording (Step 28d) ---


def heading_and_message(response) -> tuple[str, str]:
    """Return the h1 and the lead paragraph of an HTML error page."""
    body = response.get_data(as_text=True)
    heading = body.split("<h1>", 1)[1].split("</h1>", 1)[0]
    message = body.split('<p class="lead">', 1)[1].split("</p>", 1)[0]
    return heading, message


def test_an_unknown_page_says_page_not_found(client: FlaskClient) -> None:
    response = client.get("/no-such-page")
    assert heading_and_message(response) == (
        "Page not found",
        "There is no page at this address. Check the address, or choose a page below.",
    )
    assert "The requested URL was not found" not in response.get_data(as_text=True)


def test_an_unknown_api_address_points_to_the_api_guide(client: FlaskClient) -> None:
    error = client.get("/api/no-such-thing").get_json()["error"]
    assert error["title"] == "Not found"
    assert "docs/api.md" in error["message"]


@pytest.mark.parametrize("path", ["/expenses/EXP-0099/edit", "/api/expenses/EXP-0099"])
def test_an_unknown_expense_says_expense_not_found(
    client: FlaskClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 404
    if response.is_json:
        error = response.get_json()["error"]
        title, message = error["title"], error["message"]
    else:
        title, message = heading_and_message(response)
    assert (title, message) == ("Expense not found", "No expense with ID EXP-0099.")


def test_an_unexpected_error_points_to_the_terminal(client: FlaskClient) -> None:
    response = client.get("/test/crash")
    title, message = heading_and_message(response)
    assert title == "Something went wrong"
    assert "Terminal window where PennyTrack is running" in message
    api = client.get("/api/test/crash").get_json()["error"]
    assert api["title"] == "Something went wrong"


def test_a_wrong_method_is_explained_and_keeps_the_allow_header(
    tmp_path: Path,
) -> None:
    client = build_app(tmp_path, WTF_CSRF_ENABLED=False).test_client()
    response = client.post("/")
    assert response.status_code == 405
    assert set(response.headers["Allow"].split(", ")) == {"GET", "HEAD", "OPTIONS"}
    assert heading_and_message(response) == (
        "Not allowed here",
        "This address does not accept this kind of request.",
    )


def test_a_request_flask_cannot_read_asks_for_a_reload(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    app.add_url_rule("/test/bad", "page_bad", raiser(BadRequest()))
    title, message = heading_and_message(app.test_client().get("/test/bad"))
    assert title == "Bad request"
    assert message.startswith("PennyTrack could not read this request.")


def test_a_file_over_the_upload_limit_says_how_large_a_file_may_be(
    tmp_path: Path,
) -> None:
    client = build_app(tmp_path, WTF_CSRF_ENABLED=False).test_client()
    too_big = io.BytesIO(b"x" * (client.application.config["MAX_CONTENT_LENGTH"] + 1))
    response = client.post(
        "/import-export/preview", data={"file": (too_big, "big.csv")}
    )
    assert response.status_code == 413
    assert heading_and_message(response) == (
        "File too large",
        "The file is too large. PennyTrack imports CSV files of up to 5 MiB.",
    )
