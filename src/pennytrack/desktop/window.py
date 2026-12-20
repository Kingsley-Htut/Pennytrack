"""The real window and alerts, with pywebview and PyObjC (ADR 0024).

This is the only module that imports pywebview or PyObjC, and it imports them
only inside the methods that need them, so importing it costs nothing and
works where they are not installed (ADR 0027). The shell tests use a fake
window instead.

Checked against pywebview 6.2.1 (the version pinned in
requirements-desktop.txt):

- ``create_window(text_select=...)`` is False by default, which would stop
  every page's text from being selected or copied, so it is switched on.
- ``start(private_mode=True)``, the default, keeps cookies in memory only, so
  the launch cookie ends with the app (ADR 0026).
- Links to other websites open in the default browser by default
  (``webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"]``, FR-30).
- Returning False from a ``closing`` handler cancels the close. The Quit menu
  item would otherwise end the process from inside macOS without returning
  here, which would skip the shell's clean shutdown.
"""

import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger("pennytrack.desktop")

TITLE = "PennyTrack"
FIRST_SIZE = (1200, 800)
MIN_SIZE = (800, 600)
# The window stays hidden until its first page has loaded, so it never shows
# an empty or half-drawn page. After this many seconds it is shown anyway.
SHOW_AT_LATEST = 5.0


class PyWebviewWindow:
    """The app's native window and alerts, for ``desktop.shell.run_app``."""

    def show_app(self, start_url: str) -> None:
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
        reveal = _Reveal(window)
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


def _close_cleanly(window: Any) -> Any:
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
    """Open a Finder window with ``path`` selected."""
    import AppKit

    url = AppKit.NSURL.fileURLWithPath_(str(path))
    AppKit.NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([url])
