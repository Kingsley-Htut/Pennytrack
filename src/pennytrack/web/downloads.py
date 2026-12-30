"""The downloads: the CSV file, which the page and the API share (FR-10), and the
complete export (FR-54).
"""

from collections.abc import Iterable

from flask import Response

from pennytrack.export import DEFAULT_EXPORT_NAME, csv_bytes
from pennytrack.models import Expense


def csv_download(expenses: Iterable[Expense]) -> Response:
    """Return expenses as a CSV file download. Nothing is written on the server."""
    return _download(csv_bytes(expenses), DEFAULT_EXPORT_NAME, "text/csv")


def json_download(content: bytes, name: str) -> Response:
    """Return a JSON file download. ``name`` is PennyTrack's own, never typed."""
    return _download(content, name, "application/json")


def _download(content: bytes, name: str, mimetype: str) -> Response:
    return Response(
        content,
        mimetype=mimetype,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
