import csv
import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.export import (
    COLUMNS,
    DEFAULT_EXPORT_NAME,
    ExportError,
    ExportFileExistsError,
    export_expenses,
    resolve_export_path,
)
from pennytrack.models import Expense
from pennytrack.validation import ValidationError

D = datetime.date
HEADER = "id,date,amount,category,description"


DEFAULT_DATE = D(2026, 1, 1)


def make(
    expense_id: str,
    when: datetime.date = DEFAULT_DATE,
    amount: str = "5.00",
    category: str = "Food",
    text: str = "Sample",
) -> Expense:
    return Expense(expense_id, when, Decimal(amount), category, text)


DATA = [
    make("EXP-0001", D(2026, 1, 15), "10.00", "Food", "Weekly groceries"),
    make("EXP-0002", D(2026, 2, 10), "3.50", "Transport", "Bus ticket"),
    make("EXP-0003", D(2026, 2, 10), "25.00", "Food", "Restaurant dinner"),
    make("EXP-0004", D(2025, 12, 31), "3.50", "Entertainment", "Cinema"),
]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "out.csv"


# --- Format ---


def test_columns_are_stable() -> None:
    assert COLUMNS == ("id", "date", "amount", "category", "description")


def test_file_starts_with_bom_and_the_header_row(out: Path) -> None:
    export_expenses(out, DATA)
    data = out.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    assert data[3:].startswith(HEADER.encode("ascii") + b"\r\n")


def test_every_line_ends_with_crlf(out: Path) -> None:
    export_expenses(out, DATA)
    body = out.read_bytes()
    assert body.count(b"\n") == body.count(b"\r\n") == len(DATA) + 1


def test_rows_hold_the_expected_values(out: Path) -> None:
    export_expenses(out, DATA)
    assert read_rows(out)[0] == {
        "id": "EXP-0004",
        "date": "2025-12-31",
        "amount": "3.50",
        "category": "Entertainment",
        "description": "Cinema",
    }


def test_amounts_keep_two_decimal_places(out: Path) -> None:
    export_expenses(out, [make("EXP-0001", amount="45.9"), make("EXP-0002")])
    assert [row["amount"] for row in read_rows(out)] == ["45.90", "5.00"]


def test_returns_the_number_of_rows_written(out: Path) -> None:
    assert export_expenses(out, DATA) == 4


def test_special_characters_survive_a_round_trip(out: Path) -> None:
    tricky = 'He said "hi", then left\nsecond line'
    export_expenses(out, [make("EXP-0001", category="Caf\u00e9, bar", text=tricky)])
    [row] = read_rows(out)
    assert row["category"] == "Caf\u00e9, bar"
    assert row["description"] == tricky


# --- Ordering ---


def test_rows_are_ordered_by_date_then_id(out: Path) -> None:
    export_expenses(out, DATA)
    assert [row["id"] for row in read_rows(out)] == [
        "EXP-0004",
        "EXP-0001",
        "EXP-0002",
        "EXP-0003",
    ]


def test_output_does_not_depend_on_input_order(tmp_path: Path) -> None:
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    export_expenses(first, DATA)
    export_expenses(second, reversed(DATA))
    assert first.read_bytes() == second.read_bytes()


def test_ties_break_by_id_number_not_text(out: Path) -> None:
    same_day = D(2026, 5, 5)
    export_expenses(out, [make("EXP-10000", same_day), make("EXP-9999", same_day)])
    assert [row["id"] for row in read_rows(out)] == ["EXP-9999", "EXP-10000"]


def test_input_is_not_modified(out: Path) -> None:
    data = list(DATA)
    export_expenses(out, data)
    assert data == DATA


def test_empty_export_writes_only_the_header(out: Path) -> None:
    assert export_expenses(out, []) == 0
    assert out.read_text(encoding="utf-8-sig").splitlines() == [HEADER]


# --- Spreadsheet formula protection ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("=SUM(A1:A9)", "'=SUM(A1:A9)"),
        ("+1", "'+1"),
        ("-2", "'-2"),
        ("@cmd", "'@cmd"),
        ("Food = fun", "Food = fun"),
        ("Normal text", "Normal text"),
    ],
)
def test_text_that_looks_like_a_formula_is_neutralised(
    out: Path, text: str, expected: str
) -> None:
    export_expenses(out, [make("EXP-0001", category=text, text=text)])
    [row] = read_rows(out)
    assert row["description"] == expected
    assert row["category"] == expected


def test_amounts_and_dates_are_never_altered(out: Path) -> None:
    export_expenses(out, [make("EXP-0001", D(2026, 3, 4), "0.01")])
    [row] = read_rows(out)
    assert (row["date"], row["amount"]) == ("2026-03-04", "0.01")


# --- Overwrite and failure behaviour ---


def test_existing_file_is_not_overwritten_by_default(out: Path) -> None:
    out.write_text("precious", encoding="utf-8")
    with pytest.raises(ExportFileExistsError, match="already exists"):
        export_expenses(out, DATA)
    assert out.read_text(encoding="utf-8") == "precious"


def test_overwrite_replaces_the_file(out: Path) -> None:
    out.write_text("old", encoding="utf-8")
    export_expenses(out, DATA, overwrite=True)
    assert len(read_rows(out)) == 4


def test_exporting_to_a_folder_is_rejected(tmp_path: Path) -> None:
    folder = tmp_path / "folder.csv"
    folder.mkdir()
    with pytest.raises(ExportError, match="is a folder"):
        export_expenses(folder, DATA, overwrite=True)


def test_missing_folder_is_rejected_and_not_created(tmp_path: Path) -> None:
    target = tmp_path / "nope" / "out.csv"
    with pytest.raises(ExportError, match="Folder does not exist"):
        export_expenses(target, DATA)
    assert not (tmp_path / "nope").exists()


def test_successful_export_leaves_no_temp_files(tmp_path: Path, out: Path) -> None:
    export_expenses(out, DATA)
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]


def test_failed_write_keeps_original_and_leaves_no_temp_files(
    tmp_path: Path, out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out.write_text("original", encoding="utf-8")

    def broken_replace(*args: object) -> None:
        raise OSError("file is locked")

    monkeypatch.setattr("pennytrack.export.os.replace", broken_replace)
    with pytest.raises(ExportError, match="file is locked"):
        export_expenses(out, DATA, overwrite=True)

    assert out.read_text(encoding="utf-8") == "original"
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]


# --- resolve_export_path ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("out.csv", "out.csv"),
        ("out", "out.csv"),
        ("OUT.CSV", "OUT.CSV"),
        ("  out.csv  ", "out.csv"),
        ('"my file.csv"', "my file.csv"),
        ("sub/out", "sub/out.csv"),
    ],
)
def test_resolve_accepts_and_normalises(raw: str, expected: str) -> None:
    assert resolve_export_path(raw) == Path(expected)


def test_resolve_expands_the_home_folder() -> None:
    assert resolve_export_path("~/x.csv") == Path.home() / "x.csv"


@pytest.mark.parametrize(
    "raw",
    ["", "   ", '""', "notes.txt", "expenses.json", ".", ".."],
)
def test_resolve_rejects_bad_names(raw: str) -> None:
    with pytest.raises(ValidationError):
        resolve_export_path(raw)


def test_default_export_name_is_valid() -> None:
    assert resolve_export_path(DEFAULT_EXPORT_NAME) == Path(DEFAULT_EXPORT_NAME)
