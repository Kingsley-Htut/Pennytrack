"""Postgres storage for the hosted edition (ADR 0034, ADR 0039).

Where this fits: services call the interfaces in ``pennytrack.repository``, and
this is their implementation for one account and one request. The request's
transaction is opened and saved elsewhere (``request_database.py``), so nothing
here commits. Values reach Postgres only as parameters, never as SQL text.
"""

import contextlib
import logging
import uuid
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

import psycopg

from pennytrack.models import (
    Expense,
    NewExpense,
    format_expense_id,
    parse_expense_id,
)
from pennytrack.money import from_cents, to_cents
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.validation import ValidationError, validate_expense_id
from pennytrack_hosted.limits import check_expenses, check_text

_LOGGER = logging.getLogger("pennytrack.database")

COLUMNS = "number, date, amount_cents, category, description, row_id, version"
_SELECT_ALL = f"""
    SELECT {COLUMNS} FROM pennytrack.expenses
    WHERE account_id = %s ORDER BY number
"""
_SELECT_ONE = f"""
    SELECT {COLUMNS} FROM pennytrack.expenses
    WHERE account_id = %s AND number = %s
"""
_SELECT_BY_FORM = f"""
    SELECT {COLUMNS} FROM pennytrack.expenses
    WHERE account_id = %s AND submission_id = %s
"""
# Only one request at a time chooses numbers for an account. NO KEY, so that
# requests that only refer to the account need not wait.
_LOCK_ACCOUNT = "SELECT 1 FROM pennytrack.accounts WHERE id = %s FOR NO KEY UPDATE"
_HIGHEST_NUMBER = """
    SELECT coalesce(max(number), 0), count(*)
    FROM pennytrack.expenses WHERE account_id = %s
"""
# One statement for any number of rows. COPY would be faster, but it does not
# work with row-level security (ADR 0035).
_INSERT = f"""
    INSERT INTO pennytrack.expenses
        (account_id, number, date, amount_cents, category, description,
         submission_id, made_up)
    SELECT %s, new.number, new.date, new.cents, new.category, new.description, %s, %s
    FROM unnest(%s::bigint[], %s::date[], %s::bigint[], %s::text[], %s::text[])
        AS new (number, date, cents, category, description)
    RETURNING {COLUMNS}
"""
# Whoever changes a made-up expense makes it their own (ADR 0045).
_UPDATE = f"""
    UPDATE pennytrack.expenses
    SET date = %s, amount_cents = %s, category = %s, description = %s,
        version = version + 1, made_up = false
    WHERE account_id = %s AND number = %s
    RETURNING {COLUMNS}
"""
_DELETE = f"""
    DELETE FROM pennytrack.expenses WHERE account_id = %s AND number = %s
    RETURNING {COLUMNS}
"""
# Largest value a BIGINT can hold. A bigger number can never exist.
_MAX_NUMBER = 2**63 - 1

NOT_SAVED = (
    "PennyTrack could not read or save its data. Nothing was changed. Please try "
    "again in a minute."
)

Row = tuple[Any, ...]


def log_problem(error: Exception) -> None:
    """Write the kind of a database problem in the log, never its message."""
    _LOGGER.warning("The database said no: %s", type(error).__name__)


@contextlib.contextmanager
def plain_errors() -> Iterator[None]:
    """Turn a database error into a StorageError that shows nothing private.

    Postgres's own messages can quote what a member typed.
    """
    try:
        yield
    except psycopg.Error as error:
        log_problem(error)
        raise StorageError(NOT_SAVED) from None


def _check_texts(expense: NewExpense | Expense) -> None:
    """Refuse texts that are too long, before Postgres does without a reason."""
    check_text("Category", expense.category)
    check_text("Description", expense.description)


class PostgresExpenses:
    """The expenses of one account, inside one request's transaction."""

    def __init__(
        self,
        connection: psycopg.Connection,
        account_id: uuid.UUID,
        *,
        for_change: bool,
    ) -> None:
        """``for_change`` locks each expense that is read one by one.

        A request that changes something reads the expense first. The lock
        makes another request for the same expense wait until this one is
        saved, so neither can undo the other.
        """
        self._connection = connection
        self._account_id = account_id
        self._for_change = for_change
        self._stamps: dict[str, str] = {}
        self._form_code: uuid.UUID | None = None

    # What only the hosted edition needs

    def stamp(self, expense_id: str) -> str:
        """Return a text that changes with every change of the expense.

        It names the row itself as well as its version, because the number of
        a deleted expense can belong to a new one later.
        """
        if expense_id not in self._stamps:
            self.get(expense_id)
        return self._stamps[expense_id]

    def use_form_code(self, code: uuid.UUID) -> None:
        """Let ``add()`` recognise a form that was sent twice."""
        self._form_code = code

    def hold_additions(self) -> None:
        """Make other requests wait before they add to this account.

        They go on when this request is saved or undone. A request that also uses
        the previewed file takes that first, always in this order, so that two
        requests never wait for each other.
        """
        self._lock_account()

    def check_room(self, new: int) -> None:
        """Raise LimitReachedError if ``new`` more expenses do not fit."""
        check_expenses(self._numbers()[1], new)

    # ExpenseRepository

    def list_all(self) -> list[Expense]:
        """Return every expense, ordered by number."""
        return [self._to_expense(row) for row in self._rows(_SELECT_ALL)]

    def get(self, expense_id: str) -> Expense:
        """Return one expense, or raise ExpenseNotFoundError."""
        wanted, number = self._locate(expense_id)
        query = _SELECT_ONE + (" FOR UPDATE" if self._for_change else "")
        return self._only(self._rows(query, number), wanted)

    def add(self, new_expense: NewExpense) -> Expense:
        """Store a new expense under the next number (highest plus one).

        The same form sent twice adds one expense, and both answers are that
        one. If the form's code is known but what it says is different, it is
        another expense, and dropping it would lose what was typed.
        """
        self._lock_account()
        code, self._form_code = self._form_code, None
        if code is not None:
            for row in self._rows(_SELECT_BY_FORM, code):
                before = self._to_expense(row)
                if new_expense.with_id(before.id) == before:
                    return before
                code = None
        return self._insert([new_expense], code)[0]

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        """Store several new expenses as one change, with consecutive numbers."""
        drafts = list(new_expenses)
        if not drafts:
            return []
        self._lock_account()
        return self._insert(drafts, None)

    def update(self, expense: Expense) -> None:
        """Replace the stored expense with the same ID."""
        wanted, number = self._locate(expense.id)
        _check_texts(expense)
        with plain_errors():
            rows = self._connection.execute(
                _UPDATE,
                (
                    expense.date,
                    to_cents(expense.amount),
                    expense.category,
                    expense.description,
                    self._account_id,
                    number,
                ),
            ).fetchall()
        self._only(rows, wanted)

    def delete(self, expense_id: str) -> Expense:
        """Remove an expense and return it."""
        wanted, number = self._locate(expense_id)
        return self._only(self._rows(_DELETE, number), wanted)

    # Helpers

    def _rows(self, query: str, *values: object) -> list[Row]:
        with plain_errors():
            return self._connection.execute(
                query, (self._account_id, *values)
            ).fetchall()

    def _lock_account(self) -> None:
        if not self._rows(_LOCK_ACCOUNT):
            raise StorageError(NOT_SAVED)

    def _insert(
        self, drafts: Sequence[NewExpense], code: uuid.UUID | None
    ) -> list[Expense]:
        highest, stored = self._numbers()
        check_expenses(stored, len(drafts))
        numbers = range(highest + 1, highest + 1 + len(drafts))
        return self._insert_as(numbers, drafts, code)

    def _numbers(self) -> tuple[int, int]:
        """Return the highest number, and how many expenses there are."""
        highest, stored = self._rows(_HIGHEST_NUMBER)[0]
        return int(highest), int(stored)

    def _insert_as(
        self,
        numbers: Iterable[int],
        drafts: Sequence[NewExpense | Expense],
        code: uuid.UUID | None = None,
        *,
        made_up: bool = False,
    ) -> list[Expense]:
        for draft in drafts:
            _check_texts(draft)
        rows = self._rows(
            _INSERT,
            code,
            made_up,
            list(numbers),
            [draft.date for draft in drafts],
            [to_cents(draft.amount) for draft in drafts],
            [draft.category for draft in drafts],
            [draft.description for draft in drafts],
        )
        return [self._to_expense(row) for row in sorted(rows)]

    def _only(self, rows: list[Row], wanted: str) -> Expense:
        if not rows:
            raise ExpenseNotFoundError(wanted)
        return self._to_expense(rows[0])

    def _to_expense(self, row: Row) -> Expense:
        number, date, cents, category, description, row_id, version = row
        try:
            expense = Expense(
                id=format_expense_id(number),
                date=date,
                amount=from_cents(cents),
                category=category,
                description=description,
            )
        except ValidationError:
            raise StorageError(NOT_SAVED) from None
        self._stamps[expense.id] = f"{row_id}.{version}"
        return expense

    @staticmethod
    def _locate(expense_id: str) -> tuple[str, int]:
        wanted = validate_expense_id(expense_id)
        number = parse_expense_id(wanted)
        if number > _MAX_NUMBER:
            raise ExpenseNotFoundError(wanted)
        return wanted, number
