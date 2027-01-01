# Running the hosted edition on your computer

The hosted edition is being built for 4.0 and is not released
([requirements](requirements-v4.md)). This page is for developers. It runs the
website in the same kind of container that the host will use, next to a
throwaway Postgres.

**Use made-up data only.**

## What you need

- macOS with Docker Desktop open. Docker Desktop is free for personal use.
- Port 8000 free.
- A Google project for tests, with a sign-in client of the type "Web application".
  Its only return address is `http://localhost:8000/sign-in/callback`. It needs no
  billing account.
- That client's ID and secret in the Mac's Keychain. The first command shows what
  is typed, which is fine for an ID. The second one asks without showing it:

```bash
security add-generic-password -U -a "$USER" -s pennytrack-google-test-client-id -w "123-example.apps.googleusercontent.com"
security add-generic-password -U -a "$USER" -s pennytrack-google-test-secret -w
```

Without a Keychain, set `PENNYTRACK_GOOGLE_CLIENT_ID` and
`PENNYTRACK_GOOGLE_CLIENT_SECRET` in the environment instead.

## Start and stop

In the project's folder:

```bash
zsh scripts/hosted_start.zsh
```

Then invite your own Google address, and open <http://localhost:8000> in Chrome:

```bash
zsh scripts/hosted_invite.zsh add
```

`list` shows members and invitations, and `remove` takes an invitation back.
`block` signs a member out at once and keeps them out until `unblock`. `deleted` shows
the list of deleted accounts. No email is
sent. After signing in, the pages work as in the Mac app, with your own data. Use
made-up expenses only. The website's cookies need HTTPS. Chrome and Safari make an
exception for `localhost`, but other browsers may not.

```bash
zsh scripts/hosted_stop.zsh
```

- **Secrets** are random, made at each start, never shown and never saved. Only the
  two values from Google are read from the Keychain.
- **The databases** are kept in memory, so stopping erases them, with the accounts,
  invitations and the list of deleted accounts, which has a server of its own. A separate container
  creates their tables at each start. Nothing outside the containers can reach them,
  and they cannot reach the internet.
- **The website** can be opened only from your own computer.

To see what it writes, run `docker compose logs web`. Each request has one line, without
who it was ([ADR 0049](decisions/0049-health-checks-and-logs.md)).

## Ask whether it is well

```bash
zsh scripts/hosted_check.zsh
```

It says whether the website runs and whether both databases answer, and how long each
took. For a website elsewhere, this asks for the address and the key, which it never
shows:

```bash
.venv/bin/python scripts/check_website.py
```

## Check the image

```bash
.venv/bin/python scripts/check_container_image.py pennytrack-hosted:local
```

It looks inside the image for secrets, data, tests and Git history. Then it runs
the image with a tenth of a processor and 512 MB of memory, and checks that it
starts, keeps the members' pages closed, cannot change its own code and stops cleanly.

## Settings

The website reads these from its environment and refuses to start without them.

| Name | Meaning |
|---|---|
| `PENNYTRACK_ADDRESS` | The one address it answers, such as `localhost:8000` |
| `PENNYTRACK_SECRET_KEY` | A long random value that protects cookies and forms |
| `PENNYTRACK_DATABASE_URL` | Where Postgres is, with the restricted login `pennytrack_app`. A database on another computer is always reached encrypted, and an address that turns encryption off is refused. |
| `PENNYTRACK_DELETED_LIST_URL` | Where the list of deleted accounts is, with the login `pennytrack_recorder`. It must be on another server than the main database ([ADR 0048](decisions/0048-deleting-an-account.md)). |
| `PENNYTRACK_HEALTH_KEY` | A long random value that lets the operator ask whether the databases answer. It must differ from the secret key. |
| `PENNYTRACK_GOOGLE_CLIENT_ID` | The public name of the website's sign-in client at Google |
| `PENNYTRACK_GOOGLE_CLIENT_SECRET` | The secret that proves to Google that a request comes from this website |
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

## Add a page

A new page or API address is closed to visitors until it is on the short public list
in `pennytrack_hosted/security.py`. It also needs an attack in
`tests/test_break_in.py`, or the tests fail
([how the break-in tests work](testing.md#break-in-tests)).

## Invite and block people

```bash
.venv/bin/python scripts/invitations.py add
.venv/bin/python scripts/invitations.py list
.venv/bin/python scripts/invitations.py remove
.venv/bin/python scripts/invitations.py block
.venv/bin/python scripts/invitations.py unblock
.venv/bin/python scripts/invitations.py events
```

- This is for a database elsewhere. For the website on your computer, use
  `scripts/hosted_invite.zsh`, which calls it.
- It asks for the database's address without showing it, and needs the operator's
  login. The website itself cannot invite anybody.
- An invitation works once, within 14 days, for one Google address. Inviting the
  same address again gives it 14 new days.
- `block` finds an account by the address that Google named at its last sign-in. It
  ends every session at once and deletes nothing.

## Delete accounts again after a restore

```bash
.venv/bin/python scripts/deleted_accounts.py set-up
.venv/bin/python scripts/deleted_accounts.py show
.venv/bin/python scripts/deleted_accounts.py again
```

- Members delete their own accounts in Settings. Each deletion is noted in a list in
  another database, because a restored backup would bring the account back
  ([ADR 0048](decisions/0048-deleting-an-account.md)).
- `set-up` makes that list and the login `pennytrack_recorder`. Run it once more to
  change the login's password.
- `again` is for after a restore, **before the website opens**. It says how many deleted
  accounts are back, and asks before it deletes them.
- All three ask for the addresses without showing them.

## Change the image

- **Packages:** `requirements-hosted.txt` has exact versions and fingerprints, and
  `requirements-operator.txt` those of the migration tool.
  The versions match the Mac app's, and a test compares them.
- **Base images:** `Dockerfile` and `compose.yaml` name them by fingerprint.
  Raise the version and the fingerprint together.
- **Time zones:** governments change their clocks, and `tzdata` has the rules. Raise
  it when a new version comes out, usually a few times a year.
- **Files:** `.dockerignore` leaves out everything that it does not name.

## Publish the image

```bash
zsh scripts/publish_image.zsh
zsh scripts/check_published_image.zsh
```

- Only the owner can do this, and only for the newest commit of `main`. The first command
  asks before it starts, and GitHub builds, checks and publishes the image
  ([ADR 0050](decisions/0050-publishing-the-image.md)).
- The second one downloads it without signing in and checks it again.
- Both show the image's digest. The load test and the host name it that way.
- Publishing puts no website online.
