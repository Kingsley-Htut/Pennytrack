"""What the Import / Export page says about a preview and an import.

These functions turn an import plan or result into text and rows for the
template, so the template does no counting (ui-design 8.5, ADR 0017). They
only describe; the rules live in csv_import and import_service.
"""

from dataclasses import dataclass

from pennytrack.csv_import import ImportPlan, ImportRow, RowError
from pennytrack.import_service import ImportResult
from pennytrack.web.import_drafts import ImportDraft

PREVIEW_NEW_ROWS = 50


@dataclass(frozen=True)
class ImportCount:
    """One figure above the preview, such as "112" and "new"."""

    number: str
    words: str


@dataclass(frozen=True)
class ImportChoice:
    """One Import button: what it says and whether it imports duplicates too."""

    label: str
    include_duplicates: bool


@dataclass(frozen=True)
class ImportPreview:
    """A checked file as the page shows it.

    Every error and every duplicate is listed, but only the first
    PREVIEW_NEW_ROWS new rows. ``code`` is the one-time draft code; it is None
    when the file has rows with errors, because such a file cannot be imported.
    """

    file_name: str
    counts: tuple[ImportCount, ...]
    errors: tuple[RowError, ...]
    duplicates: tuple[ImportRow, ...]
    new_rows: tuple[ImportRow, ...]
    new_caption: str
    more_new: str | None
    choices: tuple[ImportChoice, ...]
    code: str | None


def noun(count: int, word: str) -> str:
    """Return ``word`` for one thing, or with an "s" for any other number."""
    return word if count == 1 else f"{word}s"


def counted(count: int, word: str) -> str:
    """Return a number and a noun, such as "1 expense" or "1,200 expenses"."""
    return f"{count:,} {noun(count, word)}"


def file_label(name: str) -> str:
    """Return the file's own name, without any folder a browser sent with it."""
    return name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "the chosen file"


def duplicate_numbers(plan: ImportPlan) -> tuple[int, ...]:
    """Return the row numbers of the duplicates, in file order."""
    return tuple(row.row_number for row in plan.duplicate_rows)


def same_as_preview(draft: ImportDraft, plan: ImportPlan) -> bool:
    """Tell whether a plan made now matches what the preview showed."""
    return (
        not plan.errors
        and len(plan.new_rows) == draft.new_rows
        and duplicate_numbers(plan) == draft.duplicate_rows
    )


def import_choices(new: int, duplicates: int) -> tuple[ImportChoice, ...]:
    """Return the Import buttons, each naming exactly what it imports."""
    choices = []
    if new:
        word = "new expense" if duplicates else "expense"
        choices.append(ImportChoice(f"Import {counted(new, word)}", False))
    if duplicates and new:
        label = f"Import all {new + duplicates:,}, including "
        choices.append(ImportChoice(label + counted(duplicates, "duplicate"), True))
    elif duplicates:
        label = f"Import {counted(duplicates, 'duplicate')} anyway"
        choices.append(ImportChoice(label, True))
    return tuple(choices)


def describe_preview(
    plan: ImportPlan, file_name: str, code: str | None
) -> ImportPreview:
    """Describe a checked file: counts, rows to list and the Import buttons."""
    new_rows = plan.new_rows
    duplicates = plan.duplicate_rows
    hidden = len(new_rows) - PREVIEW_NEW_ROWS
    if hidden > 0:
        caption = f"The first {PREVIEW_NEW_ROWS} of {len(new_rows):,} new expenses"
        verb = "is" if hidden == 1 else "are"
        more = f"{counted(hidden, 'more new expense')} {verb} not listed here."
    else:
        caption = "New expenses"
        more = None
    counts = (
        ImportCount(f"{plan.row_count:,}", f"{noun(plan.row_count, 'row')} read"),
        ImportCount(f"{len(new_rows):,}", "new"),
        ImportCount(f"{len(duplicates):,}", noun(len(duplicates), "duplicate")),
        ImportCount(f"{len(plan.errors):,}", noun(len(plan.errors), "error")),
    )
    choices = () if plan.errors else import_choices(len(new_rows), len(duplicates))
    return ImportPreview(
        file_name=file_name,
        counts=counts,
        errors=plan.errors,
        duplicates=duplicates,
        new_rows=new_rows[:PREVIEW_NEW_ROWS],
        new_caption=f"{caption}, in file order",
        more_new=more,
        choices=choices,
        code=code,
    )


def import_message(result: ImportResult, duplicates: int, included: bool) -> str:
    """Describe a finished import: how many, their IDs, duplicates and backup.

    The IDs are consecutive (ExpenseRepository.add_many), so the first and the
    last name them all.
    """
    imported = result.imported
    ids = imported[0].id
    if len(imported) > 1:
        ids = f"{imported[0].id} to {imported[-1].id}"
    message = f"Imported {counted(len(imported), 'expense')} ({ids})"
    if duplicates and included:
        message += f", including {counted(duplicates, 'duplicate')}."
    elif duplicates:
        verb = "was" if duplicates == 1 else "were"
        message += f". {counted(duplicates, 'duplicate')} {verb} skipped."
    else:
        message += "."
    if result.backup is not None:
        message += f" Your database was backed up first as {result.backup.path.name}."
    return message
