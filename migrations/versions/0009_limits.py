"""Limit how long texts are, and note how often somebody checks files or exports.

ADR 0043 has the numbers and ADR 0046 explains how they are kept. The website checks
texts itself and says what is wrong. These rules are for the day it forgets.

The notes hold an account, a kind and a time. The website may add and count its own, but
not choose the time, change or delete them. Old ones are cleared away like previews
(migration 0005).
"""

from alembic import op

revision = "0009"
down_revision = "0008"

# Everybody starts counting again.
DELETED_BY_GOING_BACK = ("daily_uses",)

APP, CLEANER = "pennytrack_app", "pennytrack_cleaner"
# The account of this transaction, as in migration 0002.
CURRENT = "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid)"
WINDOW = "interval '24 hours'"

# (table, column, most characters)
LENGTHS = (
    ("expenses", "description", 200),
    ("expenses", "category", 50),
    ("categories", "name", 50),
    ("budget_changes", "category", 50),
    ("settings", "key", 50),
    ("settings", "value", 100),
)

FORWARD = (
    """
    CREATE TABLE pennytrack.daily_uses (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (kind IN ('file', 'export')),
        used_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX daily_uses_by_account "
    "ON pennytrack.daily_uses (account_id, kind, used_at)",
    "ALTER TABLE pennytrack.daily_uses ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE pennytrack.daily_uses FORCE ROW LEVEL SECURITY",
    "GRANT SELECT ON pennytrack.daily_uses TO pennytrack_backup",
    "GRANT SELECT ON SEQUENCE pennytrack.daily_uses_id_seq TO pennytrack_backup",
    "CREATE POLICY backup_reads ON pennytrack.daily_uses FOR SELECT "
    "TO pennytrack_backup USING (true)",
    f"GRANT SELECT, INSERT (account_id, kind) ON pennytrack.daily_uses TO {APP}",
    f"CREATE POLICY own_rows ON pennytrack.daily_uses TO {APP} "
    f"USING (account_id = {CURRENT}) WITH CHECK (account_id = {CURRENT})",
    f"GRANT SELECT (used_at), DELETE ON pennytrack.daily_uses TO {CLEANER}",
    f"CREATE POLICY expired ON pennytrack.daily_uses TO {CLEANER} "
    f"USING (used_at <= now() - {WINDOW})",
    # It needs CREATE only while it makes its function.
    f"GRANT CREATE ON SCHEMA pennytrack TO {CLEANER}",
)

NAME = "pennytrack.forget_old_uses()"
FUNCTION = f"""
    CREATE FUNCTION {NAME} RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DELETE FROM pennytrack.daily_uses WHERE used_at <= now() - {WINDOW}
    $$
"""


def upgrade() -> None:
    """Add the lengths, the table with its rules, and the function."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    for table, column, most in LENGTHS:
        op.execute(
            f"ALTER TABLE pennytrack.{table} ADD CONSTRAINT {table}_{column}_length "
            f"CHECK (char_length({column}) <= {most})"
        )
    for statement in FORWARD:
        op.execute(statement)
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {CLEANER}")
    op.execute(FUNCTION)
    op.execute(f"REVOKE ALL ON FUNCTION {NAME} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {NAME} TO {APP}")
    op.execute("RESET ROLE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {CLEANER}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove all of it."""
    op.execute(f"DROP FUNCTION {NAME}")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("DROP TABLE pennytrack.daily_uses")
    for table, column, _ in LENGTHS:
        op.execute(
            f"ALTER TABLE pennytrack.{table} DROP CONSTRAINT {table}_{column}_length"
        )
    op.execute("RESET ROLE")
