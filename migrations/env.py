"""How Alembic runs PennyTrack's Postgres migrations (ADR 0037).

``scripts/migrate_database.py`` opens the connection and hands it over, so the
database's address never needs to be written in a file. Each migration runs in
its own transaction: a failed one changes nothing.
"""

from alembic import context

# Where the database says which version it has. The website reads it too
# (pennytrack_hosted.database).
SCHEMA = "pennytrack"
VERSION_TABLE = "schema_version"

connection = context.config.attributes["connection"]
context.configure(
    connection=connection,
    version_table=VERSION_TABLE,
    version_table_schema=SCHEMA,
    transaction_per_migration=True,
)
with context.begin_transaction():
    context.run_migrations()
