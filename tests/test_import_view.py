"""Tests for what the Import / Export page says about a preview (ADR 0017)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.csv_import import plan_import
from pennytrack.import_backup import BackupResult
from pennytrack.import_service import ImportResult
from pennytrack.models import Expense
from pennytrack.web.import_drafts import ImportDraft
from pennytrack.web.import_view import (
    PREVIEW_NEW_ROWS,
    ImportChoice,
    counted,
    describe_preview,
    duplicate_numbers,
    file_label,
    import_choices,
    import_message,
    same_as_preview,
)

HEADER = "date,amount,category,description\n"
STORED = Expense(
    id="EXP-0001",
    date=date(2026, 12, 3),
    amount=Decimal("12.00"),
    category="Food",
    description="Lunch",
)


def rows(count: int) -> str:
    """Return CSV text with ``count`` different valid rows."""
    lines = [
        f"2026-11-{day % 28 + 1:02d},{day + 1}.00,Food,Item {day}"
        for day in range(count)
    ]
    return HEADER + "\n".join(lines) + "\n"


def imported(*ids: str) -> tuple[Expense, ...]:
    return tuple(
        Expense(
            id=expense_id,
            date=date(2026, 12, 3),
            amount=Decimal("1.00"),
            category="Food",
            description="Item",
        )
        for expense_id in ids
    )


@pytest.mark.parametrize(
    ("count", "text"),
    [(0, "0 expenses"), (1, "1 expense"), (2, "2 expenses"), (1200, "1,200 expenses")],
)
def test_counted_uses_the_right_noun(count: int, text: str) -> None:
    assert counted(count, "expense") == text


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("bank.csv", "bank.csv"),
        ("C:\\fakepath\\bank.csv", "bank.csv"),
        ("folder/bank.csv", "bank.csv"),
        ("   ", "the chosen file"),
    ],
)
def test_file_label_drops_any_folder(name: str, label: str) -> None:
    assert file_label(name) == label


@pytest.mark.parametrize(
    ("new", "duplicates", "choices"),
    [
        (2, 0, [ImportChoice("Import 2 expenses", False)]),
        (1, 0, [ImportChoice("Import 1 expense", False)]),
        (
            112,
            8,
            [
                ImportChoice("Import 112 new expenses", False),
                ImportChoice("Import all 120, including 8 duplicates", True),
            ],
        ),
        (
            1,
            1,
            [
                ImportChoice("Import 1 new expense", False),
                ImportChoice("Import all 2, including 1 duplicate", True),
            ],
        ),
        (0, 3, [ImportChoice("Import 3 duplicates anyway", True)]),
        (0, 0, []),
    ],
)
def test_each_button_names_what_it_imports(
    new: int, duplicates: int, choices: list[ImportChoice]
) -> None:
    assert list(import_choices(new, duplicates)) == choices


def test_preview_counts_and_buttons() -> None:
    text = HEADER + "2026-12-03,12.00,Food,Lunch\n2026-12-04,6.50,Transport,Tram\n"
    preview = describe_preview(plan_import(text, [STORED]), "bank.csv", "code")
    counts = [(count.number, count.words) for count in preview.counts]
    assert counts == [
        ("2", "rows read"),
        ("1", "new"),
        ("1", "duplicate"),
        ("0", "errors"),
    ]
    assert [row.row_number for row in preview.duplicates] == [2]
    assert [row.row_number for row in preview.new_rows] == [3]
    assert preview.new_caption == "New expenses, in file order"
    assert preview.more_new is None
    assert len(preview.choices) == 2
    assert preview.code == "code"


def test_a_file_with_errors_offers_no_buttons() -> None:
    text = HEADER + "2026-12-40,1.00,Food,Bad day\n"
    preview = describe_preview(plan_import(text, []), "bank.csv", None)
    assert [error.row_number for error in preview.errors] == [2]
    assert preview.choices == ()
    assert ("1", "error") in [(count.number, count.words) for count in preview.counts]


def test_only_the_first_new_rows_are_listed() -> None:
    preview = describe_preview(plan_import(rows(53), []), "bank.csv", "code")
    assert len(preview.new_rows) == PREVIEW_NEW_ROWS == 50
    assert preview.new_caption == "The first 50 of 53 new expenses, in file order"
    assert preview.more_new == "3 more new expenses are not listed here."
    one_more = describe_preview(plan_import(rows(51), []), "bank.csv", "code")
    assert one_more.more_new == "1 more new expense is not listed here."


def test_a_plan_matches_the_preview_only_with_the_same_duplicates() -> None:
    text = HEADER + "2026-12-03,12.00,Food,Lunch\n2026-12-04,6.50,Transport,Tram\n"
    before = plan_import(text, [])
    draft = ImportDraft(
        text, "bank.csv", len(before.new_rows), duplicate_numbers(before)
    )
    assert same_as_preview(draft, before)
    after = plan_import(text, [STORED])
    assert duplicate_numbers(after) == (2,)
    assert not same_as_preview(draft, after)


@pytest.mark.parametrize(
    ("ids", "duplicates", "included", "message"),
    [
        (
            ("EXP-0001", "EXP-0002"),
            0,
            False,
            "Imported 2 expenses (EXP-0001 to EXP-0002).",
        ),
        (("EXP-0007",), 0, False, "Imported 1 expense (EXP-0007)."),
        (
            ("EXP-0002",),
            1,
            False,
            "Imported 1 expense (EXP-0002). 1 duplicate was skipped.",
        ),
        (
            ("EXP-0002", "EXP-0003"),
            2,
            False,
            "Imported 2 expenses (EXP-0002 to EXP-0003). 2 duplicates were skipped.",
        ),
        (
            ("EXP-0002", "EXP-0003"),
            1,
            True,
            "Imported 2 expenses (EXP-0002 to EXP-0003), including 1 duplicate.",
        ),
    ],
)
def test_import_message(
    ids: tuple[str, ...], duplicates: int, included: bool, message: str
) -> None:
    result = ImportResult(imported(*ids), None)
    assert import_message(result, duplicates, included) == message


def test_import_message_names_the_backup_file() -> None:
    backup = BackupResult(Path("/data/pennytrack.db.pre-import-0003.bak"), ())
    result = ImportResult(imported("EXP-0001"), backup)
    assert import_message(result, 0, False) == (
        "Imported 1 expense (EXP-0001). Your database was backed up first as "
        "pennytrack.db.pre-import-0003.bak."
    )
