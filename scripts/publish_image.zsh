#!/usr/bin/env zsh
# Publish the hosted edition's image from main (ADR 0050). GitHub builds it, checks
# it and puts it in its registry. This script starts that, after asking, and waits.
# It changes nothing on this computer, and no website goes online.

emulate -L zsh
setopt no_unset pipe_fail
export GIT_PAGER=cat GH_PAGER=cat PAGER=cat NO_COLOR=1 GH_PROMPT_DISABLED=1 GIT_TERMINAL_PROMPT=0

SLUG="Kingsley-Htut/Pennytrack"
NAME="ghcr.io/kingsley-htut/pennytrack-hosted"
WORKFLOW="publish-image.yml"
WAIT="${PENNYTRACK_WAIT:-10}"
where="Nothing was published."

stop() { print -r -- ""; print -r -- "STOP: $1 $where"; exit 1 }
trap 'stop "The script was interrupted."' INT TERM
newest() { gh run list --repo "$SLUG" --workflow "$WORKFLOW" --limit 1 --json databaseId --jq '.[].databaseId' }

cd "${0:A:h}/.." || stop "The project folder was not found."
[[ "$(git branch --show-current)" == main ]] || stop "The project is not on the main branch."
[[ -z "$(git status --porcelain)" ]] || stop "The project has uncommitted changes."
git fetch --quiet origin || stop "GitHub could not be reached with git fetch."
commit="$(git rev-parse HEAD)"
[[ "$commit" == "$(git rev-parse origin/main)" ]] || stop "Your main is not the same as main on GitHub."
checks="$(gh api "repos/$SLUG/commits/$commit/check-runs" --jq '.check_runs[] | "\(.conclusion) \(.name)"')" || stop "GitHub's checks could not be read."
for name in "checks (3.11)" "checks (3.13)" image; do
  print -r -- "$checks" | grep -qxF "success $name" || stop "GitHub's check \"$name\" has not passed for main. If it was merged just now, wait a few minutes."
done
print -r -- "  ok    main is at ${commit[1,7]}, and every check has passed"

print -r -- ""
print -r -- "WARNING: this publishes the hosted edition's image from commit ${commit[1,7]} as"
print -r -- "  $NAME"
print -r -- "If that name is public already, anyone can download this image straight away. If it"
print -r -- "is new, only you can see it until you make it public."
print -r -- ""
answer=""
read -r "answer?Type publish to continue, or anything else to stop: "
[[ "$answer" == publish ]] || stop "You did not type publish."
print -r -- ""

before="$(newest)" || stop "The earlier runs could not be read."
gh workflow run "$WORKFLOW" --repo "$SLUG" --ref main -f "commit=$commit" >/dev/null || stop "GitHub did not start it."
where="GitHub may still publish it. Look at https://github.com/$SLUG/actions"
print -r -- "  ...   GitHub builds, checks and publishes it, usually in a few minutes"
run=""
for (( try = 1; try <= 30; try++ )); do
  run="$(newest 2>/dev/null)" || run=""
  [[ -n "$run" && "$run" != "$before" ]] && break
  run=""
  sleep "$WAIT"
done
[[ -n "$run" ]] || stop "The run was not found."
state=""
for (( try = 1; try <= 200; try++ )); do
  state="$(gh run view "$run" --repo "$SLUG" --json status,conclusion --jq '"\(.status) \(.conclusion)"' 2>/dev/null)" || state=""
  [[ "$state" == completed* ]] && break
  sleep "$WAIT"
done
where="Look at https://github.com/$SLUG/actions/runs/$run"
[[ "$state" == completed* ]] || stop "It did not finish in time."
[[ "$state" == "completed success" ]] || stop "It did not work."
image="$(gh run view "$run" --repo "$SLUG" --log | grep -oE "PUBLISHED $NAME@sha256:[0-9a-f]{64}" | tail -1)"
[[ -n "$image" ]] || stop "It worked, but its digest was not found."
trap - INT TERM
print -r -- ""
print -r -- "DONE: published as"
print -r -- "  ${image#PUBLISHED }"
print -r -- "Next: zsh scripts/check_published_image.zsh"
