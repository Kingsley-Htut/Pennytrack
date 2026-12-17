"""PennyTrack's local web app (ADR 0005, ADR 0013).

The web layer only reads requests, calls services and shapes responses.
"""

from pennytrack.web.app import create_app

__all__ = ["create_app"]
