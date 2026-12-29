#!/usr/bin/env zsh
# Build the hosted edition's image and start it with a throwaway Postgres.
# Needs Docker Desktop to be open. Stop it with scripts/hosted_stop.zsh.
#
# The secrets are random, made at each start, never shown and never saved.

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

cd "${0:A:h}/.." || stop "The project folder was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found. Install Docker Desktop first."
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, wait until it is ready and try again."

# Any copy that still runs has other secrets, so it goes first.
docker compose down --remove-orphans --timeout 30 >/dev/null 2>&1 || stop "The copy that is running could not be stopped."

PENNYTRACK_SECRET_KEY="$(openssl rand -hex 32)" || stop "A random secret could not be made."
PENNYTRACK_LOCAL_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_APP_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_BACKUP_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
export PENNYTRACK_SECRET_KEY PENNYTRACK_LOCAL_PASSWORD PENNYTRACK_LOCAL_APP_PASSWORD PENNYTRACK_LOCAL_BACKUP_PASSWORD

print -r -- "Building the image. The first time takes a few minutes."
docker compose build --quiet || stop "The image could not be built."
print -r -- "Starting the website and its database."
if docker compose up --detach --wait --wait-timeout 180 >/dev/null 2>&1; then :; else
  docker compose logs --no-color --tail 15 migrate logins web
  docker compose down --timeout 30 >/dev/null 2>&1
  stop "It did not start. The lines above may say why. If another program uses port 8000, quit it and try again."
fi

print -r -- ""
print -r -- "DONE: open http://localhost:8000 in Chrome. Stop it with: zsh scripts/hosted_stop.zsh"
