"""Open PennyTrack in its own window: ``python -m pennytrack.desktop``.

This is how the app runs from ``.venv`` while it is being built. The packaged
PennyTrack.app is to start the same ``main()`` (Step 19). ``--data-folder``
points it at another folder, so it can be tried without touching
~/.pennytrack.

Arguments it does not know are ignored and named in the app's log, because
macOS and launchers can add their own, such as ``-psn_0_12345`` or
``-NSDocumentRevisionsDebugMode YES``. Stopping on them would end the app
before any window, with the message only in the system log (Step 21).
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from pennytrack.desktop.shell import Window, run_app


def build_parser() -> argparse.ArgumentParser:
    """Return the parser for the app's few options."""
    parser = argparse.ArgumentParser(
        prog="python -m pennytrack.desktop",
        description="Open PennyTrack in its own window (the Mac app).",
    )
    parser.add_argument(
        "--data-folder",
        type=Path,
        default=None,
        help=(
            "use this folder for the database and backups instead of "
            "~/.pennytrack, for trying the app without touching your data"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None, window: Window | None = None) -> int:
    """Run the app and return its exit code. Tests pass a fake ``window``."""
    args, unknown = build_parser().parse_known_args(argv)
    data_folder = args.data_folder
    if data_folder is not None:
        data_folder = data_folder.expanduser().absolute()
    if window is None:
        from pennytrack.desktop.window import PyWebviewWindow

        window = PyWebviewWindow()
    return run_app(window, data_folder=data_folder, ignored_arguments=unknown)


if __name__ == "__main__":
    sys.exit(main())
