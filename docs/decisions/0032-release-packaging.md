# 0032: A script zips a checked build as the release download

## Status

Accepted (2026-12-22)

Related: ADR 0025 (Briefcase, ad-hoc signing), ADR 0029 (build and install
scripts), ADR 0030 (MIT licence), requirements-v3.1 FR-40, NFR-23 and
NFR-24, issue #109.

## Context

In 3.1 ordinary Mac users download PennyTrack.app from the GitHub release
page (requirements-v3.1). The owner builds it on their own Mac with
`scripts/build_app.zsh`; something must turn that build into the file people
download, and prove it is the right build before anyone gets it.

The Step 1 inspect (2026-12-22) found, in a build from fd207c4:

- The ad-hoc signature verifies with `codesign --verify --deep --strict`, and
  `spctl` rejects the app, as expected without notarisation.
- The main program and the packages are arm64 only, but the Python that
  Briefcase bundles (BeeWare's support package) is universal: 89 of the 111
  program files also contain Intel code. The app still cannot start on an
  Intel Mac, because its main program is arm64 only.
- No library or library search path points outside the app and macOS, and
  every symbolic link stays inside the app.
- Four scripts that pip writes, `app_packages/bin/flask`, `waitress-serve`,
  `bottle` and `bottle.py`, start with the path of this Mac's build folder,
  which names the owner's account. The app never runs them.
- Four of the 20 bundled packages ship no licence file (`pyobjc-core`,
  `pyobjc-framework-Security`, `pyobjc-framework-UniformTypeIdentifiers` and
  `proxy_tools`), although their MIT licence asks for its notice to go with
  every copy.

`ditto`'s manual page on the owner's Mac (macOS 26.3.1) documents
`ditto -c -k --keepParent` for making a zip the way Finder does, and
`ditto -x -k` for unpacking one. Briefcase 0.4.8's `cleanup_paths` setting
removes paths from the built app (its `create` command, checked in its
source).

## Options considered

For the download:

- A. **A zip made by `ditto`.** Opens with a double-click in Finder, keeps
  the app's symbolic links and signature, and is what Apple's own guides
  use for apps.
- B. **A `.dmg` disk image.** Out of scope for 3.1.
- C. **`briefcase package macOS -p zip`.** Briefcase also signs and notarises
  when packaging, which PennyTrack does not do, and it would not run the
  checks below.

For Apple silicon:

- D. **The main program arm64 only, and every program file contains
  arm64.** The bundled Python may also contain Intel code.
- E. **Every program file arm64 only.** The Intel code would have to be
  stripped from BeeWare's Python and the app signed again by hand, changing
  what Briefcase built.

For the licence notices:

- F. **A notices file inside the app**, listing every bundled part with its
  version, licence and licence text, checked against the built app.
- G. **Rely on the licence files the packages ship.** Four ship none.

## Decision

Options A, D and F.

- `scripts/package_release.zsh` never builds. It refuses a project with
  uncommitted changes, a missing build, a build from another commit or one
  made with uncommitted changes. For a release it also needs the annotated
  tag `v<version>` on the current commit; `--test` makes a test package
  instead, named after the commit, for trying the download before a release.
- Before zipping it checks and prints: the signature (strict) and that it is
  ad hoc; the bundle identifier and version; the main program arm64 only and
  every program file containing arm64; no library, library search path or
  symbolic link outside the app; no file containing this Mac's home folder,
  the project's folder, `/.venv/` or `/opt/anaconda3`; no pip scripts; the
  notices file in the app, identical to the project's, Python's licence
  text in the app, and the notices listing exactly the packages in the app.
- It zips with `ditto -c -k --keepParent`, unpacks the zip with `ditto -x -k`
  into a temporary folder, and requires that copy to verify (strict) and to
  be identical to the build (`diff -rq`). Then it writes
  `dist/PennyTrack-<version>-macOS-arm64.zip` and
  `dist/PennyTrack-<version>-macOS-arm64.zip.sha256`, which `shasum -a 256
  -c` can check. `dist/` is ignored by git.
- It runs Apple's tools from `/usr/bin` first, ahead of others on the PATH
  such as Anaconda's `lipo` and `otool`.
- `pyproject.toml` sets `cleanup_paths` so Briefcase leaves
  `app_packages/bin` out of the app.
- `src/pennytrack/THIRD-PARTY-NOTICES.md` lists Python, BeeWare Briefcase
  and the 20 packages. Briefcase copies it into the app with the rest of the
  package.

## Consequences

- A download can only be made from a committed, built and checked app, and
  the zip itself is checked before it leaves the Mac.
- Changing a pinned package means updating its entry in the notices file;
  `tests/test_third_party_notices.py` fails until it is.
- The zip still contains Intel code inside Python, which only makes it
  bigger. Intel Macs remain a known limitation.
- `tests/test_package_release.py` runs the script against a stand-in app
  with stand-ins for the Mac's tools. The real run, and what macOS shows a
  downloader, are checked on the owner's Mac (docs/testing.md).
