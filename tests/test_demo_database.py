"""Tests for scripts/make_demo_database.py, the manual checklist's demo data.

The script lives outside the package, so it is loaded from its file. Every
test passes a path in pytest's tmp_path and points HOME there too, so the
real ~/.pennytrack is never involved.
"""

import importlib.util
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
from helpers import browser, stored, text

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_demo_database.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_demo_database", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


demo = load_script()


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def database(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    path = tmp_path / "demo.db"
    assert demo.main([str(path), "--today", "2026-12-17"]) == 0
    capsys.readouterr()
    return path


def test_the_script_runs_from_the_command_line(tmp_path: Path) -> None:
    path = tmp_path / "demo.db"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--today", "2026-12-17"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"Created a demo database of synthetic expenses: {path.resolve()}",
        "  98 expenses from 2026-06-01 to 2026-12-17, 2 custom categories.",
        "  Budgets this month: 2 OK, 2 Approaching, 1 Exceeded.",
        "To look at it, run:",
        f"  pennytrack serve --db-file {path.resolve()}",
    ]
    assert result.stderr == ""


def test_this_months_budgets_show_all_three_states(database: Path) -> None:
    reply = browser(database).get("/api/budgets?month=2026-12").get_json()
    statuses = {item["category"]: item["status"] for item in reply["budgets"]}
    assert statuses == {
        None: "Approaching",
        "Food": "Approaching",
        "Transport": "Exceeded",
        "Entertainment": "OK",
        "Pets": "OK",
    }
    food = [item for item in reply["budgets"] if item["category"] == "Food"][0]
    assert (food["spent"], food["amount"], food["percent_used"]) == (
        "510.00",
        "600.00",
        85,
    )


def test_the_data_fills_several_pages_and_the_category_chart(database: Path) -> None:
    client = browser(database)
    listed = client.get("/api/expenses").get_json()
    assert (listed["total"], listed["pages"]) == (98, 4)
    december = "/api/reports?start=2026-12-01&end=2026-12-31"
    assert len(client.get(december).get_json()["by_category"]) == 9
    # The category chart shows five categories and adds up the rest.
    assert '<span class="chart-label">4 other categories</span>' in text(
        client.get("/")
    )


def test_every_kind_of_category_and_a_budget_history_are_there(
    database: Path,
) -> None:
    client = browser(database)
    page = text(client.get("/categories"))
    for kind in ("Default", "Custom", "From expenses"):
        assert kind in page
    changes = client.get("/api/budgets/changes").get_json()["changes"]
    assert ("Shopping", "2026-11", None) in [
        (c["category"], c["effective_from"], c["amount"]) for c in changes
    ]
    assert [c["amount"] for c in changes if c["category"] == "Food"] == [
        "550.00",
        "600.00",
    ]


def test_the_layout_cases_are_in_this_month(database: Path) -> None:
    rows = [row for row in stored(database) if row[1].startswith("2026-12")]
    descriptions = [row[4] for row in rows]
    assert any(len(description) > 70 for description in descriptions)
    assert "Caf\u00e9 cr\u00e8me and pastries" in descriptions
    assert max(Decimal(row[2]) for row in rows) == Decimal("1850.00")
    assert ("2026-12-13", "1249.00", "Shopping", "Laptop repair") in [
        row[1:] for row in rows
    ]


def test_nothing_is_dated_after_today_early_in_a_month(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "early.db"
    assert demo.main([str(path), "--today", "2027-01-01"]) == 0
    assert "Budgets this month: 2 OK, 2 Approaching, 1 Exceeded." in (
        capsys.readouterr().out
    )
    dates = [row[1] for row in stored(path)]
    assert max(dates) == "2027-01-01"
    assert min(dates) == "2026-07-01"


def test_the_same_day_always_gives_the_same_data(tmp_path: Path) -> None:
    for name in ("one.db", "two.db"):
        assert demo.main([str(tmp_path / name), "--today", "2026-12-17"]) == 0
    assert stored(tmp_path / "one.db") == stored(tmp_path / "two.db")


def test_an_existing_file_is_never_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "keep.db"
    path.write_bytes(b"not mine to replace")
    assert demo.main([str(path)]) == 1
    assert "already exists" in capsys.readouterr().err
    assert path.read_bytes() == b"not mine to replace"


def test_the_real_data_folder_is_refused(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = home / ".pennytrack"
    folder.mkdir()
    for path in (folder, folder / "demo.db", folder / "inside" / "demo.db"):
        assert demo.main([str(path)]) == 1
        assert "where your real data lives" in capsys.readouterr().err
    assert list(folder.iterdir()) == []


def test_a_missing_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert demo.main([str(tmp_path / "missing" / "demo.db")]) == 1
    assert "does not exist" in capsys.readouterr().err
    assert not (tmp_path / "missing").exists()


def test_a_date_that_is_not_real_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        demo.main([str(tmp_path / "demo.db"), "--today", "2026-02-30"])
    assert stopped.value.code == 2
    assert "not a date in YYYY-MM-DD form: 2026-02-30" in capsys.readouterr().err
    assert not (tmp_path / "demo.db").exists()
