# Install the built PennyTrack.app into /Applications (ADR 0029).
#
# Run it from anywhere:  zsh scripts/install_app.zsh
#
# Build the app first with zsh scripts/build_app.zsh. This script:
# - refuses while PennyTrack is running, or when the built app is missing,
#   fails its checks or was built from another commit;
# - copies the new app into the Applications folder under a hidden name and
#   checks the copy, so the installed app stays in place until the new one
#   is ready;
# - asks before replacing an installed copy, then swaps them and keeps the
#   replaced copy in build/installed-previous/ (one copy, ignored by git);
# - opens the installed app.
# It never touches your data folder, the log or the window position.
#
# PENNYTRACK_APPLICATIONS replaces /Applications; only the tests set it.

emulate -L zsh
setopt pipe_fail

root=${0:A:h:h}
app_name=PennyTrack
bundle_id=io.github.kingsley-htut.pennytrack
built_app=build/pennytrack/macos/app/$app_name.app
built_from=build/pennytrack/built-from.txt
applications=${PENNYTRACK_APPLICATIONS:-/Applications}
target=$applications/$app_name.app
staging=$applications/.$app_name.app.installing
previous_folder=build/installed-previous
previous=$previous_folder/$app_name.app

stop() {
  print -r -- "STOP: $1 Nothing was changed."
  exit 1
}
remove_staging() {
  rm -rf -- "$staging"
}
info_value() {
  sed -n "s/^$1=//p" "$built_from"
}
app_id() {
  plutil -extract CFBundleIdentifier raw "$1/Contents/Info.plist" 2>/dev/null
}
app_version() {
  plutil -extract CFBundleShortVersionString raw "$1/Contents/Info.plist" 2>/dev/null
}

cd "$root" || stop "Cannot open the project folder $root."
[[ -f pyproject.toml && -d .git ]] || stop "$root does not look like the PennyTrack project."
[[ "$(uname -s)" == Darwin ]] || stop "PennyTrack.app can only be installed on a Mac."
[[ -d "$applications" ]] || stop "$applications does not exist."

# Any PennyTrack.app that is running: the installed one or a built one.
if pgrep -f "$app_name.app/Contents/MacOS/$app_name" > /dev/null; then
  stop "PennyTrack is running. Quit it first (Cmd+Q), then run this again."
fi

# The built app and where it came from.
[[ -d "$built_app" ]] || stop "There is no built app. Build it first: zsh scripts/build_app.zsh"
[[ -f "$built_from" ]] || stop "$built_from is missing. Build the app again: zsh scripts/build_app.zsh"
commit=$(info_value commit)
state=$(info_value state)
new_version=$(info_value version)
head=$(git rev-parse HEAD) || stop "Cannot read the current commit."
if [[ "$commit" == "$head" ]]; then :; else
  stop "The built app is from ${commit[1,7]:-an unknown commit}, but the project is at ${head[1,7]}. Build it again: zsh scripts/build_app.zsh"
fi
codesign --verify --deep --strict "$built_app" || stop "The built app's signature does not verify. Build it again: zsh scripts/build_app.zsh"
[[ "$(app_id "$built_app")" == "$bundle_id" ]] || stop "The built app is not $bundle_id."
[[ "$(app_version "$built_app")" == "$new_version" ]] || stop "The built app does not match $built_from. Build it again: zsh scripts/build_app.zsh"

print -r -- "New:       $app_name $new_version from ${commit[1,7]} ($state), built $(info_value built)"
if [[ "$state" == clean ]]; then :; else
  print -r -- "Warning:   it was built with uncommitted changes in the project."
fi

# An installed copy is replaced only when it is PennyTrack and you agree.
if [[ -e "$target" || -L "$target" ]]; then
  if [[ -L "$target" || -f "$target" ]]; then
    stop "$target is not an app folder. Move it away first."
  fi
  [[ "$(app_id "$target")" == "$bundle_id" ]] || stop "$target is not PennyTrack ($bundle_id). Move it away first."
  print -r -- "Installed: $app_name $(app_version "$target") in $applications"
  print -r -- "Replacing it keeps the installed copy in $previous_folder."
  print -r -- "Your data folder, log and window position are not touched."
  print -rn -- "Replace it? Type y and press Return: "
  read -r answer
  # Without a terminal the answer is not echoed, so end the prompt's line.
  [[ -t 0 ]] || print -r -- ""
  if [[ "$answer" == [yY] || "$answer" == [yY][eE][sS] ]]; then :; else
    stop "You did not answer y."
  fi
else
  print -r -- "Installed: none in $applications"
fi

# Copy and check the new app next to the installed one first.
remove_staging
if ditto "$built_app" "$staging"; then :; else
  remove_staging
  stop "Could not copy the app into $applications."
fi
if codesign --verify --deep --strict "$staging" && [[ "$(app_id "$staging")" == "$bundle_id" ]]; then :; else
  remove_staging
  stop "The copy in $applications did not pass its checks."
fi

# Swap: the installed copy moves to build/, the new one takes its place.
replaced=no
if [[ -e "$target" ]]; then
  mkdir -p -- "$previous_folder" || { remove_staging; stop "Cannot create $previous_folder."; }
  rm -rf -- "$previous"
  if mv -- "$target" "$previous"; then
    replaced=yes
  else
    remove_staging
    stop "Could not move the installed app aside."
  fi
fi
if mv -- "$staging" "$target"; then :; else
  if [[ "$replaced" == yes ]]; then
    mv -- "$previous" "$target"
  fi
  remove_staging
  print -r -- "FAILED: could not put the new app in place. The installed app was put back."
  exit 1
fi

codesign --verify --deep --strict "$target" || { print -r -- "FAILED: the installed app's signature does not verify. The replaced copy is in $previous_folder."; exit 1; }
installed_version=$(app_version "$target")
[[ "$installed_version" == "$new_version" ]] || { print -r -- "FAILED: the installed app says version '$installed_version'."; exit 1; }

open "$target" || print -r -- "Warning:   could not open $target. Open it from Applications."
print -r -- "To keep it in the Dock: Control-click PennyTrack's Dock icon, then Options > Keep in Dock."
if [[ "$replaced" == yes ]]; then
  print -r -- "DONE: installed $app_name $new_version in $applications; the replaced copy is in $previous_folder."
else
  print -r -- "DONE: installed $app_name $new_version in $applications."
fi
