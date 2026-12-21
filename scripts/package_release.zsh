# Package a built PennyTrack.app as the release download (ADR 0032).
#
# Run it from anywhere:  zsh scripts/package_release.zsh
#                   or:  zsh scripts/package_release.zsh --test
#
# Build the app first with zsh scripts/build_app.zsh, from a clean project at
# the commit to release. This script never builds and never changes the
# build. It:
# - refuses unless the project is clean and the built app was made from the
#   current commit without uncommitted changes; for a release (no --test)
#   the commit must also carry the annotated tag v<version>;
# - checks the app and prints each check: the ad hoc signature (strict), the
#   bundle identifier and version, Apple silicon, no symbolic link or library
#   outside the app, no build paths of this Mac (home folder, .venv,
#   Anaconda), no pip scripts, and the third-party notices;
# - zips the app with ditto, unpacks the zip into a temporary folder and
#   checks that copy (signature, identical to the build), then writes the
#   zip and its SHA-256 file into dist/, which git ignores.
# A release makes dist/PennyTrack-<version>-macOS-arm64.zip; --test makes
# dist/PennyTrack-<version>-<commit>-test-macOS-arm64.zip, for trying the
# download before a release (docs/testing.md). It never touches the
# installed app or your data folder.
#
# PENNYTRACK_TOOLS replaces /usr/bin as the place of the Mac's tools; only
# the tests set it.

emulate -L zsh
setopt pipe_fail

root=${0:A:h:h}
app_name=PennyTrack
bundle_id=io.github.kingsley-htut.pennytrack
built_app=build/pennytrack/macos/app/$app_name.app
built_from=build/pennytrack/built-from.txt
notices_source=src/pennytrack/THIRD-PARTY-NOTICES.md
notices_in_app=Contents/Resources/app/pennytrack/THIRD-PARTY-NOTICES.md
dist=dist

# Apple's own tools first, ahead of any others on the PATH (such as Anaconda's).
path=(${PENNYTRACK_TOOLS:-/usr/bin} $path)

stop() {
  print -r -- "STOP: $1 Nothing was changed."
  exit 1
}
check() {
  print -r -- "check: $1"
}

mode=release
case "$*" in
  "") ;;
  --test) mode=test ;;
  *) stop "Unknown option '$*'. Use no option for a release, or --test." ;;
esac

cd "$root" || stop "Cannot open the project folder $root."
if [[ -f pyproject.toml && -d .git ]]; then :; else
  stop "$root does not look like the PennyTrack project."
fi
[[ "$(uname -s)" == Darwin ]] || stop "The release download can only be made on a Mac."
[[ -f .venv/bin/activate ]] || stop "There is no .venv in $root."
source .venv/bin/activate

version=$(python -I -c '
import sys
sys.path.insert(0, "src")
import pennytrack
print(pennytrack.__version__)
') || stop "Cannot read the version from src/pennytrack."
head=$(git rev-parse HEAD) || stop "Cannot read the current commit."

# --- The project and the build ------------------------------------------------
[[ -z "$(git status --porcelain --untracked-files=all)" ]] || stop "The project has uncommitted changes. Commit them, build again, then package."
[[ -d "$built_app" ]] || stop "There is no built app. Build it first: zsh scripts/build_app.zsh"
[[ -f "$built_from" ]] || stop "$built_from is missing. Build again: zsh scripts/build_app.zsh"
info_value() { sed -n "s/^$1=//p" "$built_from"; }
[[ "$(info_value commit)" == "$head" ]] || stop "The built app is from $(info_value commit | cut -c1-7), but the project is at ${head[1,7]}. Build again: zsh scripts/build_app.zsh"
[[ "$(info_value state)" == clean ]] || stop "The app was built with uncommitted changes. Build again from a clean project."
[[ "$(info_value version)" == "$version" ]] || stop "The built app is version $(info_value version), but the code is $version. Build again."
check "built from ${head[1,7]} with no uncommitted changes, version $version"

if [[ "$mode" == release ]]; then
  tag=v$version
  [[ "$(git cat-file -t "refs/tags/$tag" 2>/dev/null)" == tag ]] || stop "There is no annotated tag $tag. Tag the release first, or use --test."
  [[ "$(git rev-parse "$tag^{commit}")" == "$head" ]] || stop "The tag $tag is not on the current commit ${head[1,7]}."
  check "the current commit carries the tag $tag"
  zip_name=$app_name-$version-macOS-arm64.zip
else
  zip_name=$app_name-$version-${head[1,7]}-test-macOS-arm64.zip
fi

# --- The app ----------------------------------------------------------------------
codesign --verify --deep --strict "$built_app" > /dev/null 2>&1 || stop "The app's signature does not verify. Build again."
signature=$(codesign -dv "$built_app" 2>&1 | sed -n 's/^Signature=//p')
[[ "$signature" == adhoc ]] || stop "The app is not signed ad hoc (Signature=${signature:-none})."
check "signature valid (strict), ad hoc"

plist=$built_app/Contents/Info.plist
[[ "$(plutil -extract CFBundleIdentifier raw "$plist")" == "$bundle_id" ]] || stop "The bundle identifier is not $bundle_id."
[[ "$(plutil -extract CFBundleShortVersionString raw "$plist")" == "$version" ]] || stop "The app's Info.plist does not say version $version."
check "bundle identifier $bundle_id, version $version"

work=$(mktemp -d /tmp/pennytrack-package.XXXXXX) || stop "Cannot make a folder in /tmp."
trap 'rm -rf -- "$work"' EXIT

main_archs=$(lipo -archs "$built_app/Contents/MacOS/$app_name" 2>/dev/null)
[[ "$main_archs" == arm64 ]] || stop "The main program is built for '$main_archs', not arm64 only."
# file pads the names with spaces when it is given several files.
find "$built_app" -type f -exec file {} + 2>/dev/null \
  | grep -E ':[[:space:]]+Mach-O' | grep -v ' (for architecture ' \
  | sed -E 's/:[[:space:]]+Mach-O.*$//' | LC_ALL=C sort -u > "$work/programs.txt"
programs=$(wc -l < "$work/programs.txt" | tr -d ' ')
(( programs > 0 )) || stop "No program files were found in the app."
while IFS= read -r program; do
  archs=" $(lipo -archs "$program" 2>/dev/null) "
  [[ "$archs" == *" arm64 "* ]] || stop "${program#$built_app/} has no Apple silicon code (${archs// /})."
done < "$work/programs.txt"
check "main program arm64 only; all $programs program files contain arm64"

while IFS= read -r program; do
  otool -L "$program" 2>/dev/null | awk '/^[ \t]/ {print $1}' | while IFS= read -r library; do
    case "$library" in
      @*|/usr/lib/*|/System/*) ;;
      *) stop "${program#$built_app/} uses a library outside the app and macOS: $library" ;;
    esac
  done || exit 1
  otool -l "$program" 2>/dev/null | awk '/cmd LC_RPATH/ {getline; getline; print $2}' | while IFS= read -r rpath; do
    case "$rpath" in
      @*) ;;
      *) stop "${program#$built_app/} looks for libraries in $rpath, outside the app." ;;
    esac
  done || exit 1
done < "$work/programs.txt"
check "no library or library search path outside the app and macOS"

app_real=${built_app:A}
find "$built_app" -type l > "$work/links.txt"
links=$(wc -l < "$work/links.txt" | tr -d ' ')
while IFS= read -r link; do
  case "${link:A}" in
    "$app_real"/*) ;;
    *) stop "The symbolic link ${link#$built_app/} points outside the app." ;;
  esac
done < "$work/links.txt"
check "all $links symbolic links stay inside the app"

home_folder=${HOME:A}
for text in "$home_folder/" "$root/" "/.venv/" "/opt/anaconda3"; do
  if grep -rlaF -e "$text" "$built_app" > "$work/found.txt" 2>/dev/null; then
    stop "$(wc -l < "$work/found.txt" | tr -d ' ') files in the app contain '$text', for example ${$(head -n 1 "$work/found.txt")#$built_app/}."
  fi
done
check "no file names this Mac's home folder, the project, .venv or Anaconda"

[[ -e "$built_app/Contents/Resources/app_packages/bin" ]] && stop "The app still has pip's scripts in Contents/Resources/app_packages/bin (see cleanup_paths in pyproject.toml)."
check "no pip scripts in the app"

# --- Third-party notices ----------------------------------------------------------
[[ -f "$built_app/$notices_in_app" ]] || stop "The app has no $notices_in_app."
cmp -s "$built_app/$notices_in_app" "$notices_source" || stop "The notices in the app differ from $notices_source. Build again."
# Versions/Current is a link to the real version folder, so it may be found twice.
python_licence=("$built_app"/Contents/Frameworks/Python.framework/Versions/*/lib/python*/LICENSE.txt(N))
(( ${#python_licence} > 0 )) || stop "Python's LICENSE.txt is not in the app."
normal() { print -r -- "${(L)1}" | sed 's/[-_.][-_.]*/-/g'; }
grep '^### ' "$notices_source" | sed 's/^### //' | while IFS= read -r line; do
  print -r -- "$(normal "${line% *}") ${line##* }"
done | LC_ALL=C sort > "$work/notices.txt"
for info in "$built_app"/Contents/Resources/app_packages/*.dist-info(N); do
  base=${${info:t}%.dist-info}
  print -r -- "$(normal "${base%%-*}") ${base#*-}"
done | LC_ALL=C sort > "$work/packages.txt"
packages=$(wc -l < "$work/packages.txt" | tr -d ' ')
(( packages > 0 )) || stop "No packages were found in the app."
if cmp -s "$work/packages.txt" "$work/notices.txt"; then :; else
  print -r -- "In the app but not in the notices:"
  comm -23 "$work/packages.txt" "$work/notices.txt"
  print -r -- "In the notices but not in the app:"
  comm -13 "$work/packages.txt" "$work/notices.txt"
  stop "$notices_source does not list exactly the $packages packages in the app."
fi
check "notices in the app, Python's licence in the app, all $packages packages listed"

# --- The zip ------------------------------------------------------------------------
ditto -c -k --keepParent "$built_app" "$work/$zip_name" || stop "ditto could not make the zip."
mkdir -p "$work/unpacked"
ditto -x -k "$work/$zip_name" "$work/unpacked" || stop "ditto could not unpack the zip it made."
[[ "$(ls -A "$work/unpacked")" == "$app_name.app" ]] || stop "The zip does not hold just $app_name.app."
codesign --verify --deep --strict "$work/unpacked/$app_name.app" > /dev/null 2>&1 || stop "The unpacked copy's signature does not verify."
diff -rq "$built_app" "$work/unpacked/$app_name.app" > "$work/diff.txt" 2>&1 || stop "The unpacked copy differs from the build: $(head -n 1 "$work/diff.txt")"
check "the zip unpacks to an identical $app_name.app whose signature verifies"

(cd "$work" && shasum -a 256 "$zip_name" > "$zip_name.sha256") || stop "Cannot compute the checksum."
(cd "$work" && shasum -a 256 -c "$zip_name.sha256" > /dev/null) || stop "The checksum file does not check."
mkdir -p "$dist" || stop "Cannot make $dist."
mv -f -- "$work/$zip_name" "$dist/$zip_name" || stop "Cannot move the zip into $dist."
mv -f -- "$work/$zip_name.sha256" "$dist/$zip_name.sha256" || stop "Cannot move the checksum file into $dist."
(cd "$dist" && shasum -a 256 -c "$zip_name.sha256" > /dev/null) || { print -r -- "FAILED: the zip in $dist does not match its checksum."; exit 1; }
sum=$(cut -d' ' -f1 "$dist/$zip_name.sha256")
size=$(du -h "$dist/$zip_name" | cut -f1 | tr -d ' ')
check "SHA-256 $sum"
print -r -- "DONE: $dist/$zip_name ($size) and $dist/$zip_name.sha256, $mode package of $app_name $version from ${head[1,7]}."
