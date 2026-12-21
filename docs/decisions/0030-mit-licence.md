# 0030: PennyTrack is released under the MIT licence

## Status

Accepted (2026-12-22)

Related: requirements-v3.1 FR-45, ADR 0031 (contributions and support),
issue #107.

## Context

Until 3.0 the repository was private and had no licence file: the code was
the owner's alone and the app ran only on the owner's Mac. In 3.1 the
repository becomes public and anyone can download the app (requirements-v3.1).

Without a licence, people may look at public code but may not legally reuse,
change or share it. A licence says plainly what others may do with the code
and the app, and that the owner gives no warranty.

The app also carries other people's open source code: Python, Flask, Jinja2,
Werkzeug, waitress, pywebview, PyObjC and the rest of the pinned
requirements. Their licences (mostly MIT, BSD and the Python Software
Foundation licence) let PennyTrack ship them, as long as their notices are
kept.

## Options considered

- A. **MIT.** Anyone may use, copy, change and share the code and the app,
  also in paid or closed products, as long as the copyright and licence
  notice stay with it. No warranty. Short and widely understood.
- B. **Apache-2.0.** The same freedoms, plus an explicit patent grant and a
  rule that changed files are marked. Longer, and mostly useful to
  companies with patents.
- C. **All rights reserved.** The code can be read on GitHub, but not
  legally reused, changed or shared. A public repository under this notice
  confuses people, and forks of it cannot be used legally.

## Decision

Option A, MIT, with the copyright line:

    Copyright (c) 2026 Kingsley Htut

## Consequences

- Step 8 adds a `LICENSE` file with the standard MIT text and that line, and
  changes the licence setting in `pyproject.toml` (now
  `LicenseRef-Proprietary`, with a comment saying the code is private) to
  match. Until then the repository stays private.
- Anyone may build on PennyTrack, including in closed products. The owner
  gives no warranty and accepts no liability.
- The notices of the bundled open source packages must stay in the app; the
  release packaging (Step 6) checks that they do.
- Contributions are accepted under the same licence (ADR 0031).
