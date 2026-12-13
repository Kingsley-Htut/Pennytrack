# AI-assisted workflow

PennyTrack is built with an AI assistant acting as a mentor, pair programmer and
reviewer. It is not used as an unchecked code generator. This document records
the process so that anyone reading the history can see how the work was done.

## Roles

- **The developer** decides scope, runs every command, reviews every diff,
  writes the commit messages and merges the pull requests.
- **The assistant** explains design choices and Python concepts, proposes small
  plans, drafts code and tests, and reviews diffs.

## The governing brief

A project brief (a PDF) is the plan: scope, architecture, roadmap, quality
gates and rules for the assistant. It is the intended plan only. The repository
is the source of truth for what is actually implemented.

## Session routine

At the start of a session the assistant must:

1. Read the brief.
2. Inspect the real repository state, not assume it.
3. Summarise the current milestone, completed work, outstanding work and any
   differences between the plan and the code.
4. Propose the single most useful next task.
5. Write no code until the task and its acceptance criteria are clear.

To give the assistant the real state, a PowerShell snapshot script writes a text
file containing the git branches and history, the tracked file list, the source
code, the test names, and the actual output of `ruff` and `pytest`. The snapshot
excludes `.git`, virtual environments and caches, and is never committed.

## Prompt pattern

Every task follows: context, a precise task, constraints, acceptance criteria,
tests and verification. Each feature moves through the same rhythm:

```text
PLAN -> INSPECT REPOSITORY -> IMPLEMENT ONE TASK -> ADD TESTS -> RUN CHECKS
     -> REVIEW DIFF -> UPDATE DOCS -> COMMIT / PUSH -> MERGE
```

## Rules for the assistant

- Do one agreed task at a time; never rewrite the whole application at once.
- State which files will change and why before a non-trivial change.
- Follow the existing architecture and conventions; do not invent files,
  functions, dependencies or results.
- Include tests for new behaviour, failure paths and edge cases.
- Never claim a command or test passed unless it was actually run. Otherwise,
  give the exact command and say it is unverified.
- Write documentation only from behaviour that exists and has been checked.
- Never ask for, store or use real personal financial data.

## Human review and verification

Before anything is merged the developer:

- reads the whole diff, including tests and docs;
- runs `pytest`, `ruff check .` and `ruff format --check .` locally;
- confirms that GitHub Actions is green on the pull request;
- checks that no real data, secrets, caches or exports are included.

Review and debugging prompts used with the assistant ask for findings ordered
by severity with file and line references, the likely root cause with the
smallest safe fix, and regression tests, and say not to make unrelated changes.

<!-- TODO(author): add two or three real examples of prompts you used, or of a
place where you corrected the assistant's output, then delete this comment. -->
