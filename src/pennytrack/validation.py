"""Parsing and validation helpers shared across PennyTrack."""

import re
from datetime import date, datetime
from decimal import Decimal

_AMOUNT_PATTERN = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ID_PATTERN = re.compile(r"EXP-[0-9]{4,}")
# Control characters: U+0000 to U+001F and U+007F (issue #46).
_CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f]")
_CENT = Decimal("0.01")

# Decimal arithmetic silently rounds past 28 significant digits. Capping each
# amount keeps every total, even a sum of millions of expenses, exact.
MAX_AMOUNT = Decimal("999999999.99")


class ValidationError(ValueError):
    """Raised when user-supplied or stored data fails validation."""


def parse_amount(value: str | Decimal) -> Decimal:
    """Return a positive Decimal of at most MAX_AMOUNT, with two decimal places.

    Accepts a string such as "45.9" or an existing Decimal. Floats are
    rejected because they cannot represent most decimal amounts exactly.
    Amounts with more than two decimal places are rejected, not rounded, and
    so are amounts above MAX_AMOUNT.
    """
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_PATTERN.fullmatch(text):
            raise ValidationError(f"Invalid amount: {value!r}.")
        amount = Decimal(text)
    else:
        raise ValidationError(
            f"Amount must be text or Decimal, not {type(value).__name__}."
        )

    if not amount.is_finite():
        raise ValidationError(f"Invalid amount: {value!r}.")
    if amount <= 0:
        raise ValidationError("Amount must be greater than zero.")
    if amount > MAX_AMOUNT:
        raise ValidationError(f"Amount cannot be more than {MAX_AMOUNT:,}.")

    rounded = amount.quantize(_CENT)
    if rounded != amount:
        raise ValidationError("Amount cannot have more than 2 decimal places.")
    return rounded


def parse_date(value: str) -> date:
    """Parse a strict YYYY-MM-DD string into a valid calendar date."""
    if not isinstance(value, str):
        raise ValidationError(f"Date must be text, not {type(value).__name__}.")
    text = value.strip()
    if not _DATE_PATTERN.fullmatch(text):
        raise ValidationError(f"Date must be in YYYY-MM-DD format: {value!r}.")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"Not a real calendar date: {value!r}.") from None


def ensure_date(value: date) -> date:
    """Check that value is a plain date (not a string or datetime)."""
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError(f"Date must be a date, not {type(value).__name__}.")
    return value


def require_text(value: str, field_name: str) -> str:
    """Return value stripped of surrounding whitespace; it must not be empty."""
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text, not {type(value).__name__}.")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field_name} cannot be empty.")
    return text


def require_plain_text(value: str, field_name: str) -> str:
    """Return typed or imported text, stripped; it must be non-empty and plain.

    Plain means no control characters such as tabs, line breaks or NUL. They
    are invisible, can upset the terminal and other programs, and NUL ends
    text early inside SQLite. Use this wherever people type or import text.
    Stored data and 1.0 data being migrated are read with require_text(), so
    older data is never refused (issue #46).
    """
    text = require_text(value, field_name)
    if _CONTROL_CHARACTER.search(text):
        raise ValidationError(
            f"{field_name} cannot contain control characters, such as tabs or "
            "line breaks."
        )
    return text


def validate_expense_id(value: str) -> str:
    """Return a valid expense ID such as EXP-0001."""
    if not isinstance(value, str):
        raise ValidationError(f"ID must be text, not {type(value).__name__}.")
    text = value.strip()
    if not _ID_PATTERN.fullmatch(text):
        raise ValidationError(f"ID must look like EXP-0001: {value!r}.")
    return text
