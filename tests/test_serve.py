"""Tests for "pennytrack serve", which starts the web app (ADR 0019)."""

import io
import json
import os
import signal
import socket
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

import pytest
from flask import Flask

import pennytrack
from pennytrack.cli import DEFAULT_PORT, build_parser, main
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack.web import server as web_server
from pennytrack.web.server import HOST, PortInUseError, open_server

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
JSON_TEXT = '{"version": 1, "expenses": []}'
POSIX_ONLY = pytest.mark.skipif(
    not os.name == "posix", reason="sends SIGINT, which needs macOS or Linux"
)


class FakeServer:
    """Stands in for Waitress. Its run() returns at once, like after Ctrl+C."""

    def __init__(self, app: Flask, port: int) -> None:
        self.app = app
        self.effective_port = port
        self.served = False
        self.closed = False

    def run(self) -> None:
        self.served = True

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[FakeServer]:
    """Replace the real server. The list holds every server that was opened."""
    servers: list[FakeServer] = []

    def fake_open(app: Flask, port: int) -> FakeServer:
        servers.append(FakeServer(app, port))
        return servers[-1]

    monkeypatch.setattr(web_server, "open_server", fake_open)
    return servers


@pytest.fixture
def default_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    folder = tmp_path / "home" / ".pennytrack"
    database = folder / "pennytrack.db"
    json_file = folder / "expenses.json"
    monkeypatch.setattr("pennytrack.cli.default_database_path", lambda: database)
    monkeypatch.setattr("pennytrack.cli.default_data_path", lambda: json_file)
    return database, json_file


def refuse(error: Exception):
    """Return a replacement for open_server that raises ``error``."""

    def open_refused(app: Flask, port: int) -> FakeServer:
        raise error

    return open_refused


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


# --- The command line ---


def test_serve_uses_port_8765_and_the_default_database_unless_told() -> None:
    args = build_parser().parse_args(["serve"])
    assert (args.command, args.db_file, args.port) == ("serve", None, 8765)
    assert DEFAULT_PORT == 8765


def test_serve_is_listed_in_the_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--help"])
    assert stop.value.code == 0
    assert "start the web app on this computer" in capsys.readouterr().out


def test_serve_help_explains_its_options(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["serve", "--help"])
    assert stop.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    for text in ("--db-file", "--port", "127.0.0.1", "no login", "Ctrl+C", "8765"):
        assert text in help_text


@pytest.mark.parametrize("port", ["1024", "8766", "65535"])
def test_ports_from_1024_to_65535_are_accepted(port: str) -> None:
    assert build_parser().parse_args(["serve", "--port", port]).port == int(port)


@pytest.mark.parametrize(
    "port", ["0", "80", "1023", "65536", "-1", "abc", "8765.0", "", " 8765", "\u0668"]
)
def test_other_ports_are_refused(port: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        build_parser().parse_args(["serve", "--port", port])
    assert stop.value.code == 2
    assert "must be a whole number from 1024 to 65535" in capsys.readouterr().err


def test_the_pennytrack_command_is_declared() -> None:
    with PYPROJECT.open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert project["scripts"] == {"pennytrack": "pennytrack.cli:main"}


def test_bare_pennytrack_still_opens_the_menu(
    default_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    opened: list[FakeServer],
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("9\n"))
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "1. Add expense" in out
    assert out.rstrip().endswith("Goodbye.")
    assert opened == []


# --- Starting and stopping ---


def test_serve_prints_the_address_and_stops_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    database = tmp_path / "web.db"
    assert main(["serve", "--db-file", str(database)]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        f"PennyTrack {pennytrack.__version__} web app",
        f"Database: {database}",
        "Open http://127.0.0.1:8765/ in your browser.",
        "Only this computer can reach it, and there is no login.",
        "Press Ctrl+C to stop.",
        "PennyTrack stopped.",
    ]
    assert captured.err == ""
    assert opened[0].served
    assert opened[0].closed


def test_the_app_is_built_for_the_chosen_database(
    tmp_path: Path, opened: list[FakeServer]
) -> None:
    database = tmp_path / "web.db"
    main(["serve", "--db-file", str(database)])
    assert opened[0].app.config["DATABASE_PATH"] == database


def test_the_session_cookie_is_named_after_the_port(
    tmp_path: Path, opened: list[FakeServer]
) -> None:
    main(["serve", "--db-file", str(tmp_path / "web.db"), "--port", "8766"])
    assert opened[0].app.config["SESSION_COOKIE_NAME"] == "pennytrack_8766"


def test_a_relative_database_path_is_shown_in_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    opened: list[FakeServer],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["serve", "--db-file", "demo.db"]) == 0
    assert f"Database: {tmp_path / 'demo.db'}" in capsys.readouterr().out
    assert opened[0].app.config["DATABASE_PATH"] == tmp_path / "demo.db"


def test_the_default_database_and_its_folder_are_created(
    default_paths: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    opened: list[FakeServer],
) -> None:
    database, _ = default_paths
    assert main(["serve"]) == 0
    assert database.exists()
    assert opened[0].app.config["DATABASE_PATH"] == database
    assert f"Database: {database}" in capsys.readouterr().out


def test_a_new_database_is_ready_before_the_server_opens(
    tmp_path: Path, opened: list[FakeServer]
) -> None:
    database = tmp_path / "new folder" / "web.db"
    assert main(["serve", "--db-file", str(database)]) == 0
    assert SqliteExpenseRepository(database).list_all() == []


def test_another_port_can_be_chosen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    assert main(["serve", "--db-file", str(tmp_path / "web.db"), "--port", "8766"]) == 0
    assert opened[0].effective_port == 8766
    assert "Open http://127.0.0.1:8766/ in your browser." in capsys.readouterr().out


# --- Refusing to start ---


def test_data_file_with_serve_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    demo = tmp_path / "demo.db"
    assert main(["--data-file", str(demo), "serve"]) == 1
    captured = capsys.readouterr()
    assert "--data-file only applies to the menu" in captured.err
    assert f"pennytrack serve --db-file {demo}" in captured.err
    assert captured.out == ""
    assert opened == []
    assert not demo.exists()


def test_json_data_without_a_database_points_to_the_migration(
    default_paths: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    opened: list[FakeServer],
) -> None:
    database, json_file = default_paths
    json_file.parent.mkdir(parents=True)
    json_file.write_text(JSON_TEXT, encoding="utf-8")
    assert main(["serve"]) == 1
    captured = capsys.readouterr()
    assert "migrate-json" in captured.err
    assert captured.out == ""
    assert opened == []
    assert not database.exists()
    assert json_file.read_text(encoding="utf-8") == JSON_TEXT


def test_a_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    assert main(["serve", "--db-file", str(tmp_path)]) == 1
    assert "is a folder" in capsys.readouterr().err
    assert opened == []


def test_a_file_that_is_not_a_database_is_refused_and_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    path = tmp_path / "demo.json"
    path.write_text(JSON_TEXT, encoding="utf-8")
    assert main(["serve", "--db-file", str(path)]) == 1
    assert "not a SQLite database" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == JSON_TEXT
    assert opened == []


def test_a_damaged_database_is_reported_before_the_server_opens(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[FakeServer]
) -> None:
    path = tmp_path / "damaged.db"
    damaged = b"SQLite format 3\x00" + b"\xff" * 200
    path.write_bytes(damaged)
    assert main(["serve", "--db-file", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Error: ")
    assert captured.out == ""
    assert opened == []
    assert path.read_bytes() == damaged


@pytest.mark.parametrize(("port", "suggested"), [(8765, 8766), (65535, 65534)])
def test_a_busy_port_is_reported_with_another_to_try(
    port: int,
    suggested: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    busy = refuse(PortInUseError(f"Port {port} is already in use."))
    monkeypatch.setattr(web_server, "open_server", busy)
    args = ["serve", "--db-file", str(tmp_path / "web.db"), "--port", str(port)]
    assert main(args) == 1
    captured = capsys.readouterr()
    assert f"port {port} is already in use" in captured.err
    assert f"pennytrack serve --port {suggested}" in captured.err
    assert captured.out == ""


def test_other_network_errors_are_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    denied = refuse(PermissionError(13, "Permission denied"))
    monkeypatch.setattr(web_server, "open_server", denied)
    assert main(["serve", "--db-file", str(tmp_path / "web.db")]) == 1
    captured = capsys.readouterr()
    assert "cannot listen on 127.0.0.1:8765: Permission denied" in captured.err
    assert captured.out == ""


# --- The real server ---


def test_the_server_listens_on_127_0_0_1_only(tmp_path: Path) -> None:
    server = open_server(create_app(tmp_path / "web.db"), 0)
    try:
        assert server.effective_host == "127.0.0.1"
        assert int(server.effective_port) > 0
    finally:
        server.close()


def test_a_port_that_is_taken_is_refused(tmp_path: Path) -> None:
    with socket.socket() as other:
        other.bind((HOST, 0))
        other.listen()
        port = other.getsockname()[1]
        with pytest.raises(PortInUseError, match=f"Port {port} is already in use"):
            open_server(create_app(tmp_path / "web.db"), port)


@POSIX_ONLY
def test_serve_answers_requests_until_ctrl_c(tmp_path: Path) -> None:
    """Run the real command in its own process, as in Terminal."""
    port = free_port()
    database = tmp_path / "web.db"
    command = [sys.executable, "-m", "pennytrack", "serve"]
    process = subprocess.Popen(
        [*command, "--db-file", str(database), "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "HOME": str(tmp_path)},
        # Python only turns Ctrl+C into KeyboardInterrupt when SIGINT has not
        # been switched off, which some shells do for background jobs.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    # Without proxies, so a proxy setting on the computer cannot get in the way.
    browser = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    address = f"http://{HOST}:{port}"
    try:
        health = None
        deadline = time.monotonic() + 20
        while health is None and time.monotonic() < deadline:
            try:
                with browser.open(f"{address}/api/health", timeout=5) as reply:
                    health = json.load(reply)
            except OSError:
                time.sleep(0.1)
        with browser.open(f"{address}/", timeout=5) as reply:
            home_page = reply.read().decode("utf-8")
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=20)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    assert health == {"status": "ok"}
    assert "<h1>Dashboard</h1>" in home_page
    assert process.returncode == 0
    assert f"Open {address}/ in your browser." in out
    assert out.splitlines()[-1] == "PennyTrack stopped."
    assert err == ""
