"""An unexpected error inside the Mac app (docs/ui-design.md 13.8, Step 21).

In the app there is no Terminal, so the error page points to the log file,
and the error is written to the app's log: its kind and where it happened,
never its message, which can hold what was typed (the log never holds
expense data, FR-36). ``pennytrack serve`` keeps the 2.0 wording and logs as
Flask does, for the Terminal.
"""

import logging
from pathlib import Path

import pytest
from flask import Flask
from markupsafe import escape

from pennytrack.app_log import LOG_FILE_NAME, start_app_log, stop_app_log
from pennytrack.web import create_app
from pennytrack.web.desktop import DESKTOP_ACTIONS, LOG_FILE
from pennytrack.web.errors import APP_SERVER_ERROR_MESSAGE, SERVER_ERROR_MESSAGE

PRIVATE = "Tea at the harbour 4.50"


class FakeMac:
    """The Mac app's actions; these tests never use them."""

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return None

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        return None

    def show_in_finder(self, path: Path) -> None:
        return None


def crash() -> str:
    """A page that fails with a message holding what was typed."""
    raise RuntimeError(PRIVATE)


def build(tmp_path: Path, *, in_app: bool) -> Flask:
    """Build the web app as the Mac app or ``pennytrack serve`` does."""
    config: dict[str, object] = {"TESTING": True, "PROPAGATE_EXCEPTIONS": False}
    if in_app:
        config[DESKTOP_ACTIONS] = FakeMac()
        config[LOG_FILE] = tmp_path / "logs" / LOG_FILE_NAME
    app = create_app(tmp_path / "test.db", config)
    app.add_url_rule("/test/crash", endpoint="crash", view_func=crash)
    app.add_url_rule("/api/test/crash", endpoint="api_crash", view_func=crash)
    return app


@pytest.fixture
def app_log(tmp_path: Path):
    """Start the app's log in a temporary folder; return a reader for it."""
    path = start_app_log(tmp_path / "logs")
    yield lambda: path.read_text(encoding="utf-8")
    stop_app_log()


def test_in_the_app_the_error_page_points_to_the_log_file(
    tmp_path: Path, app_log
) -> None:
    response = build(tmp_path, in_app=True).test_client().get("/test/crash")
    page = response.get_data(as_text=True)
    assert response.status_code == 500
    assert str(escape(APP_SERVER_ERROR_MESSAGE)) in page
    assert "Help &gt; Show Log File in Finder" in page
    assert "Terminal" not in page
    assert PRIVATE not in page


def test_in_the_app_the_api_error_points_to_the_log_file(
    tmp_path: Path, app_log
) -> None:
    response = build(tmp_path, in_app=True).test_client().get("/api/test/crash")
    error = response.get_json()["error"]
    assert response.status_code == 500
    assert error["message"] == APP_SERVER_ERROR_MESSAGE


def test_in_the_app_the_log_has_the_kind_and_place_but_not_the_message(
    tmp_path: Path, app_log
) -> None:
    build(tmp_path, in_app=True).test_client().get("/test/crash")
    text = app_log()
    assert "ERROR pennytrack: Unexpected error on GET /test/crash: RuntimeError" in text
    assert "tests/test_app_errors.py" in text
    assert "in crash" in text
    assert PRIVATE not in text
    assert "Traceback" not in text


def test_in_the_app_the_route_pattern_is_logged_not_the_address(
    tmp_path: Path, app_log
) -> None:
    app = build(tmp_path, in_app=True)
    app.add_url_rule(
        "/test/item/<name>", endpoint="item", view_func=lambda name: crash()
    )
    app.test_client().get("/test/item/Groceries")
    text = app_log()
    assert "Unexpected error on GET /test/item/<name>: RuntimeError" in text
    assert "Groceries" not in text


def test_serve_keeps_the_terminal_wording_and_full_details(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger="pennytrack"):
        response = build(tmp_path, in_app=False).test_client().get("/test/crash")
    page = response.get_data(as_text=True)
    assert SERVER_ERROR_MESSAGE in page
    assert "Terminal window where PennyTrack is running" in page
    (record,) = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert record.getMessage() == "Exception on /test/crash [GET]"
    assert record.exc_info is not None
    assert str(record.exc_info[1]) == PRIVATE
