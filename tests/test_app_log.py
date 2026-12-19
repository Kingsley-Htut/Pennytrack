"""Tests for the Mac app's rotating log file (FR-36, NFR-21).

Every test writes its log into pytest's tmp_path, or into a home folder moved
there, and stops the log afterwards so no handler outlives its test.
"""

import logging
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from pennytrack.app_log import (
    BACKUP_COUNT,
    LOG_FILE_NAME,
    LOGGER_NAME,
    MAX_BYTES,
    AppLogError,
    default_log_folder,
    start_app_log,
    stop_app_log,
)

LINE = re.compile(
    r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[+-]\d{4} "
    r"(?P<level>[A-Z]+) (?P<name>[a-z.]+): (?P<message>.*)"
)


@pytest.fixture(autouse=True)
def no_log_left_open() -> Iterator[None]:
    yield
    stop_app_log()


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_the_limits_are_1_mb_and_five_files() -> None:
    assert MAX_BYTES == 1_000_000
    assert BACKUP_COUNT == 4
    assert LOG_FILE_NAME == "pennytrack.log"
    assert LOGGER_NAME == "pennytrack"


def test_the_default_folder_is_in_the_users_library_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_log_folder() == tmp_path / "Library" / "Logs" / "PennyTrack"
    path = start_app_log()
    assert path == tmp_path / "Library" / "Logs" / "PennyTrack" / "pennytrack.log"
    assert path.is_file()


def test_messages_go_to_the_file_with_time_level_and_source(tmp_path: Path) -> None:
    path = start_app_log(tmp_path / "logs")
    logging.getLogger("pennytrack.desktop").info("PennyTrack started.")
    logging.getLogger("pennytrack").error("Something failed.")
    found = [LINE.fullmatch(line) for line in lines(path)]
    assert all(found), lines(path)
    assert [(m["level"], m["name"], m["message"]) for m in found if m] == [
        ("INFO", "pennytrack.desktop", "PennyTrack started."),
        ("ERROR", "pennytrack", "Something failed."),
    ]


def test_debug_messages_are_left_out(tmp_path: Path) -> None:
    path = start_app_log(tmp_path)
    logging.getLogger("pennytrack").debug("noise")
    logging.getLogger("pennytrack").info("kept")
    assert [line.endswith("kept") for line in lines(path)] == [True]


def test_nothing_reaches_the_terminal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    start_app_log(tmp_path)
    logging.getLogger("pennytrack.desktop").error("Only in the file.")
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


def test_nothing_reaches_the_terminal_in_a_fresh_process(tmp_path: Path) -> None:
    code = (
        "import logging, sys\n"
        "from pathlib import Path\n"
        "from pennytrack.app_log import start_app_log\n"
        "start_app_log(Path(sys.argv[1]))\n"
        "logging.getLogger('pennytrack.desktop').error('Only in the file.')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == result.stderr == ""
    assert lines(tmp_path / "pennytrack.log")[0].endswith("Only in the file.")


def test_starting_twice_writes_each_message_once(tmp_path: Path) -> None:
    start_app_log(tmp_path / "first")
    path = start_app_log(tmp_path / "second")
    logging.getLogger("pennytrack").info("once")
    assert len(lines(path)) == 1
    assert lines(tmp_path / "first" / "pennytrack.log") == []


def test_the_file_rotates_and_keeps_five_files(tmp_path: Path) -> None:
    path = start_app_log(tmp_path)
    logger = logging.getLogger("pennytrack")
    for number in range(700):
        logger.info("%05d %s", number, "x" * 10_000)
    names = sorted(child.name for child in tmp_path.iterdir())
    assert names == [
        "pennytrack.log",
        "pennytrack.log.1",
        "pennytrack.log.2",
        "pennytrack.log.3",
        "pennytrack.log.4",
    ]
    for child in tmp_path.iterdir():
        assert child.stat().st_size <= MAX_BYTES
    # The newest message is in the current file.
    assert "00699" in lines(path)[-1]


def test_stopping_closes_the_file_and_stops_writing(tmp_path: Path) -> None:
    path = start_app_log(tmp_path)
    logging.getLogger("pennytrack").info("before")
    stop_app_log()
    logging.getLogger("pennytrack").info("after")
    assert [line.endswith("before") for line in lines(path)] == [True]
    logger = logging.getLogger(LOGGER_NAME)
    assert logger.handlers == []
    assert logger.propagate


def test_stopping_twice_or_before_starting_is_safe() -> None:
    stop_app_log()
    stop_app_log()


def test_a_file_in_place_of_the_folder_is_reported(tmp_path: Path) -> None:
    (tmp_path / "logs").write_text("not a folder")
    with pytest.raises(AppLogError) as refused:
        start_app_log(tmp_path / "logs")
    assert str(refused.value).startswith(
        f"PennyTrack cannot write its log file {tmp_path / 'logs' / 'pennytrack.log'}: "
    )


def test_a_failed_start_leaves_an_earlier_log_running(tmp_path: Path) -> None:
    path = start_app_log(tmp_path / "good")
    (tmp_path / "bad").write_text("not a folder")
    with pytest.raises(AppLogError):
        start_app_log(tmp_path / "bad")
    logging.getLogger("pennytrack").info("still logged")
    assert lines(path)[-1].endswith("still logged")


def test_the_startup_services_load_no_web_or_window_code() -> None:
    code = (
        "import sys\n"
        "import pennytrack.app_log, pennytrack.data_folder, pennytrack.lock\n"
        "loaded = [m for m in ('flask', 'waitress', 'webview') if m in sys.modules]\n"
        "print(','.join(loaded))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""
