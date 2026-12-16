"""Tests that cross module boundaries, plus interruption and failure paths."""

import csv
import datetime
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.cli import Cli, main
from pennytrack.export import export_expenses
from pennytrack.reporting import summarise, totals_by_category
from pennytrack.services import ExpenseService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.storage import JsonExpenseRepository

D = datetime.date


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def interrupt(*args: object) -> None:
    raise KeyboardInterrupt


def run_app(
    data_path: Path, typed: str, encoding: str = "utf-8"
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONIOENCODING": encoding}
    return subprocess.run(
        [sys.executable, "-m", "pennytrack", "--data-file", str(data_path)],
        input=typed,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
        check=False,
    )


def run_until_interrupt(service: ExpenseService, *answers: str) -> list[str]:
    """Run the CLI with scripted answers, then simulate Ctrl+C at the next prompt."""
    queue = list(answers)
    output: list[str] = []

    def read(prompt: str) -> str:
        if not queue:
            raise KeyboardInterrupt
        return queue.pop(0)

    Cli(service, input_fn=read, output_fn=output.append).run()
    return output


# --- A realistic lifecycle across restarts ---


def test_full_lifecycle_across_restarts(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    first = ExpenseService(JsonExpenseRepository(path))
    groceries = first.add_expense(D(2026, 1, 15), Decimal("10.00"), "Food", "Shop")
    first.add_expense(D(2026, 2, 10), Decimal("3.50"), "Transport", "Bus")
    first.add_expense(D(2026, 2, 11), Decimal("25.00"), "food", "Dinner")
    first.update_expense(groceries.id, amount=Decimal("12.00"))
    first.delete_expense("EXP-0002")

    second = ExpenseService(JsonExpenseRepository(path))
    expenses = second.list_expenses()
    assert [e.id for e in expenses] == ["EXP-0001", "EXP-0003"]
    assert summarise(expenses).total == Decimal("37.00")
    [food] = totals_by_category(expenses)
    assert (food.label, food.count, food.total) == ("Food", 2, Decimal("37.00"))

    out = tmp_path / "out.csv"
    assert export_expenses(out, second.find_expenses(category="FOOD")) == 2
    rows = read_csv(out)
    assert [row["id"] for row in rows] == ["EXP-0001", "EXP-0003"]
    assert rows[0]["amount"] == "12.00"


# --- Ctrl+C (KeyboardInterrupt) never leaves a half-written file ---


def test_interrupt_while_saving_keeps_the_data_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "expenses.json"
    service = ExpenseService(JsonExpenseRepository(path))
    service.add_expense(D(2026, 1, 1), Decimal("5.00"), "Food", "One")
    before = path.read_bytes()

    monkeypatch.setattr("pennytrack.storage.os.fsync", interrupt)
    with pytest.raises(KeyboardInterrupt):
        service.add_expense(D(2026, 1, 2), Decimal("6.00"), "Food", "Two")

    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.json"]


def test_interrupt_during_the_first_save_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = ExpenseService(JsonExpenseRepository(tmp_path / "expenses.json"))
    monkeypatch.setattr("pennytrack.storage.os.fsync", interrupt)
    with pytest.raises(KeyboardInterrupt):
        service.add_expense(D(2026, 1, 2), Decimal("6.00"), "Food", "Two")
    assert list(tmp_path.iterdir()) == []


def test_interrupt_while_exporting_keeps_the_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = ExpenseService(JsonExpenseRepository(tmp_path / "expenses.json"))
    expense = service.add_expense(D(2026, 1, 1), Decimal("5.00"), "Food", "One")
    out = tmp_path / "out.csv"
    out.write_text("old export", encoding="utf-8")

    monkeypatch.setattr("pennytrack.export.os.fsync", interrupt)
    with pytest.raises(KeyboardInterrupt):
        export_expenses(out, [expense], overwrite=True)

    assert out.read_text(encoding="utf-8") == "old export"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "expenses.json",
        "out.csv",
    ]


def test_ctrl_c_in_the_middle_of_adding_saves_nothing(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    service = ExpenseService(JsonExpenseRepository(path))
    output = run_until_interrupt(service, "1", "2026-01-02", "7.5")
    assert output[-1] == "Goodbye."
    assert not path.exists()


def test_ctrl_c_in_the_middle_of_editing_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    service = ExpenseService(JsonExpenseRepository(path))
    service.add_expense(D(2026, 1, 1), Decimal("5.00"), "Food", "One")
    before = path.read_bytes()
    output = run_until_interrupt(service, "5", "EXP-0001", "2026-02-02", "9")
    assert output[-1] == "Goodbye."
    assert path.read_bytes() == before


# --- Bad locations and corrupt data ---


def test_main_refuses_a_data_path_that_is_a_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-file", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "Error:" in captured.err
    assert captured.out == ""


def test_corrupt_data_stops_the_real_program_and_is_left_alone(
    tmp_path: Path,
) -> None:
    path = tmp_path / "expenses.json"
    path.write_text('{"version": 1, "expenses": [', encoding="utf-8")
    result = run_app(path, "9\n")
    assert result.returncode == 1
    assert "Error:" in result.stderr
    assert "Traceback" not in result.stderr
    assert path.read_text(encoding="utf-8") == '{"version": 1, "expenses": ['


# --- The real program, end to end ---


def test_complete_session_through_the_real_program(tmp_path: Path) -> None:
    data = tmp_path / "expenses.json"
    out = tmp_path / "out.csv"
    typed = "".join(
        [
            "1\n2026-01-15\n10\nFood\nGroceries\n",  # add
            "1\n2026-02-10\n3.5\nTransport\nBus\n",  # add
            "5\nEXP-0001\n\n12.00\n\n\n",  # edit the amount only
            "7\n\n\n",  # report, no date range
            f"8\n\n\n{out}\n",  # export everything
            "6\nEXP-0002\nyes\n",  # delete with confirmation
            "9\n",  # quit
        ]
    )
    first = run_app(data, typed)
    assert first.returncode == 0, first.stderr
    assert "Updated EXP-0001." in first.stdout
    assert "Total:    15.50" in first.stdout
    assert "Exported 2 expenses to" in first.stdout
    assert "Deleted EXP-0002." in first.stdout
    assert [row["id"] for row in read_csv(out)] == ["EXP-0001", "EXP-0002"]

    second = run_app(data, "2\n9\n")
    assert second.returncode == 0, second.stderr
    assert "EXP-0001" in second.stdout
    assert "12.00" in second.stdout
    assert "EXP-0002" not in second.stdout


def test_non_ascii_data_does_not_crash_a_limited_console(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    service = ExpenseService(SqliteExpenseRepository(path))
    service.add_expense(D(2026, 1, 1), Decimal("4.50"), "Food", "Caf\u00e9 au lait")
    result = run_app(path, "2\n9\n", encoding="ascii")
    assert result.returncode == 0, result.stderr
    assert "EXP-0001" in result.stdout
    assert "Traceback" not in result.stderr
