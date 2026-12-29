#!/usr/bin/env zsh
# Stop the hosted edition on this computer and erase its throwaway database.

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

cd "${0:A:h}/.." || stop "The project folder was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found."
docker info >/dev/null 2>&1 || stop "Docker is not running, so the website is not either."
docker compose down --remove-orphans --timeout 30 >/dev/null 2>&1 || stop "It could not be stopped. Try again."
print -r -- "DONE: the website has stopped and its made-up data is erased."
