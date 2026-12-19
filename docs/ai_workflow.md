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

For 1.0, a project brief (a PDF) was the plan. For 2.0, a prompt file lists
31 numbered steps with the scope, architecture, quality gates and rules for
the assistant. Either way it is the intended plan only. The repository is
the source of truth for what is actually implemented. A status file, updated
after each merged issue, records where the work stands, so a new session can
pick it up.

## Session routine

At the start of a session the assistant must:

1. Read the brief.
2. Inspect the real repository state, not assume it.
3. Summarise the current milestone, completed work, outstanding work and any
   differences between the plan and the code.
4. Propose the single most useful next task.
5. Write no code until the task and its acceptance criteria are clear.

To give the assistant the real state, a read-only inspect script (zsh, on
macOS) writes a report and a code snapshot to the Desktop. The report holds
the git state, the tool versions, the output of `pytest`, `ruff check` and
`ruff format --check`, the issue text and the SHA-256 of every tracked file.
The snapshot is `git archive` of the current commit. The assistant checks
every file of the snapshot against the report before relying on it. Neither
file is committed. During 1.0, a PowerShell script made a similar snapshot.

## How a change reaches the repository

Each step is one commit and one push, on a branch per issue.

1. **Block 1** is a downloaded zsh script. The developer compares its SHA-256
   with the one the assistant gave, then runs it. It checks the branch, a
   clean working tree, the expected commit and that the branch matches
   GitHub. It writes every file at once or none of them, checking the SHA-256
   of each file before and after, then runs `ruff format`, `ruff check`,
   `ruff format --check`, `pytest`, `git status` and `git diff --stat`.
   Nothing is committed.
2. **Block 2** runs only after Block 1's output has been checked. It commits
   only the named files and pushes.
3. When an issue is finished, a pull request is opened with `gh`, CI is
   watched until both jobs pass, and the pull request is squash-merged.

Before sending Block 1, the assistant runs the full test suite on Python
3.11, 3.12 and 3.13 with the same package versions, checks that new tests
fail without the change, and rehearses both blocks against a stand-in
repository and a local copy of GitHub, so a second run is shown to stop
safely.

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
