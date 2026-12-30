"""Realistic made-up data for the Postgres tests. Nothing in it is real."""

import datetime
import random
import uuid
from collections.abc import Sequence

import psycopg

CATEGORIES = (
    "Food",
    "Transport",
    "Housing",
    "Caf\u00e9",
    "Stra\u00dfe",
    "\u98df\u8d39",
)
PLACES = ("market", "station", "cin\u00e9ma", "bakery", "library shop")


def add_accounts(
    connection: psycopg.Connection, sizes: Sequence[int] = (1200, 700, 100)
) -> list[uuid.UUID]:
    """Add one account for each size, with that many expenses and more.

    The same call always makes the same data, apart from random IDs.
    """
    rng = random.Random(20261229)
    accounts = []
    for size in sizes:
        account = uuid.UUID(int=rng.getrandbits(128), version=4)
        accounts.append(account)
        connection.execute("INSERT INTO pennytrack.accounts VALUES (%s)", [account])
        start = datetime.date(2024, 1, 1)
        with (
            connection.cursor() as cursor,
            cursor.copy(
                "COPY pennytrack.expenses "
                "(account_id, number, date, amount_cents, category, description) "
                "FROM STDIN"
            ) as rows,
        ):
            for number in range(1, size + 1):
                day = start + datetime.timedelta(days=rng.randrange(1000))
                cents = rng.choice((1, 99_999_999_999, rng.randrange(100, 50_000)))
                place = rng.choice(PLACES)
                rows.write_row(
                    (account, number, day, cents, rng.choice(CATEGORIES), place)
                )
        for name in ("Pets", "\u00c9clair"):
            connection.execute(
                "INSERT INTO pennytrack.categories (account_id, name) VALUES (%s, %s)",
                [account, name],
            )
        for category, month, amount in (
            (None, 1, 200_000),
            (None, 6, None),
            ("Food", 1, 45_000),
        ):
            connection.execute(
                "INSERT INTO pennytrack.budget_changes "
                "(account_id, category, effective_from, amount_cents) "
                "VALUES (%s, %s, %s, %s)",
                [account, category, datetime.date(2025, month, 1), amount],
            )
        connection.execute(
            "INSERT INTO pennytrack.settings VALUES (%s, 'currency_symbol', '$')",
            [account],
        )
    connection.commit()
    return accounts


def add_sign_in_rows(
    connection: psycopg.Connection, accounts: Sequence[uuid.UUID]
) -> None:
    """Give accounts made-up Google identities, sessions, previewed imports, uses
    and events,
    and invite one more person.
    """
    for number, account in enumerate(accounts):
        connection.execute(
            "INSERT INTO pennytrack.google_identities VALUES (%s, %s, %s)",
            [account, f"10{number}", f"member-{number}@example.com"],
        )
        connection.execute(
            "INSERT INTO pennytrack.sessions (account_id, code_hash, ends_at) "
            "VALUES (%s, sha256(%s), now() + interval '7 days')",
            [account, str(account).encode()],
        )
        connection.execute(
            "INSERT INTO pennytrack.import_previews VALUES (%s, %s, 'made-up.csv', "
            "'date,amount,category,description', 1, '{}', now() + interval '1 hour')",
            [account, account.hex],
        )
        connection.execute(
            "INSERT INTO pennytrack.daily_uses (account_id, kind) VALUES (%s, 'file')",
            [account],
        )
        connection.execute(
            "INSERT INTO pennytrack.security_events (account_id, kind) "
            "VALUES (%s, 'signed_in')",
            [account],
        )
    connection.execute(
        "INSERT INTO pennytrack.refused_strangers VALUES (current_date, 3)"
    )
    connection.execute(
        "INSERT INTO pennytrack.invitations (email, expires_at) "
        "VALUES ('invited@example.com', now() + interval '14 days')"
    )
