"""The pages and the day of a signed-in member (FR-51, ui-design section 14.2).

The hosted edition has its own Settings page, because a member also has a time
zone and an account, and a page for a new account with nothing in it yet.
"""

import datetime

from flask import (
    Blueprint,
    Flask,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from pennytrack.settings_service import parse_currency_symbol
from pennytrack.validation import ValidationError
from pennytrack.web.context import (
    budget_service,
    currency_symbol,
    expense_queries,
    repository,
    settings_service,
)
from pennytrack.web.edition import PageWarning
from pennytrack.web.formatting import date_label, format_amount
from pennytrack.web.pages import EXAMPLE_AMOUNT, SYMBOL_HINT, check_form
from pennytrack_hosted.activity import recent_activity
from pennytrack_hosted.limits import MAX_EXPENSES
from pennytrack_hosted.made_up_pages import in_words, made_up
from pennytrack_hosted.sessions import Member
from pennytrack_hosted.time_zones import UTC, day_in, find, time_zones

NAME = "member"
# The setting's name in the database.
TIME_ZONE = "time_zone"
NO_TIME_ZONE = "Choose your time zone from the list."
UNKNOWN_TIME_ZONE = (
    'PennyTrack does not know your time zone, so "today" is the day in UTC.'
)


def utc_now() -> datetime.datetime:
    """Return this moment. Tests replace it."""
    return datetime.datetime.now(datetime.UTC)


def parse_time_zone(text: str) -> str:
    """Return a time zone's name of today, or refuse the text."""
    name = find(text)
    if name is None:
        raise ValidationError(NO_TIME_ZONE)
    return name


def member_time_zone() -> str | None:
    """Return the member's time zone, read once per request, or None."""
    if "time_zone" not in g:
        g.time_zone = find(repository().get_setting(TIME_ZONE))
    return g.time_zone


def member_today() -> datetime.date:
    """Return the member's date. It stays the same for the whole request."""
    if "today" not in g:
        now = current_app.config["NOW"]()
        g.today = day_in(member_time_zone() or UTC, now)
    return g.today


def time_zone_warning() -> PageWarning | None:
    """Ask for the time zone if there is none."""
    if member_time_zone() is not None:
        return None
    settings_page = url_for("pages.settings", _anchor=TIME_ZONE)
    return PageWarning(UNKNOWN_TIME_ZONE, settings_page, "Choose your time zone")


def nothing_recorded() -> bool:
    """Say whether the account has no expense and no budget."""
    return not expense_queries().count() and not budget_service().list_changes()


def show_settings(
    member: Member,
    values: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
) -> ResponseReturnValue:
    """Render the Settings page; a form with an error gets status 400."""
    errors = errors or {}
    symbol, zone = currency_symbol(), member_time_zone()
    page = render_template(
        "hosted/settings.html",
        email=member.email,
        values=values or {"currency_symbol": symbol, TIME_ZONE: zone or ""},
        errors=errors,
        error_list=list(errors.items()),
        example=format_amount(EXAMPLE_AMOUNT, symbol),
        symbol_hint=SYMBOL_HINT,
        time_zones=time_zones(),
        made_up=in_words(made_up()),
        expense_count=expense_queries().count(),
        most_expenses=MAX_EXPENSES,
        activity=recent_activity(zone),
        today=None
        if zone is None
        else f"{member_today():%A} {date_label(member_today())}",
    )
    return page, 400 if errors else 200


def settings_page(member: Member) -> ResponseReturnValue:
    """Show the settings, or save both of them, or neither."""
    if request.method == "GET":
        return show_settings(member)
    symbol = "currency_symbol"
    values = {name: request.form.get(name, "") for name in (symbol, TIME_ZONE)}
    fields, errors = check_form(
        values,
        (
            (symbol, symbol, "Enter a currency symbol.", parse_currency_symbol),
            (TIME_ZONE, TIME_ZONE, NO_TIME_ZONE, parse_time_zone),
        ),
    )
    if errors:
        return show_settings(member, values, errors)
    settings_service().set_currency_symbol(fields[symbol])
    repository().save_setting(TIME_ZONE, fields[TIME_ZONE])
    flash("Your settings are saved.", "success")
    return redirect(url_for("pages.settings"), code=303)


def register_member_pages(app: Flask) -> None:
    """Add the page for a new account to ``app``. Only members can open it."""
    pages = Blueprint(NAME, __name__)

    @pages.get("/welcome")
    def welcome() -> ResponseReturnValue:
        if not nothing_recorded():
            return redirect(url_for("pages.dashboard"), code=303)
        return render_template("hosted/welcome.html", warning=time_zone_warning())

    app.register_blueprint(pages)


def start_page() -> str | None:
    """Return the page for a new account, until there is something to show.

    Choosing a month asks for the dashboard itself.
    """
    if request.args or not nothing_recorded():
        return None
    return url_for(f"{NAME}.welcome")
