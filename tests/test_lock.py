"""Tests for the lock that lets one PennyTrack use a database at a time.

ADR 0026, FR-26 and FR-39. The lock is ``pennytrack.db.lock`` next to the
database, held with flock. A flock belongs to one open file, so a second
acquire_lock() in the same process is refused just as another process is;
the tests use that, and run real child processes for the cases that need
one: another program holding the lock, and a process killed while holding
it. Every test works in pytest's tmp_path.
"""

import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from flask import Flask
from helpers import FakeServer, csv_file, stored

from pennytrack import lock as lock_module
from pennytrack.cli import main
from pennytrack.lock import (
    HOLDER_APP,
    HOLDER_IMPORT_CSV,
    HOLDER_MENU,
    HOLDER_MIGRATE_JSON,
    HOLDER_SERVE,
    AlreadyRunningError,
    LockError,
    acquire_lock,
    lock_path_for,
    locking_supported,
)
from pennytrack.web import server as web_server

AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
NOT_AS_ROOT = pytest.mark.skipif(AS_ROOT, reason="root can write anywhere")
POSIX_ONLY = pytest.mark.skipif(
    not locking_supported(), reason="flock exists on macOS and Linux only"
)
pytestmark = POSIX_ONLY

# A child process that takes the lock, says so, and waits for a line.
HOLD = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from pennytrack.lock import acquire_lock
    lock = acquire_lock(Path(sys.argv[1]), sys.argv[2])
    print("locked", flush=True)
    sys.stdin.readline()
    if sys.argv[3] == "release":
        lock.release()
    """
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "data" / "pennytrack.db"


def holder_line(database: Path) -> str:
    return lock_path_for(database).read_text(encoding="utf-8")


def start_holder(database: Path, holder: str, end: str) -> subprocess.Popen[str]:
    """Start a child process that holds the lock until it is sent a line."""
    child = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(database), holder, end],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "locked"
    return child


# --- Taking and releasing ---


def test_the_lock_file_sits_next_to_the_database(database: Path) -> None:
    assert lock_path_for(database) == database.parent / "pennytrack.db.lock"
    assert lock_path_for(Path("demo.db")) == Path("demo.db.lock")


def test_taking_the_lock_names_the_holder_in_the_file(database: Path) -> None:
    with acquire_lock(database, HOLDER_SERVE, pid=4321) as lock:
        assert lock.held
        assert not lock.stale
        assert lock.path == lock_path_for(database)
        assert holder_line(database) == "pennytrack serve, process 4321\n"


def test_the_process_id_is_this_process_unless_given(database: Path) -> None:
    with acquire_lock(database, HOLDER_MENU):
        assert holder_line(database) == f"the PennyTrack menu, process {os.getpid()}\n"


def test_the_folder_is_created_and_the_database_is_not(database: Path) -> None:
    with acquire_lock(database, HOLDER_APP):
        assert database.parent.is_dir()
        assert not database.exists()


def test_a_second_taker_is_refused_with_who_holds_it(database: Path) -> None:
    with acquire_lock(database, HOLDER_SERVE, pid=4321):
        with pytest.raises(AlreadyRunningError) as refused:
            acquire_lock(database, HOLDER_MENU)
    assert refused.value.database == database
    assert refused.value.holder == "pennytrack serve, process 4321"
    assert str(refused.value) == (
        f"PennyTrack is already using {database} (pennytrack serve, process "
        "4321). Quit it first, then try again."
    )
    assert isinstance(refused.value, LockError)


def test_a_refusal_leaves_the_holders_line_alone(database: Path) -> None:
    with acquire_lock(database, HOLDER_SERVE, pid=4321):
        with pytest.raises(AlreadyRunningError):
            acquire_lock(database, HOLDER_MENU)
        assert holder_line(database) == "pennytrack serve, process 4321\n"


def test_release_empties_the_file_and_frees_the_lock(database: Path) -> None:
    lock = acquire_lock(database, HOLDER_SERVE)
    lock.release()
    assert not lock.held
    assert holder_line(database) == ""
    with acquire_lock(database, HOLDER_MENU) as again:
        assert not again.stale


def test_release_is_safe_twice(database: Path) -> None:
    lock = acquire_lock(database, HOLDER_SERVE)
    lock.release()
    lock.release()
    assert not lock.held


def test_leaving_a_with_block_releases_even_after_an_error(database: Path) -> None:
    with pytest.raises(RuntimeError), acquire_lock(database, HOLDER_SERVE):
        raise RuntimeError("a failure while holding the lock")
    with acquire_lock(database, HOLDER_MENU):
        pass


def test_two_databases_have_two_locks(tmp_path: Path) -> None:
    with (
        acquire_lock(tmp_path / "one.db", HOLDER_SERVE),
        acquire_lock(tmp_path / "two.db", HOLDER_SERVE),
    ):
        assert lock_path_for(tmp_path / "one.db").exists()
        assert lock_path_for(tmp_path / "two.db").exists()


# --- Another process ---


def test_a_lock_held_by_another_process_is_refused(database: Path) -> None:
    child = start_holder(database, HOLDER_APP, "release")
    try:
        with pytest.raises(AlreadyRunningError) as refused:
            acquire_lock(database, HOLDER_MENU)
        assert refused.value.holder == f"the PennyTrack app, process {child.pid}"
    finally:
        child.communicate("\n", timeout=10)
    assert child.returncode == 0
    with acquire_lock(database, HOLDER_MENU) as lock:
        assert not lock.stale


def test_a_killed_holder_leaves_a_free_lock_marked_stale(database: Path) -> None:
    child = start_holder(database, HOLDER_APP, "keep")
    child.send_signal(signal.SIGKILL)
    child.wait(timeout=10)
    assert child.stdin is not None and child.stdout is not None
    child.stdin.close()
    child.stdout.close()
    with acquire_lock(database, HOLDER_MENU, pid=99) as lock:
        assert lock.stale
        assert holder_line(database) == "the PennyTrack menu, process 99\n"
    with acquire_lock(database, HOLDER_MENU) as next_lock:
        assert not next_lock.stale


def test_a_line_left_from_an_earlier_run_marks_the_lock_stale(database: Path) -> None:
    database.parent.mkdir(parents=True)
    lock_path_for(database).write_text("the PennyTrack app, process 1\n")
    with acquire_lock(database, HOLDER_APP) as lock:
        assert lock.stale


# --- Odd lock files and folders ---


@pytest.mark.parametrize(
    ("content", "shown"),
    [
        (b"", None),
        (b"\n", None),
        (b"   \n", None),
        (b"pennytrack serve, process 7\nextra line\n", "pennytrack serve, process 7"),
        (b"bad\x00\x1b[31mcolour\n", "bad[31mcolour"),
        (b"\xff\xfe broken", "\ufffd\ufffd broken"),
        (b"x" * 5000, "x" * 200),
    ],
)
def test_the_holder_shown_is_safe_and_short(
    database: Path, content: bytes, shown: str | None
) -> None:
    database.parent.mkdir(parents=True)
    path = lock_path_for(database)
    path.write_bytes(content)
    with open(path, "r+b") as other:
        import fcntl

        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(AlreadyRunningError) as refused:
            acquire_lock(database, HOLDER_MENU)
    assert refused.value.holder == shown
    if shown is None:
        assert str(refused.value) == (
            f"PennyTrack is already using {database}. Quit it first, then try again."
        )


def test_a_folder_in_the_way_of_the_lock_file_is_reported(database: Path) -> None:
    lock_path_for(database).mkdir(parents=True)
    with pytest.raises(LockError, match="cannot create its lock file"):
        acquire_lock(database, HOLDER_MENU)


def test_a_file_in_place_of_the_folder_is_reported(tmp_path: Path) -> None:
    (tmp_path / "data").write_text("not a folder")
    with pytest.raises(LockError, match="cannot create its lock file"):
        acquire_lock(tmp_path / "data" / "pennytrack.db", HOLDER_MENU)


@NOT_AS_ROOT
def test_a_folder_that_cannot_be_written_is_reported(tmp_path: Path) -> None:
    folder = tmp_path / "read-only"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        with pytest.raises(LockError) as refused:
            acquire_lock(folder / "pennytrack.db", HOLDER_MENU)
    finally:
        folder.chmod(0o755)
    assert "Permission denied" in str(refused.value)
    assert "The folder must be one you can write to." in str(refused.value)


def test_without_flock_nothing_is_locked(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lock_module, "fcntl", None)
    assert not locking_supported()
    with acquire_lock(database, HOLDER_MENU) as first:
        with acquire_lock(database, HOLDER_SERVE) as second:
            assert not first.held and not second.held
    assert not lock_path_for(database).exists()


# --- The commands share the lock ---


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[FakeServer]:
    """Replace the real server. The list holds every server that was opened."""
    servers: list[FakeServer] = []

    def fake_open(app: Flask, port: int) -> FakeServer:
        servers.append(FakeServer(app, port))
        return servers[-1]

    monkeypatch.setattr(web_server, "open_server", fake_open)
    return servers


def refusal(database: Path) -> str:
    return (
        f"Error: PennyTrack is already using {database} (the PennyTrack app, "
        "process 4321). Quit it first, then try again.\n"
    )


def test_the_menu_refuses_a_database_in_use(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with acquire_lock(database, HOLDER_APP, pid=4321):
        assert main(["--data-file", str(database)]) == 1
    assert capsys.readouterr().err == refusal(database)
    assert not database.exists()


def test_the_menu_holds_the_lock_and_releases_it(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def run_menu(self: object) -> None:
        try:
            acquire_lock(database, HOLDER_SERVE)
        except AlreadyRunningError as refused:
            seen.append(refused.holder or "")

    monkeypatch.setattr("pennytrack.cli.Cli.run", run_menu)
    assert main(["--data-file", str(database)]) == 0
    assert seen == [f"the PennyTrack menu, process {os.getpid()}"]
    assert holder_line(database) == ""


def test_serve_refuses_a_database_in_use(
    database: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    with acquire_lock(database, HOLDER_APP, pid=4321):
        assert main(["serve", "--db-file", str(database)]) == 1
    assert capsys.readouterr().err == refusal(database.absolute())
    assert opened == []
    assert not database.exists()


def test_serve_holds_the_lock_while_it_runs(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    class CheckingServer(FakeServer):
        def run(self) -> None:
            try:
                acquire_lock(database, HOLDER_MENU)
            except AlreadyRunningError as refused:
                seen.append(refused.holder or "")

    monkeypatch.setattr(web_server, "open_server", CheckingServer)
    assert main(["serve", "--db-file", str(database)]) == 0
    assert seen == [f"pennytrack serve, process {os.getpid()}"]
    assert holder_line(database) == ""


def test_serve_releases_the_lock_when_the_port_is_busy(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(app: Flask, port: int) -> FakeServer:
        raise web_server.PortInUseError(f"Port {port} is already in use.")

    monkeypatch.setattr(web_server, "open_server", busy)
    assert main(["serve", "--db-file", str(database)]) == 1
    with acquire_lock(database, HOLDER_MENU) as lock:
        assert not lock.stale


def test_migrate_json_refuses_a_database_in_use(
    tmp_path: Path, database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    json_file = tmp_path / "expenses.json"
    json_file.write_text('{"version": 1, "expenses": []}', encoding="utf-8")
    with acquire_lock(database, HOLDER_APP, pid=4321):
        code = main(
            ["migrate-json", "--json-file", str(json_file), "--db-file", str(database)]
        )
    assert code == 1
    assert capsys.readouterr().err == refusal(database)
    assert not database.exists()


def test_migrate_json_releases_the_lock(tmp_path: Path, database: Path) -> None:
    json_file = tmp_path / "expenses.json"
    json_file.write_text('{"version": 1, "expenses": []}', encoding="utf-8")
    args = ["migrate-json", "--json-file", str(json_file), "--db-file", str(database)]
    assert main(args) == 0
    assert database.exists()
    assert holder_line(database) == ""


def test_import_csv_apply_refuses_a_database_in_use(
    tmp_path: Path, database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "new.csv"
    source.write_bytes(csv_file("2026-12-10,4.50,Food,Coffee"))
    with acquire_lock(database, HOLDER_APP, pid=4321):
        code = main(["import-csv", str(source), "--db-file", str(database), "--apply"])
    assert code == 1
    assert capsys.readouterr().err == refusal(database)
    assert not database.exists()


def test_import_csv_apply_releases_the_lock(tmp_path: Path, database: Path) -> None:
    source = tmp_path / "new.csv"
    source.write_bytes(csv_file("2026-12-10,4.50,Food,Coffee"))
    assert main(["import-csv", str(source), "--db-file", str(database), "--apply"]) == 0
    assert stored(database) == [("EXP-0001", "2026-12-10", "4.50", "Food", "Coffee")]
    assert holder_line(database) == ""


def test_an_import_preview_works_while_the_database_is_in_use(
    tmp_path: Path, database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "new.csv"
    source.write_bytes(csv_file("2026-12-10,4.50,Food,Coffee"))
    with acquire_lock(database, HOLDER_APP, pid=4321):
        assert main(["import-csv", str(source), "--db-file", str(database)]) == 0
        assert holder_line(database) == "the PennyTrack app, process 4321\n"
    assert "This was a preview. Nothing was saved." in capsys.readouterr().out


def test_the_database_checks_still_come_before_the_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "a-folder.db"
    folder.mkdir()
    assert main(["--data-file", str(folder)]) == 1
    assert "is a folder, not a database file." in capsys.readouterr().err
    assert not lock_path_for(folder).exists()


@pytest.mark.parametrize(
    ("holder", "text"),
    [
        (HOLDER_APP, "the PennyTrack app"),
        (HOLDER_MENU, "the PennyTrack menu"),
        (HOLDER_SERVE, "pennytrack serve"),
        (HOLDER_MIGRATE_JSON, "pennytrack migrate-json"),
        (HOLDER_IMPORT_CSV, "pennytrack import-csv"),
    ],
)
def test_the_holders_have_plain_names(holder: str, text: str) -> None:
    assert holder == text
