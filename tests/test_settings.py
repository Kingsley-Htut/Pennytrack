"""Tests for the currency symbol: checking, storing and showing it (ADR 0018)."""

import contextlib
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.budgets import Month
from pennytrack.reporting import GroupTotal
from pennytrack.settings_service import (
    CURRENCY_SYMBOL,
    DEFAULT_CURRENCY_SYMBOL,
    SettingsService,
    parse_currency_symbol,
)
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.validation import ValidationError
from pennytrack.web.charts import category_finding, comparison_finding, trend_finding
from pennytrack.web.formatting import format_amount

DECEMBER = Month(2026, 12)
NOVEMBER = Month(2026, 11)


class FakeSettings:
    """A SettingsRepository that keeps its values in a dictionary."""

    def __init__(self, **values: str) -> None:
        self.values = dict(values)

    def get_setting(self, key: str) -> str | None:
        return self.values.get(key)

    def save_setting(self, key: str, value: str) -> None:
        self.values[key] = value


# Checking a symbol ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("$", "$"),
        ("  \u20ac ", "\u20ac"),
        ("AUD", "AUD"),
        ("R$", "R$"),
        ("HK$", "HK$"),
        ("kr.", "kr."),
        ("\u00a5\u00a5\u00a5\u00a5\u00a5", "\u00a5\u00a5\u00a5\u00a5\u00a5"),
    ],
)
def test_valid_symbols_are_kept_trimmed(text: str, symbol: str) -> None:
    assert parse_currency_symbol(text) == symbol


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Currency symbol cannot be empty."),
        ("   ", "Currency symbol cannot be empty."),
        ("DOLLAR", "at most 5 characters"),
        ("5$", "cannot contain digits"),
        ("\u00b2", "cannot contain digits"),
        ("A B", "cannot contain spaces"),
        ("$\x00", "invisible characters"),
        (5, "must be text, not int"),
    ],
)
def test_invalid_symbols_are_refused(text: object, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        parse_currency_symbol(text)  # type: ignore[arg-type]


# The service ----------------------------------------------------------------


def test_the_default_symbol_is_used_until_one_is_stored() -> None:
    assert SettingsService(FakeSettings()).currency_symbol() == "$"
    assert DEFAULT_CURRENCY_SYMBOL == "$"


def test_setting_a_symbol_stores_it_trimmed() -> None:
    store = FakeSettings()
    service = SettingsService(store)
    assert service.set_currency_symbol(" AUD ") == "AUD"
    assert store.values == {CURRENCY_SYMBOL: "AUD"}
    assert service.currency_symbol() == "AUD"


def test_an_invalid_symbol_is_not_stored() -> None:
    store = FakeSettings(currency_symbol="\u20ac")
    with pytest.raises(ValidationError):
        SettingsService(store).set_currency_symbol("12")
    assert store.values == {CURRENCY_SYMBOL: "\u20ac"}


# SQLite storage --------------------------------------------------------------


def test_a_new_database_starts_with_the_dollar_sign(tmp_path: Path) -> None:
    assert SqliteExpenseRepository(tmp_path / "test.db").get_setting(
        CURRENCY_SYMBOL
    ) == ("$")


def test_a_saved_setting_is_kept_across_repositories(tmp_path: Path) -> None:
    path = tmp_path / "test.db"
    SqliteExpenseRepository(path).save_setting(CURRENCY_SYMBOL, "\u00a3")
    assert SqliteExpenseRepository(path).get_setting(CURRENCY_SYMBOL) == "\u00a3"


def test_an_unknown_setting_is_none(tmp_path: Path) -> None:
    assert SqliteExpenseRepository(tmp_path / "test.db").get_setting("colour") is None


def test_saving_twice_keeps_one_row(tmp_path: Path) -> None:
    path = tmp_path / "test.db"
    store = SqliteExpenseRepository(path)
    store.save_setting(CURRENCY_SYMBOL, "AUD")
    store.save_setting(CURRENCY_SYMBOL, "NZ$")
    with contextlib.closing(sqlite3.connect(path)) as connection:
        rows = connection.execute("SELECT key, value FROM settings").fetchall()
    assert rows == [(CURRENCY_SYMBOL, "NZ$")]


# Showing amounts --------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "symbol", "text"),
    [
        ("1234.50", "$", "$1,234.50"),
        ("1234.50", "\u20ac", "\u20ac1,234.50"),
        ("1234.50", "AUD", "AUD 1,234.50"),
        ("12.50", "R$", "R$ 12.50"),
        ("-12.50", "$", "-$12.50"),
        ("-12.50", "AUD", "-AUD 12.50"),
        ("0.00", "\u00a3", "\u00a30.00"),
        ("1234.50", "", "1,234.50"),
        ("-10.00", "", "-10.00"),
    ],
)
def test_the_symbol_goes_before_the_number(amount: str, symbol: str, text: str) -> None:
    assert format_amount(Decimal(amount), symbol) == text


def test_chart_findings_use_the_symbol() -> None:
    rent = [GroupTotal("Rent", 1, Decimal("640.00"))]
    assert category_finding(rent, Decimal("1052.50"), DECEMBER, "\u20ac") == (
        "Rent was the largest category in December 2026: "
        "\u20ac640.00 of \u20ac1,052.50 spent."
    )
    one_month = [GroupTotal("December 2026", 1, Decimal("5.00"))]
    assert trend_finding(one_month, "AUD").startswith(
        "AUD 5.00 spent in December 2026."
    )
    assert comparison_finding(
        DECEMBER, Decimal("100.00"), NOVEMBER, Decimal("150.00"), "$"
    ) == ("December 2026: $100.00 spent, $50.00 less than in November 2026.")
