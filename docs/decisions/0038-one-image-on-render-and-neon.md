# 0038: One container image, on Render and Neon

## Status

Accepted (2026-12-29)

Related: ADR 0019 (Waitress), ADR 0033 (two editions), ADR 0034 (Postgres),
requirements-v4 NFR-33 to NFR-35, NFR-38, NFR-39, issue #123.

## Context

The hosted edition must cost nothing, with no payment card on any account, and
reaching a limit must pause it rather than lead to a bill. It should also run
the same way on the owner's Mac, in the tests and online.

The providers' own pages said this on 2026-12-29:

- Render's free web service has a tenth of a processor and 512 MB of memory,
  sleeps after 15 minutes without visitors, and takes about a minute to wake.
  It accepts only `linux/amd64` images. Render advises against using it for
  production.
- Neon's free plan has 1 GB of storage per project, and 100 compute hours and
  5 GB of traffic a month. It sleeps after 5 minutes. It can go back about 6
  hours and makes no scheduled backups.

The owner's Mac has an ARM processor, so it has to emulate that image.

## Options considered

- A. **Render and Neon free plans.**
- B. **Google Cloud Run.** It needs a payment card.
- C. **Render with its own free Postgres.** It expires 30 days after it is
  made.

## Decision

Option A, both in Singapore.

- One `linux/amd64` image, named by its digest, is used locally, in the load
  test and on Render. It has Python 3.13 and Waitress, and does not run as
  root.
- The image holds no secrets. They come from the host's settings, and the
  website refuses to start without them.
- Nothing deploys by itself. Publishing an image and deploying it are separate
  steps that the owner starts.
- Render's health check does not use the database, so it cannot keep Neon
  awake. A second check does.
- The owner makes encrypted backups on their Mac, outside the repository.
- It is described as free hosting that sleeps when idle, not as serverless.

## Consequences

- The first visitor after a quiet time waits. The wait is measured, and how to
  handle it is decided then.
- Load-test results come from an emulated image on a Mac and are labelled that
  way.
- Changes made since the last backup can be lost, so the service is a beta and
  tells its members to keep their own export.
- The limits can change. They are checked again before any account is made.
