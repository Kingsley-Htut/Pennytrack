import datetime
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import pennytrack
from pennytrack.cli import Cli, format_expense_detail, format_expenses, main
from pennytrack.models import Expense
from pennytrack.services import DEFAULT_CATEGORIES, ExpenseService
from pennytrack.storage import JsonExpenseRepository

# Categories are listed alphabetically, so Food's menu number is computed
# rather than hard-coded.
FOOD = str(sorted(DEFAULT_CATEGORIES, key=str.casefold).index("Food") + 1)


class Script:
    """Feeds scripted answers to the CLI and records what it prints."""

    def __init__(self, *answers: str) -> None:
        self._answers = list(answers)
        self.lines: list[str] = []

    def read(self, prompt: str) -> str:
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


@pytest.mark.parametrize("answer", ["4", "q", "Q", " 4 "])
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
    script = run_cli(service, "9", "", "banana", "4")
    assert script.output.count("Unknown option") == 3
    assert script.lines[-1] == "Goodbye."


# --- Add flow ---


def test_add_expense_saves_and_confirms(service: ExpenseService) -> None:
    script = run_cli(service, "1", "2026-12-10", "45.9", FOOD, "Weekly groceries", "4")
    assert "Added EXP-0001." in script.output
    [expense] = service.list_expenses()
    assert expense.date == datetime.date(2026, 12, 10)
    assert expense.amount == Decimal("45.90")
    assert expense.category == "Food"
    assert expense.description == "Weekly groceries"


def test_add_lists_the_available_categories(service: ExpenseService) -> None:
    script = run_cli(service, "1", "2026-12-10", "5", FOOD, "Lunch", "4")
    for name in DEFAULT_CATEGORIES:
        assert name in script.output


def test_blank_date_means_today(service: ExpenseService) -> None:
    run_cli(service, "1", "", "5", FOOD, "Lunch", "4", today=datetime.date(2026, 1, 2))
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
        "4",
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
    run_cli(service, "1", "2026-12-10", "5", "Pets", "Dog food", "4")
    assert service.list_expenses()[0].category == "Pets"
    assert "Pets" in service.list_categories()


def test_typed_category_matches_existing_ignoring_case(
    service: ExpenseService,
) -> None:
    run_cli(
        service,
        "1", "2026-12-10", "5", "Pets", "Dog food",
        "1", "2026-12-11", "6", "pets", "Cat food",
        "1", "2026-12-12", "7", "food", "Lunch",
        "4",
    )  # fmt: skip
    categories = [e.category for e in service.list_expenses()]
    assert categories == ["Pets", "Pets", "Food"]


def test_added_expenses_get_sequential_ids(service: ExpenseService) -> None:
    run_cli(
        service,
        "1", "2026-12-10", "5", FOOD, "One",
        "1", "2026-12-11", "6", FOOD, "Two",
        "4",
    )  # fmt: skip
    assert [e.id for e in service.list_expenses()] == ["EXP-0001", "EXP-0002"]


# --- View flows ---


def test_view_all_when_empty(service: ExpenseService) -> None:
    script = run_cli(service, "2", "4")
    assert "No expenses recorded yet." in script.output


def test_view_all_shows_table_and_count(service: ExpenseService) -> None:
    add_sample(service)
    add_sample(service, "Coffee")
    script = run_cli(service, "2", "4")
    assert "EXP-0001" in script.output
    assert "Coffee" in script.output
    assert "2 expenses." in script.output


def test_view_all_uses_singular_for_one_expense(service: ExpenseService) -> None:
    add_sample(service)
    assert "1 expense." in run_cli(service, "2", "4").output


def test_view_one_shows_details(service: ExpenseService) -> None:
    add_sample(service)
    script = run_cli(service, "3", "EXP-0001", "4")
    assert "Description: Weekly groceries" in script.output
    assert "Amount:      45.90" in script.output


def test_view_one_accepts_lowercase_ids(service: ExpenseService) -> None:
    add_sample(service)
    assert "Weekly groceries" in run_cli(service, "3", " exp-0001 ", "4").output


def test_view_unknown_id_reports_error_and_continues(
    service: ExpenseService,
) -> None:
    script = run_cli(service, "3", "EXP-0099", "4")
    assert "Error: No expense with ID EXP-0099." in script.output
    assert script.output.count("Menu") == 2


@pytest.mark.parametrize("bad_id", ["banana", "", "EXP-1"])
def test_view_malformed_id_reports_error(service: ExpenseService, bad_id: str) -> None:
    script = run_cli(service, "3", bad_id, "4")
    assert "Error: ID must look like EXP-0001" in script.output
    assert script.lines[-1] == "Goodbye."


# --- Storage problems ---


def test_corrupt_file_during_session_is_reported_not_modified(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "2", "4")
    assert "Error:" in script.output
    assert "not valid JSON" in script.output
    assert script.lines[-1] == "Goodbye."
    assert data_path.read_text(encoding="utf-8") == "{ broken"


def test_add_fails_before_prompting_when_storage_is_corrupt(
    service: ExpenseService, data_path: Path
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    script = run_cli(service, "1", "4")
    assert "Error:" in script.output
    assert "Invalid input" not in script.output  # "4" was read as a menu choice
    assert data_path.read_text(encoding="utf-8") == "{ broken"


# --- main() and the entry point ---


def test_main_reports_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert pennytrack.__version__ in capsys.readouterr().out


def test_main_refuses_to_start_with_corrupt_data(
    data_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_path.write_text("{ broken", encoding="utf-8")
    assert main(["--data-file", str(data_path)]) == 1
    captured = capsys.readouterr()
    assert "not valid JSON" in captured.err
    assert captured.out == ""
    assert data_path.read_text(encoding="utf-8") == "{ broken"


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


def test_python_dash_m_runs_end_to_end_and_persists(data_path: Path) -> None:
    first = run_app(data_path, "1\n2026-12-10\n45.9\nFood\nGroceries\n4\n")
    assert first.returncode == 0
    assert "Added EXP-0001." in first.stdout
    assert "Data file:" in first.stdout

    second = run_app(data_path, "2\n4\n")
    assert second.returncode == 0
    assert "EXP-0001" in second.stdout
    assert "45.90" in second.stdout
    assert "Groceries" in second.stdout
