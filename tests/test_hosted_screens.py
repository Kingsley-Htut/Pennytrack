"""The styles, templates and pictures of the screens for visitors (ui-design 14)."""

import hashlib
import re
from pathlib import Path

import pytest
from test_design_tokens import contrast, themes

import pennytrack_hosted

PACKAGE = Path(pennytrack_hosted.__file__).parent
TEMPLATES = sorted((PACKAGE / "templates").rglob("*.html"))
CSS = (PACKAGE / "static" / "hosted.css").read_text(encoding="utf-8")
IMAGES = PACKAGE / "static" / "images"
HERO = dict(re.findall(r"--(hero-[a-z-]+): (#[0-9a-f]{6});", CSS))
# Google's own file, light and square, three times its size. It must stay as it is.
GOOGLE_BUTTON = "8a053b4c34e0dcb58079b84e08414a8b2de78b6b8c2f54d61aed64a89ab7aa7b"


@pytest.mark.parametrize("name", ["hero-text", "hero-text-soft", "hero-focus"])
def test_the_opening_section_is_easy_to_read(name: str) -> None:
    assert contrast(HERO[name], HERO["hero-bg"]) >= 7
    # It looks the same in both modes, so its colours are never set again.
    assert CSS.count(f"--{name}:") == 1


def test_the_opening_section_is_the_accent_s_darkest_shade() -> None:
    assert HERO["hero-bg"] == themes()["light"]["color-accent-active"]


def test_every_other_colour_is_a_token() -> None:
    rules = CSS.split("}", 1)[1]
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", rules) == []
    assert re.findall(r"\b(?:rgb|hsl)a?\(", rules) == []


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda path: path.name)
def test_templates_fit_the_security_policy(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for forbidden in ("style=", "<style", "http://", "https://", "|safe"):
        assert forbidden not in text
    # A script comes from a file of the website, never from the page itself.
    file = r"\{\{ url_for\('(?:sign_in\.)?static', filename='[\w/-]+\.js'\) \}\}"
    allowed = re.findall(rf'<script src="{file}" defer></script>', text)
    assert text.count("<script") == len(allowed)


def test_every_picture_is_described_and_small() -> None:
    text = "".join(path.read_text(encoding="utf-8") for path in TEMPLATES)
    pictures = re.findall(r"<img [^>]+>", text)
    assert len(pictures) == 4
    for picture in pictures:
        assert re.search(r'alt="[^"]{10,}"', picture)
        assert 'width="' in picture and 'height="' in picture
    named = set(re.findall(r"images/([\w-]+\.png)", text))
    assert {path.name for path in IMAGES.iterdir()} == named
    assert sum(path.stat().st_size for path in IMAGES.iterdir()) < 150_000


def test_google_s_button_is_google_s_own_file() -> None:
    found = hashlib.sha256((IMAGES / "google-sign-in.png").read_bytes()).hexdigest()
    assert found == GOOGLE_BUTTON
