#!/usr/bin/env zsh
# Download the published image of main as a stranger would, and check it (ADR 0050).
# It publishes nothing.

emulate -L zsh
setopt no_unset pipe_fail
stop() { print -r -- ""; print -r -- "STOP: $1"; exit 1 }

cd "${0:A:h}/.." || stop "The project folder was not found."
[[ -x .venv/bin/python ]] || stop "The project's .venv was not found."
git fetch --quiet origin || stop "GitHub could not be reached with git fetch."
.venv/bin/python scripts/check_published_image.py "$(git rev-parse origin/main)"
