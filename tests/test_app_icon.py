"""Tests for the app icon: scripts/make_app_icon.py and the files it made.

The icon is drawn from a few numbers (docs/ui-design.md, 13.9), so these
check the drawing at points whose colour is known, the PNG files it writes,
the 1024 pixel master committed in packaging/icons, and the PennyTrack.icns
that iconutil made from the iconset on the owner's Mac (Step 18).
"""

import importlib.util
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make_app_icon.py"
ICONS = ROOT / "packaging" / "icons"
MASTER = ICONS / "PennyTrack.png"
ICNS = ICONS / "PennyTrack.icns"
TEAL = (0x0B, 0x6B, 0x6F, 255)
WHITE = (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)


@pytest.fixture(scope="module")
def icon() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_app_icon", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_png(data: bytes) -> tuple[int, int, bytes]:
    """Return width, height and the raw rows of an RGBA PNG this script wrote."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    position, width, height, compressed = 8, 0, 0, b""
    while position < len(data):
        (length,) = struct.unpack(">I", data[position : position + 4])
        kind = data[position + 4 : position + 8]
        body = data[position + 8 : position + 8 + length]
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            assert (depth, colour) == (8, 6), "8-bit RGBA"
        elif kind == b"IDAT":
            compressed += body
        position += 12 + length
    return width, height, zlib.decompress(compressed)


def pixel_of(rows: bytes, width: int, x: int, y: int) -> tuple[int, ...]:
    """Return the RGBA of a pixel from unfiltered rows (filter type 0)."""
    start = y * (width * 4 + 1)
    assert rows[start] == 0, "filter type 0"
    offset = start + 1 + x * 4
    return tuple(rows[offset : offset + 4])


# --- The drawing ---


@pytest.mark.parametrize(
    ("point", "colour"),
    [
        ((512, 512), WHITE),  # the middle of the coin
        ((512, 512 - 158), TEAL),  # on the ring
        ((512, 512 - 190), WHITE),  # between the ring and the coin's edge
        ((512, 512 - 260), TEAL),  # the tile around the coin
        ((150, 512), TEAL),  # near the tile's left edge
        ((20, 20), CLEAR),  # the margin outside the tile
        ((110, 110), CLEAR),  # outside the rounded corner
        ((1000, 512), CLEAR),  # the right margin
    ],
)
def test_the_drawing_at_known_points(
    icon: ModuleType, point: tuple[int, int], colour: tuple[int, ...]
) -> None:
    assert icon.pixel(*point, 1024) == colour


def test_edges_are_smoothed(icon: ModuleType) -> None:
    # Half a pixel either side of the tile's left edge at x = 100.
    alpha = icon.pixel(99, 512, 1024)[3], icon.pixel(100, 512, 1024)[3]
    assert alpha == (0, 255)
    corner = [icon.pixel(x, x, 1024)[3] for x in range(140, 160)]
    assert any(0 < value < 255 for value in corner)


def test_the_icon_is_symmetric(icon: ModuleType) -> None:
    for x, y in [(130, 300), (300, 130), (400, 420), (250, 700)]:
        mirrored = icon.pixel(1023 - x, y, 1024)
        assert icon.pixel(x, y, 1024) == mirrored


def test_white_on_the_accent_colour_is_readable() -> None:
    def luminance(rgb: tuple[int, int, int]) -> float:
        def channel(value: int) -> float:
            c = value / 255
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b = (channel(value) for value in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    ratio = (1.05) / (luminance(TEAL[:3]) + 0.05)
    assert ratio >= 4.5


@pytest.mark.parametrize("size", [16, 32, 64])
def test_a_png_has_the_size_and_pixels_asked_for(icon: ModuleType, size: int) -> None:
    width, height, rows = read_png(icon.png(size))
    assert (width, height) == (size, size)
    middle = size // 2
    assert pixel_of(rows, width, middle, middle) == icon.pixel(middle, middle, size)
    assert pixel_of(rows, width, 0, 0) == CLEAR


def test_the_iconset_has_every_name_and_size_iconutil_needs(
    icon: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn: list[int] = []

    def quick_png(size: int) -> bytes:
        drawn.append(size)
        return f"{size}".encode()

    # Drawing every size takes seconds; the names and sizes are what matter.
    monkeypatch.setattr(icon, "png", quick_png)
    written = icon.write_iconset(tmp_path / "PennyTrack.iconset")
    found = {path.name: int(path.read_bytes()) for path in written}
    assert found == {
        "icon_16x16.png": 16,
        "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32,
        "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128,
        "icon_128x128@2x.png": 256,
        "icon_256x256.png": 256,
        "icon_256x256@2x.png": 512,
        "icon_512x512.png": 512,
        "icon_512x512@2x.png": 1024,
    }
    # Each size is drawn once, even when two files share it.
    assert sorted(drawn) == [16, 32, 64, 128, 256, 512, 1024]


def test_the_script_needs_somewhere_to_write() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "give --iconset, --master or both" in result.stderr


# --- The committed files ---


def test_the_master_image_is_the_drawing(icon: ModuleType) -> None:
    width, height, rows = read_png(MASTER.read_bytes())
    assert (width, height) == (1024, 1024)
    # Every 37th pixel each way, which crosses every edge of the design.
    for y in range(0, 1024, 37):
        for x in range(0, 1024, 37):
            stored = pixel_of(rows, width, x, y)
            drawn = icon.pixel(x, y, 1024)
            # Within one step per channel: floating point can round a blended
            # edge pixel the other way on another computer.
            assert all(abs(a - b) <= 1 for a, b in zip(stored, drawn, strict=True)), (
                x,
                y,
            )


def icns_entries(data: bytes) -> dict[bytes, bytes]:
    """Return the entries of an .icns file by their four-letter type."""
    assert data[:4] == b"icns"
    (total,) = struct.unpack(">I", data[4:8])
    assert total == len(data)
    entries, position = {}, 8
    while position < total:
        kind = data[position : position + 4]
        (length,) = struct.unpack(">I", data[position + 4 : position + 8])
        assert length >= 8
        entries[kind] = data[position + 8 : position + length]
        position += length
    return entries


def test_the_icns_file_holds_the_large_images_as_pngs() -> None:
    entries = icns_entries(ICNS.read_bytes())
    # 128, 256, 512 and 1024 pixels, as iconutil stores them.
    widths = {}
    for kind in (b"ic07", b"ic08", b"ic09", b"ic10"):
        assert kind in entries, kind
        data = entries[kind]
        assert data[:8] == b"\x89PNG\r\n\x1a\n", kind
        widths[kind] = struct.unpack(">I", data[16:20])[0]
    assert widths == {b"ic07": 128, b"ic08": 256, b"ic09": 512, b"ic10": 1024}
