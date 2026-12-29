# 0036: Google sign-in, invitations and our own sessions

## Status

Accepted (2026-12-29)

Related: ADR 0021 (session cookie), ADR 0022 (security headers), ADR 0035
(database roles), requirements-v4 FR-48, FR-49, NFR-29, issue #123.

## Context

Members need to prove who they are, only invited people may join, and access
must end at once when someone signs out or is removed.

With only basic identity details requested, Google lets anyone with a Google
account sign in, even while the Google project is in testing (checked
2026-12-29). Google therefore cannot be the invitation check.

## Options considered

For proving who someone is:

- A. **Google only, through Authlib.**
- B. **Passwords.** PennyTrack would have to protect, reset and check them.
- C. **Several providers.** More routes to secure, and one person could end up
  with two accounts.

For staying signed in:

- D. **A session in Postgres, with only a random ID in the cookie.**
- E. **A signed cookie that holds the account.** It needs no database, but
  cannot be cancelled before it expires.

## Decision

Options A and D.

- PennyTrack asks Google only for basic identity details. It checks the state,
  nonce and PKCE values and accepts only the exact return address. Google's
  tokens are not stored.
- An invitation names an email address that Google says is verified. It is used
  once, to create the account. From then on the account is recognised by
  Google's permanent account ID.
- The operator manages invitations with a command. There is no admin page.
- A new random session ID is made at each sign-in. The database holds only its
  hash, so a copied table cannot be used to sign in.
- The cookie is `Secure`, `HttpOnly` and `SameSite=Lax`. Flask's own signed
  cookie still carries the form token and messages. The signing key is a fixed
  secret from the host, because the service restarts whenever it sleeps.
- The JSON API uses the same session. There are no access tokens.

How long a session lasts was decided in the step that built it (below).

Signing in was built in issue #147, with these details:

- An invitation lasts 14 days and is deleted when it is used.
- Between Google's answer and "Create account", who somebody is stays in their
  own browser, in the signed session cookie, for at most 15 minutes. They could
  read it there but not change it. PennyTrack stores nothing about people who
  change their mind.
- The Google ID and the address are in their own table. The address is updated at
  each sign-in, for display. Nobody is ever looked up by it.
- Capital letters in an address do not matter, but only A to Z are treated this
  way. Rules for all languages would call "strasse@" and "straße@" the same, and
  let a stranger use an invitation. Invitations accept plain letters only.
- The button is a link, not a form, because the content security policy lets
  forms go to PennyTrack only. The policy stays as it is.
- Authlib 1.10.0 checks Google's signed answer. Each request to Google gives up
  after 10 seconds, because Authlib sets no limit of its own.
- A Google project for tests works with `localhost` only. The live website gets
  its own.

Sessions were built in issue #148, with these details:

- A session ends after a day without use, and after a week in any case. NIST asks
  for at most 30 days at its lowest level. This is stricter, because signing in
  again takes one click. Postgres decides, not the browser.
- The cookie has no date, so the browser usually forgets it when it is closed.
  Some browsers bring such cookies back, which is why Postgres decides.
- The code has 256 random bits and a cookie of its own. Postgres keeps only its
  SHA-256 fingerprint. The cookie is also signed, so made-up codes never reach
  the database and cannot keep a free one awake.
- The code is replaced once an hour. The present one goes on working until the
  browser uses the new one, so an answer that gets lost signs nobody out. After
  that the old one works for one more minute, for requests already on their way.
- Signing in ends the session that the browser had before, so a planted or copied
  code is worth nothing.
- Signing out deletes the session. If the database does not answer, the page says
  that the person is still signed in. It does not sign them out of Google.
- The operator can block an account with a command. It ends every session at once,
  keeps the person out and deletes nothing.
- When a session ends by itself, the page does not say whether time ran out or the
  account was blocked. Signing in again does.

## Consequences

- There are no passwords to leak.
- Signing out, removing someone and deleting an account take effect at the next
  request.
- For an address that is not at Gmail, Google says that its owner proved it once,
  not that they still own it. An old owner could use an invitation sent to it.
- Every signed-in request needs the database to look the session up.
- Someone who loses their Google account loses their PennyTrack account.
- The content security policy allows forms to be sent only to PennyTrack, which
  may stop the redirect to Google. Safari and Chrome are both tested.
