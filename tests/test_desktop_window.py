"""Tests for the real window's own logic: the menu bar, the frame, the actions.

``desktop/window.py`` keeps what can be decided without pywebview or PyObjC in
plain Python, so these run on any system and in CI. The menu items are built
with a stand-in for AppKit here; the last tests build them with the real
AppKit and are skipped where it is not installed, so they run on the owner's
Mac. What only a person can see is in docs/manual-app-checklist.md.
"""

import inspect
import logging
import sys
from pathlib import Path
from typing import Any

import pytest

from pennytrack.desktop import window as desktop_window
from pennytrack.desktop.window import (
    ABOUT,
    MIN_VISIBLE,
    REPORT_A_PROBLEM,
    SEPARATOR,
    SETTINGS,
    SHOW_LOG_FILE,
    MenuActions,
    MenuItem,
    app_address,
    menu_bar,
    menu_entry,
    visible_enough,
    window_actions,
)

START_URL = "http://127.0.0.1:52000/launch/" + "A" * 43
OWN_ACTIONS = {ABOUT, SETTINGS, REPORT_A_PROBLEM, SHOW_LOG_FILE}


def items(*, has_log_file: bool = True) -> dict[str, MenuItem]:
    """Every menu item by its title."""
    found = {}
    for _, menu_items in menu_bar(has_log_file=has_log_file):
        for item in menu_items:
            if item is not SEPARATOR:
                found[item.title] = item
    return found


# --- The menu bar (docs/ui-design.md section 13.3) ---


def test_the_menus_and_their_order() -> None:
    titles = [title for title, _ in menu_bar(has_log_file=True)]
    assert titles == ["PennyTrack", "Edit", "View", "Window", "Help"]


def test_each_menu_lists_its_items_in_order() -> None:
    expected = {
        "PennyTrack": [
            "About PennyTrack",
            "Settings…",
            "Hide PennyTrack",
            "Hide Others",
            "Show All",
            "Quit PennyTrack",
        ],
        "Edit": ["Undo", "Redo", "Cut", "Copy", "Paste", "Select All"],
        "View": ["Reload", "Enter Full Screen"],
        "Window": ["Minimize", "Zoom", "Close"],
        "Help": ["Reporting a Problem", "Show Log File in Finder"],
    }
    for title, menu_items in menu_bar(has_log_file=True):
        names = [item.title for item in menu_items if item is not SEPARATOR]
        assert names == expected[title], title


@pytest.mark.parametrize(
    ("title", "key", "modifiers"),
    [
        ("Settings…", ",", set()),
        ("Hide PennyTrack", "h", set()),
        ("Hide Others", "h", {"option"}),
        ("Quit PennyTrack", "q", set()),
        ("Undo", "z", set()),
        ("Redo", "z", {"shift"}),
        ("Cut", "x", set()),
        ("Copy", "c", set()),
        ("Paste", "v", set()),
        ("Select All", "a", set()),
        ("Reload", "r", set()),
        ("Enter Full Screen", "f", {"control"}),
        ("Minimize", "m", set()),
        ("Close", "w", set()),
    ],
)
def test_the_shortcuts(title: str, key: str, modifiers: set[str]) -> None:
    item = items()[title]
    assert item.key == key
    assert item.modifiers == modifiers


def test_no_two_items_share_a_shortcut() -> None:
    shortcuts = [(item.key, item.modifiers) for item in items().values() if item.key]
    assert len(shortcuts) == len(set(shortcuts))


def test_every_item_does_one_thing() -> None:
    for item in items().values():
        assert (item.selector is None) is not (item.action is None), item.title
        if item.selector is not None:
            assert item.selector.endswith(":"), item.title
        else:
            assert item.action in OWN_ACTIONS, item.title


def test_quit_close_and_the_edit_items_use_the_standard_actions() -> None:
    found = items()
    assert found["Quit PennyTrack"].selector == "terminate:"
    assert found["Close"].selector == "performClose:"
    assert found["Reload"].selector == "reload:"
    for title, selector in [
        ("Undo", "undo:"),
        ("Redo", "redo:"),
        ("Cut", "cut:"),
        ("Copy", "copy:"),
        ("Paste", "paste:"),
        ("Select All", "selectAll:"),
    ]:
        assert found[title].selector == selector


def test_there_is_no_file_menu() -> None:
    assert "File" not in [title for title, _ in menu_bar(has_log_file=True)]


def test_show_log_file_only_when_there_is_a_log_file() -> None:
    assert "Show Log File in Finder" in items(has_log_file=True)
    assert "Show Log File in Finder" not in items(has_log_file=False)
    assert "Reporting a Problem" in items(has_log_file=False)


# --- Building the AppKit menu items, with a stand-in for AppKit ---


class FakeEntry:
    def __init__(self, title: str, action: str, key: str) -> None:
        self.title, self.action, self.key = title, action, key
        self.mask: int | None = None
        self.target: Any = None
        self.represented: Any = None

    def initWithTitle_action_keyEquivalent_(self, title, action, key):
        self.title, self.action, self.key = title, action, key
        return self

    def setKeyEquivalentModifierMask_(self, mask: int) -> None:
        self.mask = mask

    def setTarget_(self, target: Any) -> None:
        self.target = target

    def setRepresentedObject_(self, value: Any) -> None:
        self.represented = value


class FakeMenuItemClass:
    @staticmethod
    def alloc() -> FakeEntry:
        return FakeEntry("", "", "")

    @staticmethod
    def separatorItem() -> str:
        return "separator"


class FakeAppKit:
    NSMenuItem = FakeMenuItemClass
    NSEventModifierFlagCommand = 1
    NSEventModifierFlagOption = 2
    NSEventModifierFlagControl = 4


ACTIONS = MenuActions({})


def test_a_separator_becomes_a_separator_item() -> None:
    assert menu_entry(FakeAppKit, SEPARATOR, ACTIONS) == "separator"


def test_a_standard_item_goes_to_whatever_has_the_focus() -> None:
    entry = menu_entry(FakeAppKit, items()["Copy"], ACTIONS)
    assert (entry.title, entry.action, entry.key) == ("Copy", "copy:", "c")
    assert entry.mask == FakeAppKit.NSEventModifierFlagCommand
    assert entry.target is None


def test_shift_is_an_upper_case_key() -> None:
    entry = menu_entry(FakeAppKit, items()["Redo"], ACTIONS)
    assert entry.key == "Z"
    assert entry.mask == FakeAppKit.NSEventModifierFlagCommand


def test_option_and_control_are_added_to_command() -> None:
    hide_others = menu_entry(FakeAppKit, items()["Hide Others"], ACTIONS)
    assert hide_others.mask == 1 | 2
    full_screen = menu_entry(FakeAppKit, items()["Enter Full Screen"], ACTIONS)
    assert full_screen.mask == 1 | 4


def test_an_item_without_a_shortcut_sets_no_mask() -> None:
    entry = menu_entry(FakeAppKit, items()["Zoom"], ACTIONS)
    assert entry.key == ""
    assert entry.mask is None


def test_an_own_item_names_its_action_for_the_target() -> None:
    entry = menu_entry(FakeAppKit, items()["Settings…"], ACTIONS)
    assert entry.action == "runAction:"
    assert entry.target is ACTIONS
    assert entry.represented == SETTINGS


# --- PennyTrack's own actions ---


class FakeSender:
    def __init__(self, name: str) -> None:
        self._name = name

    def representedObject(self) -> str:
        return self._name


class FakeWebview:
    def __init__(self) -> None:
        self.loaded: list[str] = []

    def load_url(self, url: str) -> None:
        self.loaded.append(url)


def test_settings_opens_the_settings_page() -> None:
    webview = FakeWebview()
    window_actions(webview, START_URL, None).runAction_(FakeSender(SETTINGS))
    assert webview.loaded == ["http://127.0.0.1:52000/settings"]


def test_reporting_a_problem_opens_its_section_of_settings() -> None:
    webview = FakeWebview()
    window_actions(webview, START_URL, None).runAction_(FakeSender(REPORT_A_PROBLEM))
    assert webview.loaded == ["http://127.0.0.1:52000/settings#report-a-problem"]


def test_every_own_action_in_the_menus_exists() -> None:
    actions = window_actions(FakeWebview(), START_URL, None)
    named = {item.action for item in items().values() if item.action}
    assert named == set(actions.actions) == OWN_ACTIONS


def test_show_log_file_selects_it_in_finder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[Path] = []
    monkeypatch.setattr(desktop_window, "_show_in_finder", shown.append)
    log_file = tmp_path / "pennytrack.log"
    log_file.write_text("", encoding="utf-8")
    window_actions(FakeWebview(), START_URL, log_file).runAction_(
        FakeSender(SHOW_LOG_FILE)
    )
    missing = tmp_path / "missing.log"
    window_actions(FakeWebview(), START_URL, missing).runAction_(
        FakeSender(SHOW_LOG_FILE)
    )
    assert shown == [log_file]


def test_a_failing_action_is_logged_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken() -> None:
        raise RuntimeError("no window")

    with caplog.at_level(logging.ERROR, logger="pennytrack.desktop"):
        MenuActions({"broken": broken}).runAction_(FakeSender("broken"))
    assert "The menu action broken failed." in caplog.text


def test_the_home_address_comes_from_the_start_address() -> None:
    assert app_address(START_URL) == "http://127.0.0.1:52000/"
    assert app_address("http://127.0.0.1:8765/") == "http://127.0.0.1:8765/"


# --- Window position (FR-27) ---

MAIN = (0.0, 0.0, 1512.0, 944.0)
LEFT = (-1920.0, 0.0, 1920.0, 1080.0)


@pytest.mark.parametrize(
    ("frame", "screens", "visible"),
    [
        ((156.0, 72.0, 1200.0, 800.0), [MAIN], True),
        ((-1500.0, 100.0, 1200.0, 800.0), [MAIN, LEFT], True),
        ((-1500.0, 100.0, 1200.0, 800.0), [MAIN], False),
        ((3000.0, 3000.0, 1200.0, 800.0), [MAIN], False),
        ((1512.0 - MIN_VISIBLE, 0.0, 1200.0, 800.0), [MAIN], True),
        ((1512.0 - MIN_VISIBLE + 1, 0.0, 1200.0, 800.0), [MAIN], False),
        ((0.0, 944.0 - MIN_VISIBLE + 1, 1200.0, 800.0), [MAIN], False),
        ((156.0, 72.0, 1200.0, 800.0), [], False),
    ],
)
def test_a_window_must_be_mostly_on_a_screen(
    frame: tuple[float, float, float, float],
    screens: list[tuple[float, float, float, float]],
    visible: bool,
) -> None:
    assert visible_enough(frame, screens) is visible


# --- Preparing the window ---


class BrokenNative:
    @property
    def native(self) -> Any:
        raise RuntimeError("no native window")


def test_preparing_the_window_never_stops_the_app(
    caplog: pytest.LogCaptureFixture,
) -> None:
    prepare = desktop_window._Prepare(BrokenNative(), ACTIONS, has_log_file=True)
    with caplog.at_level(logging.ERROR, logger="pennytrack.desktop"):
        prepare.now()
    assert "could not be set" in caplog.text


def test_preparing_the_window_restores_the_frame_and_installs_the_menus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    done: list[Any] = []

    class Native:
        native = "the NSWindow"

    monkeypatch.setattr(desktop_window, "_restore_frame", done.append)
    monkeypatch.setattr(
        desktop_window, "_install_menu_bar", lambda menus, actions: done.append(menus)
    )
    desktop_window._Prepare(Native(), ACTIONS, has_log_file=False).now()
    assert done == ["the NSWindow", menu_bar(has_log_file=False)]


# --- The real AppKit (skipped where it is not installed) ---


def test_real_appkit_builds_every_menu_item() -> None:
    appkit = pytest.importorskip("AppKit")
    for _, menu_items in menu_bar(has_log_file=True):
        for item in menu_items:
            entry = menu_entry(appkit, item, ACTIONS)
            if item is SEPARATOR:
                assert entry.isSeparatorItem()
                continue
            assert entry.title() == item.title
            expected_key = item.key.upper() if "shift" in item.modifiers else item.key
            assert entry.keyEquivalent() == expected_key


def test_real_appkit_has_what_the_window_uses() -> None:
    appkit = pytest.importorskip("AppKit")
    for name in (
        "NSAboutPanelOptionApplicationName",
        "NSAboutPanelOptionApplicationVersion",
        "NSAboutPanelOptionVersion",
        "NSEventModifierFlagCommand",
        "NSEventModifierFlagControl",
        "NSEventModifierFlagOption",
        "NSMenu",
        "NSMenuItem",
        "NSScreen",
    ):
        assert hasattr(appkit, name), name
    pytest.importorskip("PyObjCTools.AppHelper")


# --- The save dialog for CSV export (FR-33) ---


@pytest.mark.parametrize(
    ("chosen", "expected"),
    [
        (None, None),
        ("", None),
        ("/Users/someone/Downloads/x.csv", Path("/Users/someone/Downloads/x.csv")),
        (("/tmp/a.csv",), Path("/tmp/a.csv")),
        (["/tmp/a.csv", "/tmp/b.csv"], Path("/tmp/a.csv")),
        ((), None),
    ],
)
def test_what_the_dialog_returns_becomes_one_path(
    chosen: Any, expected: Path | None
) -> None:
    assert desktop_window.chosen_path(chosen) == expected


def test_the_save_dialog_starts_in_downloads(home_folder: Path) -> None:
    assert desktop_window.downloads_folder() == home_folder / "Downloads"


@pytest.fixture
def home_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


class FakeFileDialogWindow:
    """Stands in for a pywebview window's create_file_dialog."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def create_file_dialog(self, dialog_type: Any, **options: Any) -> Any:
        self.calls.append((dialog_type, options))
        return self.answer


@pytest.fixture
def fake_webview(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A stand-in pywebview module, so the dialog code runs without it."""
    import enum
    import types

    module = types.ModuleType("webview")

    class FileDialog(enum.IntEnum):
        OPEN = 10
        FOLDER = 20
        SAVE = 30

    module.FileDialog = FileDialog  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "webview", module)
    return module


def test_the_save_dialog_suggests_the_name_in_downloads(
    fake_webview: Any, home_folder: Path
) -> None:
    files = desktop_window.NativeFiles()
    files.window = FakeFileDialogWindow("/Users/someone/Desktop/mine.csv")
    assert files.choose_save_path("pennytrack-export.csv") == Path(
        "/Users/someone/Desktop/mine.csv"
    )
    ((dialog_type, options),) = files.window.calls
    assert dialog_type == fake_webview.FileDialog.SAVE
    assert options == {
        "directory": str(home_folder / "Downloads"),
        "save_filename": "pennytrack-export.csv",
    }


def test_a_cancelled_save_dialog_gives_none(fake_webview: Any) -> None:
    files = desktop_window.NativeFiles()
    files.window = FakeFileDialogWindow(None)
    assert files.choose_save_path("pennytrack-export.csv") is None


def test_no_dialog_before_the_window_exists(
    caplog: pytest.LogCaptureFixture,
) -> None:
    files = desktop_window.PyWebviewWindow().desktop_actions()
    with caplog.at_level(logging.ERROR, logger="pennytrack.desktop"):
        assert files.choose_save_path("pennytrack-export.csv") is None
    assert "before the window existed" in caplog.text


def test_installed_pywebview_has_the_save_dialog() -> None:
    webview = pytest.importorskip("webview")
    assert webview.FileDialog.SAVE
    options = inspect.signature(webview.Window.create_file_dialog).parameters
    for name in ("dialog_type", "directory", "save_filename"):
        assert name in options, name


# --- Show in Finder (FR-31) ---


@pytest.fixture
def fake_app_helper(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """A stand-in for PyObjCTools.AppHelper that records callAfter."""
    import types

    called: list[tuple[Any, ...]] = []
    package = types.ModuleType("PyObjCTools")
    helper = types.ModuleType("PyObjCTools.AppHelper")
    helper.callAfter = lambda function, *args: called.append((function, *args))  # type: ignore[attr-defined]
    package.AppHelper = helper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PyObjCTools", package)
    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", helper)
    return called


def test_show_in_finder_runs_on_the_main_thread(
    fake_app_helper: list[tuple[Any, ...]], tmp_path: Path
) -> None:
    desktop_window.NativeFiles().show_in_finder(tmp_path)
    assert fake_app_helper == [(desktop_window._show_in_finder, tmp_path)]


# --- The open dialog for the 1.0 import (FR-32) ---


def test_the_open_dialog_asks_for_one_file_from_home(
    fake_webview: Any, home_folder: Path
) -> None:
    files = desktop_window.NativeFiles()
    files.window = FakeFileDialogWindow(("/Users/someone/expenses.json",))
    chosen = files.choose_open_path(("JSON files (*.json)",))
    assert chosen == Path("/Users/someone/expenses.json")
    ((dialog_type, options),) = files.window.calls
    assert dialog_type == fake_webview.FileDialog.OPEN
    assert options == {
        "directory": str(home_folder),
        "allow_multiple": False,
        "file_types": ("JSON files (*.json)",),
    }


def test_a_cancelled_open_dialog_gives_none(fake_webview: Any) -> None:
    files = desktop_window.NativeFiles()
    files.window = FakeFileDialogWindow(None)
    assert files.choose_open_path(("JSON files (*.json)",)) is None


def test_no_open_dialog_before_the_window_exists() -> None:
    files = desktop_window.PyWebviewWindow().desktop_actions()
    assert files.choose_open_path(("JSON files (*.json)",)) is None


def test_installed_pywebview_accepts_the_1_0_file_type() -> None:
    pytest.importorskip("webview")
    from webview.util import parse_file_type

    from pennytrack.web.import_1_0 import JSON_FILE_TYPES

    for file_type in JSON_FILE_TYPES:
        assert parse_file_type(file_type) == ("JSON files", "*.json")
