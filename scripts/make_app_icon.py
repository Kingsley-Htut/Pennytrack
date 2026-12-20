"""Draw PennyTrack's app icon, the Harbour coin (docs/ui-design.md, 13.9).

Writes the PNG images macOS needs for an ``.iconset`` folder, which
``iconutil -c icns`` (part of macOS) turns into ``PennyTrack.icns``, and the
1024 by 1024 master image. Only the standard library is used, and every pixel
is worked out from the same few numbers, so the icon is the same on every
computer and the tests can check it anywhere.

The design, on Apple's 1024 by 1024 grid: a rounded square tile in the accent
colour #0b6b6f, 824 by 824 with a 185 corner radius, 100 in from each edge;
a white coin 412 across in the middle; and a ring in the accent colour, 24
thick, 36 inside the coin's edge. Edges are smoothed by how much of each
pixel a shape covers.

    python scripts/make_app_icon.py --iconset /tmp/PennyTrack.iconset \\
        --master packaging/icons/PennyTrack.png
"""

import argparse
import math
import struct
import zlib
from pathlib import Path

GRID = 1024
CENTRE = GRID / 2
TILE_HALF = 412
TILE_RADIUS = 185
COIN_RADIUS = 206
RING_RADIUS = 158  # The middle of the ring: 206 - 36 - 24 / 2.
RING_HALF_WIDTH = 12
ACCENT = (0x0B, 0x6B, 0x6F)
WHITE = (0xFF, 0xFF, 0xFF)

# The file names iconutil expects, and their sizes in pixels.
ICONSET = {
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


def _coverage(distance: float, pixel: float) -> float:
    """How much of a pixel a shape covers, from the signed distance to its edge.

    ``distance`` is negative inside the shape, in grid units; ``pixel`` is the
    size of one pixel in grid units. Half a pixel either side of the edge is
    blended, which smooths the edge.
    """
    return min(1.0, max(0.0, 0.5 - distance / pixel))


def _tile_distance(x: float, y: float) -> float:
    """Signed distance from a point to the edge of the rounded square tile."""
    inner = TILE_HALF - TILE_RADIUS
    qx = abs(x - CENTRE) - inner
    qy = abs(y - CENTRE) - inner
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    return outside + min(max(qx, qy), 0.0) - TILE_RADIUS


def pixel(px: int, py: int, size: int) -> tuple[int, int, int, int]:
    """Return the RGBA colour of pixel (px, py) in an icon ``size`` pixels wide."""
    unit = GRID / size
    x = (px + 0.5) * unit
    y = (py + 0.5) * unit
    tile = _coverage(_tile_distance(x, y), unit)
    if tile == 0.0:
        return (0, 0, 0, 0)
    from_centre = math.hypot(x - CENTRE, y - CENTRE)
    coin = _coverage(from_centre - COIN_RADIUS, unit)
    ring = _coverage(abs(from_centre - RING_RADIUS) - RING_HALF_WIDTH, unit)
    # The coin covers the tile, and the ring covers the coin.
    white = coin * (1.0 - ring)
    rgb = tuple(
        round(accent * (1.0 - white) + bright * white)
        for accent, bright in zip(ACCENT, WHITE, strict=True)
    )
    return (*rgb, round(tile * 255))


def png(size: int) -> bytes:
    """Return the icon as an RGBA PNG file, ``size`` by ``size`` pixels."""
    rows = bytearray()
    for py in range(size):
        rows.append(0)  # PNG filter type 0: the row as it is.
        for px in range(size):
            rows.extend(pixel(px, py, size))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _chunk(b"IEND", b"")
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    """Return one PNG chunk: length, kind, data and checksum."""
    checksum = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)


def write_iconset(folder: Path) -> list[Path]:
    """Write every image of the iconset into ``folder``; return their paths."""
    folder.mkdir(parents=True, exist_ok=True)
    made: dict[int, bytes] = {}
    written = []
    for name, size in ICONSET.items():
        if size not in made:
            made[size] = png(size)
        path = folder / name
        path.write_bytes(made[size])
        written.append(path)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw PennyTrack's app icon.")
    parser.add_argument("--iconset", type=Path, help="folder for the .iconset images")
    parser.add_argument("--master", type=Path, help="file for the 1024 pixel image")
    args = parser.parse_args()
    if args.iconset is None and args.master is None:
        parser.error("give --iconset, --master or both")
    if args.iconset is not None:
        for path in write_iconset(args.iconset):
            print(f"Wrote {path}")
    if args.master is not None:
        args.master.parent.mkdir(parents=True, exist_ok=True)
        args.master.write_bytes(png(GRID))
        print(f"Wrote {args.master}")


if __name__ == "__main__":
    main()
