"""The pages that come with the Mac app: Welcome and Your data (FR-31).

Where this fits: these are ordinary pages in the web layer. What needs the
Mac, "Show in Finder", goes through the shell's DesktopActions
(web/desktop.py), so in browser mode the pages show the paths without the
buttons. The welcome page replaces the dashboard only in the app, until
"Start using PennyTrack" is pressed or an expense exists.
"""

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from pennytrack.backup_service import KEEP, BackupKind
from pennytrack.web.context import expense_service, settings_service
from pennytrack.web.desktop import (
    LOG_FILE,
    backups_folder,
    data_files,
    desktop_actions,
    found_json_data,
    in_app,
)

desktop_pages = Blueprint("desktop_pages", __name__)

# Where a "Show in Finder" button may send the window back to.
_BACK = {
    "data": "desktop_pages.your_data",
    "welcome": "desktop_pages.welcome",
    "settings": "pages.settings",
}
AUTOMATIC_KEPT = KEEP[BackupKind.AUTOMATIC]
SAFETY_KEPT = KEEP[BackupKind.SAFETY]
# Where problems are reported (Settings, "Report a problem", FR-37). It opens
# in the default browser, as every link to another website does (FR-30).
ISSUES_URL = "https://github.com/Kingsley-Htut/Pennytrack/issues"


def welcome_due() -> bool:
    """True when the app should open on the welcome page instead of the dashboard.

    Only in the app, and only until the welcome page was finished or the
    first expense exists.
    """
    if not in_app():
        return False
    if settings_service().welcome_finished():
        return False
    return not expense_service().list_expenses()


def app_settings() -> dict[str, object]:
    """What the Settings page shows only in the app (FR-37)."""
    return {
        "in_app": in_app(),
        "files": data_files(),
        "log_file": current_app.config.get(LOG_FILE),
        "backups_folder": backups_folder(),
        "automatic_kept": AUTOMATIC_KEPT,
        "safety_kept": SAFETY_KEPT,
        "issues_url": ISSUES_URL,
    }


@desktop_pages.get("/welcome")
def welcome() -> ResponseReturnValue:
    """Explain where the data lives and that it stays on this Mac (FR-31)."""
    files = {item.key: item for item in data_files()}
    return render_template(
        "welcome.html",
        database=files["database"],
        in_app=in_app(),
        found_1_0=found_json_data(),
        automatic_kept=AUTOMATIC_KEPT,
    )


@desktop_pages.post("/welcome")
def finish_welcome() -> ResponseReturnValue:
    """Remember that the welcome page is done, and open the dashboard."""
    settings_service().finish_welcome()
    return redirect(url_for("pages.dashboard"), code=303)


@desktop_pages.get("/data")
def your_data() -> ResponseReturnValue:
    """Show where every PennyTrack file is, with "Show in Finder" in the app."""
    return render_template("data.html", files=data_files(), in_app=in_app())


@desktop_pages.post("/data/show")
def show_in_finder() -> ResponseReturnValue:
    """Show one of PennyTrack's own files in Finder, then go back.

    The form names the file by its key, never by its path, so no page can
    open anything else on this Mac. Only in the app.
    """
    actions = desktop_actions()
    if actions is None:
        abort(404)
    files = {item.key: item for item in data_files()}
    item = files.get(request.form.get("item", ""))
    if item is None:
        abort(400)
    back = url_for(_BACK.get(request.form.get("back", ""), _BACK["data"]))
    if not item.path.exists():
        flash(f"{item.label} {item.path} does not exist yet.", "error")
        return redirect(back, code=303)
    actions.show_in_finder(item.path)
    return redirect(back, code=303)
