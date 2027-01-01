"""The two editions give the same answers to the same requests (NFR-31).

The same steps go through the JSON API and the pages of the Mac edition, on
SQLite, and of the hosted edition, on Postgres. Every answer is compared. What
the hosted edition adds or leaves out on purpose is named here.
"""

import datetime
import io
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import add_account
from flask.testing import FlaskClient
from made_up_google import CLIENT_ID, CLIENT_SECRET, HEALTH_KEY, LIST_URL

from pennytrack.web import create_app
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.edition import HostedEdition
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase
from pennytrack_hosted.sessions import Member
from pennytrack_hosted.settings import HostedSettings

ADDRESS = "pennytrack.example"
CONFIG = {
    "WTF_CSRF_ENABLED": False,
    "TODAY": lambda: datetime.date(2026, 12, 29),
}
# Only the Mac edition may name files, and only the hosted one has versions.
LOCAL_ONLY = {"database", "backup"}
HOSTED_ONLY = {"version"}
TIME_ZONE = "time_zone"
CSV = (
    "date,amount,category,description\n"
    "2026-11-03,12.50,Stra\u00dfe,Made-up tram\n"
    "2026-11-04,0.01,STRASSE,Made-up sweet\n"
    "2026-12-05,3.50,\u98df\u8d39,Made-up noodles\n"
).encode()


def expense(day: str, amount: str, category: str, words: str) -> dict[str, str]:
    return {"date": day, "amount": amount, "category": category, "description": words}


# (method, address, JSON body). None sends no body, and CSV sends the file.
STEPS = (
    ("GET", "/api/expenses", None),
    ("GET", "/api/settings", None),
    ("GET", "/api/categories", None),
    ("POST", "/api/expenses", expense("2026-12-10", "45.90", "Food", "Groceries")),
    ("POST", "/api/expenses", expense("2026-12-11", "999999999.99", "Pets", "Ark")),
    ("POST", "/api/expenses", expense("2026-12-11", "0.1", "food", "Penny sweet")),
    ("POST", "/api/expenses", expense("2026-12-12", "1.005", "Food", "Too fine")),
    ("POST", "/api/expenses", expense("2026-02-30", "1.00", "Food", "No such day")),
    ("POST", "/api/expenses", expense("2026-12-12", "1.00", " ", "No category")),
    ("POST", "/api/expenses", expense("2026-12-12", "1.00", "Food", "a\x00b")),
    ("POST", "/api/expenses", {"date": "2026-12-12"}),
    ("GET", "/api/expenses/EXP-0002", None),
    ("GET", "/api/expenses/EXP-0099", None),
    ("GET", "/api/expenses/nonsense", None),
    ("PATCH", "/api/expenses/EXP-0001", {"amount": "46.00"}),
    ("PATCH", "/api/expenses/EXP-0001", {}),
    ("PATCH", "/api/expenses/EXP-0099", {"amount": "1.00"}),
    ("DELETE", "/api/expenses/EXP-0003", None),
    ("DELETE", "/api/expenses/EXP-0003", None),
    ("POST", "/api/expenses", expense("2026-12-13", "7.00", "Caf\u00e9", "Tea")),
    ("POST", "/api/categories", {"name": "\u00c9clair"}),
    ("POST", "/api/categories", {"name": "\u00e9clair"}),
    ("POST", "/api/categories", {"name": "CAF\u00c9"}),
    ("POST", "/api/categories", {"name": "a\tb"}),
    ("GET", "/api/categories", None),
    ("PATCH", "/api/settings", {"currency_symbol": "\u20ac"}),
    ("PATCH", "/api/settings", {"currency_symbol": "12"}),
    ("GET", "/api/settings", None),
    ("POST", "/api/import/preview", CSV),
    ("POST", "/api/import", CSV),
    ("POST", "/api/import", CSV),
    ("POST", "/api/budgets", {"category": None, "amount": "100.00"}),
    ("POST", "/api/budgets", {"category": "food", "amount": "50.00"}),
    ("POST", "/api/budgets", {"category": "FOOD", "amount": "60.00"}),
    ("POST", "/api/budgets", {"category": "Food", "amount": "0"}),
    ("POST", "/api/budgets/stop", {"category": "Nothing"}),
    ("GET", "/api/budgets", None),
    ("GET", "/api/budgets?month=2026-11", None),
    ("GET", "/api/budgets/changes", None),
    ("GET", "/api/expenses?q=STRASSE", None),
    ("GET", "/api/expenses?category=strasse&sort=amount&order=asc", None),
    ("GET", "/api/expenses?min=1&max=50&start=2026-11-04", None),
    ("GET", "/api/expenses?page=2", None),
    ("GET", "/api/expenses?page=99999999999999999999", None),
    ("GET", "/api/expenses?q=a%00b", None),
    ("GET", "/api/expenses?q=%25&order=asc", None),
    ("GET", "/api/expenses?q=exp-000", None),
    ("GET", "/api/expenses?sort=amount&order=desc", None),
    ("GET", "/api/reports", None),
    ("GET", "/api/reports?start=2026-12-01&end=2026-11-01", None),
    ("GET", "/api/export", None),
)
PAGES = (
    "/",
    "/?month=2026-11&compare=2026-12",
    "/expenses",
    "/expenses?q=made-up&sort=amount",
    "/expenses/new",
    "/expenses/EXP-0001/edit",
    "/expenses/EXP-0001/delete",
    "/categories",
    "/budgets",
    "/budgets/set",
    "/reports",
    "/settings",
    "/import-export",
    "/expenses/EXP-0099/edit",
)


@pytest.fixture
def editions(
    hosted_database: str, tmp_path: Path
) -> Iterator[tuple[FlaskClient, FlaskClient]]:
    """The Mac edition and the hosted edition, both empty."""
    account: uuid.UUID = add_account(hosted_database)
    database = RequestDatabase(hosted_database, PostgresStorage, lambda: account)
    hosted = create_hosted_app(
        HostedSettings(
            ADDRESS,
            "0123456789abcdefghijklmnopqrstuv",
            hosted_database,
            CLIENT_ID,
            CLIENT_SECRET,
            LIST_URL,
            HEALTH_KEY,
        ),
        CONFIG,
        open_storage=database.open_storage,
        current_member=lambda: Member(account, "sam@example.com"),
    )
    database.register(hosted)
    with database.for_account(account) as storage:
        storage.save_setting(TIME_ZONE, "Australia/Melbourne")
    yield create_app(tmp_path / "test.db", CONFIG).test_client(), hosted.test_client()
    database.close()


def comparable(data: object) -> object:
    """Leave out what only one edition says, on purpose."""
    if isinstance(data, dict):
        ours = LOCAL_ONLY | (HOSTED_ONLY if "description" in data else {TIME_ZONE})
        return {key: comparable(v) for key, v in data.items() if key not in ours}
    if isinstance(data, list):
        return [comparable(item) for item in data]
    return data


def test_every_answer_is_the_same(editions: tuple[FlaskClient, FlaskClient]) -> None:
    local, hosted = editions
    for method, path, body in STEPS:
        replies = []
        for client, base in (
            (local, "http://localhost"),
            (hosted, f"https://{ADDRESS}"),
        ):
            options: dict = {}
            if isinstance(body, bytes):
                options = {"data": {"file": (io.BytesIO(body), "made-up.csv")}}
            elif body is not None:
                options = {"json": body}
            reply = client.open(path, method=method, base_url=base, **options)
            told = reply.get_json() if reply.is_json else reply.text
            replies.append((reply.status_code, comparable(told)))
        assert replies[0] == replies[1], (method, path, body)
        assert replies[0][0] < 500, (method, path)


@pytest.mark.parametrize(
    "path",
    [
        *(path for path in PAGES if "EXP-" not in path),
        "/api/expenses?q=made-up",
        "/api/budgets",
        "/api/categories",
        "/api/reports",
        "/api/health",
    ],
)
def test_no_hosted_page_loads_every_expense(
    editions: tuple[FlaskClient, FlaskClient],
    monkeypatch: pytest.MonkeyPatch,
    path: str,
) -> None:
    def refuse(self: PostgresStorage) -> None:
        raise AssertionError(f"{path} loads every expense.")

    # With no expense at all, "/" leads to the page for a new account.
    body = expense("2026-12-10", "45.90", "Food", "Groceries")
    base = f"https://{ADDRESS}"
    assert (
        editions[1].post("/api/expenses", json=body, base_url=base).status_code == 201
    )
    monkeypatch.setattr(PostgresStorage, "list_all", refuse)
    reply = editions[1].get(path, base_url=base)
    assert reply.status_code == 200


def words(page: str) -> list[str]:
    """Return what a page says, without its tags, footer and account menu."""
    text = re.sub(r"<footer.*?</footer>", "", page, flags=re.S)
    text = re.sub(r'<details class="account-menu">.*?</details>', "", text, flags=re.S)
    return re.sub(r"<[^>]+>", " ", text).split()


def test_every_shared_page_says_the_same(
    editions: tuple[FlaskClient, FlaskClient],
) -> None:
    local, hosted = editions
    for method, path, body in STEPS:
        if method == "GET" or isinstance(body, bytes):
            continue
        for client, base in (
            (local, "http://localhost"),
            (hosted, f"https://{ADDRESS}"),
        ):
            client.open(path, method=method, base_url=base, json=body)
    for path in PAGES:
        mine = local.get(path, base_url="http://localhost")
        theirs = hosted.get(path, base_url=f"https://{ADDRESS}")
        assert mine.status_code == theirs.status_code, path
        if path == "/settings":
            # Each edition has its own: files on a Mac, an account online. The
            # frame around them is the same.
            assert "Your data folder" not in theirs.text
            frame = words(mine.text)
            frame = frame[: frame.index("Settings", frame.index("Export")) + 1]
            assert words(theirs.text)[: len(frame)] == frame
        else:
            told = theirs.text
            if path == "/import-export":
                # Only an account has an address and sign-in times.
                assert told.count(HostedEdition.everything_adds) == 1
                told = told.replace(HostedEdition.everything_adds, "")
                # A Mac has backups instead of this section.
                told, found = re.subn(
                    r'<section[^>]*id="import-everything".*?</section>',
                    "",
                    told,
                    flags=re.S,
                )
                assert found == 1
            assert words(told) == words(mine.text), path
