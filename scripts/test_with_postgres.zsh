#!/usr/bin/env zsh
# Run every test, with a throwaway Postgres for the tests that need one.
# Needs Docker Desktop to be open. Extra words go to pytest, for example:
#   zsh scripts/test_with_postgres.zsh tests/test_postgres.py

emulate -L zsh
setopt no_unset pipe_fail
export PATH="$HOME/.docker/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
container=""

clean_up() { if [[ -n "$container" ]]; then docker rm --force --volumes "$container" >/dev/null 2>&1; container=""; fi }
stop() { clean_up; print -r -- ""; print -r -- "STOP: $1"; exit 1 }
trap 'stop "The script was interrupted."' INT TERM

cd "${0:A:h}/.." || stop "The project folder was not found."
[[ -x .venv/bin/python ]] || stop "The project's .venv was not found."
command -v docker >/dev/null 2>&1 || stop "The docker command was not found. Install Docker Desktop first."
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, wait until it is ready and try again."

image="$(sed -n 's/^ *image: \(postgres:.*\)$/\1/p' compose.yaml | sort -u)"
[[ -n "$image" && "$image" != *$'\n'* ]] || stop "compose.yaml must name one Postgres image."
password="$(openssl rand -hex 32)" || stop "A random password could not be made."

print -r -- "Starting a throwaway Postgres."
container="$(POSTGRES_PASSWORD="$password" docker run --detach --env POSTGRES_PASSWORD \
  --publish 127.0.0.1::5432 --tmpfs /var/lib/postgresql "$image")" || stop "Postgres did not start."
port="$(docker port "$container" 5432/tcp | head -1)"
port="${port##*:}"
export PENNYTRACK_TEST_DATABASE_URL="postgresql://postgres:$password@127.0.0.1:$port/postgres"
ready=no
for try in {1..60}; do
  if .venv/bin/python -c 'import os, psycopg; psycopg.connect(os.environ["PENNYTRACK_TEST_DATABASE_URL"], connect_timeout=2).close()' >/dev/null 2>&1; then ready=yes; break; fi
  sleep 1
done
[[ "$ready" == yes ]] || stop "Postgres did not answer within a minute."

print -r -- "Running the tests."
.venv/bin/python -m pytest -q -p no:cacheprovider "$@"
result=$?
clean_up
trap - INT TERM
print -r -- ""
(( result == 0 )) || { print -r -- "STOP: the tests did not all pass."; exit 1 }
print -r -- "DONE: the tests passed, with Postgres. The throwaway database is gone."
