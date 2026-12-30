"""Say what kind of file a preview holds.

A complete export (step 25) waits in the same place as a CSV file, so an account still
keeps only its newest preview. The kind keeps one from being imported as the other.
"""

from alembic import op

revision = "0007"
down_revision = "0006"

# People who were looking at a preview have to choose their file again.
DELETED_BY_GOING_BACK = ("import_previews",)


def upgrade() -> None:
    """Add the kind. What is there already is a CSV file."""
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute(
        "ALTER TABLE pennytrack.import_previews ADD COLUMN kind text NOT NULL "
        "DEFAULT 'csv' CHECK (kind IN ('csv', 'everything'))"
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Remove the previews and the kind.

    Without its kind, a complete export would be taken for a CSV file. DELETE would
    remove nothing here and say nothing, because the rules bind the owner as well.
    """
    op.execute("SET LOCAL ROLE pennytrack_owner")
    op.execute("TRUNCATE pennytrack.import_previews")
    op.execute("ALTER TABLE pennytrack.import_previews DROP COLUMN kind")
    op.execute("RESET ROLE")
