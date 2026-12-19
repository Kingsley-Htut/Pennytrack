"""Tests for the data folder and first-run report (FR-31).

prepare_data_folder() creates the folder if it is missing and reports what
is in it, by name only. Every test uses pytest's tmp_path, or a home folder
moved into it, so ~/.pennytrack is never touched.
"""

import os
from pathlib import Path

import pytest

from pennytrack.data_folder import (
    BACKUPS_FOLDER_NAME,
    DataFolderError,
    DataFolderReport,
    default_data_folder,
    prepare_data_folder,
)

AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
NOT_AS_ROOT = pytest.mark.skipif(AS_ROOT, reason="root can write anywhere")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".pennytrack"


def test_the_default_folder_is_dot_pennytrack_in_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_data_folder() == tmp_path / ".pennytrack"


def test_without_a_folder_the_default_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    report = prepare_data_folder()
    assert report.folder == tmp_path / ".pennytrack"
    assert report.folder.is_dir()


def test_a_missing_folder_is_created_for_a_first_run(folder: Path) -> None:
    report = prepare_data_folder(folder)
    assert folder.is_dir()
    assert report == DataFolderReport(
        folder=folder,
        created=True,
        database=folder / "pennytrack.db",
        database_exists=False,
        json_data=folder / "expenses.json",
        json_data_exists=False,
        backups=folder / BACKUPS_FOLDER_NAME,
        backups_exist=False,
    )
    assert report.first_run
    assert not report.needs_1_0_import
    # Only the folder: no database, lock, backups folder or anything else.
    assert list(folder.iterdir()) == []


def test_an_existing_empty_folder_is_still_a_first_run(folder: Path) -> None:
    folder.mkdir(parents=True)
    report = prepare_data_folder(folder)
    assert not report.created
    assert report.first_run


def test_a_database_means_it_is_not_a_first_run(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "pennytrack.db").write_bytes(b"SQLite format 3\x00")
    report = prepare_data_folder(folder)
    assert report.database_exists
    assert not report.first_run
    assert not report.needs_1_0_import


def test_1_0_data_without_a_database_needs_the_import(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "expenses.json").write_text('{"version": 1, "expenses": []}')
    report = prepare_data_folder(folder)
    assert report.json_data_exists
    assert report.needs_1_0_import
    assert not report.first_run


def test_1_0_data_beside_a_database_needs_nothing(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "expenses.json").write_text('{"version": 1, "expenses": []}')
    (folder / "pennytrack.db").write_bytes(b"SQLite format 3\x00")
    report = prepare_data_folder(folder)
    assert not report.needs_1_0_import
    assert not report.first_run


def test_the_backups_folder_is_reported(folder: Path) -> None:
    (folder / "backups").mkdir(parents=True)
    assert prepare_data_folder(folder).backups_exist


def test_a_file_named_backups_is_not_a_backups_folder(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "backups").write_text("not a folder")
    assert not prepare_data_folder(folder).backups_exist


def test_nothing_in_the_folder_is_opened_or_changed(folder: Path) -> None:
    folder.mkdir(parents=True)
    files = {
        "pennytrack.db": b"SQLite format 3\x00 and more",
        "expenses.json": b'{"version": 1}',
        "notes.txt": b"left alone",
    }
    for name, content in files.items():
        (folder / name).write_bytes(content)
        os.utime(folder / name, (1_000_000_000, 1_000_000_000))
    prepare_data_folder(folder)
    assert sorted(path.name for path in folder.iterdir()) == sorted(files)
    for name, content in files.items():
        assert (folder / name).read_bytes() == content
        assert (folder / name).stat().st_mtime == 1_000_000_000


def test_a_file_in_place_of_the_folder_is_reported_and_kept(folder: Path) -> None:
    folder.parent.mkdir(parents=True)
    folder.write_text("someone's file")
    with pytest.raises(DataFolderError) as refused:
        prepare_data_folder(folder)
    assert str(refused.value) == (
        f"{folder} is a file, not a folder. PennyTrack keeps its data in this "
        "folder. Rename or move the file, then open PennyTrack again."
    )
    assert folder.read_text() == "someone's file"


def test_a_file_in_place_of_a_parent_folder_is_reported(tmp_path: Path) -> None:
    (tmp_path / "home").write_text("not a folder")
    with pytest.raises(DataFolderError, match="cannot create its data folder"):
        prepare_data_folder(tmp_path / "home" / ".pennytrack")


@NOT_AS_ROOT
def test_a_home_folder_that_cannot_be_written_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    home.chmod(0o555)
    try:
        with pytest.raises(DataFolderError) as refused:
            prepare_data_folder(home / ".pennytrack")
    finally:
        home.chmod(0o755)
    assert str(refused.value) == (
        f"PennyTrack cannot create its data folder {home / '.pennytrack'}: "
        "Permission denied."
    )
