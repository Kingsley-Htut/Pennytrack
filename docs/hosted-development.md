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
- **The database** is kept in memory, so stopping erases it. Only the website
  can reach it, and it cannot reach the internet.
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
| `PENNYTRACK_DATABASE_URL` | Where Postgres is. Nothing is stored there yet. |
| `PORT` | The port to listen on, 8000 if the host names none |

## Change the image

- **Packages:** `requirements-hosted.txt` has exact versions and fingerprints.
  The versions match the Mac app's, and a test compares them.
- **Base images:** `Dockerfile` and `compose.yaml` name them by fingerprint.
  Raise the version and the fingerprint together.
- **Files:** `.dockerignore` leaves out everything that it does not name.
