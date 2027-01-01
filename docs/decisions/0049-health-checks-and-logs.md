# 0049: Two health checks, and logs that name nobody

## Status

Accepted (2027-01-01)

Related: ADR 0034 (Postgres sleeps), ADR 0038 (Render and Neon), ADR 0048 (the list of
deleted accounts), requirements-v4 NFR-35, NFR-37 and NFR-38.

## Context

Render asks every few seconds whether the website is well. If that used a database, it
would never sleep and use up its free hours. Still, the operator wants to know whether the
databases answer, also from a script, to measure how long they take to wake up. Until now
only a signed-in member could ask that.

The log said nothing when a database did not answer, and nothing about slow pages. It is
kept by the host for about a week, where others could read it.

## Options considered

Who may ask about the databases:

- A. **Whoever has a secret key.**
- B. Everybody. Anyone could then keep a database awake until its free hours are gone.
- C. Signed-in members only, as before. A script cannot sign in with Google.

What the log holds:

- D. Problems only.
- E. **Problems, and one line for each request.** It shows what is slow, for the load test
  and for waking up.

## Decision

Options A and E.

- `/health/live` says that the website runs, for everybody, and uses no database. Render
  and the container ask this one.
- `/health/database` asks both databases and says how long each took. Without the right
  key in the `Authorization` header it answers as an address that does not exist, before
  any database is asked. It changes nothing.
- It also finds a wrong address or password of the list of deleted accounts, which would
  otherwise show only when somebody deletes an account.
- The website refuses to start if the key is weak or the same as its secret key.
- `scripts/check_website.py` asks both. It sends the key only over HTTPS or to this
  computer, and never follows to another address with it.
- A request's line has the method, the page's pattern, the status and the time, such as
  `GET /expenses/<expense_id>/edit 200 84 ms`. Never the address that was asked for, a
  network address, an account or an email address.
- Shared files and `/health/live` have no line.
- A database problem is logged with its kind only, because Postgres quotes what somebody
  typed.
- Other packages keep only their name, the place and the kind of error.

## Consequences

- There is one more secret to set at the host.
- With only a kind and a place, some problems need the tests to be understood.
- Render's own logs are Render's. On the free plan it shows no list of requests, which
  step 35 checks.
- If the program itself fails while it starts, Python writes its usual full error. No
  visitor has sent anything by then.
