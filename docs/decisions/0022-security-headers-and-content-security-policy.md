# 0022: Security headers and a strict Content Security Policy

## Status

Accepted (2026-12-19)

Related: ADR 0007 (charts and offline assets, which planned a strict policy
for Step 28), ADR 0021 (Host check), issue #44.

## Context

A Content Security Policy is a header that tells the browser where a page may
load scripts, styles and images from, and where its forms may send data. ADR
0007 planned one limited to PennyTrack itself, so the browser enforces the
rule that nothing comes from the internet. The templates were built for it:
`tests/test_design_tokens.py` already refuses inline styles, inline scripts
and outside addresses.

The Step 28 inspect (2026-12-19) found that PennyTrack sent no security
headers at all. Its pages could be shown inside another website's frame, and
a browser was free to guess a file's type from its content. The browser's
automatic request for `/favicon.ico` also got a 404 page.

## Options considered

- A. A strict policy that starts from `default-src 'none'` and allows only
  what PennyTrack uses, from PennyTrack itself, plus five short headers that
  forbid framing, file-type guessing, referrers and cross-site use.
- B. The policy alone.
- C. `default-src 'self'`, shorter but looser: it would allow anything new
  from PennyTrack's own address without a decision.

## Decision

Option A. Every response, including error pages, refused requests, static
files and downloads, carries:

| Header | Value | Why |
| --- | --- | --- |
| `Content-Security-Policy` | `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'` | Scripts, styles and images only from PennyTrack, forms only to PennyTrack, no frames, nothing else |
| `X-Content-Type-Options` | `nosniff` | Files are used only as the type PennyTrack declares |
| `X-Frame-Options` | `DENY` | No frames, for browsers older than `frame-ancestors` |
| `Referrer-Policy` | `no-referrer` | No PennyTrack address is sent to another site |
| `Cross-Origin-Opener-Policy` | `same-origin` | A website that opens PennyTrack keeps no handle on its window |
| `Cross-Origin-Resource-Policy` | `same-origin` | Other websites cannot load PennyTrack's pages or files into theirs |

`src/pennytrack/web/security.py` holds the values and adds them with an
after-request function, which Flask also runs for error responses. The tab
icon is `static/favicon.ico` (16, 32 and 48 pixels), linked from every page
and also served at `/favicon.ico`.

The policy was tried in headless Chromium 161 on every page, at 1,280 and 320
pixels wide: nothing was blocked, and app.js still worked. Safari is checked
in the manual checklist run.

## Consequences

- The browser itself enforces the offline rule: a script, style or image
  from anywhere but PennyTrack is refused.
- Any new script, style, image, font or network request from a page needs
  this policy to be changed on purpose. app.js cannot call `fetch()` without
  adding `connect-src 'self'`.
- Inline styles, inline scripts and `style=` attributes would be refused by
  the browser, not just by the tests.
- No other website can show PennyTrack inside a frame.
- `tests/test_web_security.py` checks the headers on every kind of response.
