"""The data folder and first run (FR-31).

The Mac app calls ``prepare_data_folder()`` at launch, before it takes the
lock, because the lock file lives in this folder. It creates
``~/.pennytrack/`` if it is missing and reports what is in it, so the app
knows whether this is a first run and whether 1.0 data is waiting to be
imported. It only looks at names: it never opens, reads or changes the
database or the 1.0 data.
"""

from dataclasses import dataclass
from pathlib import Path

from pennytrack.sqlite_repository import default_database_path
from pennytrack.storage import default_data_path

BACKUPS_FOLDER_NAME = "backups"


class DataFolderError(Exception):
    """The data folder cannot be used. The message says why and what to do."""


@dataclass(frozen=True)
class DataFolderReport:
    """What the data folder holds at launch."""

    folder: Path
    created: bool
    database: Path
    database_exists: bool
    json_data: Path
    json_data_exists: bool
    backups: Path
    backups_exist: bool

    @property
    def first_run(self) -> bool:
        """True when there is no database and no 1.0 data yet."""
        return not self.database_exists and not self.json_data_exists

    @property
    def needs_1_0_import(self) -> bool:
        """True when 1.0 data is waiting and there is no database yet."""
        return self.json_data_exists and not self.database_exists


def default_data_folder() -> Path:
    """Return the default data folder, ~/.pennytrack."""
    return default_database_path().parent


def prepare_data_folder(folder: Path | None = None) -> DataFolderReport:
    """Create the data folder if it is missing, and report what is in it.

    ``folder`` defaults to ~/.pennytrack; tests pass a temporary folder. The
    database and the 1.0 data keep their usual names inside it. Raises
    ``DataFolderError`` if the folder cannot be created or is not a folder.
    """
    folder = default_data_folder() if folder is None else folder
    if folder.exists() and not folder.is_dir():
        raise DataFolderError(
            f"{folder} is a file, not a folder. PennyTrack keeps its data in "
            "this folder. Rename or move the file, then open PennyTrack again."
        )
    created = not folder.exists()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DataFolderError(
            f"PennyTrack cannot create its data folder {folder}: {exc.strerror or exc}."
        ) from exc
    database = folder / default_database_path().name
    json_data = folder / default_data_path().name
    backups = folder / BACKUPS_FOLDER_NAME
    return DataFolderReport(
        folder=folder,
        created=created,
        database=database,
        database_exists=database.exists(),
        json_data=json_data,
        json_data_exists=json_data.exists(),
        backups=backups,
        backups_exist=backups.is_dir(),
    )
