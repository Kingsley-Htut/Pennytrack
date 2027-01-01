"""Let a member delete their own account, with everything in it.

ADR 0048 explains the choices. The website still has no right to delete an account. It
calls one function, which takes no account ID: it deletes the account of the present
transaction. It runs as ``pennytrack_signin``, like the other functions about accounts,
and a rule keeps that role from deleting any other one.

Everything that refers to the account goes with it: expenses, budgets, categories,
settings, previews, sessions, notes of uses and the Google identity. Security events
stay for 90 days on purpose (migration 0010), with a random ID that leads to nobody.
"""

from alembic import op

revision = "0011"
down_revision = "0010"

# Nothing is lost by going back.
DELETED_BY_GOING_BACK = ()

SIGN_IN = "pennytrack_signin"
# The account of this transaction, as in migration 0002.
CURRENT = "nullif(current_setting('pennytrack.account_id', true), '')::uuid"

NAME = "pennytrack.delete_own_account()"
# An unused invitation for the same address holds that address too, so it goes as well.
# False means that the account was gone already, for example after a double click.
FUNCTION = f"""
    CREATE FUNCTION {NAME} RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    DECLARE
        the_account uuid := {CURRENT};
    BEGIN
        DELETE FROM pennytrack.invitations WHERE email_key = (
            SELECT lower(email COLLATE "C") FROM pennytrack.google_identities
            WHERE account_id = the_account
        );
        DELETE FROM pennytrack.accounts WHERE id = the_account;
        IF NOT FOUND THEN
            RETURN false;
        END IF;
        PERFORM pennytrack.forget_old_events();
        INSERT INTO pennytrack.security_events (account_id, kind)
            VALUES (the_account, 'account_deleted');
        RETURN true;
    END $$
"""

OWNER = "SET LOCAL ROLE pennytrack_owner"


def upgrade() -> None:
    """Add the right, its rule and the function."""
    op.execute(OWNER)
    op.execute(f"GRANT DELETE ON pennytrack.accounts TO {SIGN_IN}")
    op.execute(
        "CREATE POLICY delete_own_account ON pennytrack.accounts FOR DELETE "
        f"TO {SIGN_IN} USING (id = (SELECT {CURRENT}))"
    )
    # It needs CREATE only while it makes its function.
    op.execute(f"GRANT CREATE ON SCHEMA pennytrack TO {SIGN_IN}")
    op.execute("RESET ROLE")
    op.execute(f"SET LOCAL ROLE {SIGN_IN}")
    op.execute(FUNCTION)
    op.execute(f"REVOKE ALL ON FUNCTION {NAME} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {NAME} TO pennytrack_app")
    op.execute("RESET ROLE")
    op.execute(OWNER)
    op.execute(f"REVOKE CREATE ON SCHEMA pennytrack FROM {SIGN_IN}")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the function, the rule and the right."""
    op.execute(f"DROP FUNCTION {NAME}")
    op.execute(OWNER)
    op.execute("DROP POLICY delete_own_account ON pennytrack.accounts")
    op.execute(f"REVOKE DELETE ON pennytrack.accounts FROM {SIGN_IN}")
    op.execute("RESET ROLE")
