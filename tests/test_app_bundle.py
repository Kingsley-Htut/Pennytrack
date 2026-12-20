"""How ``python -m pennytrack`` chooses between the app and the menu (ADR 0028).

Briefcase starts the built PennyTrack.app by running ``python -m pennytrack``.
Inside the app that must open the window; everywhere else it stays the 1.0
menu. These tests use paths only, with stand-ins for the window and the menu.
"""

import subprocess
import sys
from pathlib import Path

import pytest

import pennytrack
import pennytrack.__main__ as entry
from pennytrack.desktop.bundle import running_in_app_bundle

IN_APP = Path("/Applications/PennyTrack.app/Contents/Resources/app/pennytrack")
IN_BUILD = Path(
    "/Users/kingsley/Developer/Pennytrack/build/pennytrack/macos/app/"
    "PennyTrack.app/Contents/Resources/app/pennytrack"
)


@pytest.mark.parametrize(
    "package_file",
    [
        IN_APP / "__main__.py",
        IN_BUILD / "__main__.py",
        IN_APP / "__init__.py",
        str(IN_APP / "__main__.py"),
        Path("/Volumes/Spare Disk/My Apps/Penny Track.app")
        / "Contents/Resources/app/pennytrack/__main__.py",
    ],
)
def test_a_file_of_the_package_inside_an_app_counts(package_file) -> None:
    assert running_in_app_bundle(package_file)


@pytest.mark.parametrize(
    "package_file",
    [
        "/Users/kingsley/Developer/Pennytrack/src/pennytrack/__main__.py",
        "/Users/kingsley/Developer/Pennytrack/.venv/lib/python3.12/"
        "site-packages/pennytrack/__main__.py",
        # The same folders, but not inside an app.
        "/Users/kingsley/Contents/Resources/app/pennytrack/__main__.py",
        # A folder named only ".app".
        "/.app/Contents/Resources/app/pennytrack/__main__.py",
        # Installed as a requirement of another app, not as the app's code.
        "/Applications/Other.app/Contents/Resources/app_packages/pennytrack/"
        "__main__.py",
        # Another app's own code.
        "/Applications/Other.app/Contents/Resources/app/other/__main__.py",
        # A module of a subpackage, one folder too deep.
        str(IN_APP / "desktop" / "__main__.py"),
        # Folders in another case.
        "/Applications/PennyTrack.app/contents/resources/app/pennytrack/__main__.py",
        "pennytrack/__main__.py",
        "__main__.py",
        "",
    ],
)
def test_any_other_file_does_not_count(package_file: str) -> None:
    assert not running_in_app_bundle(package_file)


def test_the_package_running_these_tests_is_not_in_an_app() -> None:
    assert entry.PACKAGE_FILE == Path(entry.__file__)
    assert not running_in_app_bundle(entry.PACKAGE_FILE)


class Recorder:
    """Stands in for the window or the menu and remembers how it was called."""

    def __init__(self, exit_code: int) -> None:
        self.exit_code = exit_code
        self.calls: list[object] = []

    def __call__(self, argv=None) -> int:
        self.calls.append(argv)
        return self.exit_code


@pytest.fixture
def stand_ins(monkeypatch: pytest.MonkeyPatch) -> tuple[Recorder, Recorder]:
    """Replace the app's and the menu's main functions; return (app, menu)."""
    import pennytrack.cli
    import pennytrack.desktop.__main__

    app, menu = Recorder(3), Recorder(4)
    monkeypatch.setattr(pennytrack.desktop.__main__, "main", app)
    monkeypatch.setattr(pennytrack.cli, "main", menu)
    return app, menu


def test_inside_the_app_it_opens_the_window(stand_ins) -> None:
    app, menu = stand_ins
    code = entry.main(["--data-folder", "/tmp/x"], package_file=IN_APP / "a.py")
    assert code == 3
    assert app.calls == [["--data-folder", "/tmp/x"]]
    assert menu.calls == []


def test_the_app_reads_its_own_arguments_when_given_none(stand_ins) -> None:
    app, _ = stand_ins
    entry.main(package_file=IN_BUILD / "__main__.py")
    assert app.calls == [None]


def test_outside_the_app_it_runs_the_menu(stand_ins) -> None:
    app, menu = stand_ins
    code = entry.main(["--version"])
    assert code == 4
    assert menu.calls == [["--version"]]
    assert app.calls == []


def test_the_menu_still_answers_version(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"pennytrack {pennytrack.__version__}"


def test_python_m_pennytrack_is_still_the_menu() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pennytrack", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"pennytrack {pennytrack.__version__}"


def test_the_menu_does_not_load_the_desktop_shell() -> None:
    code = (
        "import sys, pennytrack.__main__; "
        "print(sorted(name for name in sys.modules "
        "if name.startswith(('pennytrack.desktop.', 'webview', 'AppKit'))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "['pennytrack.desktop.bundle']"
