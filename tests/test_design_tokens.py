"""Checks on the design tokens, stylesheets and templates (docs/ui-design.md).

The contrast table in ui-design section 5.2 is recomputed here from the real
tokens.css, in both themes, so the stylesheet cannot drift below WCAG AA.
"""

import re
from pathlib import Path

import pytest

import pennytrack

PACKAGE = Path(pennytrack.__file__).parent
CSS = PACKAGE / "static" / "css"
TEMPLATES = PACKAGE / "templates"
DARK_START = "@media (prefers-color-scheme: dark)"
COLOUR_TOKEN = re.compile(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;")

TEXT = 4.5
NON_TEXT = 3.0
CONTRAST_PAIRS = [
    ("color-text", "color-bg", TEXT),
    ("color-text", "color-surface", TEXT),
    ("color-text-muted", "color-surface", TEXT),
    ("color-text-muted", "color-bg", TEXT),
    ("color-link", "color-surface", TEXT),
    ("color-link", "color-bg", TEXT),
    ("color-link-hover", "color-surface", TEXT),
    ("color-link-hover", "color-bg", TEXT),
    ("color-on-accent", "color-accent", TEXT),
    ("color-on-accent", "color-accent-hover", TEXT),
    ("color-on-accent", "color-accent-active", TEXT),
    ("color-accent", "color-accent-tint", TEXT),
    ("color-on-bad", "color-bad", TEXT),
    ("color-on-bad", "color-bad-hover", TEXT),
    ("color-on-bad", "color-bad-active", TEXT),
    ("color-ok", "color-ok-bg", TEXT),
    ("color-warn", "color-warn-bg", TEXT),
    ("color-bad", "color-bad-bg", TEXT),
    ("color-ok", "color-surface", TEXT),
    ("color-warn", "color-surface", TEXT),
    ("color-bad", "color-surface", TEXT),
    ("color-accent", "color-surface", NON_TEXT),
    ("color-border-ui", "color-bg", NON_TEXT),
    ("color-border-ui", "color-surface", NON_TEXT),
    ("color-focus", "color-bg", NON_TEXT),
    ("color-focus", "color-surface", NON_TEXT),
    *[(f"chart-{n}", "color-surface", NON_TEXT) for n in range(1, 7)],
]


def colour_tokens(text: str) -> dict[str, str]:
    """Return the colour tokens defined in a piece of CSS, by name."""
    return {name: value.lower() for name, value in COLOUR_TOKEN.findall(text)}


def themes() -> dict[str, dict[str, str]]:
    """Return the light and dark colour tokens from tokens.css."""
    text = (CSS / "tokens.css").read_text(encoding="utf-8")
    light_part, dark_part = text.split(DARK_START)
    light = colour_tokens(light_part)
    return {"light": light, "dark": {**light, **colour_tokens(dark_part)}}


def channel(value: int) -> float:
    """Linearise one sRGB channel (WCAG 2.2 relative luminance)."""
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    """Return the WCAG relative luminance of a #rrggbb colour."""
    red, green, blue = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast(first: str, second: str) -> float:
    """Return the WCAG contrast ratio between two colours."""
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_contrast_formula_matches_known_values() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


def test_dark_theme_redefines_every_light_colour() -> None:
    text = (CSS / "tokens.css").read_text(encoding="utf-8")
    light_part, dark_part = text.split(DARK_START)
    assert set(colour_tokens(dark_part)) == set(colour_tokens(light_part))


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize(("foreground", "background", "minimum"), CONTRAST_PAIRS)
def test_colour_pairs_meet_wcag_aa(
    theme: str, foreground: str, background: str, minimum: float
) -> None:
    colours = themes()[theme]
    ratio = contrast(colours[foreground], colours[background])
    assert ratio >= minimum, f"{foreground} on {background}: {ratio:.2f}"


@pytest.mark.parametrize("name", ["base.css", "components.css"])
def test_stylesheets_use_tokens_for_every_colour(name: str) -> None:
    text = (CSS / name).read_text(encoding="utf-8")
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", text) == []
    assert re.findall(r"\b(?:rgb|rgba|hsl|hsla)\(", text) == []


def asset_files() -> list[Path]:
    """Return every template, stylesheet and script shipped with the package.

    Images such as favicon.ico are left out: they are binary, not text, and
    cannot load anything.
    """
    files = sorted(TEMPLATES.rglob("*.html"))
    for pattern in ("*.css", "*.js"):
        files += sorted((PACKAGE / "static").rglob(pattern))
    return files


def relative(path: Path) -> str:
    """Name a packaged file by its path inside the package, for test IDs."""
    return path.relative_to(PACKAGE).as_posix()


@pytest.mark.parametrize("path", asset_files(), ids=relative)
def test_assets_load_nothing_from_other_sites(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "http://" not in text
    assert "https://" not in text
    assert "//cdn" not in text


@pytest.mark.parametrize("path", sorted(TEMPLATES.rglob("*.html")), ids=relative)
def test_templates_have_no_inline_styles_or_scripts(path: Path) -> None:
    # The strict Content-Security-Policy planned for Step 28 depends on this.
    text = path.read_text(encoding="utf-8")
    assert "style=" not in text
    assert "<style" not in text
    for tag in re.findall(r"<script[^>]*>", text):
        assert "src=" in tag
