# Build PennyTrack.app for this Mac (ADR 0025, ADR 0029).
#
# Run it from anywhere:  zsh scripts/build_app.zsh
#
# It rebuilds build/pennytrack/macos/app/PennyTrack.app from the code in this
# project with Briefcase, checks the result and writes
# build/pennytrack/built-from.txt, which scripts/install_app.zsh reads. It
# changes only build output, which git ignores. It never touches the installed
# app, your data folder, the log or the window position. It needs the
# internet, because Briefcase downloads the app's Python and packages.

emulate -L zsh
setopt pipe_fail

root=${0:A:h:h}
app_name=PennyTrack
bundle_id=io.github.kingsley-htut.pennytrack
app_build=build/pennytrack
built_app=$app_build/macos/app/$app_name.app
built_from=$app_build/built-from.txt
wheels=build/wheels

stop() {
  print -r -- "STOP: $1 Nothing was changed."
  exit 1
}
failed() {
  print -r -- "FAILED: $1 Only build output changed; the installed app and your data were not touched."
  exit 1
}

cd "$root" || stop "Cannot open the project folder $root."
if [[ -f pyproject.toml && -d .git && -f requirements-desktop.txt ]]; then :; else
  stop "$root does not look like the PennyTrack project."
fi
[[ "$(uname -s)" == Darwin ]] || stop "PennyTrack.app can only be built on a Mac."
[[ "$(uname -m)" == arm64 ]] || stop "PennyTrack.app is built for Apple silicon only (ADR 0025)."
[[ -f .venv/bin/activate ]] || stop "There is no .venv in $root."
source .venv/bin/activate

# The versions come from the project's own files, so they are never repeated
# here: Briefcase from requirements-desktop.txt, proxy_tools and the app's
# version from pyproject.toml and the package.
wanted_briefcase=$(sed -n 's/^briefcase==\([0-9][0-9.]*\).*/\1/p' requirements-desktop.txt)
[[ -n "$wanted_briefcase" ]] || stop "requirements-desktop.txt does not pin briefcase."
have_briefcase=$(briefcase --version 2>/dev/null)
if [[ "$have_briefcase" == "$wanted_briefcase" ]]; then :; else
  stop "Briefcase $wanted_briefcase is needed, but .venv has '${have_briefcase:-none}'. Run: python -m pip install -r requirements-desktop.txt"
fi
proxy_tools=$(python -I -c '
import tomllib
with open("pyproject.toml", "rb") as file:
    requires = tomllib.load(file)["tool"]["briefcase"]["app"]["pennytrack"]["requires"]
print(next(line for line in requires if line.startswith("proxy_tools==")))
') || stop "pyproject.toml does not pin proxy_tools for the app."
version=$(python -I -c '
import sys
sys.path.insert(0, "src")
import pennytrack
print(pennytrack.__version__)
') || stop "Cannot read the version from src/pennytrack."

# Rebuilding deletes the built app, so it must not be running from build/.
if pgrep -f "$built_app/Contents/MacOS/$app_name" > /dev/null; then
  stop "PennyTrack is running from $built_app. Quit it first (Cmd+Q)."
fi

commit=$(git rev-parse HEAD) || stop "Cannot read the current commit."
if [[ -z "$(git status --porcelain)" ]]; then
  state=clean
else
  state="uncommitted changes"
fi

print -r -- "Building $app_name.app $version from ${commit[1,7]} ($state)."
print -r -- "This takes a few minutes and needs the internet."

# Briefcase installs wheels only, and proxy_tools is published as source only.
python -m pip wheel --no-deps "$proxy_tools" -w "$wheels" || stop "Could not make the $proxy_tools wheel."

# "briefcase create" refuses to replace an app that exists, so the old build
# goes first. Only build output is deleted.
rm -rf -- "$app_build"
briefcase create macOS app --no-input || failed "briefcase create did not finish."
briefcase build macOS app --no-input --no-update || failed "briefcase build did not finish."

print -r -- ""
print -r -- "Checking the built app..."
[[ -d "$built_app" ]] || failed "Briefcase did not make $built_app."
codesign --verify --deep --strict "$built_app" || failed "The app's signature does not verify."
signature=$(codesign -dv "$built_app" 2>&1 | sed -n 's/^Signature=//p')
[[ "$signature" == adhoc ]] || failed "The app is not signed ad hoc (Signature=${signature:-none})."
plist=$built_app/Contents/Info.plist
built_id=$(plutil -extract CFBundleIdentifier raw "$plist")
[[ "$built_id" == "$bundle_id" ]] || failed "The bundle identifier is '$built_id', not $bundle_id."
built_version=$(plutil -extract CFBundleShortVersionString raw "$plist")
[[ "$built_version" == "$version" ]] || failed "The app says version '$built_version', but the code is $version."
archs=$(lipo -archs "$built_app/Contents/MacOS/$app_name")
[[ "$archs" == arm64 ]] || failed "The app is built for '$archs', not arm64."

{
  print -r -- "commit=$commit"
  print -r -- "state=$state"
  print -r -- "version=$version"
  print -r -- "built=$(date '+%Y-%m-%d %H:%M:%S %z')"
} > "$built_from" || failed "Could not write $built_from."

print -r -- "signature: ad hoc, verified; $bundle_id $version; arm64"
print -r -- "DONE: built $built_app ($version, ${commit[1,7]}, $state). Install it with: zsh scripts/install_app.zsh"
