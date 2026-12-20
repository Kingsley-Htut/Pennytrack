# 0029: Committed scripts build and install PennyTrack.app

## Status

Accepted (2026-12-21)

Related: ADR 0025 (Briefcase, ad-hoc signing, where the built app goes and
how it is updated), ADR 0028 (how the app starts), requirements-v3 FR-38,
issue #83.

## Context

ADR 0025 decided that the app is built in `build/`, installed as
`/Applications/PennyTrack.app` with the old copy kept until the new one is in
place, and updated by updating `main`, building again and installing again.
Step 19 built the app with a one-off block that only worked at one commit.
Updating must not depend on such a block.

Replacing an app in `/Applications` is the one place where the build touches
something outside the project, so it needs the same care as the blocks:
checks first, a question before replacing, and nothing half done.

There is no Homebrew on the Mac, so there is no `dockutil`. macOS has no
supported command for adding an app to the Dock.

## Options considered

- A. **Two committed zsh scripts**, `scripts/build_app.zsh` and
  `scripts/install_app.zsh`, that read every version from the project's own
  files, check their results and are tested with stand-ins for the Mac's
  tools.
- B. **One-off blocks for each update**, as in Step 19. Every update would
  need a new block written for that commit.
- C. **One script that builds and installs.** Simpler to run, but a failed
  or unwanted build could not be looked at before it replaced the installed
  app, and the build could not be rehearsed on its own.

For the Dock:

- D. **The person keeps it in the Dock** with Options > Keep in Dock, the
  normal Mac way.
- E. **Write the Dock's settings** with `defaults write com.apple.dock` and
  restart the Dock. Not supported by Apple, it could break with a macOS
  update, and a mistake changes the whole Dock.

## Decision

Options A and D.

- `build_app.zsh` refuses unless it is on an Apple silicon Mac with the
  pinned Briefcase in `.venv` and no built copy running. It makes the
  `proxy_tools` wheel, deletes `build/pennytrack`, runs `briefcase create`
  and `briefcase build`, and checks the signature (ad hoc), the bundle
  identifier, the version and the architecture. It records the commit,
  whether the project had uncommitted changes, the version and the time in
  `build/pennytrack/built-from.txt`.
- `install_app.zsh` refuses while any PennyTrack.app is running, without a
  checked build from the project's current commit, or when the installed
  `PennyTrack.app` is not PennyTrack. It asks before replacing. It copies the
  app with `ditto` into `/Applications/.PennyTrack.app.installing`, checks
  the copy, moves the installed copy to
  `build/installed-previous/PennyTrack.app` (one copy) and renames the new
  one into place, putting the old one back if that fails. Then it opens the
  app and says how to keep it in the Dock.
- Neither script touches `~/.pennytrack`, the log, the window position or
  the Dock, and neither uses `sudo`; tests check their text for this.
- Removing the app is done in Finder and documented in
  `docs/installing.md`, with what stays behind.

## Consequences

- Updating is the same few commands at any commit (`docs/installing.md`).
- An installed app can always be traced to a commit, and an app built with
  uncommitted changes is called out when it is installed.
- `tests/test_app_scripts.py` runs both scripts against a copy of the project
  with stand-ins for Briefcase, codesign and the other Mac tools, and a
  temporary Applications folder (`PENNYTRACK_APPLICATIONS`). The real build
  and install are checked on the Mac (manual app checklist, sections 11 and
  12). The runs need zsh and are skipped where it is not installed.
- One previous copy of the app is kept in `build/`, which git ignores. It
  takes about 115 MB.
- If macOS protects `/Applications` from changes by Terminal (App
  Management), the install stops or puts the old copy back, and the person
  allows Terminal in System Settings.
