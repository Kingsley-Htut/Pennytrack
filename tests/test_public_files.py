"""The files a visitor to the public repository reads say what is true.

PennyTrack 3.1 is downloaded by people who never open Terminal (FR-40 to
FR-46). These tests pin the public files to the decisions behind them: the
MIT licence (ADR 0030), contributions and support (ADR 0031) and the release
download (ADR 0032). The messages macOS shows on the first open are written
from what it showed on 22 December 2026, so the user guide and the download
checklist in docs/testing.md must quote them the same way.
"""

import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/Kingsley-Htut/Pennytrack"
TEMPLATES = ROOT / ".github" / "ISSUE_TEMPLATE"

# The messages macOS 26.3.1 showed the first time the download was opened.
FIRST_OPEN_MESSAGES = (
    "“PennyTrack.app” Not Opened",
    "“PennyTrack.app” was blocked to protect your Mac.",
    "Open Anyway",
    "Move to Bin",
    "Use Password…",
)
FIRST_OPEN_PICTURES = (
    "first-open-not-opened.png",
    "first-open-privacy-security.png",
    "first-open-confirm.png",
    "first-open-approve.png",
)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Return ``text`` with every run of white space made one space."""
    return re.sub(r"\s+", " ", text)


def section(text: str, heading: str) -> str:
    """Return the part of a Markdown file under ``heading``, to the next one
    of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    start = lines.index(heading)
    end = len(lines)
    for number in range(start + 1, len(lines)):
        match = re.match(r"^(#+) ", lines[number])
        if match and len(match.group(1)) <= level:
            end = number
            break
    return "\n".join(lines[start + 1 : end])


# The licence (ADR 0030)


def test_the_licence_is_the_standard_mit_text_with_the_owner_s_name() -> None:
    text = read("LICENSE")
    assert text.startswith("MIT License\n\nCopyright (c) 2026 Kingsley Htut\n")
    assert "Permission is hereby granted, free of charge" in text
    assert 'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND' in text
    assert text.endswith("SOFTWARE.\n")


def test_the_readme_names_the_licence() -> None:
    licence = flat(section(read("README.md"), "## Licence"))
    assert "[MIT licence](LICENSE)" in licence
    assert "Kingsley Htut" in licence


# The README and the user guide (FR-40 to FR-46)


def test_the_readme_starts_with_the_download() -> None:
    headings = re.findall(r"^## (.+)$", read("README.md"), flags=re.MULTILINE)
    assert headings[0] == "Download"
    assert headings[-1] == "For developers"
    download = flat(section(read("README.md"), "## Download"))
    assert f"{REPO_URL}/releases/latest" in download
    assert "Apple silicon" in download


def test_the_user_guide_starts_with_getting_pennytrack() -> None:
    headings = re.findall(r"^## (.+)$", read("docs/user_guide.md"), re.MULTILINE)
    assert headings[:2] == ["Getting PennyTrack", "Everyday use"]
    getting = section(read("docs/user_guide.md"), "## Getting PennyTrack")
    for part in (
        "### What you need",
        "### Downloading",
        "### Opening it the first time",
        "### Checking the download",
        "### Updating to a new version",
        "### Removing PennyTrack",
    ):
        assert part in getting.splitlines()


def test_the_first_open_shows_every_picture_in_order() -> None:
    opening = section(read("docs/user_guide.md"), "### Opening it the first time")
    shown = re.findall(r"\(images/(first-open-[a-z-]+\.png)\)", opening)
    assert tuple(shown) == FIRST_OPEN_PICTURES


@pytest.mark.parametrize("name", FIRST_OPEN_PICTURES)
def test_each_first_open_picture_is_a_small_png(name: str) -> None:
    data = (ROOT / "docs" / "images" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert 300 <= width <= 1000
    assert 300 <= height <= 800
    assert len(data) < 400_000


@pytest.mark.parametrize("message", FIRST_OPEN_MESSAGES)
def test_the_guide_and_the_checklist_quote_macos_the_same_way(message: str) -> None:
    opening = flat(section(read("docs/user_guide.md"), "### Opening it the first time"))
    checklist = flat(read("docs/testing.md"))
    assert message in opening
    assert message in checklist


def test_the_guide_warns_that_return_would_move_the_app_to_the_bin() -> None:
    opening = flat(section(read("docs/user_guide.md"), "### Opening it the first time"))
    assert "the highlighted button is **Move to Bin**" in opening
    assert "pressing Return would move PennyTrack to the Bin" in opening


def test_the_checksum_command_matches_the_release_file_names() -> None:
    checking = section(read("docs/user_guide.md"), "### Checking the download")
    assert "shasum -a 256 -c PennyTrack-*-macOS-arm64.zip.sha256" in checking
    script = read("scripts/package_release.zsh")
    assert "-macOS-arm64.zip" in script
    assert ".sha256" in script


def test_removing_pennytrack_names_every_place_it_keeps_something() -> None:
    removing = flat(section(read("docs/user_guide.md"), "### Removing PennyTrack"))
    assert "~/.pennytrack" in removing
    assert "~/Library/Logs/PennyTrack" in removing
    assert "defaults delete io.github.kingsley-htut.pennytrack" in removing
    # Found in ~/Library on the owner's Mac in Step 9.
    assert "`~/Library/Caches` and to `~/Library/WebKit`" in removing
    assert "`io.github.kingsley-htut.pennytrack`" in removing


def test_the_newer_version_message_points_to_updating() -> None:
    messages = section(read("docs/user_guide.md"), "### Messages and what to do")
    newer = next(line for line in messages.splitlines() if "newer version" in line)
    assert "(#updating-to-a-new-version)" in newer
    assert "installing.md" not in newer


@pytest.mark.parametrize(
    "relative",
    ["docs/user_guide.md", "CONTRIBUTING.md", ".github/ISSUE_TEMPLATE/bug_report.yml"],
)
def test_sharing_the_log_warns_about_the_account_name(relative: str) -> None:
    text = flat(read(relative))
    assert "Mac account name" in text
    assert "safe to share" not in text


def test_the_bundle_identifier_in_the_guide_is_the_app_s() -> None:
    text = read("pyproject.toml")
    assert 'bundle = "io.github.kingsley-htut"' in text
    assert "[tool.briefcase.app.pennytrack]" in text


@pytest.mark.parametrize(
    "relative", ["README.md", "docs/user_guide.md", "docs/known_limitations.md"]
)
def test_public_pages_say_the_app_is_not_notarised(relative: str) -> None:
    assert "not notarised" in flat(read(relative)).lower()


@pytest.mark.parametrize(
    "relative",
    ["README.md", "docs/user_guide.md", "SECURITY.md", "CONTRIBUTING.md"],
)
def test_public_pages_promise_no_accounts_sync_or_encryption(relative: str) -> None:
    text = flat(read(relative)).lower()
    for promise in (
        "your data is encrypted",
        "is encrypted",
        "sign in to",
        "create an account",
        "syncs your",
        "cloud backup",
        "updates itself automatically",
        "is notarised",
    ):
        assert promise not in text


# Contributions, support and security (ADR 0031)


def test_contributing_sets_expectations_and_points_to_the_forms() -> None:
    text = flat(read("CONTRIBUTING.md"))
    assert "no promise of a reply time" in text
    assert "ADR 0031" in text
    assert f"{REPO_URL}/issues/new/choose" in text
    assert "[MIT licence](LICENSE)" in text
    assert "[SECURITY.md](SECURITY.md)" in text
    headings = re.findall(r"^## (.+)$", read("CONTRIBUTING.md"), re.MULTILINE)
    assert len(headings) == len(set(headings))
    assert "Fork the repository" in text
    assert "3.0 Mac app" not in text


def test_security_problems_are_reported_privately() -> None:
    text = flat(read("SECURITY.md"))
    reporting = flat(section(read("SECURITY.md"), "## Reporting a vulnerability"))
    assert f"{REPO_URL}/security/advisories/new" in reporting
    assert "public issue" in reporting
    versions = flat(section(read("SECURITY.md"), "## Supported versions"))
    assert f"{REPO_URL}/releases" in versions
    assert "## The download" in read("SECURITY.md")
    assert "not notarised" in text


def test_only_the_two_issue_forms_and_their_settings_exist() -> None:
    names = sorted(path.name for path in TEMPLATES.iterdir())
    assert names == ["bug_report.yml", "config.yml", "idea.yml"]


def test_blank_issues_are_off_and_security_has_its_own_link() -> None:
    text = (TEMPLATES / "config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false\n" in text
    assert f"url: {REPO_URL}/security/advisories/new\n" in text
    assert f"url: {REPO_URL}/blob/main/docs/user_guide.md\n" in text


@pytest.mark.parametrize(
    ("name", "label"), [("bug_report.yml", "bug"), ("idea.yml", "enhancement")]
)
def test_each_issue_form_has_its_label_and_a_privacy_warning(
    name: str, label: str
) -> None:
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    assert text.startswith("name: ")
    assert f'labels: ["{label}"]\n' in text
    assert "\nbody:\n" in text
    assert "\t" not in text


def test_the_bug_report_asks_for_versions_and_warns_about_data() -> None:
    text = flat((TEMPLATES / "bug_report.yml").read_text(encoding="utf-8"))
    assert "never include your own expenses" in text
    assert "PennyTrack > About PennyTrack" in text
    assert "Help > Show Log File in Finder" in text
    assert "label: macOS version" in text


def test_the_changelog_lists_the_download_before_it_is_released() -> None:
    unreleased = section(read("CHANGELOG.md"), "## [Unreleased]")
    assert "### Added" in unreleased
    assert "ADR 0032" in unreleased
    assert "ADR 0030" in unreleased
