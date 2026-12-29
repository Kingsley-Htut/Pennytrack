# Running the hosted edition on your computer

The hosted edition is being built for 4.0 and is not released
([requirements](requirements-v4.md)). This page is for developers. It runs the
website in the same kind of container that the host will use, next to a
throwaway Postgres.

**Use made-up data only.**

## What you need

- macOS with Docker Desktop open. Docker Desktop is free for personal use.
- Port 8000 free.

## Start and stop

In the project's folder:

```bash
zsh scripts/hosted_start.zsh
```

Then open <http://localhost:8000> in Chrome. Nobody can sign in yet, so it says
"Sign-in needed". The website's cookies need HTTPS. Chrome makes an exception
for `localhost`, but other browsers may not.

```bash
zsh scripts/hosted_stop.zsh
```

- **Secrets** are random, made at each start, never shown and never saved.
- **The database** is kept in memory, so stopping erases it. A separate container
  creates its tables at each start. Nothing outside the containers can reach it,
  and it cannot reach the internet.
- **The website** can be opened only from your own computer.

To see what it writes, run `docker compose logs web`.

## Check the image

```bash
.venv/bin/python scripts/check_container_image.py pennytrack-hosted:local
```

It looks inside the image for secrets, data, tests and Git history. Then it runs
the image with a tenth of a processor and 512 MB of memory, and checks that it
starts, keeps its pages closed, cannot change its own code and stops cleanly.

## Settings

The website reads these from its environment and refuses to start without them.

| Name | Meaning |
|---|---|
| `PENNYTRACK_ADDRESS` | The one address it answers, such as `localhost:8000` |
| `PENNYTRACK_SECRET_KEY` | A long random value that protects cookies and forms |
| `PENNYTRACK_DATABASE_URL` | Where Postgres is, with the restricted login `pennytrack_app`. A database on another computer is always reached encrypted, and an address that turns encryption off is refused. |
| `PORT` | The port to listen on, 8000 if the host names none |

The website also looks at the database's version when it starts:

- **Too old, or without tables:** it refuses to start, so a host that is updating
  keeps the version that works.
- **A login with too much power,** such as the administrator's: it refuses to
  start, because the rules that keep accounts apart would not bind it.
- **The version it needs, or newer:** it starts. A migration keeps the website
  before it working.
- **No answer:** it starts and looks again before the first use, because a
  database on a free plan may only be asleep.

## Change the database

Every change to the tables is a numbered file in `migrations/versions/`, in plain
SQL, with a part that goes forward and a part that goes back
([ADR 0037](decisions/0037-migrations-with-alembic.md)).

```bash
.venv/bin/python scripts/migrate_database.py status
.venv/bin/python scripts/migrate_database.py forward
.venv/bin/python scripts/migrate_database.py back
.venv/bin/python scripts/migrate_database.py logins
```

- It asks for the database's address without showing it. Never put the address in
  the command, because the Terminal remembers commands.
- `forward` asks for the database's name first. `back` also shows what it
  deletes, and how many rows.
- `logins` sets the passwords of the website's login and the backup login. It
  asks for them without showing them. A migration never contains a password.
- A migration that fails changes nothing. Two at once take turns.
- The website's image does not contain this tool. The local start uses a separate
  image.

Postgres keeps accounts apart with rules on every table
([ADR 0035](decisions/0035-database-roles-and-row-level-security.md)). A migration
that adds a table starts with `SET LOCAL ROLE pennytrack_owner` and gives the
table its rules, including the one for backups. A test fails if one is missing.
A migration that changes rows must lift `FORCE ROW LEVEL SECURITY` first and put
it back, or it changes nothing without an error.

To add a migration, copy the newest file and give it the next number. List in
`DELETED_BY_GOING_BACK` the tables that its backward part removes, and raise
`REQUIRED_VERSION` in `pennytrack_hosted/database.py` when the website needs it.
The tests run it forward, back and forward with about 2,000 made-up expenses.

## Change the image

- **Packages:** `requirements-hosted.txt` has exact versions and fingerprints, and
  `requirements-operator.txt` those of the migration tool.
  The versions match the Mac app's, and a test compares them.
- **Base images:** `Dockerfile` and `compose.yaml` name them by fingerprint.
  Raise the version and the fingerprint together.
- **Files:** `.dockerignore` leaves out everything that it does not name.
