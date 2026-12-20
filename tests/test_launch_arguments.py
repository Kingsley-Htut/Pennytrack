"""Arguments the app does not know are ignored and logged (Step 21).

macOS and launchers can start an app with arguments of their own, such as
``-psn_0_12345`` (older macOS) or ``-NSDocumentRevisionsDebugMode YES``
(Xcode). Inside PennyTrack.app an unknown argument used to stop the app
before any window, with the message only in the system log (ADR 0028). Now
the app opens as usual and its log names what it ignored. ``--data-folder``
and ``--help`` work as before.
"""

from pathlib import Path

import pytest

from pennytrack.app_log import LOG_FILE_NAME
from pennytrack.desktop import __main__ as desktop_main


class FakeMac:
    """The Mac app's actions; these tests never use them."""

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return None

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        return None

    def show_in_finder(self, path: Path) -> None:
        return None


class FakeWindow:
    """Stands in for the real window: it opens and closes at once."""

    def __init__(self) -> None:
        self.opened: list[str] = []
        self.errors: list[tuple[str, str, Path | None]] = []

    def show_app(self, start_url: str, log_file: Path | None) -> None:
        self.opened.append(start_url)

    def show_error(self, title: str, message: str, log_file: Path | None) -> None:
        self.errors.append((title, message, log_file))

    def show_warning(self, title: str, message: str) -> None:
        return None

    def desktop_actions(self) -> FakeMac:
        return FakeMac()


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point HOME at a temporary folder: the app's default folders go there."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    return fake_home


def log_text(home: Path) -> str:
    """Return the app's log, in its default folder under HOME."""
    path = home / "Library" / "Logs" / "PennyTrack" / LOG_FILE_NAME
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "argv",
    [
        ["-psn_0_12345"],
        ["-NSDocumentRevisionsDebugMode", "YES"],
        ["--no-such-option"],
        ["stray"],
    ],
    ids=["process serial number", "Xcode option", "unknown option", "stray word"],
)
def test_unknown_arguments_are_ignored_and_the_app_opens(
    home: Path, argv: list[str]
) -> None:
    window = FakeWindow()
    assert desktop_main.main(argv, window=window) == 0
    assert len(window.opened) == 1
    assert window.errors == []
    assert f"Ignored launch arguments it does not know: {' '.join(argv)}" in (
        log_text(home)
    )


def test_known_and_unknown_arguments_together(home: Path, tmp_path: Path) -> None:
    data = tmp_path / "data"
    window = FakeWindow()
    argv = ["-NSDocumentRevisionsDebugMode", "YES", "--data-folder", str(data)]
    assert desktop_main.main(argv, window=window) == 0
    assert (data / "pennytrack.db").is_file()
    assert not (home / ".pennytrack").exists()
    ignored = "Ignored launch arguments it does not know: "
    (line,) = [line for line in log_text(home).splitlines() if ignored in line]
    assert line.endswith(ignored + "-NSDocumentRevisionsDebugMode YES")


def test_nothing_is_logged_as_ignored_without_unknown_arguments(home: Path) -> None:
    assert desktop_main.main([], window=FakeWindow()) == 0
    assert "Ignored" not in log_text(home)


def test_help_still_explains_the_option(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit) as stopped:
        desktop_main.main(["--help"], window=FakeWindow())
    assert stopped.value.code == 0
    assert "--data-folder" in capsys.readouterr().out
