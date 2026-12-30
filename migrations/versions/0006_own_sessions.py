"""Let a member's complete export list when they signed in.

The website may not read the sessions (migration 0004), and that stays so. It calls
one function, which names no account: it answers only for the account of the present
transaction, and never gives out a fingerprint. It runs as ``pennytrack_signin``, like
the others about sessions. ADR 0043 explains the export.
"""

from alembic import op

revision = "0006"
down_revision = "0005"

# Nothing is lost by going back.
DELETED_BY_GOING_BACK = ()

SIGN_IN = "pennytrack_signin"
# As in migration 0004: a session ends a week after it began.
LONGEST_SESSION = "interval '7 days'"

NAME = "pennytrack.own_sessions()"
FUNCTION = f"""
    CREATE FUNCTION {NAME}
    RETURNS TABLE (signed_in_at timestamptz, last_used_at timestamptz,
                   ends_at timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        SELECT s.ends_at - {LONGEST_SESSION}, s.last_used_at, s.ends_at
        FROM pennytrack.sessions s
        WHERE s.account_id
            = nullif(current_setting('pennytrack.account_id', true), '')::uuid
        ORDER BY s.ends_at, s.id
    $$
"""


def upgrade() -> None:
    """Add the function."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    # It needs CREATE only while it makes its function.
    op.execute(f"GRANT CREATE ON SCHEMA pennytrack TO {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    op.execute(FUNCTION)
    op.execute(f"REVOKE ALL ON FUNCTION {NAME} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {NAME} TO pennytrack_app")
    op.execute("RESET ROLE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the function."""
    op.execute(f"DROP FUNCTION {NAME}")
