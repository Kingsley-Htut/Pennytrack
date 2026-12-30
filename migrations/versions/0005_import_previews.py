"""Keep previewed imports in Postgres, one for each account.

ADR 0042 explains the choices. A preview is a member's own row, so the usual rule
keeps it apart. Old ones have to go even if their owner never comes back, which the
website itself may not do: it sees only the rows of one account. It calls one
function instead. That runs as ``pennytrack_cleaner``, which nobody can sign in as,
and which can see and delete previews that have expired and nothing else.
"""

from alembic import op

revision = "0005"
down_revision = "0004"

# People who were looking at a preview have to choose their file again.
DELETED_BY_GOING_BACK = ("import_previews",)

CLEANER = "pennytrack_cleaner"

# The same check as in migration 0002: a role that is already there must have no
# special powers.
MAKE_ROLE = f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{CLEANER}') THEN
            CREATE ROLE {CLEANER} NOLOGIN;
        ELSIF EXISTS (
            SELECT FROM pg_roles WHERE rolname = '{CLEANER}'
            AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                 OR rolreplication OR rolcanlogin)
        ) OR EXISTS (
            SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
            WHERE r.rolname = '{CLEANER}'
        ) THEN
            RAISE EXCEPTION 'The role {CLEANER} has too much power.';
        END IF;
    END $$
"""

# The account of this transaction, as in migration 0002.
CURRENT = "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid)"

FORWARD = (
    # The account is the key, so there is never more than one for each. The file is
    # kept as bytes, because a text in Postgres cannot hold a NUL character.
    """
    CREATE TABLE pennytrack.import_previews (
        account_id uuid PRIMARY KEY
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        code text NOT NULL CHECK (length(code) = 32),
        file_name text NOT NULL CHECK (length(file_name) <= 255),
        content bytea NOT NULL CHECK (length(content) <= 5242880),
        new_rows integer NOT NULL CHECK (new_rows >= 0),
        duplicate_rows integer[] NOT NULL,
        expires_at timestamptz NOT NULL
    )
    """,
    "ALTER TABLE pennytrack.import_previews ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE pennytrack.import_previews FORCE ROW LEVEL SECURITY",
    "GRANT SELECT ON pennytrack.import_previews TO pennytrack_backup",
    "CREATE POLICY backup_reads ON pennytrack.import_previews FOR SELECT "
    "TO pennytrack_backup USING (true)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON pennytrack.import_previews "
    "TO pennytrack_app",
    "CREATE POLICY own_rows ON pennytrack.import_previews TO pennytrack_app "
    f"USING (account_id = {CURRENT}) WITH CHECK (account_id = {CURRENT})",
    # It may look at one column, to find the old ones.
    f"GRANT SELECT (expires_at), DELETE ON pennytrack.import_previews TO {CLEANER}",
    f"CREATE POLICY expired ON pennytrack.import_previews TO {CLEANER} "
    "USING (expires_at <= now())",
    # It needs CREATE only while it makes its function.
    f"GRANT USAGE, CREATE ON SCHEMA pennytrack TO {CLEANER}",
)

NAME = "pennytrack.forget_old_previews()"
FUNCTION = f"""
    CREATE FUNCTION {NAME} RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DELETE FROM pennytrack.import_previews WHERE expires_at <= now()
    $$
"""


def upgrade() -> None:
    """Make the role, the table with its rules, and the function."""
    op.execute(MAKE_ROLE)
    op.execute(f"GRANT {CLEANER} TO CURRENT_USER WITH INHERIT TRUE, SET TRUE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    for statement in FORWARD:
        op.execute(statement)
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {CLEANER}")
    op.execute(FUNCTION)
    # Postgres lets everybody call a new function.
    op.execute(f"REVOKE ALL ON FUNCTION {NAME} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {NAME} TO pennytrack_app")
    op.execute("RESET ROLE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {CLEANER}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the function and the table. The role stays, without any rights."""
    op.execute(f"DROP FUNCTION {NAME}")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("DROP TABLE pennytrack.import_previews")
    op.execute(f"REVOKE ALL ON SCHEMA pennytrack FROM {CLEANER}")
    op.execute("RESET ROLE")
