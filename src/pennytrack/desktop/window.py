"""The real window, menu bar and alerts, with pywebview and PyObjC (ADR 0024).

This is the only module that imports pywebview or PyObjC, and it imports them
only inside the functions that need them, so importing it costs nothing and
works where they are not installed (ADR 0027). What can be decided without
them, such as the menu bar's items and whether a window is on a screen, is
plain Python, so the tests check it on any system.

Checked against pywebview 6.2.1 (the version pinned in
requirements-desktop.txt):

- ``create_window(text_select=...)`` is False by default, which would stop
  every page's text from being selected or copied, so it is switched on.
- ``start(private_mode=True)``, the default, keeps cookies in memory only, so
  the launch cookie ends with the app (ADR 0026).
- Links with ``target="_blank"`` open in the default browser
  (``webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"]``). Other links load
  in the window, so every link to another website has ``target="_blank"``
  (FR-30, tests/test_outside_links.py).
- Returning False from a ``closing`` handler cancels the close. The Quit menu
  item would otherwise end the process from inside macOS without returning
  here, which would skip the shell's clean shutdown.
- Its own menu items cannot have keyboard shortcuts, and its default menus
  have no Undo, Redo, Window or Help menu. So the menu bar is built here with
  AppKit, once the window exists, and replaces pywebview's.
- AppKit must be used on the main thread. pywebview's own calls see to
  that; "Show in Finder", asked for by a page on one of the server's
  threads, uses ``AppHelper.callAfter``.
- A file field opens the Mac's open panel, limited to the field's file
  types, so CSV import works as in a browser. Downloads do not: they are off
  by default, and when switched on pywebview fetches the file again without
  the window's cookie, which the launch secret refuses. So CSV export asks
  for a place with ``create_file_dialog(FileDialog.SAVE)`` here, and the web
  app writes the file itself (web/desktop.py).
"""

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pennytrack import __version__

logger = logging.getLogger("pennytrack.desktop")

TITLE = "PennyTrack"
FIRST_SIZE = (1200, 800)
MIN_SIZE = (800, 600)
# The window stays hidden until its first page has loaded, so it never shows
# an empty or half-drawn page. After this many seconds it is shown anyway.
SHOW_AT_LATEST = 5.0
# macOS saves the window's size and position under this name, in the app's
# preferences, and restores them at the next launch (FR-27).
FRAME_NAME = "PennyTrack window"
# How much of the window, in points each way, must be on a screen to count as
# visible. With less than this, the window is centred instead.
MIN_VISIBLE = 100
SETTINGS_PAGE = "settings"
REPORT_A_PROBLEM_PAGE = "settings#report-a-problem"

# PennyTrack's own menu actions, by name.
ABOUT = "about"
SETTINGS = "settings"
REPORT_A_PROBLEM = "report-a-problem"
SHOW_LOG_FILE = "show-log-file"

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class MenuItem:
    """One menu item.

    ``selector`` is a standard macOS action, sent to whatever has the focus
    (the page, a text field or the window), so it behaves as in any Mac app.
    ``action`` names one of PennyTrack's own actions instead. ``key`` is the
    shortcut's key, pressed with Command and any ``modifiers`` ("shift",
    "option", "control").
    """

    title: str
    selector: str | None = None
    action: str | None = None
    key: str = ""
    modifiers: frozenset[str] = frozenset()


# A line between groups of items.
SEPARATOR = None

Menu = tuple[str, tuple[MenuItem | None, ...]]


def menu_bar(*, has_log_file: bool) -> tuple[Menu, ...]:
    """Return the app's menus, as docs/ui-design.md section 13.3 lists them.

    "Show Log File in Finder" is left out when there is no log file.
    """
    help_items: tuple[MenuItem | None, ...] = (
        MenuItem("Reporting a Problem", action=REPORT_A_PROBLEM),
    )
    if has_log_file:
        help_items += (MenuItem("Show Log File in Finder", action=SHOW_LOG_FILE),)
    return (
        (
            TITLE,
            (
                MenuItem(f"About {TITLE}", action=ABOUT),
                SEPARATOR,
                MenuItem("Settings…", action=SETTINGS, key=","),
                SEPARATOR,
                MenuItem(f"Hide {TITLE}", selector="hide:", key="h"),
                MenuItem(
                    "Hide Others",
                    selector="hideOtherApplications:",
                    key="h",
                    modifiers=frozenset({"option"}),
                ),
                MenuItem("Show All", selector="unhideAllApplications:"),
                SEPARATOR,
                MenuItem(f"Quit {TITLE}", selector="terminate:", key="q"),
            ),
        ),
        (
            "Edit",
            (
                MenuItem("Undo", selector="undo:", key="z"),
                MenuItem(
                    "Redo", selector="redo:", key="z", modifiers=frozenset({"shift"})
                ),
                SEPARATOR,
                MenuItem("Cut", selector="cut:", key="x"),
                MenuItem("Copy", selector="copy:", key="c"),
                MenuItem("Paste", selector="paste:", key="v"),
                MenuItem("Select All", selector="selectAll:", key="a"),
            ),
        ),
        (
            "View",
            (
                MenuItem("Reload", selector="reload:", key="r"),
                SEPARATOR,
                MenuItem(
                    "Enter Full Screen",
                    selector="toggleFullScreen:",
                    key="f",
                    modifiers=frozenset({"control"}),
                ),
            ),
        ),
        (
            "Window",
            (
                MenuItem("Minimize", selector="performMiniaturize:", key="m"),
                MenuItem("Zoom", selector="performZoom:"),
                SEPARATOR,
                MenuItem("Close", selector="performClose:", key="w"),
            ),
        ),
        ("Help", help_items),
    )


def app_address(start_url: str) -> str:
    """Return the app's home address, such as http://127.0.0.1:52000/."""
    parts = urlsplit(start_url)
    return f"{parts.scheme}://{parts.netloc}/"


def visible_enough(frame: Rect, screens: Sequence[Rect]) -> bool:
    """True when MIN_VISIBLE points each way of ``frame`` are on one screen.

    Rectangles are (x, y, width, height) in the same coordinates, as macOS
    gives them for windows and screens.
    """
    x, y, width, height = frame
    for screen_x, screen_y, screen_width, screen_height in screens:
        across = min(x + width, screen_x + screen_width) - max(x, screen_x)
        down = min(y + height, screen_y + screen_height) - max(y, screen_y)
        if across >= MIN_VISIBLE and down >= MIN_VISIBLE:
            return True
    return False


class MenuActions:
    """Runs PennyTrack's own menu actions for one window.

    AppKit calls ``runAction_`` (the selector ``runAction:``) with the menu
    item, whose represented object is the action's name. The functions are
    passed in, so the tests check the wiring without a real window.
    """

    def __init__(self, actions: dict[str, Callable[[], None]]) -> None:
        self.actions = actions

    # The name is AppKit's: "runAction_" is the selector "runAction:".
    def runAction_(self, sender: Any) -> None:
        """Run the action named by the menu item. A failure is only logged."""
        name = str(sender.representedObject())
        try:
            self.actions[name]()
        except Exception:
            logger.exception("The menu action %s failed.", name)


def downloads_folder() -> Path:
    """Return ~/Downloads, where the save dialog starts."""
    return Path.home() / "Downloads"


def chosen_path(chosen: Any) -> Path | None:
    """Turn what pywebview's file dialog returns into one path, or None.

    pywebview 6.2.1 returns the path as text for a save dialog on macOS, and
    a sequence of paths for an open dialog; None means cancelled.
    """
    if chosen is None:
        return None
    if isinstance(chosen, str):
        return Path(chosen) if chosen else None
    paths = [str(path) for path in chosen]
    return Path(paths[0]) if paths and paths[0] else None


class NativeFiles:
    """The Mac actions the pages can use (web/desktop.py), for one window.

    The local server starts before the window exists, so the window is set
    once it does. The server's threads call these; pywebview shows the
    dialog on the main thread and waits for the answer.
    """

    def __init__(self) -> None:
        self.window: Any = None

    def choose_save_path(self, suggested_name: str) -> Path | None:
        """Ask where to save a file, starting in Downloads; None if cancelled."""
        if self.window is None:
            logger.error("The save dialog was asked for before the window existed.")
            return None
        import webview

        chosen = self.window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=str(downloads_folder()),
            save_filename=suggested_name,
        )
        return chosen_path(chosen)

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        """Ask for one file to open, from the home folder; None if cancelled."""
        if self.window is None:
            logger.error("The open dialog was asked for before the window existed.")
            return None
        import webview

        chosen = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=str(Path.home()),
            allow_multiple=False,
            file_types=file_types,
        )
        return chosen_path(chosen)

    def show_in_finder(self, path: Path) -> None:
        """Open Finder on ``path``; safe from any thread (it runs on the main one)."""
        from PyObjCTools import AppHelper

        AppHelper.callAfter(_show_in_finder, path)


class PyWebviewWindow:
    """The app's native window, menu bar and alerts, for ``desktop.shell``."""

    def __init__(self) -> None:
        # AppKit does not keep a menu item's target alive, so this does.
        self._menu_actions: MenuActions | None = None
        self._files = NativeFiles()

    def desktop_actions(self) -> NativeFiles:
        """Return the Mac actions for the pages, such as the save dialog."""
        return self._files

    def show_app(self, start_url: str, log_file: Path | None) -> None:
        """Open the window on ``start_url`` and return once it has closed.

        Must be called on the main thread, as macOS requires for windows.
        """
        import webview

        window = webview.create_window(
            TITLE,
            url=start_url,
            width=FIRST_SIZE[0],
            height=FIRST_SIZE[1],
            min_size=MIN_SIZE,
            hidden=True,
            text_select=True,
        )
        self._files.window = window
        self._menu_actions = window_actions(window, start_url, log_file)
        reveal = _Reveal(window)
        prepare = _Prepare(
            window, self._menu_actions, has_log_file=log_file is not None
        )
        window.events.shown += prepare.soon
        window.events.loaded += reveal.now
        window.events.closed += reveal.cancel
        window.events.closing += _close_cleanly(window)
        webview.start(reveal.at_the_latest, private_mode=True)

    def show_error(self, title: str, message: str, log_file: Path | None) -> None:
        """Show a critical alert with Quit, and Show Log File when there is one."""
        if log_file is None or not log_file.exists():
            _alert(title, message, ["Quit"], critical=True)
        elif _alert(title, message, ["Quit", "Show Log File"], critical=True) == 1:
            _show_in_finder(log_file)

    def show_warning(self, title: str, message: str) -> None:
        """Show a warning alert with an OK button."""
        _alert(title, message, ["OK"], critical=False)


def window_actions(window: Any, start_url: str, log_file: Path | None) -> MenuActions:
    """Return PennyTrack's own menu actions for ``window``."""
    home = app_address(start_url)

    def open_page(path: str) -> Callable[[], None]:
        return lambda: window.load_url(home + path)

    return MenuActions(
        {
            ABOUT: _show_about,
            SETTINGS: open_page(SETTINGS_PAGE),
            REPORT_A_PROBLEM: open_page(REPORT_A_PROBLEM_PAGE),
            SHOW_LOG_FILE: lambda: _show_log_file(log_file),
        }
    )


class _Prepare:
    """Sets up the hidden window before it is shown: its frame and the menu bar."""

    def __init__(
        self, window: Any, actions: MenuActions, *, has_log_file: bool
    ) -> None:
        self._window = window
        self._actions = actions
        self._has_log_file = has_log_file

    def soon(self) -> None:
        """Ask the main thread to prepare the window. pywebview calls this."""
        from PyObjCTools import AppHelper

        AppHelper.callAfter(self.now)

    def now(self) -> None:
        """Restore the window's frame and put up the menu bar (main thread)."""
        try:
            _restore_frame(self._window.native)
            _install_menu_bar(menu_bar(has_log_file=self._has_log_file), self._actions)
        except Exception:
            # The window still works without them; the log says what failed.
            logger.exception("The window's size or the menu bar could not be set.")


class _Reveal:
    """Shows the hidden window once: when its first page loads, or at the latest."""

    def __init__(self, window: Any) -> None:
        self._window = window
        self._done = threading.Event()
        self._lock = threading.Lock()

    def now(self) -> None:
        """Show the window, unless it was already shown or has closed."""
        with self._lock:
            if self._done.is_set():
                return
            self._done.set()
        if self._window.events.closed.is_set():
            return
        try:
            self._window.show()
        except Exception:
            logger.exception("The window could not be shown.")

    def cancel(self) -> None:
        """Never show the window: it has closed."""
        self._done.set()

    def at_the_latest(self) -> None:
        """Wait for the first page, then show the window even if it never came."""
        if not self._done.wait(SHOW_AT_LATEST):
            logger.warning(
                "The first page took more than %g seconds; showing the window.",
                SHOW_AT_LATEST,
            )
            self.now()


def _close_cleanly(window: Any) -> Callable[[], bool]:
    """Make closing the window and quitting both end the window's main loop.

    The close button, Cmd+W and Quit PennyTrack all ask the ``closing``
    handlers first. Cancelling and closing the window ourselves ends
    ``webview.start()``, so the shell then stops the server and releases the
    lock (FR-28).
    """

    def on_closing() -> bool:
        window.destroy()
        return False

    return on_closing


def _restore_frame(nswindow: Any) -> None:
    """Put the window where it was last time, or centre it if that is off-screen.

    macOS saves the frame under FRAME_NAME whenever the window moves or is
    resized, and ``setFrameUsingName_`` restores it.
    """
    import AppKit

    restored = bool(nswindow.setFrameUsingName_(FRAME_NAME))
    nswindow.setFrameAutosaveName_(FRAME_NAME)
    screens = [_rect(screen.visibleFrame()) for screen in AppKit.NSScreen.screens()]
    if restored and not visible_enough(_rect(nswindow.frame()), screens):
        logger.info("The saved window position is off-screen; centring the window.")
        nswindow.center()


def _rect(frame: Any) -> Rect:
    """Turn an AppKit rectangle into (x, y, width, height)."""
    return (frame.origin.x, frame.origin.y, frame.size.width, frame.size.height)


def _install_menu_bar(menus: Sequence[Menu], actions: MenuActions) -> None:
    """Build ``menus`` with AppKit and make them the app's menu bar."""
    import AppKit

    app = AppKit.NSApplication.sharedApplication()
    bar = AppKit.NSMenu.alloc().initWithTitle_("")
    for title, items in menus:
        menu = AppKit.NSMenu.alloc().initWithTitle_(title)
        holder = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, None, ""
        )
        holder.setSubmenu_(menu)
        bar.addItem_(holder)
        for item in items:
            menu.addItem_(menu_entry(AppKit, item, actions))
        if title == "Window":
            app.setWindowsMenu_(menu)
        elif title == "Help":
            app.setHelpMenu_(menu)
    app.setMainMenu_(bar)


def menu_entry(appkit: Any, item: MenuItem | None, actions: MenuActions) -> Any:
    """Return the AppKit menu item for ``item`` (a separator for None)."""
    if item is None:
        return appkit.NSMenuItem.separatorItem()
    # AppKit reads an upper-case key as Shift plus that key.
    key = item.key.upper() if "shift" in item.modifiers else item.key
    entry = appkit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        item.title, item.selector or "runAction:", key
    )
    if key:
        mask = appkit.NSEventModifierFlagCommand
        if "option" in item.modifiers:
            mask |= appkit.NSEventModifierFlagOption
        if "control" in item.modifiers:
            mask |= appkit.NSEventModifierFlagControl
        entry.setKeyEquivalentModifierMask_(mask)
    if item.action is not None:
        entry.setTarget_(actions)
        entry.setRepresentedObject_(item.action)
    return entry


def _show_about() -> None:
    """Show the standard About panel with PennyTrack's name and version (FR-37)."""
    import AppKit

    app = AppKit.NSApplication.sharedApplication()
    app.orderFrontStandardAboutPanelWithOptions_(
        {
            AppKit.NSAboutPanelOptionApplicationName: TITLE,
            AppKit.NSAboutPanelOptionApplicationVersion: __version__,
            AppKit.NSAboutPanelOptionVersion: __version__,
        }
    )


def _show_log_file(log_file: Path | None) -> None:
    """Select the log file in Finder, if there is one."""
    if log_file is not None and log_file.exists():
        _show_in_finder(log_file)


def _alert(title: str, message: str, buttons: list[str], *, critical: bool) -> int:
    """Show a native alert and return the index of the button pressed."""
    import AppKit

    app = AppKit.NSApplication.sharedApplication()
    # A Dock icon and the keyboard focus, so the alert is not hidden behind
    # other apps.
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    app.activateIgnoringOtherApps_(True)
    alert = AppKit.NSAlert.alloc().init()
    alert.setMessageText_(title)
    alert.setInformativeText_(message)
    alert.setAlertStyle_(
        AppKit.NSAlertStyleCritical if critical else AppKit.NSAlertStyleWarning
    )
    for button in buttons:
        alert.addButtonWithTitle_(button)
    return int(alert.runModal()) - int(AppKit.NSAlertFirstButtonReturn)


def _show_in_finder(path: Path) -> None:
    """Open a Finder window: a folder's contents, or a file selected.

    Opening a folder, instead of selecting it, also works for ~/.pennytrack,
    which Finder hides because its name starts with a dot.
    """
    import AppKit

    url = AppKit.NSURL.fileURLWithPath_(str(path))
    workspace = AppKit.NSWorkspace.sharedWorkspace()
    if path.is_dir():
        workspace.openURL_(url)
    else:
        workspace.activateFileViewerSelectingURLs_([url])
