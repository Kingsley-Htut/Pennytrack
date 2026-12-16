import datetime
import io
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import pennytrack
from pennytrack.cli import (
    Cli,
    format_expense_detail,
    format_expenses,
    format_group_totals,
    format_summary,
    main,
    make_output_safe,
)
from pennytrack.models import Expense
from pennytrack.reporting import GroupTotal, summarise
from pennytrack.services import DEFAULT_CATEGORIES, ExpenseService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.storage import JsonExpenseRepository

# Categories are listed alphabetically, so Food's menu number is computed
# rather than hard-coded.
FOOD = str(sorted(DEFAULT_CATEGORIES, key=str.casefold).index("Food") + 1)


class Script:
    """Feeds scripted answers to the CLI and records what it prints."""

    def __init__(self, *answers: str) -> None:
        self._answers = list(answers)
        self.lines: list[str] = []
        self.prompts: list[str] = []

    def read(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self._answers:
            raise EOFError  # ends the session, so a test can never hang
        return self._answers.pop(0)

    def write(self, text: str = "") -> None:
        self.lines.append(text)

    @property
    def output(self) -> str:
        return "\n".join(self.lines)


@pytest.fixture
def data_path(tmp_path: Path) -> Path:
    return tmp_path / "expenses.json"


@pytest.fixture
def service(data_path: Path) -> ExpenseService:
    return ExpenseService(JsonExpenseRepository(data_path))


def run_cli(
    service: ExpenseService,
    *answers: str,
    today: datetime.date = datetime.date(2026, 6, 15),
) -> Script:
    script = Script(*answers)
    Cli(
        service,
        input_fn=script.read,
        output_fn=script.write,
        today=lambda: today,
    ).run()
    return script


def add_sample(service: ExpenseService, description: str = "Weekly groceries") -> None:
    service.add_expense(
        datetime.date(2026, 12, 10), Decimal("45.90"), "Food", description
    )


# --- Formatting ---


def make_expense(expense_id: str, amount: str, category: str, text: str) -> Expense:
    return Expense(
        expense_id, datetime.date(2026, 12, 10), Decimal(amount), category, text
    )


def test_format_expenses_builds_an_aligned_table() -> None:
    table = format_expenses(
        [
            make_expense("EXP-0001", "45.90", "Food", "Weekly groceries"),
            make_expense("EXP-0002", "3.50", "Transport", "Bus"),
        ]
    )
    lines = table.splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("ID")
    assert set(lines[1]) <= {"-", " "}
    # Amounts are right-aligned: both numbers end in the same column.
    assert lines[2].index("45.90") + len("45.90") == lines[3].index("3.50") + len(
        "3.50"
    )
    assert all(line == line.rstrip() for line in lines)


def test_format_expense_detail_shows_every_field() -> None:
    detail = format_expense_detail(
        make_expense("EXP-0001", "45.9", "Food", "Weekly groceries")
    )
    assert "EXP-0001" in detail
    assert "2026-12-10" in detail
    assert "45.90" in detail
    assert "Food" in detail
    assert "Weekly groceries" in detail


# --- Menu and exiting ---


@pytest.mark.parametrize("answer", ["9", "q", "Q", " 9 "])
def test_quit_options_exit_cleanly(service: ExpenseService, answer: str) -> None:
    script = run_cli(service, answer)
    assert script.lines[-1] == "Goodbye."


def test_end_of_input_exits_cleanly(service: ExpenseService) -> None:
    assert run_cli(service).lines[-1] == "Goodbye."


def test_ctrl_c_exits_cleanly(service: ExpenseService) -> None:
    def interrupt(prompt: str) -> str:
        raise KeyboardInterrupt

    output: list[str] = []
    Cli(service, input_fn=interrupt, output_fn=output.append).run()
    assert output[-1] == "Goodbye."


def test_unknown_options_are_reported_and_menu_continues(
    service: ExpenseService,
) -> None:
    script = run_cli(service, "99", "", "banana", "9")
    assert script.output.count("Unknown option") == 3
    assert script.lines[-1] == "Goodbye."


# --- Add flow ---


def test_add_expense_saves_and_confirms(service: ExpenseService) -> None:
    script = run_cli(service, "1", "2026-12-10", "45.9", FOOD, "Weekly groceries", "9")
    assert "Added EXP-0001." in script.output
    [expense] = service.list_expenses()
    assert expense.date == datetime.date(2026, 12, 10)
    assert expense.amount == Decimal("45.90")
    assert expense.category == "Food"
    assert expense.description == "Weekly groceries"


def test_add_lists_the_available_categories(service: ExpenseService) -> None:
    script = run_cli(service, "1", "2026-12-10", "5", FOOD, "Lunch", "9")
    for name in DEFAULT_CATEGORIES:
        assert name in script.output


def test_blank_date_means_today(service: ExpenseService) -> None:
    run_cli(service, "1", "", "5", FOOD, "Lunch", "9", today=datetime.date(2026, 1, 2))
    assert service.list_expenses()[0].date == datetime.date(2026, 1, 2)


def test_invalid_answers_reprompt_only_that_field(service: ExpenseService) -> None:
    script = run_cli(
        service,
        "1",
        "31/12/2026",  # bad date
        "2026-12-31",
        "abc",  # bad amounts
        "-5",
        "0",
        "1.005",
        "12.50",
        "99",  # bad category numbers
        "0",
        "Food",
        "",  # blank descriptions
        "   ",
        "Lunch",
        "9",
    )
    assert script.output.count("Invalid input") == 9
    [expense] = service.list_expenses()
    assert expense.date == datetime.date(2026, 12, 31)
    assert expense.amount == Decimal("12.50")
    assert expense.category == "Food"
    assert expense.description == "Lunch"


def test_nothing_is_saved_if_input_ends_mid_form(
    service: ExpenseService, data_path: Path
) -> None:
    script = run_cli(service, "1", "2026-12-10", "5")
    assert script.lines[-1] == "Goodbye."
    assert service.list_expenses() == []
    assert not data_path.exists()


def test_new_category_names_are_accepted(service: ExpenseService) -> None:
    run_cli(service, "1", "2026-12-10", "5", "Pets", "Dog food", "9")
    assert service.list_expenses()[0].category == "Pets"
    assert "Pets" in service.list_categories()


def test_typed_category_matches_existing_ignoring_case(
    service: ExpenseService,
) -> None:
    run_cli(
        service,
        "1", "2026-12-10", "5", "Pets", "Dog food",
        "1", "2026-12-11", "6", "pets", "Cat food",
        "1", "2026-12-12", "9", "food", "Lunch",
        "9",
    )  # fmt: skip
    categories = [e.category for e in service.list_expenses()]
    assert categories == ["Pets", "Pets", "Food"]


def test_added_expenses_get_sequential_ids(service: ExpenseService) -> None:
    run_cli(
        service,
        "1", "2026-12-10", "5", FOOD, "One",
        "1", "2026-12-11", "6", FOOD, "Two",
        "9",
    )  # fmt: skip
    assert [e.id for e in service.list_expenses()] == ["EXP-0001", "EXP-0002"]


# --- View flows ---


def test_view_all_when_empty(service: ExpenseService) -> None:
    script = run_cli(service, "2", "9")
    assert "No expenses recorded yet." in script.output


def test_view_all_shows_table_and_count(service: ExpenseService) -> None:
    add_sample(service)
    add_sample(service, "Coffee")
    script = run_cli(service, "2", "9")
    assert "EXP-0001" in script.output
    assert "Coffee" in script.output
    assert "2 expenses." in script.output


def test_view_all_uses_singular_for_one_expense(service: ExpenseService) -> None:
    add_sample(service)
    assert "1 expense." in run_cli(service, "2", "9").output


def test_view_one_shows_details(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(service, "3", "EXP-0001", "9")
    assert "Description: Weekly groceries" in script.output
    assert "Amount:      45.90" in script.output


def test_view_one_accepts_lowercase_ids(service: ExpenseService) -> None:
    add_sample(service)
    assert "Weekly groceries" in run_cli(service, "3", " exp-0001 ", "9").output


def test_view_unknown_id_reports_error_and_continues(
    service: ExpenseService,
) -> None:
    script = run_cli(service, "3", "EXP-0099", "9")
    assert "Error: No expense with ID EXP-0099." in script.output
    assert script.output.count("Menu") == 2


@pytest.mark.parametrize("bad_id", ["banana", "", "EXP-1"])
def test_view_malformed_id_reports_error(service: ExpenseService, bad_id: str) -> None:
    script = run_cli(service, "3", bad_id, "9")
    assert "Error: ID must look like EXP-0001" in script.output
    assert script.lines[-1] == "Goodbye."


# --- Storage problems ---


def test_corrupt_file_during_session_is_reported_not_modified(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "2", "9")
    assert "Error:" in script.output
    assert "not valid JSON" in script.output
    assert script.lines[-1] == "Goodbye."
    assert data_path.read_text(encoding="utf-8") == "{ broken"


def test_add_fails_before_prompting_when_storage_is_corrupt(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "1", "9")
    assert "Error:" in script.output
    assert "Invalid input" not in script.output  # "9" was read as a menu choice
    assert data_path.read_text(encoding="utf-8") == "{ broken"


# --- main() and the entry point ---


def test_main_reports_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert pennytrack.__version__ in capsys.readouterr().out


def test_main_refuses_to_start_with_a_corrupt_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "broken.db"
    damaged = b"SQLite format 3\x00" + b"broken" * 100
    path.write_bytes(damaged)
    assert main(["--data-file", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Error:")
    assert captured.out == ""
    assert path.read_bytes() == damaged


def run_app(data_path: Path, typed: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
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


def test_python_dash_m_runs_end_to_end_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    first = run_app(path, "1\n2026-12-10\n45.9\nFood\nGroceries\n9\n")
    assert first.returncode == 0
    assert "Added EXP-0001." in first.stdout
    assert "Database:" in first.stdout

    second = run_app(path, "2\n9\n")
    assert second.returncode == 0
    assert "EXP-0001" in second.stdout
    assert "45.90" in second.stdout
    assert "Groceries" in second.stdout


def test_make_output_safe_replaces_unencodable_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", newline="\n")
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(UnicodeEncodeError):
        print("caf\u00e9 \u65e5\u672c")  # the crash this guards against

    make_output_safe()
    print("caf\u00e9 \u65e5\u672c")
    stream.flush()
    assert raw.getvalue() == b"caf\xe9 ??\n"


def test_unencodable_text_does_not_crash_a_limited_console(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    repository = SqliteExpenseRepository(path)
    add_sample(ExpenseService(repository), "caf\u00e9 \u65e5\u672c")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252:strict"}
    result = subprocess.run(
        [sys.executable, "-m", "pennytrack", "--data-file", str(path)],
        input="2\n9\n",
        capture_output=True,
        text=True,
        encoding="cp1252",
        env=env,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    assert "caf\xe9 ??" in result.stdout
    assert repository.list_all()[0].description == "caf\u00e9 \u65e5\u672c"


# --- Menu additions ---

TRANSPORT = str(sorted(DEFAULT_CATEGORIES, key=str.casefold).index("Transport") + 1)


def test_menu_lists_the_new_options(service: ExpenseService) -> None:
    output = run_cli(service, "9").output
    assert "Search, filter and sort" in output
    assert "Edit expense" in output
    assert "Delete expense" in output


# --- Edit flow ---


def test_edit_changes_only_the_fields_given(service: ExpenseService) -> None:
    add_sample(service)
    original = service.list_expenses()[0]
    script = run_cli(service, "5", "exp-0001", "", "60", "", "", "9")
    assert "Updated EXP-0001." in script.output
    [edited] = service.list_expenses()
    assert edited.amount == Decimal("60.00")
    assert edited.date == original.date
    assert edited.category == original.category
    assert edited.description == original.description


def test_edit_can_change_every_field(service: ExpenseService) -> None:
    add_sample(service)
    run_cli(service, "5", "EXP-0001", "2026-01-02", "12.5", "Pets", "Dog food", "9")
    [edited] = service.list_expenses()
    assert edited.date == datetime.date(2026, 1, 2)
    assert edited.amount == Decimal("12.50")
    assert edited.category == "Pets"
    assert edited.description == "Dog food"


def test_edit_shows_the_current_values(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(service, "5", "EXP-0001", "", "", "", "", "9")
    assert "Weekly groceries" in script.output


def test_edit_with_no_changes_saves_nothing(service: ExpenseService) -> None:
    add_sample(service)
    original = service.list_expenses()
    script = run_cli(service, "5", "EXP-0001", "", "", "", "", "9")
    assert "No changes made." in script.output
    assert service.list_expenses() == original


@pytest.mark.parametrize("answer", [TRANSPORT, "transport"])
def test_edit_category_by_number_or_name(service: ExpenseService, answer: str) -> None:
    add_sample(service)
    run_cli(service, "5", "EXP-0001", "", "", answer, "", "9")
    assert service.list_expenses()[0].category == "Transport"


def test_edit_reprompts_only_the_invalid_field(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(
        service,
        "5", "EXP-0001",
        "bad", "2026-03-04",  # date
        "abc", "0", "7.25",  # amount
        "", "",  # category and description kept
        "9",
    )  # fmt: skip
    assert script.output.count("Invalid input") == 3
    [edited] = service.list_expenses()
    assert edited.date == datetime.date(2026, 3, 4)
    assert edited.amount == Decimal("7.25")
    assert edited.category == "Food"
    assert edited.description == "Weekly groceries"


def test_edit_unknown_id_reports_error_and_continues(
    service: ExpenseService,
) -> None:
    script = run_cli(service, "5", "EXP-0099", "9")
    assert "Error: No expense with ID EXP-0099." in script.output
    assert script.lines[-1] == "Goodbye."


def test_edit_abandoned_mid_form_saves_nothing(service: ExpenseService) -> None:
    add_sample(service)
    original = service.list_expenses()
    script = run_cli(service, "5", "EXP-0001", "2026-01-02")  # input then ends
    assert script.lines[-1] == "Goodbye."
    assert service.list_expenses() == original


# --- Delete flow ---


@pytest.mark.parametrize("answer", ["yes", "y", " YES ", "Yes"])
def test_delete_with_confirmation_removes_the_expense(
    service: ExpenseService, answer: str
) -> None:
    add_sample(service)
    script = run_cli(service, "6", "EXP-0001", answer, "9")
    assert "Deleted EXP-0001." in script.output
    assert service.list_expenses() == []


@pytest.mark.parametrize("answer", ["", "no", "n", "yes please", "maybe"])
def test_delete_without_clear_confirmation_cancels(
    service: ExpenseService, answer: str
) -> None:
    add_sample(service)
    script = run_cli(service, "6", "EXP-0001", answer, "9")
    assert "Cancelled. Nothing was deleted." in script.output
    assert len(service.list_expenses()) == 1


def test_delete_shows_the_expense_before_asking(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(service, "6", "EXP-0001", "no", "9")
    assert "Weekly groceries" in script.output


def test_delete_removes_only_the_chosen_expense(service: ExpenseService) -> None:
    add_sample(service, "First")
    add_sample(service, "Second")
    run_cli(service, "6", "EXP-0002", "yes", "9")
    assert [e.description for e in service.list_expenses()] == ["First"]


def test_delete_unknown_id_reports_error(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(service, "6", "EXP-0099", "9")
    assert "Error: No expense with ID EXP-0099." in script.output
    assert len(service.list_expenses()) == 1


def test_delete_is_not_applied_if_input_ends_at_confirmation(
    service: ExpenseService,
) -> None:
    add_sample(service)
    run_cli(service, "6", "EXP-0001")  # input then ends
    assert len(service.list_expenses()) == 1


# --- Search, filter and sort flow ---


def seed_for_find(service: ExpenseService) -> None:
    rows = [
        (datetime.date(2026, 1, 15), "10.00", "Food", "Weekly groceries"),
        (datetime.date(2026, 2, 10), "3.50", "Transport", "Bus ticket"),
        (datetime.date(2026, 2, 10), "25.00", "Food", "Restaurant dinner"),
        (datetime.date(2026, 3, 1), "100.00", "Housing", "Rent contribution"),
    ]
    for when, amount, category, text in rows:
        service.add_expense(when, Decimal(amount), category, text)


def find_answers(
    text: str = "",
    start: str = "",
    end: str = "",
    category: str = "",
    low: str = "",
    high: str = "",
    sort_by: str = "",
    order: str = "",
) -> list[str]:
    return ["4", text, start, end, category, low, high, sort_by, order, "9"]


def test_find_with_no_criteria_lists_everything_by_date(
    service: ExpenseService,
) -> None:
    seed_for_find(service)
    output = run_cli(service, *find_answers()).output
    assert "4 matching expenses." in output
    positions = [output.index(f"EXP-000{n}") for n in (1, 2, 3, 4)]
    assert positions == sorted(positions)


def test_find_by_text(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, *find_answers(text="food")).output
    assert "2 matching expenses." in output
    assert "Bus ticket" not in output


def test_find_by_date_range(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(
        service, *find_answers(start="2026-02-01", end="2026-02-28")
    ).output
    assert "2 matching expenses." in output
    assert "Rent contribution" not in output


def test_find_by_category_ignoring_case(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, *find_answers(category="food")).output
    assert "2 matching expenses." in output


def test_find_by_amount_range(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, *find_answers(low="10", high="30")).output
    assert "2 matching expenses." in output
    assert "Weekly groceries" in output
    assert "Restaurant dinner" in output


def test_find_sorted_by_amount_descending(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, *find_answers(sort_by="Amount", order=" DESC ")).output
    positions = [output.index(f"EXP-000{n}") for n in (4, 3, 1, 2)]
    assert positions == sorted(positions)


def test_find_reports_when_nothing_matches(service: ExpenseService) -> None:
    seed_for_find(service)
    assert "No matching expenses." in run_cli(service, *find_answers(text="zzz")).output


def test_find_uses_singular_for_one_match(service: ExpenseService) -> None:
    seed_for_find(service)
    assert "1 matching expense." in run_cli(service, *find_answers(text="rent")).output


def test_find_reprompts_only_the_invalid_field(service: ExpenseService) -> None:
    seed_for_find(service)
    script = run_cli(
        service,
        "4",
        "",  # text
        "yesterday", "2026-02-01",  # from
        "2026-01-01", "2026-02-28",  # to (first is before "from")
        "",  # category
        "abc", "",  # minimum
        "",  # maximum
        "colour", "date",  # sort by
        "up", "desc",  # order
        "9",
    )  # fmt: skip
    assert script.output.count("Invalid input") == 5
    assert "2 matching expenses." in script.output


def test_find_rejects_a_maximum_below_the_minimum(service: ExpenseService) -> None:
    seed_for_find(service)
    script = run_cli(
        service,
        "4", "", "", "", "",  # text, from, to, category
        "50",  # minimum
        "10", "100",  # maximum (first is below the minimum)
        "", "",  # sort by, order
        "9",
    )  # fmt: skip
    assert script.output.count("Invalid input") == 1
    assert "1 matching expense." in script.output


def test_find_never_changes_stored_data(
    service: ExpenseService, data_path: Path
) -> None:
    seed_for_find(service)
    before = data_path.read_bytes()
    run_cli(service, *find_answers(sort_by="amount", order="desc"))
    assert data_path.read_bytes() == before


# --- Reports ---


def test_menu_lists_reports(service: ExpenseService) -> None:
    assert "Reports" in run_cli(service, "9").output


def test_format_group_totals_builds_an_aligned_table() -> None:
    table = format_group_totals(
        "Category",
        [
            GroupTotal("Housing", 1, Decimal("100.00")),
            GroupTotal("Food", 12, Decimal("5.50")),
        ],
    )
    lines = table.splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("Category")
    assert set(lines[1]) <= {"-", " "}
    # Totals are right-aligned: both numbers end in the same column.
    assert lines[2].index("100.00") + 6 == lines[3].index("5.50") + 4
    assert all(line == line.rstrip() for line in lines)


def test_format_group_totals_with_no_groups_is_just_a_header() -> None:
    assert len(format_group_totals("Month", []).splitlines()) == 2


def test_format_summary_shows_every_figure() -> None:
    text = format_summary(
        summarise([make_expense("EXP-0001", "45.9", "Food", "Groceries")])
    )
    assert "Expenses: 1" in text
    assert "Total:    45.90" in text
    assert "Average:  45.90" in text
    assert "Smallest: 45.90" in text
    assert "Largest:  45.90" in text


def test_report_shows_summary_categories_and_months(
    service: ExpenseService,
) -> None:
    seed_for_find(service)
    output = run_cli(service, "7", "", "", "9").output
    assert "Expenses: 4" in output
    assert "Total:    138.50" in output
    assert "Average:  34.63" in output  # 34.625 rounds half-up
    assert "Smallest: 3.50" in output
    assert "Largest:  100.00" in output
    assert "By category" in output
    assert "By month" in output
    assert "28.50" in output  # February total
    assert "2026-01" in output
    assert "2026-03" in output


def test_report_lists_categories_largest_total_first(
    service: ExpenseService,
) -> None:
    seed_for_find(service)
    output = run_cli(service, "7", "", "", "9").output
    positions = [output.index(name) for name in ("Housing", "Food", "Transport")]
    assert positions == sorted(positions)


def test_report_for_a_date_range(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, "7", "2026-02-01", "2026-02-28", "9").output
    assert "Expenses: 2" in output
    assert "Total:    28.50" in output
    assert "2026-02" in output
    assert "2026-01" not in output
    assert "2026-03" not in output


def test_report_with_no_expenses(service: ExpenseService) -> None:
    output = run_cli(service, "7", "", "", "9").output
    assert "No expenses to report." in output
    assert "None" not in output


def test_report_with_no_expenses_in_range(service: ExpenseService) -> None:
    seed_for_find(service)
    output = run_cli(service, "7", "2030-01-01", "2030-12-31", "9").output
    assert "No expenses to report." in output


def test_report_reprompts_when_to_is_before_from(service: ExpenseService) -> None:
    seed_for_find(service)
    script = run_cli(service, "7", "2026-02-01", "2026-01-01", "2026-02-28", "9")
    assert script.output.count("Invalid input") == 1
    assert "Expenses: 2" in script.output


def test_report_never_changes_stored_data(
    service: ExpenseService, data_path: Path
) -> None:
    seed_for_find(service)
    before = data_path.read_bytes()
    run_cli(service, "7", "", "", "9")
    assert data_path.read_bytes() == before


def test_report_reports_corrupt_storage_and_continues(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "7", "", "", "9")
    assert "Error:" in script.output
    assert script.lines[-1] == "Goodbye."
    assert data_path.read_text(encoding="utf-8") == "{ broken"


# --- Export ---

HEADER = "id,date,amount,category,description"


def export_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig").splitlines()


def test_menu_lists_export(service: ExpenseService) -> None:
    assert "Export to CSV" in run_cli(service, "9").output


def test_export_all_expenses(service: ExpenseService, tmp_path: Path) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    script = run_cli(service, "8", "", "", str(out), "9")
    assert "Exported 4 expenses to" in script.output
    lines = export_lines(out)
    assert lines[0] == HEADER
    assert [line.split(",")[0] for line in lines[1:]] == [
        "EXP-0001",
        "EXP-0002",
        "EXP-0003",
        "EXP-0004",
    ]
    assert lines[1] == "EXP-0001,2026-01-15,10.00,Food,Weekly groceries"


def test_export_a_date_range(service: ExpenseService, tmp_path: Path) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    script = run_cli(service, "8", "2026-02-01", "2026-02-28", str(out), "9")
    assert "Exported 2 expenses to" in script.output
    assert [line.split(",")[0] for line in export_lines(out)[1:]] == [
        "EXP-0002",
        "EXP-0003",
    ]


def test_export_uses_singular_for_one_expense(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    script = run_cli(service, "8", "2026-03-01", "2026-03-31", str(out), "9")
    assert "Exported 1 expense to" in script.output


def test_blank_file_name_uses_the_default_in_the_current_folder(
    service: ExpenseService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_for_find(service)
    monkeypatch.chdir(tmp_path)
    run_cli(service, "8", "", "", "", "9")
    assert (tmp_path / "pennytrack-export.csv").exists()


def test_missing_extension_is_added(service: ExpenseService, tmp_path: Path) -> None:
    seed_for_find(service)
    run_cli(service, "8", "", "", str(tmp_path / "report"), "9")
    assert (tmp_path / "report.csv").exists()


def test_quoted_paths_are_accepted(service: ExpenseService, tmp_path: Path) -> None:
    seed_for_find(service)
    out = tmp_path / "my report.csv"
    run_cli(service, "8", "", "", f'"{out}"', "9")
    assert out.exists()


def test_bad_file_names_reprompt_only_that_question(
    service: ExpenseService, tmp_path: Path, data_path: Path
) -> None:
    seed_for_find(service)
    before = data_path.read_bytes()
    out = tmp_path / "out.csv"
    script = run_cli(service, "8", "", "", "notes.txt", "expenses.json", str(out), "9")
    assert script.output.count("Invalid input") == 2
    assert out.exists()
    assert data_path.read_bytes() == before


def test_export_reprompts_when_to_is_before_from(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    script = run_cli(
        service, "8", "2026-02-01", "2026-01-01", "2026-02-28", str(out), "9"
    )
    assert script.output.count("Invalid input") == 1
    assert "Exported 2 expenses to" in script.output


def test_existing_file_is_overwritten_after_confirmation(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    out.write_text("old", encoding="utf-8")
    script = run_cli(service, "8", "", "", str(out), "YES", "9")
    assert any("already exists" in p for p in script.prompts)
    assert "Exported 4 expenses to" in script.output
    assert export_lines(out)[0] == HEADER


@pytest.mark.parametrize("answer", ["", "no", "maybe"])
def test_existing_file_is_kept_without_clear_confirmation(
    service: ExpenseService, tmp_path: Path, answer: str
) -> None:
    seed_for_find(service)
    out = tmp_path / "out.csv"
    out.write_text("old", encoding="utf-8")
    script = run_cli(service, "8", "", "", str(out), answer, "9")
    assert "Cancelled. Nothing was exported." in script.output
    assert out.read_text(encoding="utf-8") == "old"


def test_no_expenses_means_nothing_to_export(
    service: ExpenseService, tmp_path: Path
) -> None:
    script = run_cli(service, "8", "", "", "9")
    assert "No expenses to export." in script.output
    assert list(tmp_path.glob("*.csv")) == []


def test_no_expenses_in_range_means_nothing_to_export(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    script = run_cli(service, "8", "2030-01-01", "2030-12-31", "9")
    assert "No expenses to export." in script.output
    assert list(tmp_path.glob("*.csv")) == []


def test_missing_folder_is_reported_and_not_created(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    script = run_cli(service, "8", "", "", str(tmp_path / "nope" / "out.csv"), "9")
    assert "Error: Folder does not exist" in script.output
    assert script.lines[-1] == "Goodbye."
    assert not (tmp_path / "nope").exists()


def test_exporting_to_a_folder_is_reported(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    folder = tmp_path / "folder.csv"
    folder.mkdir()
    script = run_cli(service, "8", "", "", str(folder), "9")
    assert "is a folder" in script.output
    assert script.lines[-1] == "Goodbye."


def test_abandoning_export_at_the_file_name_writes_nothing(
    service: ExpenseService, tmp_path: Path
) -> None:
    seed_for_find(service)
    script = run_cli(service, "8", "", "")  # input then ends
    assert script.lines[-1] == "Goodbye."
    assert list(tmp_path.glob("*.csv")) == []


def test_export_never_changes_stored_data(
    service: ExpenseService, data_path: Path, tmp_path: Path
) -> None:
    seed_for_find(service)
    before = data_path.read_bytes()
    run_cli(service, "8", "", "", str(tmp_path / "out.csv"), "9")
    assert data_path.read_bytes() == before


def test_export_reports_corrupt_storage_and_continues(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "8", "", "", "9")
    assert "Error:" in script.output
    assert script.lines[-1] == "Goodbye."
    assert data_path.read_text(encoding="utf-8") == "{ broken"
