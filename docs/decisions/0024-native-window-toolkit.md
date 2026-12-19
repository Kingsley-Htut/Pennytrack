# 0024: pywebview for the native window

## Status

Accepted (2026-12-20)

Related: ADR 0025 (packaging and signing), ADR 0005 (Flask with
server-rendered templates), requirements-v3 FR-24, FR-29, FR-30, FR-33 and
NFR-19, issue #70.

## Context

3.0 shows the existing 2.0 pages in a native Mac window instead of a browser
tab (FR-24). The web layer, services and templates stay as they are, so the
window only needs a web view: a component that displays web pages inside an
app. A rewrite in Swift or another language is out of scope.

The window must also:

- let `<input type="file">` open a file picker, for CSV import and the 1.0
  import (FR-33)
- save a download, such as the CSV export, through a save dialog (FR-33)
- show a standard Mac menu bar with the usual shortcuts (FR-29)
- open links to other websites in the default browser (FR-30)
- follow the system's light and dark appearance, as the pages already do

The toolkit is a new dependency, so it has to be small and justified, and it
has to fit the packaging tool chosen in ADR 0025. Versions were checked on
PyPI from the owner's Mac on 2026-12-20 (Step 4 inspect): pywebview 6.2.1,
pyobjc-core 13.1 and Briefcase 0.4.8.

## Options considered

- A. **pywebview 6.2.1.** A thin Python wrapper around each system's own
  web view. On macOS it uses WKWebView, the WebKit engine that Safari uses,
  through PyObjC. Its macOS code handles a file picker for file inputs,
  downloads through a save dialog (when the `ALLOW_DOWNLOADS` setting is on),
  an application menu, and opening outside links in the browser. It adds
  little to the app's size. One of its dependencies, `proxy_tools`, is
  published only as a source archive (version 0.1.0, no wheel). That matters
  for packaging (ADR 0025).
- B. **Toga's WebView (BeeWare).** Also WKWebView on macOS, and made by the
  same project as Briefcase. File inputs and downloads in its web view could
  not be confirmed, and both are needed for CSV import and export.
- C. **Qt WebEngine (PySide6).** Ships a complete Chromium browser engine.
  File inputs, downloads and menus all work, but it adds a few hundred
  megabytes and a large dependency to an app that only shows local pages.

## Decision

Option A: pywebview with its macOS (Cocoa) backend, which uses WKWebView.

- pywebview, and PyObjC through it, are imported only inside the desktop
  package (`src/pennytrack/desktop/`, built from Step 12). Everything else,
  and its tests, runs without them (NFR-19).
- The exact version pin and how it is installed (an optional extra or a
  separate requirements file) are set in Step 7.
- The features listed in the context are taken from pywebview's own code and
  changelog. Each one is checked against the installed version's own
  documentation in the step that uses it: menus in Step 13, file picker and
  downloads in Step 14.

## Consequences

- The pages run in the same WebKit engine as Safari, so the 2.0 pages need no
  changes to display.
- pywebview brings PyObjC packages (core, Cocoa, Quartz, WebKit, Security and
  UniformTypeIdentifiers) on macOS, plus `bottle`, `proxy_tools` and
  `typing_extensions`. PennyTrack does not use pywebview's built-in `bottle`
  server; the window loads the local server's address (ADR 0026, Step 5).
- `proxy_tools` must be turned into a wheel before Briefcase can put it in
  the app (ADR 0025).
- A native window cannot be run in CI on Linux or in the assistant's
  workspace. Window behaviour is checked by running the app on the owner's
  Mac, with a manual checklist (ADR 0027, Step 5).
- If a needed feature turns out not to work in the installed pywebview,
  Qt WebEngine (option C) is the fallback. Changing to it would need a new
  ADR.
