"""Links and images in the Markdown documentation lead somewhere real.

Docs must never describe things that are not there. A link to a renamed file,
a screenshot that was never committed or a heading that changed would break
silently on GitHub, so every relative link and image in the repository's
Markdown files is checked: the file must exist, and a ``#part`` must match a
heading of that file the way GitHub writes heading anchors.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# The Markdown files that are part of the project's documentation.
DOC_GLOBS = ("*.md", "docs/**/*.md", "examples/**/*.md", ".github/**/*.md")
# [text](target) and ![alt](target); the text may run over several lines.
LINK = re.compile(r"!?\[[^\]]*\]\(([^()\s]+)\)")
HEADING = re.compile(r"^#{1,6} +(.+?) *#*$")
FENCE = re.compile(r"^ *(```|~~~)")
OUTSIDE = ("http://", "https://", "mailto:")


def doc_files() -> list[Path]:
    """Return every documentation file, in a fixed order."""
    found = {path for pattern in DOC_GLOBS for path in ROOT.glob(pattern)}
    return sorted(found)


def without_code(text: str) -> str:
    """Return ``text`` with fenced code blocks and inline code blanked out.

    Code shows commands and examples, not links to follow.
    """
    kept = []
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            kept.append("")
            continue
        kept.append("" if in_fence else re.sub(r"`[^`]*`", "``", line))
    return "\n".join(kept)


def slug(heading: str) -> str:
    """Return the anchor GitHub gives a heading (without the duplicate suffix)."""
    text = heading.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    """Return every heading anchor of a Markdown file, as GitHub makes them."""
    seen: dict[str, int] = {}
    result = set()
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        match = None if in_fence else HEADING.match(line)
        if match is None:
            continue
        base = slug(match.group(1))
        count = seen.get(base, 0)
        seen[base] = count + 1
        result.add(base if count == 0 else f"{base}-{count}")
    return result


def links(path: Path) -> list[str]:
    """Return the relative link targets in a Markdown file, in order."""
    text = without_code(path.read_text(encoding="utf-8"))
    return [target for target in LINK.findall(text) if not target.startswith(OUTSIDE)]


def broken(path: Path) -> list[str]:
    """Return the links in ``path`` that lead nowhere, each with the reason."""
    problems = []
    for target in links(path):
        file_part, _, anchor = target.partition("#")
        linked = path if not file_part else (path.parent / file_part).resolve()
        if not linked.exists():
            problems.append(f"{target}: no such file")
        elif anchor and linked.suffix == ".md" and anchor not in anchors(linked):
            problems.append(f"{target}: no heading #{anchor}")
    return problems


@pytest.mark.parametrize(
    "path", doc_files(), ids=lambda path: path.relative_to(ROOT).as_posix()
)
def test_every_relative_link_and_image_exists(path: Path) -> None:
    assert broken(path) == []


def test_the_docs_are_found() -> None:
    names = {path.relative_to(ROOT).as_posix() for path in doc_files()}
    assert {"README.md", "docs/user_guide.md", "docs/installing.md"} <= names


def test_the_readme_shows_the_app_window() -> None:
    images = [target for target in links(ROOT / "README.md") if ".png" in target]
    assert images[0] == "docs/images/app-dashboard.png"


def test_slug_follows_github() -> None:
    assert slug("Moving from PennyTrack 1.0") == "moving-from-pennytrack-10"
    assert slug("Browser mode: `pennytrack serve`") == "browser-mode-pennytrack-serve"
    assert slug("Web app (`web/`)") == "web-app-web"


def test_a_broken_link_and_a_missing_heading_are_found(tmp_path: Path) -> None:
    (tmp_path / "other.md").write_text("# Other\n\n## A part\n", encoding="utf-8")
    page = tmp_path / "page.md"
    page.write_text(
        "# Page\n\n[ok](other.md#a-part) [gone](missing.md) "
        "[no part](other.md#nothing) ![picture](images/none.png)\n"
        "[here](#page) [outside](https://example.com)\n"
        "```text\n[in code](nowhere.md)\n```\n"
        "`[inline](nowhere.md)`\n",
        encoding="utf-8",
    )
    assert broken(page) == [
        "missing.md: no such file",
        "other.md#nothing: no heading #nothing",
        "images/none.png: no such file",
    ]


def test_repeated_headings_get_numbered_anchors(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text("# Notes\n\n## Notes\n\n## Notes\n", encoding="utf-8")
    assert anchors(page) == {"notes", "notes-1", "notes-2"}
