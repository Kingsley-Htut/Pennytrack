# 0028: PennyTrack.app starts through `python -m pennytrack`

## Status

Accepted (2026-12-20)

Related: ADR 0025 (Briefcase builds PennyTrack.app), requirements-v3
section 9 (the bundle identifier), issue #82.

## Context

Briefcase 0.4.8 starts a built macOS app by running the module named after
the app: its template writes the module name into the app's `Info.plist`
(`MainModule`), and the app's stub runs it as `python -m <module>`. There is
no setting for another module. The module name is the app name, and the
bundle identifier is the `bundle` setting joined to the app name.

The agreed bundle identifier is `io.github.kingsley-htut.pennytrack`
(requirements-v3, section 9), so the app is named `pennytrack`, and the
built app would run `python -m pennytrack`. Since 1.0 that has been the
terminal menu, and the window is `python -m pennytrack.desktop`.

## Options considered

- A. **`pennytrack/__main__.py` chooses.** When its own file is inside an
  app's code folder (`<Name>.app/Contents/Resources/app/pennytrack/`), it
  runs the app's `main()`; anywhere else it runs the menu as before. The
  bundle identifier stays as agreed, and the check is a small function that
  reads a path.
- B. **A second package for the app**, such as `pennytrack_app`, whose
  `__main__.py` opens the window. `python -m pennytrack` would not change,
  but the bundle identifier would become `...pennytrack-app`, against the
  agreed one, and the project would have a second top-level package.
- C. **Change `MainModule` in `Info.plist` after Briefcase writes it.**
  Briefcase writes that file again whenever it recreates the app, and a
  changed `Info.plist` must be signed again, so a step would be easy to
  miss.

## Decision

Option A. `pennytrack/desktop/bundle.py` holds `running_in_app_bundle()`,
which reads a path only and needs no GUI library. `pennytrack/__main__.py`
calls it with its own file: inside an app it imports and runs
`pennytrack.desktop.__main__.main()`, which reads the app's arguments;
otherwise it runs `pennytrack.cli.main()`, as before. Neither is imported
until it is chosen.

## Consequences

- `python -m pennytrack` and the `pennytrack` command behave as in 2.0
  anywhere outside an app. Tests check both choices with stand-ins, and
  that the menu does not load the desktop shell.
- The built app can be given the development option `--data-folder` when it
  is opened from Terminal (`open PennyTrack.app --args --data-folder ...`),
  so it can be tried on a throwaway folder before it uses `~/.pennytrack`.
  Opened from Finder or the Dock it gets no arguments.
- An unknown argument would stop the app before it opens a window, with the
  message only in the system log. macOS does not pass arguments to apps
  opened from Finder or the Dock, so this cannot happen in everyday use.
  (Changed in Step 21: unknown arguments are now ignored and named in the
  app's log, so the app opens whatever a launcher adds.)
- If Briefcase ever lets an app name its main module, this check can be
  replaced by that setting.
