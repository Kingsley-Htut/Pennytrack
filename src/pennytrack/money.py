"""Exact conversion between Decimal amounts and whole minor units (cents).

ADR 0006: money is stored as integer cents, and the conversion happens here and
nowhere else. It uses integer arithmetic only: never float, and never the
Decimal context, which could round without telling anyone.
"""

from decimal import Decimal

from pennytrack.validation import ValidationError

_MINOR_DIGITS = 2
# The most digits a cents value may have. SQLite integers hold 19 digits, and
# the limit also stops a value like 1E+999999 from building a huge number.
_MAX_DIGITS = 19


def to_cents(amount: Decimal) -> int:
    """Return an amount as whole cents, e.g. Decimal("12.10") becomes 1210.

    Raises ValidationError for anything that is not a finite Decimal with at
    most 2 decimal places. Nothing is ever rounded.
    """
    if not isinstance(amount, Decimal):
        raise ValidationError("Amount must be a Decimal.")
    sign, digits, exponent = amount.as_tuple()
    if not isinstance(exponent, int):
        raise ValidationError("Amount must be a finite number.")
    coefficient = int("".join(map(str, digits)))
    if coefficient == 0:
        return 0
    shift = exponent + _MINOR_DIGITS
    if shift >= 0:
        if len(digits) + shift > _MAX_DIGITS:
            raise ValidationError("Amount is too large.")
        cents = coefficient * 10**shift
    else:
        if -shift >= len(digits):
            raise ValidationError("Amount cannot have more than 2 decimal places.")
        cents, remainder = divmod(coefficient, 10**-shift)
        if remainder:
            raise ValidationError("Amount cannot have more than 2 decimal places.")
    return -cents if sign else cents


def from_cents(cents: int) -> Decimal:
    """Return whole cents as a Decimal with 2 places, e.g. 1210 becomes 12.10."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise ValidationError("Amount in cents must be an integer.")
    digits = tuple(int(c) for c in str(abs(cents)).zfill(_MINOR_DIGITS + 1))
    return Decimal((1 if cents < 0 else 0, digits, -_MINOR_DIGITS))
