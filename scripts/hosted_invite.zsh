#!/usr/bin/env zsh
# Decide who may use the hosted edition that runs on this computer. Its accounts
# and invitations are gone when it stops, like the rest of its throwaway database.
#   zsh scripts/hosted_invite.zsh add       asks for the address
#   zsh scripts/hosted_invite.zsh list
#   zsh scripts/hosted_invite.zsh remove    asks for the address
#   zsh scripts/hosted_invite.zsh block     asks, signs out at once and keeps out
#   zsh scripts/hosted_invite.zsh unblock   asks for the address
#   zsh scripts/hosted_invite.zsh events    shows the newest security events
#   zsh scripts/hosted_invite.zsh deleted   shows the list of deleted accounts

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

(( $# == 1 )) && [[ "$1" == (add|list|remove|block|unblock|events|deleted) ]] || stop "Say what to do: add, list, remove, block, unblock, events or deleted."
cd "${0:A:h}/.." || stop "The project folder was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found. Install Docker Desktop first."
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, wait until it is ready and try again."

# The start script made the password and kept it nowhere else. Without /dev/null,
# docker would swallow what is typed below.
PENNYTRACK_LOCAL_PASSWORD="$(docker compose exec -T db printenv POSTGRES_PASSWORD </dev/null 2>/dev/null)"
[[ -n "$PENNYTRACK_LOCAL_PASSWORD" ]] || stop "The website is not running. Start it with: zsh scripts/hosted_start.zsh"
export PENNYTRACK_LOCAL_PASSWORD
service=invitations
what="$1"
if [[ "$1" == deleted ]]; then
  PENNYTRACK_LOCAL_LIST_PASSWORD="$(docker compose exec -T deleted-list printenv POSTGRES_PASSWORD </dev/null 2>/dev/null)"
  [[ -n "$PENNYTRACK_LOCAL_LIST_PASSWORD" ]] || stop "The list of deleted accounts is not running. Start the website again with: zsh scripts/hosted_start.zsh"
  export PENNYTRACK_LOCAL_LIST_PASSWORD
  service=deleted-accounts
  what=show
fi
export PENNYTRACK_INVITE_EMAIL="${PENNYTRACK_INVITE_EMAIL:-}"
if [[ "$1" != (list|events|deleted) && -z "$PENNYTRACK_INVITE_EMAIL" ]]; then
  read -r "PENNYTRACK_INVITE_EMAIL?Their Google address: "
  [[ -n "$PENNYTRACK_INVITE_EMAIL" ]] || stop "No address was given. Nothing was changed."
fi
answer="$(docker compose --progress quiet run --rm --no-deps -T --env PENNYTRACK_INVITE_EMAIL "$service" "$what" </dev/null 2>&1)"
result=$?
print -r -- "$answer"
if (( result > 0 )) && [[ "$answer" != *STOP:* ]]; then stop "The command failed. The lines above may say why."; fi
exit $result
