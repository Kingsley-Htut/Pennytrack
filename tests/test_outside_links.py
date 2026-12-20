"""Links to other websites open in the default browser, not in the app (FR-30).

The app's window (pywebview 6.2.1) hands a link to the default browser only
when it has ``target="_blank"``; any other link would load the website inside
PennyTrack's window. So every link to another website in the templates must
have ``target="_blank"``, with ``rel="noopener noreferrer"`` so the website
gets no handle on PennyTrack's page and is not told where the click came from.
Links within PennyTrack ("/expenses", "#main") are not affected.
"""

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "pennytrack" / "templates"

_LINK = re.compile(r"<a\b[^>]*>", re.IGNORECASE)
_OUTSIDE = re.compile(r"""\bhref\s*=\s*["']?\s*(?:https?:)?//""", re.IGNORECASE)
_NEW_WINDOW = re.compile(r"""\btarget\s*=\s*["']_blank["']""", re.IGNORECASE)
_NO_HANDLE = re.compile(r"""\brel\s*=\s*["']noopener noreferrer["']""", re.IGNORECASE)


def links_that_stay_in_the_window(html: str) -> list[str]:
    """Return the links to other websites in ``html`` that lack the rule."""
    return [
        tag
        for tag in _LINK.findall(html)
        if _OUTSIDE.search(tag)
        and not (_NEW_WINDOW.search(tag) and _NO_HANDLE.search(tag))
    ]


def templates() -> list[Path]:
    found = sorted(TEMPLATES.rglob("*.html"))
    assert found, "no templates found"
    return found


@pytest.mark.parametrize("template", templates(), ids=lambda path: path.name)
def test_every_outside_link_opens_in_the_browser(template: Path) -> None:
    html = template.read_text(encoding="utf-8")
    assert links_that_stay_in_the_window(html) == []


@pytest.mark.parametrize(
    "tag",
    [
        '<a href="https://github.com/">GitHub</a>',
        '<a href="http://example.com/">Example</a>',
        "<a href='//example.com/'>Example</a>",
        '<a class="link" href="https://example.com/" target="_blank">No rel</a>',
        '<a href="https://example.com/" rel="noopener noreferrer">No target</a>',
        '<A HREF="HTTPS://EXAMPLE.COM/">Shouting</A>',
    ],
)
def test_the_check_finds_outside_links_without_the_rule(tag: str) -> None:
    assert links_that_stay_in_the_window(tag) == [tag.split(">", 1)[0] + ">"]


@pytest.mark.parametrize(
    "tag",
    [
        '<a href="https://example.com/" target="_blank" '
        'rel="noopener noreferrer">Example</a>',
        "<a href='https://example.com/' rel='noopener noreferrer' "
        "target='_blank'>Example</a>",
        '<a href="/expenses">Expenses</a>',
        "<a href=\"{{ url_for('pages.dashboard') }}\">Dashboard</a>",
        '<a href="#main">Skip to the content</a>',
        '<a href="mailto:someone@example.com">Mail</a>',
    ],
)
def test_the_check_accepts_links_that_follow_the_rule_or_stay_in_pennytrack(
    tag: str,
) -> None:
    assert links_that_stay_in_the_window(tag) == []
