"""What the web app can ask of the Mac app when it runs inside it (ADR 0026).

Where this fits: the web layer never imports the desktop package. Instead
the Mac app's shell gives ``create_app()`` a small object with the few Mac
things a page needs, such as the save dialog, under ``DESKTOP_ACTIONS``. In
browser mode (``pennytrack serve``) there is none, and the pages work as in
2.0.
"""

from pathlib import Path
from typing import Protocol

from flask import current_app

DESKTOP_ACTIONS = "DESKTOP_ACTIONS"


class DesktopActions(Protocol):
    """The Mac things the pages can ask for. ``desktop.window`` provides them."""

    def choose_save_path(self, suggested_name: str) -> Path | None:
        """Ask where to save a file, with the Mac's save dialog.

        Returns the chosen path, or None if the dialog was cancelled. The
        dialog itself asks before an existing file is replaced.
        """


def desktop_actions() -> DesktopActions | None:
    """Return the Mac app's actions, or None in browser mode."""
    return current_app.config.get(DESKTOP_ACTIONS)
