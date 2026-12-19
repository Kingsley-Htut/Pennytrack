"""The package version, and the files that repeat it as text.

The version is set in one place, ``pennytrack.__version__``. The CHANGELOG,
SECURITY.md and the example output in the docs repeat it, so these checks
fail if a release changes the version and forgets one of them.
"""

import re
from pathlib import Path

import pytest

import pennytrack

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/Kingsley-Htut/Pennytrack"
VERSION = pennytrack.__version__


def read(relative_path: str) -> str:
    """Return the text of a file in the repository."""
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_package_exposes_version() -> None:
    assert isinstance(pennytrack.__version__, str)
    assert pennytrack.__version__


def test_version_is_a_three_part_release_number() -> None:
    parts = pennytrack.__version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)


def test_changelog_has_a_dated_entry_for_this_version() -> None:
    heading = rf"^## \[{re.escape(VERSION)}\] - \d{{4}}-\d{{2}}-\d{{2}}$"
    assert re.search(heading, read("CHANGELOG.md"), re.MULTILINE)


def test_changelog_lists_unreleased_then_this_version() -> None:
    headings = re.findall(r"^## \[([^\]]+)\]", read("CHANGELOG.md"), re.MULTILINE)
    assert headings[:2] == ["Unreleased", VERSION]


def test_changelog_unreleased_link_starts_at_this_version() -> None:
    link = f"[Unreleased]: {REPOSITORY}/compare/v{VERSION}...HEAD"
    assert link in read("CHANGELOG.md").splitlines()


def test_every_changelog_version_has_a_link() -> None:
    text = read("CHANGELOG.md")
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", text, re.MULTILINE)
    assert versions
    for version in versions:
        link = rf"^\[{re.escape(version)}\]: {re.escape(REPOSITORY)}/"
        assert re.search(link, text, re.MULTILINE), version


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("README.md", f"PennyTrack {VERSION} web app"),
        ("docs/user_guide.md", f"PennyTrack {VERSION} web app"),
        ("docs/api.md", f'"version": "{VERSION}"'),
        ("SECURITY.md", f"Only the latest release, {VERSION}, is supported."),
    ],
)
def test_files_show_this_version(path: str, expected: str) -> None:
    assert expected in read(path)
