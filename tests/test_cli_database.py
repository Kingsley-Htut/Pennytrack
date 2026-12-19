"""Tests for which database the menu and the commands open (ADR 0012).

Every command that uses a database runs the same checks first: 1.0 data
waiting for migrate-json, a folder, or a file that is not a SQLite database.
"""

import io
import sys
from pathlib import Path

import pytest

from pennytrack.category_service import CategoryService
from pennytrack.cli import database_problem, main
from pennytrack.sqlite_repository import SqliteExpenseRepository

JSON_TEXT = '{"version": 1, "expenses": []}'


@pytest.fixture
def default_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    home = tmp_path / "home"
    home.mkdir()
    database = home / "pennytrack.db"
    json_file = home / "expenses.json"
    monkeypatch.setattr("pennytrack.cli.default_database_path", lambda: database)
    monkeypatch.setattr("pennytrack.cli.default_data_path", lambda: json_file)
    return database, json_file


def type_answers(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))


def test_json_data_without_a_database_points_to_the_migration(
    default_paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    database, json_file = default_paths
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    assert main([]) == 1
    captured = capsys.readouterr()
    assert "migrate-json" in captured.err
    assert captured.out == ""
    assert not database.exists()
    assert json_file.read_text(encoding="utf-8") == JSON_TEXT


def test_the_database_is_used_when_json_data_also_exists(
    default_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database, json_file = default_paths
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    SqliteExpenseRepository(database).list_all()
    type_answers(monkeypatch, "9\n")
    assert main([]) == 0
    assert f"Database: {database}" in capsys.readouterr().out


def test_a_first_run_with_no_data_creates_an_empty_database(
    default_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database, _ = default_paths
    type_answers(monkeypatch, "9\n")
    assert main([]) == 0
    assert database.exists()
    assert "Goodbye." in capsys.readouterr().out


def test_a_new_database_file_is_created_on_first_use(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "new.db"
    type_answers(monkeypatch, "9\n")
    assert main(["--data-file", str(path)]) == 0
    assert path.exists()
    assert f"Database: {path}" in capsys.readouterr().out


def test_an_empty_file_is_accepted_as_a_new_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "empty.db"
    path.write_bytes(b"")
    type_answers(monkeypatch, "9\n")
    assert main(["--data-file", str(path)]) == 0


def test_a_json_file_is_refused_and_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "demo.json"
    path.write_text(JSON_TEXT, encoding="utf-8")
    assert main(["--data-file", str(path)]) == 1
    captured = capsys.readouterr()
    assert "not a SQLite database" in captured.err
    assert "migrate-json --json-file" in captured.err
    assert captured.out == ""
    assert path.read_text(encoding="utf-8") == JSON_TEXT


def test_a_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-file", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "is a folder" in captured.err
    assert captured.out == ""


def test_checking_a_missing_database_creates_nothing(tmp_path: Path) -> None:
    path = tmp_path / "missing.db"
    assert database_problem(path) is None
    assert not path.exists()


def test_an_expense_added_in_the_menu_is_stored_in_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "menu.db"
    type_answers(monkeypatch, "1\n2026-12-10\n45.9\nFood\nGroceries\n9\n")
    assert main(["--data-file", str(path)]) == 0
    stored = SqliteExpenseRepository(path).list_all()
    assert [(item.id, item.description) for item in stored] == [
        ("EXP-0001", "Groceries")
    ]


CSV_TEXT = "date,amount,category,description\n2026-12-01,5.00,Food,Lunch\n"


def write_csv(folder: Path) -> Path:
    path = folder / "new.csv"
    path.write_text(CSV_TEXT, encoding="utf-8")
    return path


@pytest.mark.parametrize("apply", [[], ["--apply"]])
def test_data_file_before_import_csv_is_refused(
    default_paths: tuple[Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    apply: list[str],
) -> None:
    database, _ = default_paths
    demo = tmp_path / "demo.db"
    csv_file = write_csv(tmp_path)
    assert main(["--data-file", str(demo), "import-csv", str(csv_file), *apply]) == 1
    captured = capsys.readouterr()
    assert "--data-file only applies to the menu" in captured.err
    assert f"pennytrack import-csv {csv_file} --db-file {demo}" in captured.err
    assert captured.out == ""
    assert not demo.exists()
    assert not database.exists()


def test_data_file_before_migrate_json_is_refused(
    default_paths: tuple[Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database, json_file = default_paths
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    demo = tmp_path / "demo.db"
    assert main(["--data-file", str(demo), "migrate-json"]) == 1
    captured = capsys.readouterr()
    assert "--data-file only applies to the menu" in captured.err
    assert f"pennytrack migrate-json --db-file {demo}" in captured.err
    assert captured.out == ""
    assert not demo.exists()
    assert not database.exists()
    assert not list(json_file.parent.glob("*.bak*"))


@pytest.mark.parametrize("apply", [[], ["--apply"]])
def test_import_csv_waits_for_the_1_0_data_to_be_migrated(
    default_paths: tuple[Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    apply: list[str],
) -> None:
    database, json_file = default_paths
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    csv_file = write_csv(tmp_path)
    assert main(["import-csv", str(csv_file), *apply]) == 1
    captured = capsys.readouterr()
    assert "Found 1.0 data" in captured.err
    assert "pennytrack migrate-json" in captured.err
    assert captured.out == ""
    assert not database.exists()
    assert json_file.read_text(encoding="utf-8") == JSON_TEXT


def test_import_csv_into_a_json_file_says_it_is_not_a_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "expenses.json"
    target.write_text(JSON_TEXT, encoding="utf-8")
    csv_file = write_csv(tmp_path)
    assert main(["import-csv", str(csv_file), "--db-file", str(target), "--apply"]) == 1
    captured = capsys.readouterr()
    assert "not a SQLite database" in captured.err
    assert "damaged" not in captured.err
    assert captured.out == ""
    assert target.read_text(encoding="utf-8") == JSON_TEXT
    assert not list(tmp_path.glob("*.bak*"))


def test_import_csv_into_a_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    csv_file = write_csv(tmp_path)
    assert main(["import-csv", str(csv_file), "--db-file", str(folder)]) == 1
    captured = capsys.readouterr()
    assert "is a folder" in captured.err
    assert captured.out == ""


def test_migrate_json_into_a_json_file_says_it_is_not_a_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "expenses.json"
    source.write_text(JSON_TEXT, encoding="utf-8")
    target = tmp_path / "other.json"
    target.write_text(JSON_TEXT, encoding="utf-8")
    assert (
        main(["migrate-json", "--json-file", str(source), "--db-file", str(target)])
        == 1
    )
    captured = capsys.readouterr()
    assert "not a SQLite database" in captured.err
    assert "damaged" not in captured.err
    assert captured.out == ""
    assert target.read_text(encoding="utf-8") == JSON_TEXT
    assert not list(tmp_path.glob("*.bak*"))


def test_migrate_json_still_runs_when_only_1_0_data_exists(
    default_paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    database, json_file = default_paths
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    assert main(["migrate-json"]) == 0
    assert "Migration complete" in capsys.readouterr().out
    assert database.exists()


def database_with_custom_category(path: Path, name: str) -> SqliteExpenseRepository:
    repository = SqliteExpenseRepository(path)
    CategoryService(repository, repository).add_category(name)
    return repository


def test_the_menu_lists_custom_categories_added_in_the_web_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "menu.db"
    repository = database_with_custom_category(path, "Pets")
    # Defaults and Pets, sorted: Pets is number 6.
    type_answers(monkeypatch, "1\n2026-12-10\n80\n6\nVet visit\n9\n")
    assert main(["--data-file", str(path)]) == 0
    assert "  6. Pets" in capsys.readouterr().out
    assert [item.category for item in repository.list_all()] == ["Pets"]


def test_a_typed_custom_category_keeps_its_stored_spelling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "menu.db"
    repository = database_with_custom_category(path, "Pets")
    type_answers(monkeypatch, "1\n2026-12-10\n80\npets\nVet visit\n9\n")
    assert main(["--data-file", str(path)]) == 0
    assert [item.category for item in repository.list_all()] == ["Pets"]


def test_editing_in_the_menu_offers_custom_categories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "menu.db"
    type_answers(monkeypatch, "1\n2026-12-10\n80\nOther\nVet visit\n9\n")
    assert main(["--data-file", str(path)]) == 0
    repository = database_with_custom_category(path, "Pets")
    capsys.readouterr()
    type_answers(monkeypatch, "5\nEXP-0001\n\n\n6\n\n9\n")
    assert main(["--data-file", str(path)]) == 0
    assert "  6. Pets" in capsys.readouterr().out
    assert [item.category for item in repository.list_all()] == ["Pets"]
