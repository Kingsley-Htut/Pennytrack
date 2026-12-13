"""Parsing and validation helpers shared across PennyTrack."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_AMOUNT_PATTERN = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ID_PATTERN = re.compile(r"EXP-[0-9]{4,}")
_CENT = Decimal("0.01")


class ValidationError(ValueError):
    """Raised when user-supplied or stored data fails validation."""


def parse_amount(value: str | Decimal) -> Decimal:
    """Return a positive Decimal with exactly two decimal places.

    Accepts a string such as "45.9" or an existing Decimal. Floats are
    rejected because they cannot represent most decimal amounts exactly.
    Amounts with more than two decimal places are rejected, not rounded.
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

    try:
        rounded = amount.quantize(_CENT)
    except InvalidOperation:
        raise ValidationError("Amount is too large.") from None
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


def validate_expense_id(value: str) -> str:
    """Return a valid expense ID such as EXP-0001."""
    if not isinstance(value, str):
        raise ValidationError(f"ID must be text, not {type(value).__name__}.")
    text = value.strip()
    if not _ID_PATTERN.fullmatch(text):
        raise ValidationError(f"ID must look like EXP-0001: {value!r}.")
    return text
