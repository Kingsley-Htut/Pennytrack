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

How long a session lasts is decided in the step that builds it.

## Consequences

- There are no passwords to leak.
- Signing out, removing someone and deleting an account take effect at the next
  request.
- Every signed-in request needs the database to look the session up.
- Someone who loses their Google account loses their PennyTrack account.
- The content security policy allows forms to be sent only to PennyTrack, which
  may stop the redirect to Google. Safari and Chrome are both tested.
