"""Add sessions, and let the operator block an account.

ADR 0036 explains the choices. The website keeps a random code in the browser and
sends only its SHA-256 fingerprint here, so a copy of this table signs nobody in.
The website cannot read the table. It calls three functions, which run as
``pennytrack_signin`` like those of migration 0003.
"""

from alembic import op

revision = "0004"
down_revision = "0003"

# Everybody is signed out. A blocked account would no longer be blocked.
DELETED_BY_GOING_BACK = ("sessions",)

SIGN_IN = "pennytrack_signin"

# Signed out after a day without use, and after a week in any case.
LONGEST_PAUSE = "interval '1 day'"
LONGEST_SESSION = "interval '7 days'"
# A code is replaced once an hour. The old one works a little longer, for
# requests that were already on their way.
NEW_CODE_AFTER = "interval '1 hour'"
OLD_CODE_WORKS_FOR = "interval '1 minute'"
# Noting every single request would be a write for each page.
NOTE_USE_AFTER = "interval '5 minutes'"

FORWARD = (
    "ALTER TABLE pennytrack.accounts ADD COLUMN blocked_at timestamptz",
    # next_hash is a new code that the browser has been sent but has not used yet.
    # Until it does, the present one goes on working, so an answer that gets lost
    # signs nobody out.
    """
    CREATE TABLE pennytrack.sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        account_id uuid NOT NULL
            REFERENCES pennytrack.accounts (id) ON DELETE CASCADE,
        code_hash bytea NOT NULL UNIQUE CHECK (length(code_hash) = 32),
        code_since timestamptz NOT NULL DEFAULT now(),
        next_hash bytea UNIQUE CHECK (length(next_hash) = 32),
        next_since timestamptz,
        old_hash bytea UNIQUE CHECK (length(old_hash) = 32),
        old_until timestamptz,
        last_used_at timestamptz NOT NULL DEFAULT now(),
        ends_at timestamptz NOT NULL,
        CHECK ((next_hash IS NULL) = (next_since IS NULL)),
        CHECK ((old_hash IS NULL) = (old_until IS NULL))
    )
    """,
    "CREATE INDEX sessions_by_account ON pennytrack.sessions (account_id)",
)

RULES = (
    "ALTER TABLE pennytrack.sessions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE pennytrack.sessions FORCE ROW LEVEL SECURITY",
    "GRANT SELECT ON pennytrack.sessions TO pennytrack_backup",
    "CREATE POLICY backup_reads ON pennytrack.sessions FOR SELECT "
    "TO pennytrack_backup USING (true)",
    f"GRANT SELECT, INSERT, UPDATE, DELETE ON pennytrack.sessions TO {SIGN_IN}",
    f"CREATE POLICY sign_in ON pennytrack.sessions TO {SIGN_IN} USING (true)",
    # Whether an account is blocked, and nothing else about it.
    f"GRANT SELECT (id, blocked_at) ON pennytrack.accounts TO {SIGN_IN}",
    f"CREATE POLICY sign_in_reads ON pennytrack.accounts FOR SELECT TO {SIGN_IN} "
    "USING (true)",
)

SAFE = "SECURITY DEFINER SET search_path = pg_catalog, pg_temp"

FUNCTIONS = {
    # Starts a session, or returns false for an account that is blocked or gone.
    # Sessions that ended by themselves are cleared away at the same time.
    "start_session(uuid, bytea)": f"""
    CREATE FUNCTION pennytrack.start_session(the_account uuid, the_hash bytea)
    RETURNS boolean LANGUAGE plpgsql {SAFE} AS $$
    BEGIN
        DELETE FROM pennytrack.sessions
            WHERE ends_at <= now() OR last_used_at <= now() - {LONGEST_PAUSE};
        INSERT INTO pennytrack.sessions (account_id, code_hash, ends_at)
            SELECT id, the_hash, now() + {LONGEST_SESSION}
            FROM pennytrack.accounts
            WHERE id = the_account AND blocked_at IS NULL;
        RETURN FOUND;
    END $$
    """,
    # Returns whose session a code belongs to, or no row. ``renewed`` says that
    # new_hash was stored, so the browser must be sent the code it was made from.
    "use_session(bytea, bytea)": f"""
    CREATE FUNCTION pennytrack.use_session(the_hash bytea, new_hash bytea)
    RETURNS TABLE (account uuid, address text, renewed boolean)
    LANGUAGE plpgsql {SAFE} AS $$
    DECLARE
        this pennytrack.sessions;
    BEGIN
        SELECT s.* INTO this FROM pennytrack.sessions s
            WHERE s.code_hash = the_hash OR s.next_hash = the_hash
            OR (s.old_hash = the_hash AND s.old_until > now());
        IF this.id IS NULL THEN
            RETURN;
        END IF;
        IF this.ends_at <= now() OR this.last_used_at <= now() - {LONGEST_PAUSE}
            OR EXISTS (SELECT FROM pennytrack.accounts a
                       WHERE a.id = this.account_id AND a.blocked_at IS NOT NULL)
        THEN
            DELETE FROM pennytrack.sessions s WHERE s.id = this.id;
            RETURN;
        END IF;
        renewed := false;
        IF this.next_hash = the_hash THEN
            UPDATE pennytrack.sessions s
                SET old_hash = s.code_hash, old_until = now() + {OLD_CODE_WORKS_FOR},
                    code_hash = s.next_hash, code_since = now(),
                    next_hash = NULL, next_since = NULL, last_used_at = now()
                WHERE s.id = this.id AND s.next_hash = the_hash;
        ELSIF this.code_hash = the_hash
            AND this.code_since <= now() - {NEW_CODE_AFTER}
            AND (this.next_since IS NULL
                 OR this.next_since <= now() - {OLD_CODE_WORKS_FOR})
        THEN
            UPDATE pennytrack.sessions s
                SET next_hash = new_hash, next_since = now(), last_used_at = now()
                WHERE s.id = this.id AND s.code_hash = the_hash
                AND s.next_since IS NOT DISTINCT FROM this.next_since;
            renewed := FOUND;
        ELSIF this.last_used_at <= now() - {NOTE_USE_AFTER} THEN
            UPDATE pennytrack.sessions s SET last_used_at = now()
                WHERE s.id = this.id;
        END IF;
        account := this.account_id;
        SELECT i.email INTO address FROM pennytrack.google_identities i
            WHERE i.account_id = this.account_id;
        RETURN NEXT;
    END $$
    """,
    # Ends a session at once, whichever of its codes the browser still has.
    "end_session(bytea)": f"""
    CREATE FUNCTION pennytrack.end_session(the_hash bytea)
    RETURNS void LANGUAGE sql {SAFE} AS $$
        DELETE FROM pennytrack.sessions
            WHERE the_hash IN (code_hash, next_hash, old_hash)
    $$
    """,
}


def upgrade() -> None:
    """Add the table with its rules, and the functions."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    for statement in (*FORWARD, *RULES):
        op.execute(statement)
    # It needs CREATE only while it makes its functions.
    op.execute(f"GRANT CREATE ON SCHEMA pennytrack TO {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    for name, statement in FUNCTIONS.items():
        op.execute(statement)
        op.execute(f"REVOKE ALL ON FUNCTION pennytrack.{name} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION pennytrack.{name} TO pennytrack_app")
    op.execute("RESET ROLE")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the functions, the table and the mark for blocked accounts."""
    for name in FUNCTIONS:
        op.execute(f"DROP FUNCTION pennytrack.{name}")
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("DROP TABLE pennytrack.sessions")
    op.execute("DROP POLICY sign_in_reads ON pennytrack.accounts")
    op.execute(f"REVOKE SELECT (id, blocked_at) ON pennytrack.accounts FROM {SIGN_IN}")
    op.execute("ALTER TABLE pennytrack.accounts DROP COLUMN blocked_at")
    op.execute("RESET ROLE")
