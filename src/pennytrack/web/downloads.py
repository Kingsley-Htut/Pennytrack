"""The CSV download, shared by the Import / Export page and the API (FR-10).

Both send exactly the same file, so the response is built in one place.
"""

from collections.abc import Iterable

from flask import Response

from pennytrack.export import DEFAULT_EXPORT_NAME, csv_bytes
from pennytrack.models import Expense


def csv_download(expenses: Iterable[Expense]) -> Response:
    """Return expenses as a CSV file download. Nothing is written on the server."""
    disposition = f'attachment; filename="{DEFAULT_EXPORT_NAME}"'
    return Response(
        csv_bytes(expenses),
        mimetype="text/csv",
        headers={"Content-Disposition": disposition},
    )
