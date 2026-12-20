"""Run PennyTrack with ``python -m pennytrack``.

From a terminal this is the 1.0 menu and the commands (``pennytrack.cli``).
Inside the built PennyTrack.app it opens the app's window instead: Briefcase
starts the app by running this module, because the app is named
``pennytrack`` (ADR 0028).
"""

import sys
from collections.abc import Sequence
from pathlib import Path

from pennytrack.desktop.bundle import running_in_app_bundle

PACKAGE_FILE = Path(__file__)


def main(
    argv: Sequence[str] | None = None, *, package_file: Path = PACKAGE_FILE
) -> int:
    """Open the app's window inside PennyTrack.app, else run the menu.

    Returns the exit code. ``package_file`` is where this module lives;
    tests pass another path to stand for the app.
    """
    if running_in_app_bundle(package_file):
        # Imported only here, so the menu and commands never load the shell.
        from pennytrack.desktop.__main__ import main as open_app

        return open_app(argv)
    from pennytrack.cli import main as run_cli

    return run_cli(argv)


if __name__ == "__main__":
    sys.exit(main())
