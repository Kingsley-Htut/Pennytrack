"""Create the tables for accounts, expenses, categories, budgets and settings.

ADR 0039 explains every choice here. The checks repeat the application's rules
as a last line of defence, as the SQLite schema does (pennytrack.migrations).
Row-level security comes in a later migration, before anyone can sign in.
"""

from alembic import op

revision = "0001"
down_revision = None

# What ``back`` shows before it asks.
DELETED_BY_GOING_BACK = (
    "expenses",
    "categories",
    "budget_changes",
    "settings",
    "accounts",
)

# Names are compared as Python's casefold() does, by Postgres itself, and
# sorted by character code. STORED, because Postgres 18 would otherwise work
# them out at every read and could not index them.
FORWARD = (
    """
    CREATE TABLE pennytrack.accounts (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    # row_id tells apart two expenses that had the same number, because the
    # number of a deleted newest expense is used again. version goes up with
    # every change. submission_id is the form's one-time code.
    """
    CREATE TABLE pennytrack.expenses (
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        number bigint NOT NULL CHECK (number >= 1),
        date date NOT NULL
            CHECK (date BETWEEN '0001-01-01' AND '9999-12-31'),
        amount_cents bigint NOT NULL
            CHECK (amount_cents BETWEEN 1 AND 99999999999),
        category text NOT NULL CHECK (btrim(category) <> ''),
        category_key text COLLATE "C" NOT NULL
            GENERATED ALWAYS AS
            (casefold(category COLLATE "pg_unicode_fast")) STORED,
        description text NOT NULL CHECK (btrim(description) <> ''),
        row_id uuid NOT NULL DEFAULT gen_random_uuid(),
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        submission_id uuid,
        PRIMARY KEY (account_id, number),
        UNIQUE (account_id, submission_id)
    )
    """,
    """
    CREATE INDEX expenses_by_date
        ON pennytrack.expenses (account_id, date, number)
    """,
    # Custom names only. The default categories live in the code (ADR 0008).
    """
    CREATE TABLE pennytrack.categories (
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        id bigint GENERATED ALWAYS AS IDENTITY,
        name text NOT NULL CHECK (btrim(name) <> ''),
        name_key text COLLATE "C" NOT NULL
            GENERATED ALWAYS AS
            (casefold(name COLLATE "pg_unicode_fast")) STORED,
        PRIMARY KEY (account_id, id),
        UNIQUE (account_id, name_key)
    )
    """,
    # No category means the overall budget, and no amount stops a budget from
    # that month. Two overall budgets in one month count as the same.
    """
    CREATE TABLE pennytrack.budget_changes (
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        id bigint GENERATED ALWAYS AS IDENTITY,
        category text CHECK (btrim(category) <> ''),
        category_key text COLLATE "C"
            GENERATED ALWAYS AS
            (casefold(category COLLATE "pg_unicode_fast")) STORED,
        effective_from date NOT NULL
            CHECK (extract(day FROM effective_from) = 1
                   AND effective_from BETWEEN '0001-01-01' AND '9999-12-01'),
        amount_cents bigint
            CHECK (amount_cents BETWEEN 1 AND 99999999999),
        PRIMARY KEY (account_id, id),
        UNIQUE NULLS NOT DISTINCT (account_id, category_key, effective_from)
    )
    """,
    """
    CREATE TABLE pennytrack.settings (
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        key text NOT NULL CHECK (btrim(key) <> ''),
        value text NOT NULL,
        PRIMARY KEY (account_id, key)
    )
    """,
)

BACKWARD = (
    "DROP TABLE pennytrack.settings",
    "DROP TABLE pennytrack.budget_changes",
    "DROP TABLE pennytrack.categories",
    "DROP TABLE pennytrack.expenses",
    "DROP TABLE pennytrack.accounts",
)


def upgrade() -> None:
    """Create the tables."""
    for statement in FORWARD:
        op.execute(statement)


def downgrade() -> None:
    """Remove the tables, with everything in them."""
    for statement in BACKWARD:
        op.execute(statement)
