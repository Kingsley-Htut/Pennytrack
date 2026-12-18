# 0021: Refuse other websites' addresses, and name the cookie after the port

## Status

Accepted (2026-12-19)

Related: ADR 0013 (web app skeleton and CSRF), ADR 0014 (API CSRF header),
ADR 0019 (`pennytrack serve`), requirement NFR-02, issue #44.

## Context

The web app listens on 127.0.0.1 and has no login (ADR 0019). Other computers
cannot connect, but every program on this computer can, and that includes any
website open in the browser. CSRF tokens stop such a website from changing
data, because it cannot read a token (ADR 0013, ADR 0014). The Step 28 inspect
(2026-12-19) found two remaining gaps.

- DNS rebinding. A website can make its own name, such as `evil.example`,
  point first at its own server and then at 127.0.0.1. The browser then sends
  that website's requests to PennyTrack and treats the answers as the
  website's own, so its scripts can read every page, the export and a CSRF
  token, and then make changes. Each of those requests still names
  `evil.example` in its Host header, the header that says which address a
  request was sent to. PennyTrack answered them like any other request.
- Shared cookies. Browsers keep one set of cookies per address, whatever the
  port (RFC 6265, section 8.5). The manual checklist runs two PennyTracks, on
  ports 8765 and 8766. Both used Flask's default cookie name, `session`, each
  with its own secret key. Opening one replaced the other's cookie, so the
  other's next form was refused as expired. A simulation showed exactly this.

## Options considered

Host check:

- A. A small check of PennyTrack's own, run before anything else. It accepts
  `127.0.0.1` and `localhost` with any port and refuses every other Host with
  a 400 error.
- B. Flask's `TRUSTED_HOSTS` setting. Flask applies it while it sets up the
  request, before the address is matched to a route. Tried with Flask 3.1.3:
  the API refused the request correctly, but the HTML error page then failed
  while building its links, so pages got no proper answer.
- C. Option A, but also require the exact port. This adds nothing against
  rebinding, whose requests arrive at the right port anyway.

Cookie:

- A. `pennytrack serve` names the session cookie after its port, such as
  `pennytrack_8765`.
- B. Keep `session`, and document that two PennyTracks must not run at once.

## Decision

Option A in both cases.

- `src/pennytrack/web/security.py` holds the check. It reads the raw Host
  header and accepts exactly `127.0.0.1` or `localhost`, in any letter case,
  each with an optional port of up to five digits. Everything else is
  refused with a 400 error titled "Wrong address": a page, or JSON under
  `/api/`. That includes an empty or missing header, other names that end in
  `localhost`, look-alike letters and other loopback addresses.
- `create_app()` registers the check before `CSRFProtect`. Flask stops at the
  first before-request function that answers, so a refused request never
  reaches the CSRF check, a route, a static file or the database.
- `pennytrack serve` builds the app with `SESSION_COOKIE_NAME` set to
  `pennytrack_<port>`. Apps built without it, as in most tests, keep Flask's
  default.

## Consequences

- A website can no longer read or change PennyTrack's data through DNS
  rebinding.
- Only `http://127.0.0.1:<port>/` and `http://localhost:<port>/` work, which
  matches the address `pennytrack serve` prints. A request that reaches
  PennyTrack under any other name gets "Wrong address".
- Two PennyTracks on different ports can be used side by side in one browser.
- The first form sent from a page opened before this change asks for a
  reload, as after any restart, because the cookie has a new name.
- `tests/test_web_security.py` covers the check and two servers side by side.
  The real-server journey test checks the refusal through Waitress, and the
  cookie name.
