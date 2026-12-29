"""Add invitations, Google identities and the few functions that sign-in needs.

ADR 0035 and ADR 0036 explain the choices. Signing in happens before anyone's
account is known, so no rule about "my own rows" can help. The website gets
three functions instead, which answer one question each. They run as
``pennytrack_signin``, which nobody can sign in as, and that role may do only
what the functions need.
"""

from alembic import op

revision = "0003"
down_revision = "0002"

# The accounts stay, but nobody can sign in to them any more.
DELETED_BY_GOING_BACK = ("google_identities", "invitations")

SIGN_IN = "pennytrack_signin"
TABLES = ("invitations", "google_identities")

# The same check as in migration 0002: a role that is already there must have no
# special powers.
MAKE_ROLE = f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{SIGN_IN}') THEN
            CREATE ROLE {SIGN_IN} NOLOGIN;
        ELSIF EXISTS (
            SELECT FROM pg_roles WHERE rolname = '{SIGN_IN}'
            AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                 OR rolreplication OR rolcanlogin)
        ) OR EXISTS (
            SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
            WHERE r.rolname = '{SIGN_IN}'
        ) THEN
            RAISE EXCEPTION 'The role {SIGN_IN} has too much power.';
        END IF;
    END $$
"""

# Capital letters do not matter in an address. Only A to Z are folded: rules for
# all languages would make two different addresses the same, such as one with
# "ß" and one with "ss", and an invitation would let the wrong person in.
EMAIL_KEY = 'lower({email} COLLATE "C")'

FORWARD = (
    # An invitation is deleted when it is used, so an address is kept no longer
    # than needed.
    f"""
    CREATE TABLE pennytrack.invitations (
        email text NOT NULL
            CHECK (length(email) <= 254 AND email ~ '^[!-?A-~]+@[!-?A-~]+$'),
        email_key text COLLATE "C" PRIMARY KEY
            GENERATED ALWAYS AS ({EMAIL_KEY.format(email="email")}) STORED,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL CHECK (expires_at > created_at)
    )
    """,
    # google_id is Google's permanent number for a person ("sub"). The address is
    # what Google said last, and nothing is ever looked up by it.
    """
    CREATE TABLE pennytrack.google_identities (
        account_id uuid PRIMARY KEY
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        google_id text COLLATE "C" NOT NULL UNIQUE
            CHECK (google_id ~ '^[!-~]{1,255}$'),
        email text NOT NULL CHECK (length(email) BETWEEN 3 AND 254)
    )
    """,
)

RULES = (
    # What the website may see: whose address its own account has.
    "GRANT SELECT ON pennytrack.google_identities TO pennytrack_app",
    "CREATE POLICY own_rows ON pennytrack.google_identities FOR SELECT "
    "TO pennytrack_app USING (account_id = "
    "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid))",
    # What the functions may do. The website has no right to the invitations.
    f"GRANT SELECT, DELETE ON pennytrack.invitations TO {SIGN_IN}",
    f"GRANT SELECT, INSERT, UPDATE (email) ON pennytrack.google_identities "
    f"TO {SIGN_IN}",
    f"GRANT INSERT (id) ON pennytrack.accounts TO {SIGN_IN}",
    f"CREATE POLICY sign_in ON pennytrack.invitations TO {SIGN_IN} USING (true)",
    f"CREATE POLICY sign_in ON pennytrack.google_identities TO {SIGN_IN} USING (true)",
    f"CREATE POLICY sign_in ON pennytrack.accounts FOR INSERT TO {SIGN_IN} "
    "WITH CHECK (true)",
)

# The fixed search_path keeps anybody from slipping in a function of their own.
SAFE = "SECURITY DEFINER SET search_path = pg_catalog, pg_temp"

FUNCTIONS = {
    # Returns the account of a Google ID, or nothing, and keeps its address up to
    # date.
    "sign_in(text, text)": f"""
    CREATE FUNCTION pennytrack.sign_in(the_google_id text, the_email text)
    RETURNS uuid LANGUAGE plpgsql {SAFE} AS $$
    DECLARE
        found_account uuid;
    BEGIN
        UPDATE pennytrack.google_identities SET email = the_email
            WHERE google_id = the_google_id AND email <> the_email;
        SELECT account_id INTO found_account FROM pennytrack.google_identities
            WHERE google_id = the_google_id;
        RETURN found_account;
    END $$
    """,
    # Says whether an address has an invitation that can still be used.
    "is_invited(text)": f"""
    CREATE FUNCTION pennytrack.is_invited(the_email text)
    RETURNS boolean LANGUAGE sql STABLE {SAFE} AS $$
        SELECT EXISTS (
            SELECT FROM pennytrack.invitations
            WHERE email_key = {EMAIL_KEY.format(email="the_email")}
            AND expires_at > now()
        )
    $$
    """,
    # Uses up the invitation and makes the account, or returns nothing. The lock
    # makes a double click wait, and then find the account of the first one.
    "create_account(text, text)": f"""
    CREATE FUNCTION pennytrack.create_account(the_google_id text, the_email text)
    RETURNS uuid LANGUAGE plpgsql {SAFE} AS $$
    DECLARE
        new_account uuid;
    BEGIN
        PERFORM pg_advisory_xact_lock(hashtextextended(the_google_id, 3));
        SELECT account_id INTO new_account FROM pennytrack.google_identities
            WHERE google_id = the_google_id;
        IF new_account IS NOT NULL THEN
            RETURN new_account;
        END IF;
        DELETE FROM pennytrack.invitations
            WHERE email_key = {EMAIL_KEY.format(email="the_email")}
            AND expires_at > now();
        IF NOT FOUND THEN
            RETURN NULL;
        END IF;
        new_account := gen_random_uuid();
        INSERT INTO pennytrack.accounts (id) VALUES (new_account);
        INSERT INTO pennytrack.google_identities (account_id, google_id, email)
            VALUES (new_account, the_google_id, the_email);
        RETURN new_account;
    END $$
    """,
}


def upgrade() -> None:
    """Make the role, the tables with their rules, and the functions."""
    op.execute(MAKE_ROLE)
    op.execute(f"GRANT {SIGN_IN} TO CURRENT_USER WITH INHERIT TRUE, SET TRUE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    for statement in FORWARD:
        op.execute(statement)
    for table in TABLES:
        op.execute(f"ALTER TABLE pennytrack.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE pennytrack.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT ON pennytrack.{table} TO pennytrack_backup")
        op.execute(
            f"CREATE POLICY backup_reads ON pennytrack.{table} FOR SELECT "
            "TO pennytrack_backup USING (true)"
        )
    for statement in RULES:
        op.execute(statement)
    # It needs CREATE only while it makes its functions.
    op.execute(f"GRANT USAGE, CREATE ON SCHEMA pennytrack TO {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    for name, statement in FUNCTIONS.items():
        op.execute(statement)
        # Postgres lets everybody call a new function.
        op.execute(f"REVOKE ALL ON FUNCTION pennytrack.{name} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION pennytrack.{name} TO pennytrack_app")
    op.execute("RESET ROLE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the functions and the tables. The role stays, without any rights."""
    for name in FUNCTIONS:
        op.execute(f"DROP FUNCTION pennytrack.{name}")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("DROP POLICY sign_in ON pennytrack.accounts")
    op.execute(f"REVOKE INSERT (id) ON pennytrack.accounts FROM {SIGN_IN}")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE pennytrack.{table}")
    op.execute(f"REVOKE ALL ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")
