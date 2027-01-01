"""Everything PennyTrack keeps for one account, in Postgres (ADR 0039).

``PostgresExpenses`` holds the expenses, and ``PostgresQueries`` answers
questions about many of them. This class adds the budgets, the
custom categories, the settings and the previewed import, so one request needs one
storage.

When two requests change the same budget or setting at once, the last one is
kept: these are single values that a member sees and can set again.
"""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass

from pennytrack.budgets import BudgetChange, Month
from pennytrack.models import NewExpense, parse_expense_id
from pennytrack.money import from_cents, to_cents
from pennytrack.repository import StorageError
from pennytrack.settings_service import CURRENCY_SYMBOL
from pennytrack.validation import ValidationError
from pennytrack_hosted.complete_import import Everything
from pennytrack_hosted.limits import (
    check_budget_changes,
    check_categories,
    check_text,
)
from pennytrack_hosted.postgres_drafts import CSV, PostgresDrafts
from pennytrack_hosted.postgres_queries import PostgresQueries
from pennytrack_hosted.postgres_repository import NOT_SAVED, plain_errors

_SELECT_BUDGETS = """
    SELECT category, effective_from, amount_cents FROM pennytrack.budget_changes
    WHERE account_id = %s ORDER BY effective_from, id
"""
# The unique rule compares names without upper and lower case, and treats "no
# category", the overall budget, as one value.
_SAVE_BUDGET = """
    INSERT INTO pennytrack.budget_changes
        (account_id, category, effective_from, amount_cents)
    VALUES (%s, %s, %s, %s)
    ON CONFLICT (account_id, category_key, effective_from) DO UPDATE
        SET category = excluded.category, amount_cents = excluded.amount_cents,
            made_up = false
    RETURNING id
"""
_SAVE_BUDGETS = """
    INSERT INTO pennytrack.budget_changes
        (account_id, category, effective_from, amount_cents)
    SELECT %s, new.category, new.month, new.cents
    FROM unnest(%s::text[], %s::date[], %s::bigint[]) WITH ORDINALITY
        AS new (category, month, cents, place)
    ORDER BY new.place
    ON CONFLICT (account_id, category_key, effective_from) DO UPDATE
        SET category = excluded.category, amount_cents = excluded.amount_cents,
            made_up = false
    RETURNING id
"""
_ADD_MADE_UP_BUDGETS = """
    INSERT INTO pennytrack.budget_changes
        (account_id, category, effective_from, amount_cents, made_up)
    SELECT %s, new.category, new.month, new.cents, true
    FROM unnest(%s::text[], %s::date[], %s::bigint[]) WITH ORDINALITY
        AS new (category, month, cents, place)
    ORDER BY new.place
    RETURNING id
"""
_COUNT_MADE_UP = """
    SELECT
        (SELECT count(*) FROM pennytrack.expenses e
         WHERE e.account_id = a.id AND e.made_up),
        (SELECT count(*) FROM pennytrack.budget_changes b
         WHERE b.account_id = a.id AND b.made_up)
    FROM pennytrack.accounts a WHERE a.id = %s
"""
_REMOVE_MADE_UP_EXPENSES = """
    DELETE FROM pennytrack.expenses WHERE account_id = %s AND made_up RETURNING 1
"""
_REMOVE_MADE_UP_BUDGETS = """
    DELETE FROM pennytrack.budget_changes WHERE account_id = %s AND made_up
    RETURNING 1
"""
_COUNT_BUDGETS = """
    SELECT count(*) FROM pennytrack.budget_changes WHERE account_id = %s
"""
_SELECT_USES = """
    SELECT used_at FROM pennytrack.daily_uses
    WHERE account_id = %s AND kind = %s AND used_at > now() - interval '24 hours'
    ORDER BY used_at DESC LIMIT %s
"""
_ADD_USE = """
    INSERT INTO pennytrack.daily_uses (account_id, kind) VALUES (%s, %s)
    RETURNING account_id
"""
_ADD_EVENT = """
    INSERT INTO pennytrack.security_events (account_id, kind) VALUES (%s, %s)
    RETURNING account_id
"""
_SELECT_EVENTS = """
    SELECT kind, happened_at FROM pennytrack.security_events
    WHERE account_id = %s ORDER BY happened_at DESC, id DESC LIMIT %s
"""
# It names no account: Postgres deletes the one of this transaction, whatever this class
# believes (migration 0011).
_DELETE_ACCOUNT = "SELECT pennytrack.delete_own_account()"
_ADD_CATEGORIES = """
    INSERT INTO pennytrack.categories (account_id, name)
    SELECT %s, new.name FROM unnest(%s::text[]) WITH ORDINALITY AS new (name, place)
    ORDER BY new.place
    ON CONFLICT (account_id, name_key) DO NOTHING
    RETURNING id
"""
_SELECT_CATEGORIES = """
    SELECT name FROM pennytrack.categories WHERE account_id = %s ORDER BY id
"""
_ADD_CATEGORY = """
    INSERT INTO pennytrack.categories (account_id, name) VALUES (%s, %s)
    ON CONFLICT (account_id, name_key) DO NOTHING
    RETURNING id
"""
_SELECT_SETTING = """
    SELECT value FROM pennytrack.settings WHERE account_id = %s AND key = %s
"""
_SAVE_SETTING = """
    INSERT INTO pennytrack.settings (account_id, key, value) VALUES (%s, %s, %s)
    ON CONFLICT (account_id, key) DO UPDATE SET value = excluded.value
    RETURNING key
"""

_SELECT_ACCOUNT = """
    SELECT i.email, i.google_id, a.created_at
    FROM pennytrack.accounts a
    JOIN pennytrack.google_identities i ON i.account_id = a.id
    WHERE a.id = %s
"""
# The website cannot read the sessions. This answers for the account of the
# transaction, whatever this class believes (migration 0006).
_OWN_SESSIONS = """
    SELECT signed_in_at, last_used_at, ends_at FROM pennytrack.own_sessions()
"""


@dataclass(frozen=True)
class MadeUp:
    """How much made-up data there is."""

    expenses: int = 0
    budget_changes: int = 0

    def __bool__(self) -> bool:
        return bool(self.expenses or self.budget_changes)


@dataclass(frozen=True)
class SecurityEvent:
    """Something that matters for an account's security, and when it happened."""

    kind: str
    happened_at: datetime.datetime


@dataclass(frozen=True)
class SessionTimes:
    """When somebody signed in. Never the code."""

    signed_in_at: datetime.datetime
    last_used_at: datetime.datetime
    ends_at: datetime.datetime


@dataclass(frozen=True)
class AccountDetails:
    """What is kept about the account itself, for its complete export."""

    email: str
    google_id: str
    created_at: datetime.datetime
    sessions: tuple[SessionTimes, ...]
    events: tuple[SecurityEvent, ...]


class PostgresStorage(PostgresQueries):
    """One account's expenses, budgets, categories and settings."""

    # BudgetRepository

    def list_budget_changes(self) -> list[BudgetChange]:
        """Return every stored budget change, oldest month first."""
        return [
            self._to_budget_change(category, day, cents)
            for category, day, cents in self._rows(_SELECT_BUDGETS)
        ]

    def save_budget_change(self, change: BudgetChange) -> None:
        """Store a budget change, replacing one for the same budget and month."""
        month = change.effective_from
        day = datetime.date(month.year, month.month, 1)
        cents = None if change.amount is None else to_cents(change.amount)
        if change.category is not None:
            check_text("Category", change.category)
        # Two requests at once must not both be the last that fits.
        self._lock_account()
        self._rows(_SAVE_BUDGET, change.category, day, cents)
        check_budget_changes(self._rows(_COUNT_BUDGETS)[0][0])

    # CategoryRepository

    def list_custom_categories(self) -> list[str]:
        """Return the custom category names, in the order they were added."""
        return [name for (name,) in self._rows(_SELECT_CATEGORIES)]

    def add_custom_category(self, name: str) -> None:
        """Store a custom category name, or say that it exists.

        The service has looked already. This catches another request that added
        the same name in the meantime, with the service's own words.
        """
        check_text("Category", name)
        self._lock_account()
        if not self._rows(_ADD_CATEGORY, name):
            raise ValidationError(f"The category {name!r} already exists.")
        check_categories(len(self.list_custom_categories()))

    # SettingsRepository

    def get_setting(self, key: str) -> str | None:
        """Return a stored setting, or None if it has never been set."""
        rows = self._rows(_SELECT_SETTING, key)
        return rows[0][0] if rows else None

    def save_setting(self, key: str, value: str) -> None:
        """Store a setting, replacing any earlier value."""
        self._rows(_SAVE_SETTING, key, value)

    # What only the hosted edition needs

    def account_details(self) -> AccountDetails:
        """Return who the account belongs to, and its sessions."""
        rows = self._rows(_SELECT_ACCOUNT)
        if not rows:
            raise StorageError(NOT_SAVED)
        with plain_errors():
            sessions = self._connection.execute(_OWN_SESSIONS).fetchall()
        return AccountDetails(
            *rows[0],
            tuple(SessionTimes(*row) for row in sessions),
            tuple(self.security_events()),
        )

    def security_events(self, most: int | None = None) -> list[SecurityEvent]:
        """Return the account's events of the last 90 days, newest first."""
        return [SecurityEvent(*row) for row in self._rows(_SELECT_EVENTS, most)]

    def note_event(self, kind: str) -> None:
        """Record what only the website knows, and clear away what is too old."""
        self._rows(_ADD_EVENT, kind)
        with plain_errors():
            self._connection.execute("SELECT pennytrack.forget_old_events()")

    def delete_account(self) -> bool:
        """Delete the account with everything in it. False if it is gone already."""
        with plain_errors():
            return self._connection.execute(_DELETE_ACCOUNT).fetchone() == (True,)

    def import_drafts(self, kind: str = CSV) -> PostgresDrafts:
        """Return where this account's previewed import is kept."""
        return PostgresDrafts(self._connection, self._account_id, kind)

    def import_everything(self, data: Everything) -> None:
        """Save a complete export in an account without expenses (ADR 0044).

        Expenses keep their numbers. Afterwards everything is read back and compared,
        so that a difference undoes the whole import.
        """
        self._lock_account()
        if self.count():
            raise StorageError(NOT_SAVED)
        if data.expenses:
            numbers = [parse_expense_id(expense.id) for expense in data.expenses]
            self._insert_as(numbers, data.expenses)
        if data.budget_changes:
            self._rows(_SAVE_BUDGETS, *_columns(data.budget_changes))
        if data.custom_categories:
            self._rows(_ADD_CATEGORIES, list(data.custom_categories))
        self.save_setting(CURRENCY_SYMBOL, data.currency_symbol)
        if not self._has(data):
            raise StorageError(NOT_SAVED)

    def note_use(self, kind: str, most: int) -> datetime.datetime | None:
        """Note that a file is checked or an export made.

        If there were ``most`` in the last 24 hours, nothing is noted, and the answer
        is when the next one is possible. Everybody's old notes are cleared away.
        """
        self._lock_account()
        times = [row[0] for row in self._rows(_SELECT_USES, kind, most)]
        if len(times) == most:
            return times[-1] + datetime.timedelta(hours=24)
        self._rows(_ADD_USE, kind)
        with plain_errors():
            self._connection.execute("SELECT pennytrack.forget_old_uses()")
        return None

    def made_up(self) -> MadeUp:
        """Count what is made up and was not changed since."""
        rows = self._rows(_COUNT_MADE_UP)
        return MadeUp(*rows[0]) if rows else MadeUp()

    def add_made_up(
        self, expenses: Sequence[NewExpense], budgets: Sequence[BudgetChange]
    ) -> bool:
        """Add made-up data, and mark it. False if the account has expenses.

        Budgets are added only if there are none, so nobody's own is mixed up.
        """
        self._lock_account()
        if self.count():
            return False
        self._insert_as(range(1, len(expenses) + 1), expenses, made_up=True)
        if not self.list_budget_changes():
            self._rows(_ADD_MADE_UP_BUDGETS, *_columns(budgets))
        return True

    def remove_made_up(self) -> MadeUp:
        """Delete what is still marked as made up, and nothing else."""
        return MadeUp(
            len(self._rows(_REMOVE_MADE_UP_EXPENSES)),
            len(self._rows(_REMOVE_MADE_UP_BUDGETS)),
        )

    def _has(self, data: Everything) -> bool:
        """Say whether everything arrived, to the cent."""
        names = {name.casefold() for name in self.list_custom_categories()}
        return (
            self.list_all() == list(data.expenses)
            and self.report().summary.total == data.total
            and set(data.budget_changes) <= set(self.list_budget_changes())
            and {name.casefold() for name in data.custom_categories} <= names
            and self.get_setting(CURRENCY_SYMBOL) == data.currency_symbol
        )

    @staticmethod
    def _to_budget_change(
        category: str | None, day: datetime.date, cents: int | None
    ) -> BudgetChange:
        try:
            amount = None if cents is None else from_cents(cents)
            return BudgetChange(category, Month.of(day), amount)
        except ValidationError:
            raise StorageError(NOT_SAVED) from None


def _columns(changes: Sequence[BudgetChange]) -> tuple[list, list, list]:
    """Return budget changes as one list for each column."""
    return (
        [change.category for change in changes],
        [change.effective_from.first_day for change in changes],
        [None if c.amount is None else to_cents(c.amount) for c in changes],
    )
