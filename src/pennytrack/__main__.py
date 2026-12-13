"""Allow running PennyTrack with ``python -m pennytrack``."""

import sys

from pennytrack.cli import main

if __name__ == "__main__":
    sys.exit(main())
