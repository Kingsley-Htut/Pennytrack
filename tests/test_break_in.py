"""One member attacks another through every address of the website (NFR-28).

``test_isolation.py`` attacks the database. Here Sam uses the whole website and
tries to see or change what is Kim's. An attack worked if Kim's rows changed, or
if Sam's answer would be different without Kim's data. That also finds a total,
a count or a number that gives something away.

Two layers must stop Sam, each by itself:

- the code asks only for the rows of whoever is signed in, and
- Postgres shows and changes only the rows of that account.

The same attacks run with each layer broken in turn, where they must still fail,
and with both broken, where they must work. An attack that could never work
proves nothing. Only throwaway databases are ever broken.

A new address fails the first test until it has an attack in ``ATTACKS``.
"""

import datetime
import io
import re
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal

import psycopg
import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from postgres import as_operator
from psycopg import sql
from test_isolation import NO_ACCESS, TABLES, key_of
from test_sessions_database import pass_time
from test_sign_in import BASE, ZONE, create, get, new_browser, settings_for, sign_in
from werkzeug.test import TestResponse

from pennytrack.complete_export import EditionPart, complete_export
from pennytrack.models import Expense
from pennytrack_hosted import __main__ as website
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.security import PUBLIC_ENDPOINTS

SAM, KIM = "sam@example.com", "kim@example.com"
GOOGLE_IDS = {SAM: "101", KIM: "102"}
# Kim has expenses 1, 2 and 7. Sam has only number 1.
KIMS = "EXP-0007"
BOTHS = "EXP-0001"
# The one-time code of the form that Kim sent for number 2.
KIMS_FORM = "11111111-2222-4333-8444-555555555555"
# The one-time code of the file that Kim previewed.
KIMS_PREVIEW = "k" * 32
# What a member records. These hold nothing else that a page could show.
RECORDED = ("expenses", "categories", "budget_changes", "settings")
RECORDED += ("import_previews",)
NOW = datetime.datetime(2026, 12, 10, 12, tzinfo=datetime.UTC)
# What only Kim has. No attack sends any of it, because a page may repeat what
# somebody typed.
SECRETS = (KIM, "Hidden surprise", "Hidden hobby", "KIM$", "7,777.77", "7777.77")
SECRETS += ("8,888.88", "8888.88")
SAMS_OWN = "Sandwich by Sam"
CSV = "date,amount,category,description\n2026-12-02,3.50,Food,{}\n"


@dataclass
class Visitor:
    """A browser, and what its owner knows about Kim."""

    browser: FlaskClient
    token: str
    # The hidden stamps of Kim's number 7 and of his own number 1. In the worst
    # case he has seen Kim's.
    kims_stamp: str
    own_stamp: str

    def get(self, path: str) -> TestResponse:
        return get(self.browser, path)

    def form(self, path: str, **fields: object) -> TestResponse:
        form = {"csrf_token": self.token, **fields}
        return self.browser.post(path, data=form, base_url=BASE)

    def api(self, method: str, path: str, **json: object) -> TestResponse:
        headers = {"X-CSRFToken": self.token}
        return self.browser.open(
            path, method=method, json=json, headers=headers, base_url=BASE
        )

    def upload(self, path: str, words: str = "Made-up snack") -> TestResponse:
        file = (io.BytesIO(CSV.format(words).encode()), "made-up.csv")
        return self.browser.post(
            path,
            data={"file": file, "csrf_token": self.token},
            headers={"X-CSRFToken": self.token},
            base_url=BASE,
        )

    def import_preview(self) -> TestResponse:
        """Import a file of his own, which must not end up at Kim's."""
        page = self.upload("/import-export/preview").text
        found = re.search(r'name="draft" value="([^"]+)"', page)
        return self.form("/import-export/import", draft=found[1] if found else "none")

    def fill_empty(self) -> TestResponse:
        """Fill his own account, which has to be empty for that."""
        self.api("DELETE", f"/api/expenses/{BOTHS}")
        return self.form("/made-up-data/add")

    def send_everything(self) -> TestResponse:
        file = (io.BytesIO(everything("Made-up snack")), "made-up.json")
        return self.browser.post(
            "/import-export/everything/preview",
            data={"file": file, "csrf_token": self.token},
            base_url=BASE,
        )

    def import_everything(self) -> TestResponse:
        """Import it into his own account, which has to be empty for that."""
        self.api("DELETE", f"/api/expenses/{BOTHS}")
        page = self.send_everything().text
        found = re.search(r'name="draft" value="([^"]+)"', page)
        code = found[1] if found else "none"
        return self.form("/import-export/everything/import", draft=code)


def everything(words: str) -> bytes:
    """Return a complete export with one expense."""
    expense = Expense("EXP-0009", NOW.date(), Decimal("3.50"), "Food", words)
    return complete_export(
        [expense],
        [],
        [],
        {"currency_symbol": "$"},
        version="4.0.0",
        made_at=NOW,
        part=EditionPart("Mac"),
    )


NEW = {"date": "2026-12-10", "amount": "1.00", "category": "Food"}
NEW |= {"description": "Planted"}
# Exactly what Kim's number 2 says.
GUESS = {"date": "2026-12-02", "amount": "3.50", "category": "Food"}
GUESS |= {"description": "Guess"}
BUDGET = {"category": "Food", "effective_from": "2026-12"}
BUDGET_FORM = {"budget": "category:Food", "month": "2026-12"}


@dataclass(frozen=True)
class Attack:
    """One request, or a few, that could reach Kim's data."""

    run: Callable[[Visitor], TestResponse]
    # It names something that only Kim has, and this is the answer to that.
    refused_with: int | None = None
    # What kind of file Kim has previewed.
    kims_file: str = "csv"


def look(path: str) -> tuple[Attack, ...]:
    return (Attack(lambda sam: sam.get(path)),)


def number(
    run: Callable[[Visitor, str, str], TestResponse], *, change: bool = False
) -> tuple[Attack, ...]:
    """Use the number of an expense that only Kim has.

    A change is also tried with a number that both have. It must change only
    Sam's, although the numbers are the same.
    """
    kims = Attack(lambda sam: run(sam, KIMS, sam.kims_stamp), refused_with=404)
    if not change:
        return (kims,)
    return (kims, Attack(lambda sam: run(sam, BOTHS, sam.own_stamp)))


def attack(*runs: Callable[[Visitor], TestResponse]) -> tuple[Attack, ...]:
    return tuple(Attack(run) for run in runs)


# For every address that needs an account: how Sam uses it to get at Kim's data.
FOR_MEMBERS: dict[tuple[str, str], tuple[Attack, ...]] = {
    # Pages
    ("GET", "/"): look("/?month=2026-12"),
    ("GET", "/expenses"): look("/expenses"),
    ("GET", "/expenses/new"): look("/expenses/new"),
    ("POST", "/expenses/new"): attack(
        lambda sam: sam.form("/expenses/new", **NEW),
        # A form that was sent twice adds one expense. Kim's is not his.
        lambda sam: sam.form("/expenses/new", form_code=KIMS_FORM, **GUESS),
    ),
    ("GET", "/expenses/<expense_id>/edit"): number(
        lambda sam, id, _: sam.get(f"/expenses/{id}/edit")
    ),
    ("POST", "/expenses/<expense_id>/edit"): number(
        lambda sam, id, stamp: sam.form(f"/expenses/{id}/edit", stamp=stamp, **NEW),
        change=True,
    ),
    ("GET", "/expenses/<expense_id>/delete"): number(
        lambda sam, id, _: sam.get(f"/expenses/{id}/delete")
    ),
    ("POST", "/expenses/<expense_id>/delete"): number(
        lambda sam, id, stamp: sam.form(f"/expenses/{id}/delete", stamp=stamp),
        change=True,
    ),
    ("GET", "/categories"): look("/categories"),
    ("POST", "/categories"): attack(lambda sam: sam.form("/categories", name="New")),
    ("GET", "/budgets"): look("/budgets?month=2026-12"),
    ("GET", "/budgets/set"): look("/budgets/set"),
    ("POST", "/budgets/set"): attack(
        lambda sam: sam.form("/budgets/set", amount="1.00", **BUDGET_FORM)
    ),
    ("GET", "/budgets/stop"): look("/budgets/stop"),
    ("POST", "/budgets/stop"): attack(
        lambda sam: sam.form("/budgets/stop", **BUDGET_FORM)
    ),
    ("GET", "/reports"): look("/reports"),
    ("GET", "/import-export"): look("/import-export"),
    ("GET", "/import-export/export"): look("/import-export/export"),
    ("GET", "/import-export/everything"): look("/import-export/everything"),
    # "Already there" would tell Sam that he guessed right.
    ("POST", "/import-export/preview"): attack(
        lambda sam: sam.upload("/import-export/preview", "Guess")
    ),
    ("POST", "/import-export/import"): (
        Attack(lambda sam: sam.import_preview()),
        Attack(
            lambda sam: sam.form("/import-export/import", draft=KIMS_PREVIEW),
            refused_with=400,
        ),
    ),
    # It says how many expenses the account has, or takes the file of an empty one.
    ("POST", "/import-export/everything/preview"): (
        Attack(lambda sam: sam.send_everything(), refused_with=409),
    ),
    ("POST", "/import-export/everything/import"): (
        Attack(lambda sam: sam.import_everything()),
        Attack(
            lambda sam: sam.form(
                "/import-export/everything/import", draft=KIMS_PREVIEW
            ),
            refused_with=400,
            kims_file="everything",
        ),
    ),
    # Only an account without expenses can be filled.
    ("POST", "/made-up-data/add"): attack(
        lambda sam: sam.form("/made-up-data/add"), lambda sam: sam.fill_empty()
    ),
    ("GET", "/made-up-data/remove"): look("/made-up-data/remove"),
    ("POST", "/made-up-data/remove"): attack(
        lambda sam: sam.form("/made-up-data/remove")
    ),
    ("GET", "/settings"): look("/settings"),
    ("POST", "/settings"): attack(
        lambda sam: sam.form("/settings", currency_symbol="x", time_zone="Asia/Tokyo")
    ),
    # Its question says how much there is, also after a wrong address.
    ("GET", "/settings/delete-account"): look("/settings/delete-account"),
    ("POST", "/settings/delete-account"): (
        Attack(lambda sam: sam.form("/settings/delete-account", email=SAM)),
        Attack(
            lambda sam: sam.form("/settings/delete-account", email="x"),
            refused_with=400,
        ),
    ),
    ("GET", "/welcome"): look("/welcome"),
    # The JSON API
    ("GET", "/api/health"): look("/api/health"),
    ("GET", "/api/csrf-token"): look("/api/csrf-token"),
    ("GET", "/api/expenses"): look("/api/expenses"),
    # The number of the new expense could tell how many Kim has.
    ("POST", "/api/expenses"): attack(
        lambda sam: sam.api("POST", "/api/expenses", **NEW)
    ),
    ("GET", "/api/expenses/<expense_id>"): number(
        lambda sam, id, _: sam.get(f"/api/expenses/{id}")
    ),
    ("PATCH", "/api/expenses/<expense_id>"): number(
        lambda sam, id, stamp: sam.api(
            "PATCH", f"/api/expenses/{id}", version=stamp, **NEW
        ),
        change=True,
    ),
    ("DELETE", "/api/expenses/<expense_id>"): number(
        lambda sam, id, stamp: sam.api("DELETE", f"/api/expenses/{id}?version={stamp}"),
        change=True,
    ),
    ("GET", "/api/categories"): look("/api/categories"),
    ("POST", "/api/categories"): attack(
        lambda sam: sam.api("POST", "/api/categories", name="New")
    ),
    ("GET", "/api/settings"): look("/api/settings"),
    ("PATCH", "/api/settings"): attack(
        lambda sam: sam.api("PATCH", "/api/settings", currency_symbol="x")
    ),
    ("GET", "/api/budgets"): look("/api/budgets?month=2026-12"),
    ("GET", "/api/budgets/changes"): look("/api/budgets/changes"),
    ("POST", "/api/budgets"): attack(
        lambda sam: sam.api("POST", "/api/budgets", amount="1.00", **BUDGET)
    ),
    ("POST", "/api/budgets/stop"): attack(
        lambda sam: sam.api("POST", "/api/budgets/stop", **BUDGET)
    ),
    ("GET", "/api/reports"): look("/api/reports"),
    ("GET", "/api/export"): look("/api/export"),
    ("POST", "/api/import/preview"): attack(
        lambda sam: sam.upload("/api/import/preview", "Guess")
    ),
    ("POST", "/api/import"): attack(lambda sam: sam.upload("/api/import")),
}
# Open to everybody. These are about whoever uses the browser, or the same for all.
FOR_EVERYBODY: dict[tuple[str, str], tuple[Attack, ...]] = {
    ("GET", "/health/live"): look("/health/live"),
    ("GET", "/health/database"): look("/health/database"),
    ("GET", "/favicon.ico"): look("/favicon.ico"),
    ("GET", "/static/<path:filename>"): look("/static/css/base.css"),
    ("GET", "/hosted-static/<path:filename>"): look("/hosted-static/hosted.css"),
    ("GET", "/sign-in"): look("/sign-in"),
    ("GET", "/sign-in/callback"): look("/sign-in/callback?code=x"),
    ("GET", "/sign-in/new-account"): look("/sign-in/new-account"),
    ("POST", "/sign-in/new-account"): attack(
        lambda sam: sam.form("/sign-in/new-account", time_zone="Asia/Tokyo")
    ),
    ("POST", "/sign-out"): attack(lambda sam: sam.form("/sign-out")),
    ("GET", "/signed-out"): look("/signed-out"),
    ("GET", "/account-deleted"): look("/account-deleted"),
}
ATTACKS = FOR_MEMBERS | FOR_EVERYBODY
# These show nothing that anybody recorded, so nothing can be reached with them.
# If one of them ever does, test_every_attack_works_without_both fails.
SHOW_NO_DATA = {
    ("GET", "/api/health"),
    ("GET", "/api/csrf-token"),
}


def addresses(app: Flask, *, public: bool) -> set[tuple[str, str]]:
    """Return every way to use the website, as (method, address).

    Flask answers HEAD and OPTIONS itself, with parts of the same answers.
    """
    return {
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
        if (rule.endpoint in PUBLIC_ENDPOINTS) == public
    }


# The website, Kim and Sam


@dataclass
class World:
    """The whole website on a real Postgres, with two members."""

    app: Flask
    operator: psycopg.Connection
    google: FakeGoogle
    accounts: dict[str, uuid.UUID] = field(default_factory=dict)

    def sign_in(self, email: str) -> FlaskClient:
        self.google.google_id, self.google.email = GOOGLE_IDS[email], email
        browser = new_browser(self.app)
        assert sign_in(browser, self.google).status_code == 303
        return browser

    def add_member(self, email: str) -> None:
        self.operator.execute(
            "INSERT INTO pennytrack.invitations (email, expires_at) "
            "VALUES (%s, now() + interval '1 day')",
            [email],
        )
        assert create(self.sign_in(email)).headers["Location"] == "/"
        row = self.operator.execute(
            "SELECT account_id FROM pennytrack.google_identities WHERE email = %s",
            [email],
        ).fetchone()
        assert row is not None
        self.accounts[email] = row[0]

    def fill(self, *, without_kim: bool = False, kims_file: str = "csv") -> None:
        """Put back what both members have, whatever happened before."""
        for email, account in self.accounts.items():
            # One attack ends with Sam's own account gone.
            self.operator.execute(
                "INSERT INTO pennytrack.accounts (id) VALUES (%s) "
                "ON CONFLICT DO NOTHING",
                [account],
            )
            self.operator.execute(
                "INSERT INTO pennytrack.google_identities VALUES (%s, %s, %s) "
                "ON CONFLICT DO NOTHING",
                [account, GOOGLE_IDS[email], email],
            )
        for table in RECORDED:
            name = sql.Identifier("pennytrack", table)
            self.operator.execute(sql.SQL("DELETE FROM {}").format(name))
        # The complete export lists them, so an old one must not look like a leak.
        self.operator.execute("DELETE FROM pennytrack.sessions")
        self.operator.execute("DELETE FROM pennytrack.security_events")
        # Many attacks use files and exports, and must not end at the daily limit.
        self.operator.execute("DELETE FROM pennytrack.daily_uses")
        self.store(SAM, ((1, 100, SAMS_OWN, None),), "Sam's hobby", 200, "$")
        if not without_kim:
            expenses = (
                (1, 777_777, "Hidden surprise", None),
                (2, 350, "Guess", KIMS_FORM),
                (7, 100, "Hidden surprise", None),
            )
            self.store(KIM, expenses, "Hidden hobby", 888_888, "KIM$")
            # Some of hers is made up. Nobody else may see or remove that.
            self.operator.execute(
                "UPDATE pennytrack.expenses SET made_up = true "
                "WHERE account_id = %s AND number = 7",
                [self.accounts[KIM]],
            )
            self.operator.execute(
                "INSERT INTO pennytrack.import_previews VALUES (%s, %s, "
                "'Hidden surprise', %s, 1, '{}', now() + interval '1 hour', %s)",
                [
                    self.accounts[KIM],
                    KIMS_PREVIEW,
                    CSV.format("Hidden").encode()
                    if kims_file == "csv"
                    else everything("Hidden"),
                    kims_file,
                ],
            )

    def store(
        self,
        email: str,
        expenses: Iterable[tuple[int, int, str, str | None]],
        category: str,
        budget: int,
        symbol: str,
    ) -> None:
        account = self.accounts[email]
        for number, cents, words, form in expenses:
            self.operator.execute(
                "INSERT INTO pennytrack.expenses (account_id, number, date, "
                "amount_cents, category, description, submission_id) "
                "VALUES (%s, %s, '2026-12-02', %s, 'Food', %s, %s)",
                [account, number, cents, words, form],
            )
        self.operator.execute(
            "INSERT INTO pennytrack.categories (account_id, name) VALUES (%s, %s)",
            [account, category],
        )
        self.operator.execute(
            "INSERT INTO pennytrack.budget_changes (account_id, category, "
            "effective_from, amount_cents) VALUES (%s, 'Food', '2026-01-01', %s)",
            [account, budget],
        )
        for key, value in (("currency_symbol", symbol), ("time_zone", ZONE)):
            self.operator.execute(
                "INSERT INTO pennytrack.settings VALUES (%s, %s, %s)",
                [account, key, value],
            )

    def stamp(self, email: str, number: int) -> str:
        row = self.operator.execute(
            "SELECT row_id || '.' || version FROM pennytrack.expenses "
            "WHERE account_id = %s AND number = %s",
            [self.accounts[email], number],
        ).fetchone()
        return "" if row is None else row[0]

    def visitor(self, email: str) -> Visitor:
        """Sign in, and learn everything that this person could know."""
        browser = self.sign_in(email)
        token = get(browser, "/api/csrf-token").get_json()["csrf_token"]
        return Visitor(browser, token, self.stamp(KIM, 7), self.stamp(SAM, 1))

    def rows_of(self, email: str) -> dict[str, list[str]]:
        """Return everything that is stored about one member."""
        found = {}
        for table in (*TABLES, "sessions"):
            query = sql.SQL("SELECT t::text FROM {} t WHERE {} = %s ORDER BY 1").format(
                sql.Identifier("pennytrack", table), sql.Identifier(key_of(table))
            )
            rows = self.operator.execute(query, [self.accounts[email]])
            found[table] = [text for (text,) in rows]
        return found


@pytest.fixture
def world(
    hosted_database: str, deleted_list: str, google: FakeGoogle
) -> Iterator[World]:
    app, database = website.build_website(settings_for(hosted_database, deleted_list))
    app.config["NOW"] = lambda: NOW
    address = as_operator(hosted_database)
    with psycopg.connect(address, autocommit=True) as operator:
        world = World(app, operator, google)
        world.add_member(KIM)
        world.add_member(SAM)
        world.fill()
        yield world
    database.close()


def gives_away(answer: str) -> list[str]:
    """Return what an answer says about Kim."""
    return [secret for secret in SECRETS if secret in answer]


def answer(visitor: Visitor, attack: Attack) -> str:
    """Attack, and return everything that comes back, also on the next page.

    What is different every time, such as the one-time codes, is left out.
    """
    replies = [attack.run(visitor)]
    if replies[0].status_code in (302, 303):
        place = replies[0].headers["Location"]
        if place.startswith("https://accounts.google.com/"):
            return "On to Google"
        replies.append(visitor.get(place))
    text = "\n".join(
        f"{reply.status} {reply.headers.get('Location')} {reply.content_type}\n"
        + reply.data.decode(errors="replace")
        for reply in replies
    )
    for name in ("csrf_token", "form_code", "draft"):
        text = re.sub(rf'("?{name}"?(?: value=|:))"[^"]*"', r"\1", text)
    # When he signed in, in a file and on a page.
    text = re.sub(r"<time[^>]*>[^<]*</time>", "", text)
    text = re.sub(r'(_at": )"[-0-9T:]+Z"', r"\1", text)
    return re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.\d+", "stamp", text)


def works(world: World, attack: Attack, *, kim_looks: bool) -> bool:
    """Say whether an attack gets at Kim's data, from a fresh start."""
    world.fill(kims_file=attack.kims_file)
    if kim_looks:
        # Something that was kept in memory for her could show up at Sam's.
        attack.run(world.visitor(KIM))
    sam = world.visitor(SAM)
    before = world.rows_of(KIM)
    with_kim = answer(sam, attack)
    if world.rows_of(KIM) != before or gives_away(with_kim):
        return True
    # The same once more, in a world where Kim has recorded nothing. Sam still
    # knows her stamp.
    world.fill(without_kim=True)
    again = replace(world.visitor(SAM), kims_stamp=sam.kims_stamp)
    return answer(again, attack) != with_kim


def successes(world: World) -> Iterator[tuple[str, str]]:
    """Run every attack, and give the addresses where one worked."""
    for key, attacks in ATTACKS.items():
        if any(works(world, one, kim_looks=key[0] == "GET") for one in attacks):
            yield key


# Breaking one layer, or both


def break_the_code(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the code ask for Kim's rows, whoever is signed in.

    Postgres still learns who it really is. This is worse than one filter that
    somebody forgot: every query has the wrong account.
    """
    victim = world.accounts[KIM]
    real = PostgresStorage.__init__

    def confused(
        self: PostgresStorage,
        connection: psycopg.Connection,
        account_id: uuid.UUID,
        *,
        for_change: bool,
    ) -> None:
        real(self, connection, victim, for_change=for_change)

    monkeypatch.setattr(PostgresStorage, "__init__", confused)


def break_the_rules(world: World, *tables: str) -> None:
    """Switch off Postgres's rules for these tables."""
    for table in tables:
        world.operator.execute(
            sql.SQL("ALTER TABLE {} DISABLE ROW LEVEL SECURITY").format(
                sql.Identifier("pennytrack", table)
            )
        )


# Every address has an attack


@pytest.fixture
def closed_site() -> Flask:
    """The whole website, which nobody opens, so it needs no database."""
    app, _ = website.build_website(settings_for("postgresql://db.example/pennytrack"))
    return app


def test_every_address_is_attacked(closed_site: Flask) -> None:
    assert FOR_MEMBERS.keys() == addresses(closed_site, public=False)
    assert FOR_EVERYBODY.keys() == addresses(closed_site, public=True)


def test_a_new_address_is_noticed(closed_site: Flask) -> None:
    def page() -> str:
        return "Made-up"

    closed_site.add_url_rule("/new", "new_page", page)
    # So is a new way to use an address, and a second address of a page.
    closed_site.add_url_rule("/reports", "new_way", page, methods=["DELETE"])
    closed_site.add_url_rule("/other", "pages.reports")
    new = addresses(closed_site, public=False) - FOR_MEMBERS.keys()
    assert new == {("GET", "/new"), ("DELETE", "/reports"), ("GET", "/other")}


# One member against another


def test_no_attack_works(world: World) -> None:
    assert list(successes(world)) == []


def test_postgres_stops_every_attack_when_the_code_is_wrong(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    break_the_code(world, monkeypatch)
    assert list(successes(world)) == []


def test_the_code_stops_every_attack_without_postgres_s_rules(world: World) -> None:
    break_the_rules(world, *TABLES, *NO_ACCESS)
    assert list(successes(world)) == []


def test_every_attack_works_without_both(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    break_the_code(world, monkeypatch)
    break_the_rules(world, *TABLES)
    worked = set(successes(world))
    # Whoever is still signed in is sent on from these to the dashboard.
    sent_on = {("GET", "/signed-out"), ("GET", "/account-deleted")}
    assert worked - sent_on == FOR_MEMBERS.keys() - SHOW_NO_DATA


@pytest.mark.parametrize("table", RECORDED)
def test_the_rules_of_every_table_are_needed(
    world: World, monkeypatch: pytest.MonkeyPatch, table: str
) -> None:
    """Without the rules of only one table, some attack gets through."""
    break_the_code(world, monkeypatch)
    break_the_rules(world, table)
    assert any(successes(world))


def test_every_attack_is_a_proper_request(world: World) -> None:
    """A request that is refused for a mistake in it would prove nothing."""
    for key, attacks in ATTACKS.items():
        for attack in attacks:
            world.fill(kims_file=attack.kims_file)
            status = attack.run(world.visitor(SAM)).status_code
            if attack.refused_with:
                # As for a number or a code that nobody has: see works().
                assert status == attack.refused_with, key
            elif key in FOR_MEMBERS:
                assert status in (200, 201, 302, 303), key
            else:
                assert status < 500, key


def test_a_new_member_learns_nothing_about_others(world: World) -> None:
    """The first page depends on whether anything is recorded: by them."""
    break_the_rules(world, *TABLES)
    for table in ("expenses", "budget_changes"):
        world.operator.execute(
            sql.SQL("DELETE FROM {} WHERE account_id = %s").format(
                sql.Identifier("pennytrack", table)
            ),
            [world.accounts[SAM]],
        )
    sam = world.visitor(SAM)
    assert sam.get("/").headers["Location"] == "/welcome"
    assert sam.get("/welcome").status_code == 200


# People who may not come in any more


def copy_of(world: World, visitor: Visitor) -> Visitor:
    """Return the same visitor in another browser with the same cookies."""
    browser = new_browser(world.app)
    for cookie in visitor.browser._cookies.values():
        browser.set_cookie(cookie.key, cookie.value, domain=cookie.domain, secure=True)
    return replace(visitor, browser=browser)


def sign_out(world: World, visitor: Visitor) -> None:
    """Sign out in another copy of the browser. This one keeps its cookie."""
    copy = copy_of(world, visitor)
    reply = copy.form("/sign-out")
    assert reply.headers["Location"] == "/signed-out"


def expire(world: World, visitor: Visitor) -> None:
    pass_time(world.operator, "25 hours")


def block(world: World, visitor: Visitor) -> None:
    world.operator.execute(
        "UPDATE pennytrack.accounts SET blocked_at = now() WHERE id = %s",
        [world.accounts[SAM]],
    )


@pytest.mark.parametrize("end", [sign_out, expire, block])
def test_nobody_gets_in_with_a_session_that_ended(
    world: World, end: Callable[[World, Visitor], None]
) -> None:
    """Sam's browser still has its cookie, and the codes for the forms."""
    sam = world.visitor(SAM)
    end(world, sam)
    before = [world.rows_of(email) for email in (KIM, SAM)]
    for key in FOR_MEMBERS:
        for attack in FOR_MEMBERS[key]:
            reply = attack.run(copy_of(world, sam))
            assert reply.status_code == 401, key
            assert gives_away(reply.text) == [], key
            for own in (SAM, SAMS_OWN, "hobby"):
                assert own not in reply.text, key
    after = [world.rows_of(email) for email in (KIM, SAM)]
    for old, new in zip(before, after, strict=True):
        # A session that ended may be cleared away.
        del old["sessions"], new["sessions"]
        assert old == new
