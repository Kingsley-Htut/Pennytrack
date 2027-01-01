# 0050: The image is public in GitHub's registry

## Status

Accepted (2027-01-02)

Related: ADR 0037 (migrations stay out of the image), ADR 0038 (one image, on Render and
Neon), requirements-v4 NFR-33.

## Context

The load test and the host must run exactly the same image. So it has to be somewhere
that both can download it from, under a name that cannot come to mean another image.
Building it twice would give two images.

## Options considered

Where:

- A. **GitHub's registry, public.** No new account, no cost for public images, and no
  password at the host. An image that was made public cannot be made private again.
- B. GitHub's registry, private. The host and the owner's Mac each need a token.
- C. Docker Hub. Another account, and a limit on downloads.

Who builds it:

- D. **GitHub, when the owner starts it.** Built from `main`, and no password on the Mac.
- E. The owner's Mac. It needs a token that may write, and emulates the build.

## Decision

Options A and D.

- `scripts/publish_image.zsh` asks first, and then starts
  `.github/workflows/publish-image.yml`. Nothing else starts it. Merging never does.
- It accepts only the newest commit of `main`, after every required check has passed.
- The image is checked before it is published, as in every pull request.
- Each commit is published once, with the commit as its tag. There is no `latest`.
- The load test and the host name it by its digest, which is made from its contents. A
  tag could be moved, a digest cannot.
- `scripts/check_published_image.zsh` downloads it without signing in and checks it again.
- Only this workflow's job may write, and only to the registry, with GitHub's own token
  that ends with the job.
- The migration tool's image is not published. The owner runs that tool on the Mac.

## Consequences

- Everybody can read the image. It holds the public code, its packages and Python, and no
  secrets (ADR 0038). Every package in it brings its own licence.
- Changing anything in it, such as a fix after the security review, needs a new image, and
  the host needs to be told its digest.
- An old image stays available. Deleting one that somebody uses would break their copy.
- GitHub could start to charge for its registry. It promises notice first.
