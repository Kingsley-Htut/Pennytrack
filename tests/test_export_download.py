"""Tests for the CSV export as bytes, used for downloads (FR-10)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from pennytrack.export import csv_bytes, export_expenses
from pennytrack.models import Expense

EXPENSES = [
    Expense("EXP-0002", date(2026, 12, 5), Decimal("30.00"), "Transport", "Bus"),
    Expense("EXP-0001", date(2026, 12, 1), Decimal("4.50"), "Food", "=SUM(A1)"),
]


def test_csv_bytes_match_the_file_export(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    export_expenses(target, EXPENSES)
    assert csv_bytes(EXPENSES) == target.read_bytes()


def test_csv_bytes_start_with_a_bom_and_use_crlf() -> None:
    header = b"\xef\xbb\xbfid,date,amount,category,description\r\n"
    assert csv_bytes(EXPENSES).startswith(header)


def test_csv_bytes_are_ordered_and_formula_safe() -> None:
    lines = csv_bytes(EXPENSES).split(b"\r\n")
    assert lines[1] == b"EXP-0001,2026-12-01,4.50,Food,'=SUM(A1)"
    assert lines[2] == b"EXP-0002,2026-12-05,30.00,Transport,Bus"
