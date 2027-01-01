#!/usr/bin/env zsh
# Build the hosted edition's image and start it with a throwaway Postgres.
# Needs Docker Desktop to be open. Stop it with scripts/hosted_stop.zsh.
#
# The secrets are random, made at each start, never shown and never saved. The
# client ID and secret from Google are the exception: they come from the Mac's
# Keychain, or from the environment (docs/hosted-development.md).

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

cd "${0:A:h}/.." || stop "The project folder was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found. Install Docker Desktop first."
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, wait until it is ready and try again."

# Print one value from the environment or the Keychain, or fail quietly.
google_value() {
  if [[ -n "${(P)1:-}" ]]; then print -rn -- "${(P)1}"; return 0; fi
  command -v security >/dev/null 2>&1 && security find-generic-password -a "$USER" -s "$2" -w 2>/dev/null
}
PENNYTRACK_GOOGLE_CLIENT_ID="$(google_value PENNYTRACK_GOOGLE_CLIENT_ID pennytrack-google-test-client-id)" || stop "The Google client ID was not found. See docs/hosted-development.md."
PENNYTRACK_GOOGLE_CLIENT_SECRET="$(google_value PENNYTRACK_GOOGLE_CLIENT_SECRET pennytrack-google-test-secret)" || stop "The Google client secret was not found. See docs/hosted-development.md."
export PENNYTRACK_GOOGLE_CLIENT_ID PENNYTRACK_GOOGLE_CLIENT_SECRET

# Any copy that still runs has other secrets, so it goes first.
docker compose down --remove-orphans --timeout 30 >/dev/null 2>&1 || stop "The copy that is running could not be stopped."

PENNYTRACK_SECRET_KEY="$(openssl rand -hex 32)" || stop "A random secret could not be made."
PENNYTRACK_HEALTH_KEY="$(openssl rand -hex 32)" || stop "A random key could not be made."
PENNYTRACK_LOCAL_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_APP_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_BACKUP_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_LIST_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
PENNYTRACK_LOCAL_RECORDER_PASSWORD="$(openssl rand -hex 32)" || stop "A random password could not be made."
export PENNYTRACK_SECRET_KEY PENNYTRACK_HEALTH_KEY PENNYTRACK_LOCAL_PASSWORD PENNYTRACK_LOCAL_APP_PASSWORD PENNYTRACK_LOCAL_BACKUP_PASSWORD
export PENNYTRACK_LOCAL_LIST_PASSWORD PENNYTRACK_LOCAL_RECORDER_PASSWORD

print -r -- "Building the image. The first time takes a few minutes."
docker compose build --quiet || stop "The image could not be built."
print -r -- "Starting the website and its databases."
if docker compose up --detach --wait --wait-timeout 180 >/dev/null 2>&1; then :; else
  docker compose logs --no-color --tail 15 migrate logins deleted-list-set-up web
  docker compose down --timeout 30 >/dev/null 2>&1
  stop "It did not start. The lines above may say why. If another program uses port 8000, quit it and try again."
fi

print -r -- ""
print -r -- "DONE: open http://localhost:8000 in Chrome."
print -r -- "Invite an address first: zsh scripts/hosted_invite.zsh add"
print -r -- "Check the website with:  zsh scripts/hosted_check.zsh"
print -r -- "Stop the website with:   zsh scripts/hosted_stop.zsh"
