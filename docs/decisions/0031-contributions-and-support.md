# 0031: Issues and pull requests are welcome, with no promised reply time

## Status

Accepted (2026-12-22)

Related: requirements-v3.1 FR-45 and FR-46, ADR 0030 (MIT licence),
issue #107.

## Context

When the repository becomes public (3.1), people can open issues and pull
requests. PennyTrack is a one-person learning project: the owner decides
what goes in, and answers when there is time.

People who report a problem need to know what to include and what never to
include. Logs never contain expense data (NFR-21), but an expense list,
screenshot or database could.

## Options considered

- A. **Issues welcome, pull requests not accepted.** People report problems
  and ideas; only the owner changes the code.
- B. **Issues and pull requests welcome.** People open an issue first; the
  owner may decline any pull request.
- C. **Read-only project.** Issues turned off and no support.

For security problems:

- D. **Private vulnerability reporting** on GitHub: a report is seen only by
  the owner until it is fixed.
- E. **A public issue.** Anyone could read the problem before it is fixed.

## Decision

Options B and D.

- Issues and pull requests are welcome. A pull request starts with an issue,
  and the owner may decline any pull request without giving a reason.
- No reply time is promised: the owner answers when they can.
- Issues use GitHub issue forms: a bug report that asks for the macOS
  version, the PennyTrack version and the log file and says never to include
  expense data, and an idea form. Blank issues are turned off.
- Security problems are reported through GitHub's private vulnerability
  reporting, turned on when the repository becomes public. SECURITY.md says
  how.
- Contributions are accepted under the MIT licence (ADR 0030).

## Consequences

- Step 8 rewrites `CONTRIBUTING.md`, replaces the Markdown bug report
  template in `.github/ISSUE_TEMPLATE/` with issue forms and a setting that
  turns off blank issues, and rewrites `SECURITY.md` for public reporting.
- Step 11 turns on private vulnerability reporting after the repository
  becomes public.
- Nobody can expect a quick answer or a merge; CONTRIBUTING.md says so
  plainly.
