"""The Postgres migrations, on a real Postgres with made-up data (NFR-30).

Every migration goes forward, back and forward again. From version 1 on, about
2,000 made-up expenses must come through unchanged.
"""

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

import psycopg
import pytest
from made_up import add_accounts, add_sign_in_rows
from psycopg import conninfo, sql

from pennytrack_hosted.database import REQUIRED_VERSION

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "migrate_database.py"


def load_tool() -> ModuleType:
    """Import scripts/migrate_database.py, which is not a package."""
    spec = importlib.util.spec_from_file_location("migrate_database", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = load_tool()
VERSIONS = [script.revision for script in TOOL.scripts().walk_revisions()][::-1]


def describe_schema(url: str) -> list[tuple[str, ...]]:
    """Return every column, rule and index of PennyTrack's tables."""
    questions = (
        "SELECT table_name, column_name, data_type, is_nullable, column_default, "
        "generation_expression FROM information_schema.columns "
        "WHERE table_schema = 'pennytrack'",
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
        "FROM pg_constraint WHERE connamespace = 'pennytrack'::regnamespace",
        "SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'pennytrack'",
        "SELECT tablename, policyname, cmd, qual, with_check, roles::text "
        "FROM pg_policies WHERE schemaname = 'pennytrack'",
    )
    with psycopg.connect(url) as connection:
        rows = [row for text in questions for row in connection.execute(text)]
    return sorted(tuple(map(str, row)) for row in rows)


def read_rows(url: str) -> dict[str, list[dict[str, str]]]:
    """Return every row of every table, with each value as text."""
    found = {}
    with psycopg.connect(url) as connection:
        tables = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'pennytrack' "
            "AND tablename <> 'schema_version' ORDER BY tablename"
        ).fetchall()
        for (table,) in tables:
            name = sql.Identifier("pennytrack", table)
            query = sql.SQL("SELECT to_jsonb(t) FROM {} t").format(name)
            rows = [row for (row,) in connection.execute(query)]
            found[table] = sorted(rows, key=str)
    return found


# The chain of migrations


def test_the_website_needs_the_newest_version() -> None:
    assert int(TOOL.newest_version()) == REQUIRED_VERSION


def test_the_migrations_are_numbered_and_say_what_going_back_deletes() -> None:
    assert VERSIONS == [f"{n:04d}" for n in range(1, len(VERSIONS) + 1)]
    for version in VERSIONS:
        script = TOOL.scripts().get_revision(version)
        assert isinstance(script.module.DELETED_BY_GOING_BACK, tuple), version
        assert Path(script.path).name.startswith(f"{version}_")


def test_every_migration_goes_forward_back_and_forward(postgres_database: str) -> None:
    for version in VERSIONS:
        TOOL.forward(postgres_database, version)
        first = describe_schema(postgres_database)
        assert TOOL.stored_version(postgres_database) == version
        TOOL.back(postgres_database)
        TOOL.forward(postgres_database, version)
        assert describe_schema(postgres_database) == first, version


def test_data_survives_every_later_migration(postgres_database: str) -> None:
    TOOL.forward(postgres_database, VERSIONS[0])
    with psycopg.connect(postgres_database) as connection:
        add_accounts(connection)
    before = read_rows(postgres_database)
    assert len(before["expenses"]) == 2000
    for version in VERSIONS[1:]:
        for direction in ("forward", "back", "forward"):
            if direction == "forward":
                TOOL.forward(postgres_database, version)
            else:
                TOOL.back(postgres_database)
            after = read_rows(postgres_database)
            for table, rows in before.items():
                kept = [{key: row[key] for key in rows[0]} for row in after[table]]
                assert sorted(kept, key=str) == rows, (version, table)


def test_going_all_the_way_back_leaves_no_table(postgres_database: str) -> None:
    TOOL.forward(postgres_database)
    for _ in VERSIONS:
        TOOL.back(postgres_database)
    assert read_rows(postgres_database) == {}
    assert TOOL.stored_version(postgres_database) is None


def test_a_preview_never_loses_its_kind(postgres_database: str) -> None:
    """Without its kind, a complete export would be taken for a CSV file."""
    TOOL.forward(postgres_database)
    with psycopg.connect(postgres_database) as connection:
        accounts = add_accounts(connection, (1,))
        add_sign_in_rows(connection, accounts)
    while TOOL.stored_version(postgres_database) != "0006":
        TOOL.back(postgres_database)
    with psycopg.connect(postgres_database) as connection:
        kept = connection.execute(
            "SELECT count(*) FROM pennytrack.import_previews"
        ).fetchone()
    assert kept == (0,)


def test_a_second_operator_waits_for_the_first(postgres_database: str) -> None:
    environment = {**os.environ, TOOL.URL_SETTING: postgres_database}
    with psycopg.connect(postgres_database, autocommit=True) as first:
        first.execute("SELECT pg_advisory_lock(%s)", [TOOL.LOCK_NUMBER])
        with subprocess.Popen(
            [sys.executable, str(SCRIPT), "forward", "--yes"],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as second:
            wait_until_it_waits(first)
            assert second.poll() is None
            assert TOOL.stored_version(postgres_database) is None
            first.execute("SELECT pg_advisory_unlock(%s)", [TOOL.LOCK_NUMBER])
            output, _ = second.communicate(timeout=60)
    assert second.returncode == 0, output
    assert TOOL.stored_version(postgres_database) == VERSIONS[-1]


def wait_until_it_waits(connection: psycopg.Connection) -> None:
    """Return once another program waits for the operators' lock here."""
    query = (
        "SELECT count(*) FROM pg_locks JOIN pg_database d ON d.oid = database "
        "WHERE locktype = 'advisory' AND NOT granted "
        "AND datname = current_database()"
    )
    deadline = time.monotonic() + 30
    while connection.execute(query).fetchone() == (0,):
        assert time.monotonic() < deadline, "The second operator did not wait."
        time.sleep(0.05)


# The operator's command


def run(
    url: str,
    command: str,
    typed: str,
    monkeypatch: pytest.MonkeyPatch,
) -> int:
    monkeypatch.setattr("builtins.input", lambda question: typed)
    return TOOL.main([command], {TOOL.URL_SETTING: url})


def test_the_command_asks_before_it_changes_anything(
    postgres_database: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    name = TOOL.database_name(postgres_database)
    assert run(postgres_database, "forward", "yes", monkeypatch) == 1
    assert TOOL.stored_version(postgres_database) is None
    assert run(postgres_database, "forward", name, monkeypatch) == 0
    with psycopg.connect(postgres_database) as connection:
        add_accounts(connection)
    assert run(postgres_database, "back", "yes", monkeypatch) == 1
    assert TOOL.stored_version(postgres_database) == VERSIONS[-1]
    capsys.readouterr()
    for _ in VERSIONS:
        assert run(postgres_database, "back", name, monkeypatch) == 0
    output = capsys.readouterr().out
    assert "expenses: 2,000 rows" in output
    assert run(postgres_database, "back", name, monkeypatch) == 1
    assert run(postgres_database, "status", "", monkeypatch) == 0


def test_the_address_is_asked_for_without_showing_it(
    postgres_database: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("getpass.getpass", lambda question: postgres_database)
    assert TOOL.main(["status"], {}) == 0
    assert "version none" in capsys.readouterr().out


def test_the_command_reaches_a_database_elsewhere_encrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(TOOL, "do_status", asked.append)
    url = "postgresql://operator@db.example/pennytrack"
    assert TOOL.main(["status"], {TOOL.URL_SETTING: url}) == 0
    assert [conninfo.conninfo_to_dict(u)["sslmode"] for u in asked] == ["require"]


def test_a_problem_never_shows_the_address(
    capfd: pytest.CaptureFixture[str],
) -> None:
    url = "postgresql://operator:made-up-password@127.0.0.1:1/somewhere"
    assert TOOL.main(["status"], {TOOL.URL_SETTING: url}) == 1
    captured = capfd.readouterr()
    assert "OperationalError" in captured.err
    for private in ("made-up-password", "operator", "127.0.0.1"):
        assert private not in captured.out + captured.err


# What the tables refuse

ACCOUNT = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
EXPENSE = {
    "account_id": ACCOUNT,
    "number": 1,
    "date": "2026-12-10",
    "amount_cents": 4590,
    "category": "Food",
    "description": "Made-up groceries",
}
BUDGET = {
    "account_id": ACCOUNT,
    "category": "Food",
    "effective_from": "2026-12-01",
    "amount_cents": 45_000,
}


@pytest.fixture
def tables(postgres_database: str) -> psycopg.Connection:
    """A connection to the newest tables, with two empty accounts."""
    TOOL.forward(postgres_database)
    connection = psycopg.connect(postgres_database, autocommit=True)
    for account in (ACCOUNT, OTHER):
        connection.execute("INSERT INTO pennytrack.accounts VALUES (%s)", [account])
    yield connection
    connection.close()


def insert(connection: psycopg.Connection, table: str, row: dict) -> None:
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier("pennytrack", table),
        sql.SQL(", ").join(map(sql.Identifier, row)),
        sql.SQL(", ").join(map(sql.Placeholder, row)),
    )
    connection.execute(query, row)


@pytest.mark.parametrize("cents", [1, 99_999_999_999])
def test_the_smallest_and_largest_amounts_fit(
    tables: psycopg.Connection, cents: int
) -> None:
    insert(tables, "expenses", {**EXPENSE, "amount_cents": cents})
    row = tables.execute("SELECT amount_cents FROM pennytrack.expenses").fetchone()
    assert row == (cents,)


@pytest.mark.parametrize(
    ("table", "change"),
    [
        ("expenses", {"amount_cents": 0}),
        ("expenses", {"amount_cents": -1}),
        ("expenses", {"amount_cents": 100_000_000_000}),
        ("expenses", {"amount_cents": None}),
        ("expenses", {"number": 0}),
        ("expenses", {"category": "  "}),
        ("expenses", {"category": None}),
        ("expenses", {"description": ""}),
        ("expenses", {"date": "10000-01-01"}),
        ("expenses", {"date": "0044-03-15 BC"}),
        ("expenses", {"date": None}),
        ("expenses", {"version": 0}),
        ("expenses", {"account_id": None}),
        ("expenses", {"account_id": "00000000-0000-4000-8000-000000000009"}),
        ("budget_changes", {"amount_cents": 0}),
        ("budget_changes", {"category": " "}),
        ("budget_changes", {"effective_from": "2026-12-02"}),
        ("budget_changes", {"account_id": None}),
    ],
)
def test_bad_rows_are_refused(
    tables: psycopg.Connection, table: str, change: dict
) -> None:
    good = EXPENSE if table == "expenses" else BUDGET
    insert(tables, table, good)
    # Another number and month, so only the change itself can be the reason.
    other = {"number": 2} if table == "expenses" else {"effective_from": "2027-01-01"}
    with pytest.raises(psycopg.IntegrityError):
        insert(tables, table, {**good, **other, **change})


def test_numbers_and_names_are_unique_within_an_account_only(
    tables: psycopg.Connection,
) -> None:
    insert(tables, "expenses", EXPENSE)
    insert(tables, "expenses", {**EXPENSE, "account_id": OTHER})
    insert(tables, "categories", {"account_id": ACCOUNT, "name": "Stra\u00dfe"})
    insert(tables, "categories", {"account_id": OTHER, "name": "Stra\u00dfe"})
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert(tables, "expenses", EXPENSE)
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert(tables, "categories", {"account_id": ACCOUNT, "name": "STRASSE"})


@pytest.mark.parametrize(("first", "second"), [("Food", "FOOD"), (None, None)])
def test_a_budget_changes_once_a_month(
    tables: psycopg.Connection, first: str | None, second: str | None
) -> None:
    insert(tables, "budget_changes", {**BUDGET, "category": first})
    later = {**BUDGET, "category": second, "effective_from": "2027-01-01"}
    insert(tables, "budget_changes", later)
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert(tables, "budget_changes", {**BUDGET, "category": second})


def test_the_same_form_cannot_add_two_expenses(tables: psycopg.Connection) -> None:
    code = "00000000-0000-4000-8000-00000000000a"
    insert(tables, "expenses", {**EXPENSE, "submission_id": code})
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert(tables, "expenses", {**EXPENSE, "number": 2, "submission_id": code})
    for number in (3, 4):
        insert(tables, "expenses", {**EXPENSE, "number": number})


def test_a_number_that_is_used_again_belongs_to_another_row(
    tables: psycopg.Connection,
) -> None:
    seen = set()
    for _ in range(2):
        insert(tables, "expenses", EXPENSE)
        seen.add(tables.execute("SELECT row_id FROM pennytrack.expenses").fetchone())
        tables.execute("DELETE FROM pennytrack.expenses")
    assert len(seen) == 2


def test_deleting_an_account_deletes_only_its_rows(postgres_database: str) -> None:
    TOOL.forward(postgres_database)
    with psycopg.connect(postgres_database) as connection:
        accounts = add_accounts(connection, (20, 30))
        add_sign_in_rows(connection, accounts)
        query = "DELETE FROM pennytrack.accounts WHERE id = %s"
        connection.execute(query, [accounts[0]])
    rows = read_rows(postgres_database)
    assert len(rows["expenses"]) == 30
    # An invitation belongs to nobody yet, and strangers are only counted.
    assert len(rows.pop("invitations")) == len(rows.pop("refused_strangers")) == 1
    # Events stay for 90 days, with the random ID and nothing else (NFR-36).
    assert len(rows.pop("security_events")) == 2
    for table, found in rows.items():
        key = "id" if table == "accounts" else "account_id"
        assert {row[key] for row in found} == {str(accounts[1])}, table
