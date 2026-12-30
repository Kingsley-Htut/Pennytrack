"""Record security events for 90 days.

ADR 0047 explains the choices. The functions for signing in write their own events, so
the website cannot forget them. The website may add two more kinds for its own account.
Nobody but the cleaner changes or deletes an event, and it reaches only old ones.

An event holds a time, a kind and a random account ID. There is no reference to the
account on purpose: the events of a deleted account stay until their time is over.
People without an invitation are only counted for each day.
"""

from alembic import op

revision = "0010"
down_revision = "0009"

DELETED_BY_GOING_BACK = ("security_events", "refused_strangers")

APP, SIGN_IN = "pennytrack_app", "pennytrack_signin"
CLEANER = "pennytrack_cleaner"
# The account of this transaction, as in migration 0002.
CURRENT = "(SELECT nullif(current_setting('pennytrack.account_id', true), '')::uuid)"
KEPT_FOR = "interval '90 days'"
# As in migration 0004.
LONGEST_PAUSE = "interval '1 day'"
LONGEST_SESSION = "interval '7 days'"
# As in migration 0003: capitals do not matter, for the letters A to Z only.
EMAIL_KEY = 'lower(the_email COLLATE "C")'
TODAY = "(now() AT TIME ZONE 'UTC')::date"

FORWARD = (
    """
    CREATE TABLE pennytrack.security_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id uuid NOT NULL,
        kind text NOT NULL CHECK (kind IN (
            'account_created', 'signed_in', 'signed_out', 'refused_blocked',
            'blocked', 'unblocked', 'exported', 'imported_everything',
            'account_deleted'
        )),
        happened_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX security_events_by_account "
    "ON pennytrack.security_events (account_id, happened_at)",
    "CREATE INDEX security_events_by_time ON pennytrack.security_events (happened_at)",
    """
    CREATE TABLE pennytrack.refused_strangers (
        day date PRIMARY KEY,
        times bigint NOT NULL CHECK (times >= 1)
    )
    """,
)

RULES = (
    *(
        statement
        for table in ("security_events", "refused_strangers")
        for statement in (
            f"ALTER TABLE pennytrack.{table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE pennytrack.{table} FORCE ROW LEVEL SECURITY",
            f"GRANT SELECT ON pennytrack.{table} TO pennytrack_backup",
            f"CREATE POLICY backup_reads ON pennytrack.{table} FOR SELECT "
            "TO pennytrack_backup USING (true)",
        )
    ),
    "GRANT SELECT ON SEQUENCE pennytrack.security_events_id_seq TO pennytrack_backup",
    # The website reads its own account's, and adds what only it can know. It cannot
    # choose the time.
    f"GRANT SELECT, INSERT (account_id, kind) ON pennytrack.security_events TO {APP}",
    f"CREATE POLICY own_rows ON pennytrack.security_events TO {APP} "
    f"USING (account_id = {CURRENT}) WITH CHECK (account_id = {CURRENT} "
    "AND kind IN ('exported', 'imported_everything'))",
    f"GRANT INSERT (account_id, kind) ON pennytrack.security_events TO {SIGN_IN}",
    f"CREATE POLICY sign_in ON pennytrack.security_events FOR INSERT TO {SIGN_IN} "
    "WITH CHECK (true)",
    f"GRANT SELECT, INSERT, UPDATE (times) ON pennytrack.refused_strangers "
    f"TO {SIGN_IN}",
    f"CREATE POLICY sign_in ON pennytrack.refused_strangers TO {SIGN_IN} USING (true)",
    f"GRANT SELECT (happened_at), DELETE ON pennytrack.security_events TO {CLEANER}",
    f"CREATE POLICY expired ON pennytrack.security_events TO {CLEANER} "
    f"USING (happened_at <= now() - {KEPT_FOR})",
    f"GRANT SELECT (day), DELETE ON pennytrack.refused_strangers TO {CLEANER}",
    f"CREATE POLICY expired ON pennytrack.refused_strangers TO {CLEANER} "
    f"USING (day <= {TODAY} - 90)",
)

SAFE = "SECURITY DEFINER SET search_path = pg_catalog, pg_temp"

FORGET = "pennytrack.forget_old_events()"
FORGET_FUNCTION = f"""
    CREATE FUNCTION {FORGET} RETURNS void LANGUAGE sql {SAFE} AS $$
        DELETE FROM pennytrack.security_events
            WHERE happened_at <= now() - {KEPT_FOR};
        DELETE FROM pennytrack.refused_strangers WHERE day <= {TODAY} - 90;
    $$
"""

# These replace functions of migrations 0003 and 0004, with the same names and answers,
# so a website that was not updated yet goes on working.
CHANGED = {
    # As before, and says when a blocked account was refused.
    "start_session(uuid, bytea)": f"""
    CREATE OR REPLACE FUNCTION pennytrack.start_session(
        the_account uuid, the_hash bytea
    )
    RETURNS boolean LANGUAGE plpgsql {SAFE} AS $$
    DECLARE
        started boolean;
    BEGIN
        PERFORM {FORGET};
        DELETE FROM pennytrack.sessions
            WHERE ends_at <= now() OR last_used_at <= now() - {LONGEST_PAUSE};
        INSERT INTO pennytrack.sessions (account_id, code_hash, ends_at)
            SELECT id, the_hash, now() + {LONGEST_SESSION}
            FROM pennytrack.accounts
            WHERE id = the_account AND blocked_at IS NULL;
        started := FOUND;
        INSERT INTO pennytrack.security_events (account_id, kind)
            SELECT id, CASE WHEN started THEN 'signed_in' ELSE 'refused_blocked' END
            FROM pennytrack.accounts WHERE id = the_account;
        RETURN started;
    END $$
    """,
    # Somebody signed out. A session that had ended already is no event.
    "end_session(bytea)": f"""
    CREATE OR REPLACE FUNCTION pennytrack.end_session(the_hash bytea)
    RETURNS void LANGUAGE sql {SAFE} AS $$
        SELECT {FORGET};
        WITH ended AS (
            DELETE FROM pennytrack.sessions
                WHERE the_hash IN (code_hash, next_hash, old_hash)
                RETURNING account_id
        )
        INSERT INTO pennytrack.security_events (account_id, kind)
            SELECT DISTINCT account_id, 'signed_out' FROM ended
    $$
    """,
    # As before, and counts an address that is not invited, without keeping it.
    "is_invited(text)": f"""
    CREATE OR REPLACE FUNCTION pennytrack.is_invited(the_email text)
    RETURNS boolean LANGUAGE plpgsql VOLATILE {SAFE} AS $$
    BEGIN
        IF EXISTS (
            SELECT FROM pennytrack.invitations
            WHERE email_key = {EMAIL_KEY} AND expires_at > now()
        ) THEN
            RETURN true;
        END IF;
        INSERT INTO pennytrack.refused_strangers AS r (day, times)
            VALUES ({TODAY}, 1)
            ON CONFLICT (day) DO UPDATE SET times = r.times + 1;
        RETURN false;
    END $$
    """,
    "create_account(text, text)": f"""
    CREATE OR REPLACE FUNCTION pennytrack.create_account(
        the_google_id text, the_email text
    )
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
            WHERE email_key = {EMAIL_KEY} AND expires_at > now();
        IF NOT FOUND THEN
            RETURN NULL;
        END IF;
        new_account := gen_random_uuid();
        INSERT INTO pennytrack.accounts (id) VALUES (new_account);
        INSERT INTO pennytrack.google_identities (account_id, google_id, email)
            VALUES (new_account, the_google_id, the_email);
        INSERT INTO pennytrack.security_events (account_id, kind)
            VALUES (new_account, 'account_created');
        RETURN new_account;
    END $$
    """,
}

# Ends the session that a browser had before its owner signed in again. Nobody signed
# out, so this is no event.
REPLACE = "replace_session(bytea)"
REPLACE_FUNCTION = f"""
    CREATE FUNCTION pennytrack.replace_session(the_hash bytea)
    RETURNS void LANGUAGE sql {SAFE} AS $$
        DELETE FROM pennytrack.sessions
            WHERE the_hash IN (code_hash, next_hash, old_hash)
    $$
"""

OWNER = "SET LOCAL ROLE pennytrack_owner"


def upgrade() -> None:
    """Add the tables with their rules, and the functions."""
    op.execute(OWNER)
    for statement in (*FORWARD, *RULES):
        op.execute(statement)
    # They need CREATE only while they make their functions.
    op.execute(f"GRANT CREATE ON SCHEMA pennytrack TO {CLEANER}, {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {CLEANER}")
    op.execute(FORGET_FUNCTION)
    op.execute(f"REVOKE ALL ON FUNCTION {FORGET} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FORGET} TO {APP}, {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    for statement in CHANGED.values():
        op.execute(statement)
    op.execute(REPLACE_FUNCTION)
    op.execute(f"REVOKE ALL ON FUNCTION pennytrack.{REPLACE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION pennytrack.{REPLACE} TO {APP}")
    op.execute("RESET ROLE")
    op.execute(OWNER)
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {CLEANER}, {SIGN_IN}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Bring the functions back as they were, and remove the rest."""
    script = op.get_context().script
    assert script is not None
    before = {
        **script.get_revision("0003").module.FUNCTIONS,
        **script.get_revision("0004").module.FUNCTIONS,
    }
    op.execute(OWNER)
    op.execute(f"GRANT CREATE ON SCHEMA pennytrack TO {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    op.execute(f"DROP FUNCTION pennytrack.{REPLACE}")
    for name in CHANGED:
        op.execute(
            before[name].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")
        )
    op.execute("RESET ROLE")
    op.execute(OWNER)
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"DROP FUNCTION {FORGET}")
    op.execute(OWNER)
    op.execute("DROP TABLE pennytrack.security_events")
    op.execute("DROP TABLE pennytrack.refused_strangers")
    op.execute("RESET ROLE")
