"""Settings use cases: the currency symbol shown with amounts (FR-21, ADR 0018),
and whether the Mac app's welcome page has been finished (FR-31).

The symbol is for display on the web pages only. Stored amounts, CSV files,
the JSON API and the terminal menu keep plain numbers, and nothing is ever
converted.
"""

from pennytrack.repository import SettingsRepository
from pennytrack.validation import ValidationError

CURRENCY_SYMBOL = "currency_symbol"
DEFAULT_CURRENCY_SYMBOL = "$"
MAX_SYMBOL_LENGTH = 5
WELCOME_FINISHED = "welcome_finished"


def parse_currency_symbol(text: str) -> str:
    """Return a trimmed currency symbol: 1 to 5 characters, no digits or spaces.

    Digits would read as part of the amount next to it, and a symbol is shown
    on one line, so spaces and invisible characters are refused too.
    """
    if not isinstance(text, str):
        raise ValidationError(
            f"Currency symbol must be text, not {type(text).__name__}."
        )
    symbol = text.strip()
    if not symbol:
        raise ValidationError("Currency symbol cannot be empty.")
    if len(symbol) > MAX_SYMBOL_LENGTH:
        raise ValidationError(
            f"Currency symbol can have at most {MAX_SYMBOL_LENGTH} characters."
        )
    if any(char.isdigit() for char in symbol):
        raise ValidationError("Currency symbol cannot contain digits.")
    if any(char.isspace() or not char.isprintable() for char in symbol):
        raise ValidationError(
            "Currency symbol cannot contain spaces or invisible characters."
        )
    return symbol


class SettingsService:
    """Read and change the app's settings."""

    def __init__(self, settings: SettingsRepository) -> None:
        self._settings = settings

    def currency_symbol(self) -> str:
        """Return the currency symbol, or the default when none is stored."""
        stored = self._settings.get_setting(CURRENCY_SYMBOL)
        return DEFAULT_CURRENCY_SYMBOL if stored is None else stored

    def set_currency_symbol(self, text: str) -> str:
        """Check and store a new currency symbol, and return it trimmed."""
        symbol = parse_currency_symbol(text)
        self._settings.save_setting(CURRENCY_SYMBOL, symbol)
        return symbol

    def welcome_finished(self) -> bool:
        """True once "Start using PennyTrack" was pressed on the welcome page."""
        return self._settings.get_setting(WELCOME_FINISHED) is not None

    def finish_welcome(self) -> None:
        """Remember that the welcome page is done, in the database (FR-31)."""
        self._settings.save_setting(WELCOME_FINISHED, "yes")
