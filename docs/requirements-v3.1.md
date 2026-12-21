# PennyTrack 3.1 Requirements

**Status:** Accepted
**Confirmed with the project owner:** 2026-12-22
**Release:** v3.1.0 (GitHub milestone v3.1.0, issues #107 to #113)
**Builds on:** [requirements-v3.md](requirements-v3.md). That document remains
the record of 3.0 and still applies, except where this document says
otherwise.

This document describes what 3.1 adds. 3.1 is not released yet.

## 1. Purpose

PennyTrack 3.0 is a Mac app built on, and only for, the owner's Mac. 3.1 makes
PennyTrack a public project that ordinary Mac users can install like a regular
app: open the PennyTrack release page on GitHub, download one zip file, unzip
it, move PennyTrack.app to Applications and use it. They need no Terminal,
Python, git or Xcode.

The 3.0 app, its Briefcase build and its scripts are reused. 3.1 adds a
release package, public download instructions, public project files and a
public repository. It adds no app features.

## 2. Users and context

- **Ordinary Mac user:** someone with a Mac with Apple silicon who can
  download files, open Terminal when told exactly how, paste one command and
  read plain messages. They are not a developer. Every instruction and every
  message a downloader reads is written for this person.
- **Developer:** someone who builds PennyTrack from the source code, as the
  owner did in 3.0. Building stays a developer task, documented in the
  developer sections only.
- **The owner:** builds every release zip on their own Mac.

Each user's data lives in their own `~/.pennytrack/` on their own Mac. There
are still no accounts, no sign-in and no sync.

## 3. Terms

- **Release page:** the GitHub release "PennyTrack v3.1.0" on the project's
  repository.
- **Release zip:** `PennyTrack-<version>-macOS-arm64.zip`, holding
  PennyTrack.app.
- **Checksum file:** a file next to the zip holding the zip's SHA-256 checksum,
  a fingerprint that changes if even one byte of the zip changes.
- **Ad-hoc signature:** a code signature made without an Apple certificate
  (ADR 0025). macOS runs such an app only after the person allows it once.
- **Gatekeeper:** the part of macOS that checks apps downloaded from the
  internet before they first open.
- **Quarantine attribute:** the mark macOS puts on downloaded files, which
  makes Gatekeeper check them.

## 4. Functional requirements

### 4.1 Kept from 3.0

All 3.0 requirements (FR-24 to FR-39) stay. FR-38 (installing, updating and
removing the app with the build and install scripts) stays as the developer
way. FR-40 to FR-43 add the way for everyone else.

### 4.2 New in 3.1

#### FR-40 Downloading the app

*Story:* As an ordinary Mac user, I download PennyTrack from one page.

- The release page has exactly two attached files: the release zip and its
  checksum file.
- The release notes start with "Download PennyTrack-3.1.0-macOS-arm64.zip"
  and link to the first-open instructions.
- The README's Download section links to the latest release.
- The zip holds PennyTrack.app only, built and packaged from the tagged
  release commit.

#### FR-41 First open

*Story:* As an ordinary Mac user, I open PennyTrack the first time without
being surprised.

- The app is not notarised, so macOS warns the first time it is opened and the
  person must allow it once.
- The instructions describe exactly what macOS shows and what to click, with
  screenshots. They are written from what macOS showed on the owner's Mac in
  Step 7, not from memory.
- The instructions say plainly why the warning appears and that it appears
  only the first time.

#### FR-42 Updating to a new version

*Story:* As a user, I update PennyTrack and keep my expenses.

- Updating means downloading the newer zip and replacing PennyTrack.app in
  Applications. The data folder is not touched, so expenses, budgets,
  settings and backups stay.
- The instructions say to quit PennyTrack first.
- There is no automatic update and no update check.

#### FR-43 Removing the app

*Story:* As a user, I remove PennyTrack and choose whether my data stays.

- The instructions explain removing the app, and separately removing the data
  folder `~/.pennytrack`, the log folder `~/Library/Logs/PennyTrack` and the
  saved window position, for someone who wants nothing left.
- Removing only the app keeps the data for a later reinstall.

#### FR-44 Checking the download

*Story:* As a careful user, I can check that the zip I downloaded is the one
that was published.

- The instructions show how to compare the zip's SHA-256 checksum with the
  checksum file, with one command to paste.
- The check is optional; the instructions say so.

#### FR-45 The public repository

- The repository becomes public only after the privacy audit is clean and the
  download has been tested in a clean macOS user account.
- Public means: the code, the full git history (with commit author names and
  emails), issues, pull requests, releases and GitHub Actions logs.
- The repository has a LICENSE file (ADR 0030), a README written for ordinary
  users first, CONTRIBUTING.md and SECURITY.md (ADR 0031).

#### FR-46 Reporting a problem

- People report problems and ideas through GitHub issue forms. The bug form
  asks for the macOS version, the PennyTrack version and the log file, and
  tells people never to include expense data. Blank issues are turned off.
- Security problems are reported privately (ADR 0031).
- No reply time is promised.

## 5. Non-functional requirements

### 5.1 Kept from 3.0

NFR-01 to NFR-22 still apply. Notes for 3.1:

| ID | 3.1 note |
|----|----------|
| NFR-16 | The app must also run on Macs that never had the project, `.venv` or Anaconda. |
| NFR-17 | Still signed ad hoc, now also for downloaded copies: no notarisation, no paid Apple Developer membership. |

### 5.2 New in 3.1

| ID | Area | Requirement |
|----|------|-------------|
| NFR-23 | Privacy | Nothing personal is in the app, the zip, the repository or its history that others can see: no real expenses, databases, logs, `~/.pennytrack` contents, tokens or personal paths. Commit author names and emails are reported to the owner, who decides. History is never rewritten without the owner's explicit request. |
| NFR-24 | Release package | One script makes the zip and checksum file from a clean build of a committed version. It refuses a dirty tree, a missing build or a build from another commit. It checks the signature, the architecture, the version and that nothing in the app points outside it, and prints each check. The zip keeps the signature, symbolic links and extended attributes. |
| NFR-25 | Plain instructions | Download, first-open, update and removal instructions need no developer knowledge and describe only what is true. |
| NFR-26 | 3.0 keeps working | `pennytrack serve`, the terminal menu, and the build and install scripts keep working as in 3.0. |

## 6. Out of scope for 3.1

Notarisation, a paid Apple Developer membership, the App Store, Homebrew
casks, automatic updates or update checks, Intel or universal builds, a `.dmg`
or installer package, Windows or Linux builds, building releases in CI, a
build-it-yourself script for non-developers, and any new app features.

## 7. Design decisions

| Decision | Where it is recorded | Status |
|----------|----------------------|--------|
| Licence | ADR 0030 | Decided (2026-12-22): MIT, copyright Kingsley Htut |
| Contributions and support | ADR 0031 | Decided (2026-12-22): issues and pull requests welcome, no promised reply time, security reported privately |
| Release packaging (zip tool, checks, file names) | ADR 0032 | Decided (2026-12-22): `scripts/package_release.zsh`, a checked `ditto` zip and its SHA-256 file |

## 8. Rules confirmed with the project owner (2026-12-22)

| Question | Decision |
|----------|----------|
| Version | 3.1.0: a new tag v3.1.0 and release "PennyTrack v3.1.0". The v3.0.0 tag and release stay as they are. |
| Who builds the zip | The owner, on their own Mac. CI stays Linux-only. |
| How ordinary users get the app | The download only. Building from source is a developer task. |
| Architecture | Apple silicon (arm64) only. Intel Macs are a known limitation. |
| When the repository becomes public | At the end (Step 11), after the privacy audit and the clean-account download test. |
