"""Mark made-up expenses and budgets, so that they can be removed again.

ADR 0045 explains the choices. The mark is set when a row is added, and taken away as
soon as somebody changes it. No text or amount is ever used to recognise a row.
"""

from alembic import op

revision = "0008"
down_revision = "0007"

# Only the marks are lost. The rows stay, and count as the member's own.
DELETED_BY_GOING_BACK = ()

TABLES = ("expenses", "budget_changes")
APP = "pennytrack_app"
# The account of this transaction, as in migration 0002.
CURRENT = "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid)"


def upgrade() -> None:
    """Add the mark. Everything that is there already is somebody's own."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    for table in TABLES:
        op.execute(
            f"ALTER TABLE pennytrack.{table} "
            "ADD COLUMN made_up boolean NOT NULL DEFAULT false"
        )
    # The website could not delete a budget until now, because nothing needs it. It may
    # delete made-up ones, and Postgres refuses every other: a restrictive rule holds
    # on top of the rule for own rows.
    op.execute(f"GRANT DELETE ON pennytrack.budget_changes TO {APP}")
    op.execute(
        f"CREATE POLICY only_made_up ON pennytrack.budget_changes AS RESTRICTIVE "
        f"FOR DELETE TO {APP} USING (made_up AND account_id = {CURRENT})"
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the mark, and the right that needs it."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("DROP POLICY only_made_up ON pennytrack.budget_changes")
    op.execute(f"REVOKE DELETE ON pennytrack.budget_changes FROM {APP}")
    for table in TABLES:
        op.execute(f"ALTER TABLE pennytrack.{table} DROP COLUMN made_up")
    op.execute("RESET ROLE")
