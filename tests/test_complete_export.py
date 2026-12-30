"""The complete export: the file itself, and how the Mac edition gives it (FR-54)."""

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest
from helpers import build_app, seed, text
from test_export_in_app import ROWS, FakeSaveDialog

from pennytrack import __version__
from pennytrack.budgets import BudgetChange, Month
from pennytrack.complete_export import EditionPart, complete_export, file_name
from pennytrack.models import Expense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.desktop import DESKTOP_ACTIONS

EVERYTHING = "/import-export/everything"
DAY = datetime.date(2026, 12, 30)
MELBOURNE = datetime.timezone(datetime.timedelta(hours=11))
NOW = datetime.datetime(2026, 12, 30, 21, 25, tzinfo=MELBOURNE)
CLOCK = {"TODAY": lambda: DAY, "NOW": lambda: NOW}
NAME = "pennytrack-everything-2026-12-30.json"
OWN_WORDS = '\u98df\u8d39 "Stra\u00dfe" \\ \U0001f370 =1+1'


def expense(number: int, amount: str, words: str = "Made-up snack") -> Expense:
    return Expense(f"EXP-{number:04d}", DAY, Decimal(amount), "Food", words)


def made(*expenses: Expense, part: EditionPart | None = None) -> dict:
    content = complete_export(
        expenses,
        [
            BudgetChange(None, Month(2026, 1), Decimal("999999999.99")),
            BudgetChange("Food", Month(2026, 12), None),
        ],
        ["Hobby"],
        {"currency_symbol": "\u20ac"},
        version="4.0.0",
        made_at=NOW,
        part=part or EditionPart("Mac"),
    )
    return json.loads(content.decode("utf-8"))


# The file


def test_the_whole_file() -> None:
    assert made(expense(1, "3.50"), expense(7, "0.01", OWN_WORDS)) == {
        "format": "pennytrack-complete-export",
        "version": 1,
        "made_by": "PennyTrack 4.0.0 (Mac)",
        "made_at": "2026-12-30T10:25:00Z",
        "summary": {
            "expenses": 2,
            "total": "3.51",
            "budget_changes": 2,
            "custom_categories": 1,
        },
        "settings": {"currency_symbol": "\u20ac"},
        "custom_categories": ["Hobby"],
        "budget_changes": [
            {"category": None, "from": "2026-01", "amount": "999999999.99"},
            {"category": "Food", "from": "2026-12", "amount": None},
        ],
        "expenses": [
            {
                "id": "EXP-0001",
                "date": "2026-12-30",
                "amount": "3.50",
                "category": "Food",
                "description": "Made-up snack",
            },
            {
                "id": "EXP-0007",
                "date": "2026-12-30",
                "amount": "0.01",
                "category": "Food",
                "description": OWN_WORDS,
            },
        ],
    }


def test_the_total_is_exact() -> None:
    many = [expense(n, "999999999.99") for n in range(1, 1001)]
    assert made(*many)["summary"]["total"] == "999999999990.00"
    assert made()["summary"] == {
        "expenses": 0,
        "total": "0.00",
        "budget_changes": 2,
        "custom_categories": 1,
    }


def test_an_edition_adds_its_part() -> None:
    account = {"email": "sam@example.com"}
    part = EditionPart("web", {"time_zone": "Asia/Tokyo"}, account)
    file = made(part=part)
    assert file["made_by"] == "PennyTrack 4.0.0 (web)"
    assert file["settings"] == {"currency_symbol": "\u20ac", "time_zone": "Asia/Tokyo"}
    assert file["account"] == account


def test_text_from_older_data_is_kept_as_it_is() -> None:
    """Older data may hold invisible characters. Nothing is changed in silence."""
    odd = "Tea\x00\t\u2028cup"
    assert made(expense(1, "1.00", odd))["expenses"][0]["description"] == odd


def test_the_name_has_the_day() -> None:
    assert file_name(DAY) == NAME


# In the Mac edition


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "pennytrack.db"
    seed(path, ROWS)
    storage = SqliteExpenseRepository(path)
    storage.save_budget_change(BudgetChange("Food", Month(2026, 12), Decimal("400.00")))
    storage.add_custom_category("Hobby")
    storage.save_setting("currency_symbol", "\u20ac")
    storage.save_setting("welcome_finished", "yes")
    return path


def test_in_a_browser_it_is_a_download(database: Path) -> None:
    reply = build_app(database, **CLOCK).test_client().get(EVERYTHING)
    assert reply.status_code == 200
    assert reply.mimetype == "application/json"
    disposition = f'attachment; filename="{NAME}"'
    assert reply.headers["Content-Disposition"] == disposition
    file = json.loads(reply.data)
    assert file["made_by"] == f"PennyTrack {__version__} (Mac)"
    assert file["made_at"] == "2026-12-30T10:25:00Z"
    assert file["summary"]["expenses"] == len(file["expenses"]) == 3
    assert file["summary"]["total"] == "59.75"
    assert file["settings"] == {"currency_symbol": "\u20ac"}
    assert file["custom_categories"] == ["Hobby"]
    assert file["budget_changes"] == [
        {"category": "Food", "from": "2026-12", "amount": "400.00"}
    ]
    assert "account" not in file
    # Nothing about this computer.
    assert str(database.parent) not in reply.text


def test_in_the_app_the_save_dialog_asks_where(database: Path, tmp_path: Path) -> None:
    target = tmp_path / "chosen.json"
    dialog = FakeSaveDialog(target)
    client = build_app(database, **CLOCK, **{DESKTOP_ACTIONS: dialog}).test_client()
    reply = client.get(EVERYTHING)
    assert reply.status_code == 303
    assert reply.headers["Location"].endswith("/import-export")
    assert dialog.asked == [NAME]
    browser = build_app(database, **CLOCK).test_client()
    assert target.read_bytes() == browser.get(EVERYTHING).data
    page = text(client.get("/import-export"))
    assert f"Everything was saved to {target}." in page


def test_cancelling_saves_nothing(database: Path, tmp_path: Path) -> None:
    dialog = FakeSaveDialog(None)
    client = build_app(database, **{DESKTOP_ACTIONS: dialog}).test_client()
    assert client.get(EVERYTHING).status_code == 303
    assert "Everything was saved" not in text(client.get("/import-export"))
    assert list(tmp_path.glob("*.json")) == []


def test_a_file_that_cannot_be_written_says_so(database: Path, tmp_path: Path) -> None:
    dialog = FakeSaveDialog(tmp_path / "missing" / NAME)
    client = build_app(database, **{DESKTOP_ACTIONS: dialog}).test_client()
    reply = client.get(EVERYTHING)
    assert reply.status_code == 500
    assert "Nothing was saved." in text(reply)
    assert 'role="alert"' in reply.text


def test_the_page_offers_it(database: Path) -> None:
    page = build_app(database).test_client().get("/import-export").text
    assert f'href="{EVERYTHING}">Download everything</a>' in page
    assert "Anyone who has the file can read it" in page
    assert "Google" not in page
