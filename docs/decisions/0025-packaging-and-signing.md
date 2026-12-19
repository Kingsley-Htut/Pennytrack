# 0025: Briefcase builds PennyTrack.app, signed ad hoc

## Status

Accepted (2026-12-20)

Related: ADR 0024 (pywebview for the native window), requirements-v3 FR-24,
NFR-12, NFR-16 and NFR-17, issue #70.

## Context

PennyTrack.app must contain its own Python, so it runs without `.venv`,
Anaconda or a Terminal (FR-24, NFR-16). It is built and used only on the
owner's Mac: no distribution, no notarisation and no paid Apple Developer
membership (NFR-17).

The Step 4 inspect (2026-12-20) found:

- Apple silicon (arm64), macOS 26.3.1, Gatekeeper on ("assessments
  enabled").
- The only Python is Anaconda's. `.venv` uses Python 3.12.2 from
  `/opt/anaconda3`, which is not a framework build (`PYTHONFRAMEWORK` is
  empty). No Homebrew, and none may be required.
- Xcode Command Line Tools 16.2, with `codesign`, `iconutil`, `sips`,
  `plutil`, `ditto` and `xattr`. No full Xcode.
- Briefcase 0.4.8 is the newest release on PyPI.

macOS will only run arm64 code that carries a signature. An ad-hoc signature
is one made without a certificate: it needs no Apple account, and it is
enough for apps used on the Mac that built them.

## Options considered

- A. **Briefcase 0.4.8 (BeeWare).** Builds a `.app` from settings in
  `pyproject.toml`. It puts BeeWare's standalone Python build ("support
  package") inside the app instead of copying the Python that runs it, and
  it refuses a support package built for a different Python version, so the
  app gets Python 3.12 like `.venv`. It installs the app's requirements into
  an isolated environment and supports ad-hoc signing. It cannot install a
  package that is only published as a source archive: such a package must
  first be built into a wheel with `pip wheel`. That affects `proxy_tools`
  (ADR 0024).
- B. **PyInstaller.** Freezes the running environment, so the app would
  carry Anaconda's Python and its libraries. It works with Anaconda, but
  Anaconda-specific behaviour would become part of the app.
- C. **py2app.** macOS only, with a smaller user base, and less suited to
  an Anaconda Python that is not a framework build.

## Decision

Option A: Briefcase, with an ad-hoc signature.

- The app contains Briefcase's support package for Python 3.12, the version
  of the Python that runs Briefcase in `.venv`. The library code still
  supports Python 3.11 and newer and is tested in CI on 3.11 and 3.13
  (NFR-12).
- It is built for arm64 only (no universal build), because it only runs on
  the owner's Mac.
- `proxy_tools` is built into a wheel by the build block, in an ignored build
  folder, and Briefcase installs it from there. Nothing built is committed.
- Briefcase settings go in `pyproject.toml` in Step 19. Briefcase is a
  development tool installed in `.venv` (Step 7), never needed by the app.
- The exact commands and options (building, signing ad hoc, and checking the
  signature with `codesign --verify`) are taken from the installed
  Briefcase's own `--help` in Step 19.
- Where the app goes: Briefcase builds it inside the project's `build/`
  folder, which `.gitignore` already ignores, as it does `dist/`. A block in
  Step 20 installs it as `/Applications/PennyTrack.app`, keeping the old copy
  until the new one is in place.
- How it is updated: update `main`, rebuild, and run the install block again.
  There is no automatic update.

## Consequences

- The app does not depend on `.venv` or Anaconda, and it can only be built
  on a Mac. Building needs an internet connection, because Briefcase
  downloads the support package and its stub app; running the app does not.
- The app is fairly large, because it carries a whole Python. The exact size
  is reported when it is first built (Step 19).
- An app built on the same Mac is not marked as downloaded from the
  internet, so Gatekeeper should open it without the "unidentified developer"
  warning. This is checked on the owner's Mac in Step 19, not assumed.
- Replacing the app never touches the data folder (`~/.pennytrack/`), the
  log folder or the saved window position, so updating and removing the app
  keep all data. Removing it is described in Step 20.
- None of this can be built or run in CI on Linux or in the assistant's
  workspace. Packaging is checked on the owner's Mac (ADR 0027, Step 5).
- Changing the bundled Python version means rebuilding with Briefcase run
  from a matching Python.
