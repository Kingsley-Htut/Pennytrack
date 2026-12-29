"""Make the restricted logins, and let Postgres keep accounts apart.

ADR 0035 explains the roles and the rules. From here on every table belongs to
``pennytrack_owner``, and the website's login sees only the rows of the account
that its transaction names. Without an account it sees nothing.

A later migration starts with ``SET LOCAL ROLE pennytrack_owner``, so that new
tables belong to the owner too. The owner is bound by the rules as well: a
migration that changes rows must lift that with ``NO FORCE ROW LEVEL SECURITY``,
put it back, and check how many rows it changed.
"""

from alembic import op

revision = "0002"
down_revision = "0001"

# No rows. The website's login stops working, though, and the roles stay,
# because they belong to the whole server and not to this database.
DELETED_BY_GOING_BACK = ()

ROLES = ("pennytrack_owner", "pennytrack_app", "pennytrack_backup")
TABLES = ("accounts", "expenses", "categories", "budget_changes", "settings")

# None of them can sign in until the operator gives it a password
# (scripts/migrate_database.py logins). A role that is already there must have
# no special powers: one made in Neon's console could go around every rule.
MAKE_ROLE = """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
            CREATE ROLE {role} NOLOGIN;
        ELSIF EXISTS (
            SELECT FROM pg_roles WHERE rolname = '{role}'
            AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                 OR rolreplication)
        ) OR EXISTS (
            SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
            WHERE r.rolname = '{role}'
        ) THEN
            RAISE EXCEPTION 'The role {role} has too much power.';
        END IF;
    END $$
"""

# The account of this transaction. The setting is empty after a transaction
# that had one, and missing before. The brackets make Postgres read it once for
# each statement, not once for each row.
CURRENT = "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid)"

# What the website does today and nothing more.
APP_MAY = {
    "expenses": "SELECT, INSERT, UPDATE, DELETE",
    "categories": "SELECT, INSERT",
    "budget_changes": "SELECT, INSERT, UPDATE",
    "settings": "SELECT, INSERT, UPDATE",
}


def upgrade() -> None:
    """Make the roles, hand the tables over and switch the rules on."""
    for role in ROLES:
        op.execute(MAKE_ROLE.format(role=role))
    op.execute("GRANT pennytrack_owner TO CURRENT_USER WITH INHERIT TRUE, SET TRUE")
    # The owner needs the schema first, and gets it last. The other way round,
    # an administrator that is not all-powerful locks itself out.
    op.execute("GRANT USAGE, CREATE ON SCHEMA pennytrack TO pennytrack_owner")
    for table in (*TABLES, "schema_version"):
        op.execute(f"ALTER TABLE pennytrack.{table} OWNER TO pennytrack_owner")
    op.execute("ALTER SCHEMA pennytrack OWNER TO pennytrack_owner")
    op.execute("SET LOCAL ROLE pennytrack_owner")

    op.execute("GRANT USAGE ON SCHEMA pennytrack TO pennytrack_app, pennytrack_backup")
    op.execute("GRANT SELECT ON pennytrack.schema_version TO pennytrack_app")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA pennytrack TO pennytrack_backup")
    op.execute(
        "GRANT SELECT ON ALL SEQUENCES IN SCHEMA pennytrack TO pennytrack_backup"
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE pennytrack.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE pennytrack.{table} FORCE ROW LEVEL SECURITY")
        # Without this rule a backup would save the table as empty and say
        # nothing.
        op.execute(
            f"CREATE POLICY backup_reads ON pennytrack.{table} FOR SELECT "
            "TO pennytrack_backup USING (true)"
        )
    for table, actions in APP_MAY.items():
        op.execute(f"GRANT {actions} ON pennytrack.{table} TO pennytrack_app")
        op.execute(
            f"CREATE POLICY own_rows ON pennytrack.{table} TO pennytrack_app "
            f"USING (account_id = {CURRENT}) WITH CHECK (account_id = {CURRENT})"
        )
    # The website locks its account while it chooses an expense's number.
    # Postgres asks for the right to update for that, so it gets one, on one
    # column, with a rule that refuses every real change.
    op.execute("GRANT SELECT, UPDATE (id) ON pennytrack.accounts TO pennytrack_app")
    op.execute(
        "CREATE POLICY own_account ON pennytrack.accounts FOR SELECT "
        f"TO pennytrack_app USING (id = {CURRENT})"
    )
    op.execute(
        "CREATE POLICY lock_own_account ON pennytrack.accounts FOR UPDATE "
        f"TO pennytrack_app USING (id = {CURRENT}) WITH CHECK (false)"
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the rules and take the tables back."""
    for table, name in (
        *((table, "backup_reads") for table in TABLES),
        *((table, "own_rows") for table in APP_MAY),
        ("accounts", "own_account"),
        ("accounts", "lock_own_account"),
    ):
        op.execute(f"DROP POLICY {name} ON pennytrack.{table}")
    for table in TABLES:
        op.execute(f"ALTER TABLE pennytrack.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE pennytrack.{table} DISABLE ROW LEVEL SECURITY")
    for kind in ("ALL TABLES IN SCHEMA", "ALL SEQUENCES IN SCHEMA", "SCHEMA"):
        op.execute(
            f"REVOKE ALL ON {kind} pennytrack FROM pennytrack_app, pennytrack_backup"
        )
    op.execute("REVOKE UPDATE (id) ON pennytrack.accounts FROM pennytrack_app")
    for table in (*TABLES, "schema_version"):
        op.execute(f"ALTER TABLE pennytrack.{table} OWNER TO CURRENT_USER")
    op.execute("ALTER SCHEMA pennytrack OWNER TO CURRENT_USER")
