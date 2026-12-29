"""Sessions in a real Postgres: time limits, new codes and blocking (ADR 0036)."""

import secrets
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import add_account
from fake_google import FakeGoogle
from postgres import as_operator
from test_sessions import code_in, cookie, give, is_member, sign_out
from test_sign_in import get, new_browser, settings_for, sign_in
from test_sign_in_database import load_command, nobody

from pennytrack.repository import StorageError
from pennytrack_hosted.accounts import PostgresAccounts
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase
from pennytrack_hosted.sessions import PostgresSessions, fingerprint

REFUSED = psycopg.errors.InsufficientPrivilege
SAM = "sam@example.com"


@pytest.fixture
def database(hosted_database: str) -> Iterator[RequestDatabase]:
    found = RequestDatabase(hosted_database, PostgresStorage, nobody)
    yield found
    found.close()


@pytest.fixture
def store(database: RequestDatabase) -> PostgresSessions:
    return PostgresSessions(database)


@pytest.fixture
def operator(hosted_database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(as_operator(hosted_database), autocommit=True) as connection:
        yield connection


@pytest.fixture
def account(hosted_database: str, operator: psycopg.Connection) -> uuid.UUID:
    made = add_account(hosted_database)
    operator.execute(
        "INSERT INTO pennytrack.google_identities VALUES (%s, '1', %s)", [made, SAM]
    )
    return made


def new_code() -> bytes:
    return fingerprint(secrets.token_urlsafe(32))


def start(store: PostgresSessions, account: uuid.UUID) -> bytes:
    code = new_code()
    assert store.start(account, code)
    return code


def works(store: PostgresSessions, code: bytes) -> bool:
    return store.use(code, new_code()) is not None


def pass_time(operator: psycopg.Connection, time: str) -> None:
    """Make every session look as if this much time had passed."""
    moments = ("code_since", "next_since", "old_until", "last_used_at", "ends_at")
    changes = ", ".join(f"{name} = {name} - %(time)s::interval" for name in moments)
    operator.execute(f"UPDATE pennytrack.sessions SET {changes}", {"time": time})


def count(operator: psycopg.Connection) -> int:
    row = operator.execute("SELECT count(*) FROM pennytrack.sessions").fetchone()
    assert row is not None
    return row[0]


# Time limits


def test_a_session_belongs_to_one_account(
    store: PostgresSessions, account: uuid.UUID, hosted_database: str
) -> None:
    mine, other = start(store, account), start(store, add_account(hosted_database))
    use = store.use(mine, new_code())
    assert use is not None
    assert (use.member.account_id, use.member.email) == (account, SAM)
    second = store.use(other, new_code())
    assert second is not None and second.member.account_id != account
    assert store.use(new_code(), new_code()) is None


def test_a_day_without_use_ends_it(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code = start(store, account)
    pass_time(operator, "23 hours 59 minutes")
    assert works(store, code)
    pass_time(operator, "24 hours")
    assert not works(store, code)
    assert count(operator) == 0


def test_a_week_ends_it_however_much_it_is_used(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code = start(store, account)
    for _ in range(13):
        pass_time(operator, "12 hours")
        fresh = new_code()
        use = store.use(code, fresh)
        assert use is not None and use.renewed
        code = fresh
        assert works(store, code)
    pass_time(operator, "12 hours")
    assert not works(store, code)
    assert count(operator) == 0


def test_sessions_that_ended_are_cleared_away(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    for _ in range(3):
        start(store, account)
    pass_time(operator, "25 hours")
    start(store, account)
    assert count(operator) == 1


def test_using_it_a_lot_writes_little(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code = start(store, account)
    look = "SELECT xmin::text FROM pennytrack.sessions"
    before = operator.execute(look).fetchone()
    for _ in range(20):
        assert works(store, code)
    assert operator.execute(look).fetchone() == before
    pass_time(operator, "6 minutes")
    before = operator.execute(look).fetchone()
    assert works(store, code)
    assert operator.execute(look).fetchone() != before


# New codes


def test_a_new_code_comes_after_an_hour(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code, fresh = start(store, account), new_code()
    pass_time(operator, "59 minutes")
    use = store.use(code, fresh)
    assert use is not None and not use.renewed
    assert not works(store, fresh)
    pass_time(operator, "1 minute")
    use = store.use(code, fresh)
    assert use is not None and use.renewed
    # From its first use on, the old code has a minute left for requests that
    # were already on their way.
    assert works(store, fresh)
    assert works(store, code)
    pass_time(operator, "61 seconds")
    assert not works(store, code)
    assert works(store, fresh)


def test_an_answer_that_gets_lost_signs_nobody_out(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code = start(store, account)
    for _ in range(3):
        pass_time(operator, "2 hours")
        use = store.use(code, new_code())
        assert use is not None and use.renewed
    assert works(store, code)


def test_many_requests_at_once_after_an_hour_all_work(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    for _ in range(10):
        code = start(store, account)
        pass_time(operator, "2 hours")

        def ask(fresh: bytes, code: bytes = code) -> bytes | None:
            use = store.use(code, fresh)
            assert use is not None
            return fresh if use.renewed else None

        with ThreadPoolExecutor(8) as people:
            given = list(people.map(ask, [new_code() for _ in range(8)]))
        # Exactly one answer carries a new code, so none can replace another.
        (fresh,) = [found for found in given if found is not None]
        with ThreadPoolExecutor(8) as people:
            assert all(people.map(lambda code: works(store, code), [fresh, code] * 8))
        store.end(fresh)


def test_ending_works_with_every_code_of_a_session(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    for which in ("present", "next", "old"):
        code, fresh = start(store, account), new_code()
        pass_time(operator, "2 hours")
        store.use(code, fresh)
        if which == "old":
            assert works(store, fresh)
        store.end({"present": code, "next": fresh, "old": code}[which])
        assert not works(store, code)
        assert not works(store, fresh)
        store.end(code)
    assert count(operator) == 0


# Blocking, and what the website may not do


@pytest.fixture
def command(
    hosted_database: str, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., int]:
    main = load_command()

    def run(what: str, typed: str = "") -> int:
        monkeypatch.setattr("builtins.input", lambda question: typed)
        address = {"PENNYTRACK_MIGRATION_DATABASE_URL": as_operator(hosted_database)}
        return main([what], address)

    return run


def test_blocking_signs_out_at_once_and_keeps_out(
    store: PostgresSessions,
    account: uuid.UUID,
    operator: psycopg.Connection,
    command: Callable[..., int],
    hosted_database: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codes = [start(store, account) for _ in range(2)]
    other = start(store, add_account(hosted_database))
    assert command("block", "SAM@example.com") == 0
    assert count(operator) == 1
    assert not any(works(store, code) for code in codes)
    assert not store.start(account, new_code())
    assert works(store, other)
    assert command("block", SAM) == 1
    capsys.readouterr()
    assert command("list") == 0
    assert "sam@example.com: BLOCKED on" in capsys.readouterr().out
    assert command("unblock", SAM) == 0
    assert command("unblock", SAM) == 1
    assert works(store, start(store, account))
    assert not any(works(store, code) for code in codes)
    capsys.readouterr()
    assert command("list") == 0
    assert "sam@example.com: member" in capsys.readouterr().out


def test_a_session_that_slipped_through_a_block_does_not_work(
    store: PostgresSessions,
    account: uuid.UUID,
    operator: psycopg.Connection,
    command: Callable[..., int],
) -> None:
    """Somebody signs in at the very moment that they are blocked."""
    code, unused = start(store, account), start(store, account)
    operator.execute("UPDATE pennytrack.accounts SET blocked_at = now()")
    assert not works(store, code)
    assert command("unblock", SAM) == 0
    assert not works(store, unused)


def test_only_an_account_can_be_blocked(
    command: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    command("add", SAM)
    assert command("block", SAM) == 1
    assert "no account that could be blocked" in capsys.readouterr().err


def test_an_account_that_does_not_exist_gets_no_session(
    store: PostgresSessions,
) -> None:
    assert not store.start(uuid.uuid4(), new_code())


def test_deleting_an_account_ends_its_sessions(
    store: PostgresSessions, account: uuid.UUID, operator: psycopg.Connection
) -> None:
    code = start(store, account)
    operator.execute("DELETE FROM pennytrack.accounts WHERE id = %s", [account])
    assert not works(store, code)


def test_the_website_cannot_read_or_change_sessions(
    store: PostgresSessions, account: uuid.UUID, hosted_database: str
) -> None:
    start(store, account)
    with psycopg.connect(hosted_database, autocommit=True) as website:
        for query in (
            "SELECT count(*) FROM pennytrack.sessions",
            "INSERT INTO pennytrack.sessions (account_id, code_hash, ends_at) "
            "SELECT id, sha256('x'), now() FROM pennytrack.accounts",
            "UPDATE pennytrack.sessions SET ends_at = 'infinity'",
            "DELETE FROM pennytrack.sessions",
            "UPDATE pennytrack.accounts SET blocked_at = NULL",
        ):
            with pytest.raises(REFUSED):
                website.execute(query)


def test_only_a_whole_fingerprint_is_kept(
    store: PostgresSessions, account: uuid.UUID
) -> None:
    with pytest.raises(StorageError):
        store.start(account, b"short")


# The website with its database


def test_from_signing_in_to_signing_out(
    hosted_database: str,
    database: RequestDatabase,
    store: PostgresSessions,
    account: uuid.UUID,
    operator: psycopg.Connection,
    google: FakeGoogle,
) -> None:
    google.google_id = "1"
    site = create_hosted_app(
        settings_for(hosted_database),
        accounts=PostgresAccounts(database),
        session_store=store,
    )
    database.register(site)
    browser = new_browser(site)
    sign_in(browser, google)
    assert is_member(browser)
    first = code_in(browser)
    text = str(operator.execute("SELECT s::text FROM pennytrack.sessions s").fetchall())
    assert first not in text and fingerprint(first).hex() in text
    pass_time(operator, "2 hours")
    assert is_member(browser)
    assert code_in(browser) != first
    assert is_member(browser)
    copied = cookie(browser)
    assert copied is not None
    assert sign_out(browser).status_code == 303
    assert count(operator) == 0
    give(browser, copied)
    assert b"Welcome back" in get(browser, "/").data
