#!/usr/bin/env zsh
# Ask the hosted edition that runs on this computer whether it is well.
# Needs scripts/hosted_start.zsh first. For a website elsewhere, use
# scripts/check_website.py, which asks for its address and key.

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

cd "${0:A:h}/.." || stop "The project folder was not found."
[[ -x .venv/bin/python ]] || stop "The project's .venv was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found. Install Docker Desktop first."
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, wait until it is ready and try again."
# The start script made the key and kept it nowhere else.
PENNYTRACK_HEALTH_KEY="$(docker compose exec -T web printenv PENNYTRACK_HEALTH_KEY </dev/null 2>/dev/null)"
[[ -n "$PENNYTRACK_HEALTH_KEY" ]] || stop "The website is not running. Start it with: zsh scripts/hosted_start.zsh"
export PENNYTRACK_HEALTH_KEY PENNYTRACK_CHECK_ADDRESS="http://localhost:8000"
.venv/bin/python scripts/check_website.py
