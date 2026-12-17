"""Tests for the web app skeleton: factory, configuration, errors, health."""

from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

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
    assert "Not Found" in response.get_data(as_text=True)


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
