"""Tests for CSV import: planning, formatting, applying and the CLI command."""

import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import InMemoryRepository

from pennytrack import csv_import
from pennytrack.cli import main
from pennytrack.csv_import import (
    CsvImportError,
    ImportPlan,
    apply_import,
    decode_import_bytes,
    format_plan,
    plan_import,
    read_import_file,
)
from pennytrack.export import export_expenses
from pennytrack.models import Expense, NewExpense
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository

HEADER = "date,amount,category,description\n"
GOOD_BODY = "2026-12-01,12.10,Food,Lunch\n2026-12-02,5,Transport,Bus\n"


def stored(expense_id: str = "EXP-0007", description: str = "Lunch") -> Expense:
    return Expense(
        id=expense_id,
        date=datetime.date(2026, 12, 1),
        amount=Decimal("12.10"),
        category="Food",
        description=description,
    )


def draft(description: str = "Existing") -> NewExpense:
    return NewExpense(
        date=datetime.date(2026, 11, 1),
        amount=Decimal("1.00"),
        category="Food",
        description=description,
    )


def plan_of(body: str, existing: list[Expense] | None = None) -> ImportPlan:
    return plan_import(HEADER + body, existing or [])


def write_csv(folder: Path, body: str, name: str = "expenses.csv") -> Path:
    path = folder / name
    path.write_text(HEADER + body, encoding="utf-8", newline="")
    return path


# --- Planning: valid files ---


def test_valid_rows_become_new_expenses() -> None:
    plan = plan_of(GOOD_BODY)
    assert plan.errors == ()
    assert [row.row_number for row in plan.rows] == [2, 3]
    assert plan.rows[0].expense == NewExpense(
        date=datetime.date(2026, 12, 1),
        amount=Decimal("12.10"),
        category="Food",
        description="Lunch",
    )
    assert str(plan.rows[1].expense.amount) == "5.00"
    assert plan.duplicate_rows == ()
    assert plan.row_count == 2


def test_columns_may_be_in_any_order_with_any_case_and_an_id_column() -> None:
    header = " Description ,ID,AMOUNT,Date,category\n"
    text = header + "Lunch,EXP-0099,12.10,2026-12-01,Food\n"
    expense = plan_import(text, []).rows[0].expense
    assert expense.description == "Lunch"
    assert str(expense.amount) == "12.10"
    assert expense.date == datetime.date(2026, 12, 1)
    assert expense.category == "Food"


def test_a_header_only_file_is_a_valid_empty_plan() -> None:
    plan = plan_import(HEADER, [])
    assert plan.rows == ()
    assert plan.errors == ()
    assert plan.row_count == 0


def test_a_byte_order_mark_is_accepted() -> None:
    plan = plan_import("\ufeff" + HEADER + GOOD_BODY, [])
    assert len(plan.rows) == 2


# --- Planning: whole-file problems ---


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "empty"),
        ("date,amount,category\n", "Missing column.*description"),
        ("date,amount,category,description,notes\n", "Unexpected column.*notes"),
        ("date,date,amount,category,description\n", "more than once"),
    ],
)
def test_bad_headers_are_refused(text: str, message: str) -> None:
    with pytest.raises(CsvImportError, match=message):
        plan_import(text, [])


def test_malformed_quoting_is_refused() -> None:
    with pytest.raises(CsvImportError, match="not valid CSV"):
        plan_import(HEADER + '2026-12-01,5.00,"Food"x,Lunch\n', [])


# --- Planning: row errors ---


def test_row_errors_are_numbered_from_the_header_as_row_one() -> None:
    plan = plan_of("2026-12-01,12.10,Food,Lunch\n2026-12-0x,5,Food,Tea\n")
    assert len(plan.rows) == 1
    assert [error.row_number for error in plan.errors] == [3]
    assert "YYYY-MM-DD" in plan.errors[0].message


def test_blank_lines_are_skipped_but_still_counted_in_row_numbers() -> None:
    plan = plan_of("2026-12-01,10.00,Food,A\n\n2026-12-0x,1,Food,B\n")
    assert [row.row_number for row in plan.rows] == [2]
    assert [error.row_number for error in plan.errors] == [4]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("2026-12-01,1.005,Food,Tea", "more than 2 decimal places"),
        ("2026-12-01,0,Food,Tea", "greater than zero"),
        ("2026-12-01,-3,Food,Tea", "greater than zero"),
        ("2026-12-01,abc,Food,Tea", "Invalid amount"),
        ("2026-02-30,5,Food,Tea", "Not a real calendar date"),
        ("2026-12-01,5,,Tea", "Category cannot be empty"),
        ("2026-12-01,5,Food,   ", "Description cannot be empty"),
        ("2026-12-01,5,Food", "Expected 4 columns but found 3"),
        ("2026-12-01,5,Food,Tea,extra", "Expected 4 columns but found 5"),
    ],
)
def test_each_kind_of_bad_row_is_reported(row: str, message: str) -> None:
    plan = plan_of(row + "\n")
    assert plan.rows == ()
    assert len(plan.errors) == 1
    assert message in plan.errors[0].message


def test_every_problem_in_a_row_is_reported() -> None:
    plan = plan_of("bad,0,,\n")
    message = plan.errors[0].message
    for part in ("Date must be", "greater than zero", "Category cannot", "Description"):
        assert part in message


def test_any_error_blocks_the_whole_import() -> None:
    plan = plan_of("2026-12-01,12.10,Food,Lunch\nbad,5,Food,Tea\n")
    assert len(plan.rows) == 1
    with pytest.raises(CsvImportError, match="nothing can be imported"):
        plan.to_import(include_duplicates=False)


# --- Planning: duplicates ---


def test_a_row_matching_a_stored_expense_is_a_duplicate() -> None:
    plan = plan_of("2026-12-01,12.1,  food ,LUNCH  \n", [stored()])
    assert plan.new_rows == ()
    assert plan.duplicate_rows[0].duplicate_of == "already stored as EXP-0007"


def test_spaces_inside_text_do_not_hide_a_duplicate() -> None:
    plan = plan_of(
        "2026-12-01,12.10,Food,Lunch   out\n", [stored(description="lunch out")]
    )
    assert len(plan.duplicate_rows) == 1


def test_a_repeated_row_inside_the_file_is_a_duplicate_of_the_first() -> None:
    plan = plan_of("2026-12-01,5.00,Food,Tea\n2026-12-01,5,food,TEA\n")
    assert plan.rows[0].duplicate_of is None
    assert plan.rows[1].duplicate_of == "same as row 2"


@pytest.mark.parametrize(
    "row",
    [
        "2026-12-02,12.10,Food,Lunch",
        "2026-12-01,12.11,Food,Lunch",
        "2026-12-01,12.10,Transport,Lunch",
        "2026-12-01,12.10,Food,Dinner",
    ],
)
def test_a_difference_in_any_field_is_not_a_duplicate(row: str) -> None:
    plan = plan_of(row + "\n", [stored()])
    assert plan.duplicate_rows == ()


def test_duplicates_are_skipped_unless_asked_for_and_order_is_kept() -> None:
    plan = plan_of(
        "2026-12-01,5.00,Food,A\n2026-12-01,5.00,Food,a\n2026-12-03,6.00,Food,C\n"
    )
    skipped = plan.to_import(include_duplicates=False)
    everything = plan.to_import(include_duplicates=True)
    assert [e.description for e in skipped] == ["A", "C"]
    assert [e.description for e in everything] == ["A", "a", "C"]


# --- Spreadsheet apostrophe ---


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("'=SUM(A1)", "=SUM(A1)"),
        ("'+1 coupon", "+1 coupon"),
        ("'-20% off", "-20% off"),
        ("'@home", "@home"),
        ("'hello", "'hello"),
        ("'", "'"),
    ],
)
def test_the_export_apostrophe_is_removed_only_before_a_trigger(
    cell: str, expected: str
) -> None:
    plan = plan_of(f"2026-12-01,5.00,Food,{cell}\n")
    assert plan.rows[0].expense.description == expected


def test_an_exported_file_imports_back_unchanged(tmp_path: Path) -> None:
    originals = [
        Expense(
            "EXP-0001", datetime.date(2026, 12, 1), Decimal("12.10"), "=cmd", "-20% off"
        ),
        Expense(
            "EXP-0002",
            datetime.date(2026, 12, 2),
            Decimal("5.00"),
            "Food",
            'Café, "quoted" lunch',
        ),
        Expense(
            "EXP-0003", datetime.date(2026, 12, 3), Decimal("7.25"), "@work", "+1 extra"
        ),
    ]
    path = tmp_path / "out.csv"
    export_expenses(path, originals)
    plan = plan_import(read_import_file(path), [])
    assert plan.errors == ()
    assert [row.expense for row in plan.rows] == [
        NewExpense(e.date, e.amount, e.category, e.description) for e in originals
    ]


# --- Reading files ---


def test_invalid_utf8_is_refused() -> None:
    with pytest.raises(CsvImportError, match="UTF-8"):
        decode_import_bytes(b"\xff\xfe\x00bad")


def test_nul_characters_are_refused() -> None:
    with pytest.raises(CsvImportError, match="NUL"):
        decode_import_bytes(b"date\x00,amount")


def test_a_byte_order_mark_is_removed_when_decoding() -> None:
    assert decode_import_bytes(b"\xef\xbb\xbfdate") == "date"


def test_the_size_limit_is_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(csv_import, "MAX_IMPORT_BYTES", 10)
    ok = tmp_path / "ok.csv"
    ok.write_bytes(b"a" * 10)
    assert read_import_file(ok) == "a" * 10
    big = tmp_path / "big.csv"
    big.write_bytes(b"a" * 11)
    with pytest.raises(CsvImportError, match="larger than the import limit"):
        read_import_file(big)


def test_a_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(CsvImportError, match="File not found"):
        read_import_file(tmp_path / "nope.csv")


def test_a_folder_is_reported(tmp_path: Path) -> None:
    with pytest.raises(CsvImportError, match="folder"):
        read_import_file(tmp_path)


# --- Formatting ---


def test_format_plan_lists_counts_errors_and_duplicates() -> None:
    plan = plan_of("2026-12-01,12.10,Food,Lunch\nbad,5,Food,Tea\n", [stored()])
    text = format_plan(plan, include_duplicates=False)
    assert "Rows read: 2" in text
    assert "Duplicates: 1 (skipped)" in text
    assert "Errors: 1" in text
    assert "Row 3: Date must be in YYYY-MM-DD format" in text
    assert "Row 2: already stored as EXP-0007: 2026-12-01 12.10 Food Lunch" in text
    assert "Total to import" not in text


def test_format_plan_shows_the_total_to_import() -> None:
    plan = plan_of("2026-12-01,12.10,Food,Lunch\n", [stored()])
    text = format_plan(plan, include_duplicates=True)
    assert "Duplicates: 1 (will be imported)" in text
    assert "Total to import: 12.10" in text


def test_format_plan_limits_long_lists() -> None:
    plan = plan_of("bad,1,Food,X\n" * 60)
    text = format_plan(plan, include_duplicates=False)
    assert "Errors: 60" in text
    assert "... and 10 more." in text


# --- Applying ---


def test_apply_import_stores_the_rows_with_new_ids() -> None:
    repository = InMemoryRepository()
    repository.add(draft())
    saved = apply_import(repository, plan_of(GOOD_BODY))
    assert [e.id for e in saved] == ["EXP-0002", "EXP-0003"]
    assert repository.list_all()[1:] == saved


def test_apply_import_skips_duplicates_by_default() -> None:
    repository = InMemoryRepository()
    plan = plan_of("2026-12-01,5.00,Food,A\n2026-12-01,5.00,Food,A\n")
    assert len(apply_import(repository, plan)) == 1
    assert len(apply_import(InMemoryRepository(), plan, include_duplicates=True)) == 2


def test_apply_import_with_errors_saves_nothing() -> None:
    repository = InMemoryRepository()
    plan = plan_of("2026-12-01,12.10,Food,Lunch\nbad,5,Food,Tea\n")
    with pytest.raises(CsvImportError):
        apply_import(repository, plan)
    assert repository.list_all() == []


def test_apply_import_saves_nothing_when_the_write_fails() -> None:
    repository = InMemoryRepository()
    repository.fail_on_save = True
    with pytest.raises(StorageError):
        apply_import(repository, plan_of(GOOD_BODY))
    assert repository.list_all() == []


# --- The import-csv command ---


def test_preview_shows_the_plan_and_creates_no_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_file = write_csv(tmp_path, GOOD_BODY)
    db_file = tmp_path / "pennytrack.db"
    assert main(["import-csv", str(csv_file), "--db-file", str(db_file)]) == 0
    out = capsys.readouterr().out
    assert "Rows read: 2" in out
    assert "Nothing was saved" in out
    assert not db_file.exists()


def test_apply_saves_the_rows_and_needs_no_backup_for_a_new_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_file = write_csv(tmp_path, GOOD_BODY)
    db_file = tmp_path / "pennytrack.db"
    args = ["import-csv", str(csv_file), "--db-file", str(db_file), "--apply"]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "Imported 2 expenses (EXP-0001 to EXP-0002)." in out
    assert "No backup was needed" in out
    descriptions = [e.description for e in SqliteExpenseRepository(db_file).list_all()]
    assert descriptions == ["Lunch", "Bus"]
    assert list(tmp_path.glob("*.bak")) == []


def test_importing_the_same_file_again_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_file = write_csv(tmp_path, GOOD_BODY)
    db_file = tmp_path / "pennytrack.db"
    args = ["import-csv", str(csv_file), "--db-file", str(db_file), "--apply"]
    assert main(args) == 0
    capsys.readouterr()
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "Duplicates: 2 (skipped)" in out
    assert "Nothing to import." in out
    assert len(SqliteExpenseRepository(db_file).list_all()) == 2
    assert list(tmp_path.glob("*.bak")) == []


def test_include_duplicates_imports_them_and_makes_a_backup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_file = write_csv(tmp_path, GOOD_BODY)
    db_file = tmp_path / "pennytrack.db"
    base = ["import-csv", str(csv_file), "--db-file", str(db_file), "--apply"]
    assert main(base) == 0
    capsys.readouterr()
    assert main([*base, "--include-duplicates"]) == 0
    out = capsys.readouterr().out
    assert "Imported 2 expenses (EXP-0003 to EXP-0004)." in out
    assert "Backup of your database before the import" in out
    assert len(SqliteExpenseRepository(db_file).list_all()) == 4
    assert [p.name for p in tmp_path.glob("*.bak")] == [
        "pennytrack.db.pre-import-0001.bak"
    ]


def test_a_bad_row_blocks_the_import_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_file = tmp_path / "pennytrack.db"
    repository = SqliteExpenseRepository(db_file)
    repository.add(draft())
    before = repository.list_all()
    csv_file = write_csv(tmp_path, "2026-12-01,12.10,Food,Lunch\nbad,5,Food,Tea\n")
    args = ["import-csv", str(csv_file), "--db-file", str(db_file), "--apply"]
    assert main(args) == 1
    assert "Row 3:" in capsys.readouterr().out
    assert repository.list_all() == before
    assert list(tmp_path.glob("*.bak")) == []


def test_a_missing_csv_file_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_file = tmp_path / "pennytrack.db"
    args = ["import-csv", str(tmp_path / "nope.csv"), "--db-file", str(db_file)]
    assert main(args) == 1
    assert "Error: File not found" in capsys.readouterr().err
    assert not db_file.exists()
