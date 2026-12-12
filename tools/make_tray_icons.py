#!/usr/bin/env python3
"""Generate the Tauri tray/app icons without third-party dependencies."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / "apps" / "windows" / "src-tauri" / "icons"


def png(width: int, height: int, pixels: bytes) -> bytes:
    raw = b"".join(
        b"\x00" + pixels[y * width * 4 : (y + 1) * width * 4] for y in range(height)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def draw(size: int) -> bytes:
    scale = size / 64.0
    out = bytearray(size * size * 4)
    cx, cy, radius = 32 * scale, 34 * scale, 24 * scale

    def put(x: int, y: int, color: tuple[int, int, int, int]) -> None:
        if 0 <= x < size and 0 <= y < size:
            index = (y * size + x) * 4
            out[index : index + 4] = bytes(color)

    for y in range(size):
        for x in range(size):
            distance = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if distance <= radius:
                edge = distance >= radius - max(1.0, 2.0 * scale)
                color = (20, 20, 20, 255) if edge else (255, 212, 59, 255)
                if not edge:
                    # angry brows
                    brow = ((x - 18 * scale) + (y - 27 * scale) * 1.2) ** 2 < (3 * scale) ** 2 or (
                        (x - 46 * scale) + (y - 27 * scale) * 1.2
                    ) ** 2 < (3 * scale) ** 2
                    if brow:
                        color = (20, 20, 20, 255)
                    # eyes
                    if (
                        (x - 24 * scale) ** 2 + (y - 34 * scale) ** 2 < (2.6 * scale) ** 2
                        or (x - 40 * scale) ** 2 + (y - 34 * scale) ** 2 < (2.6 * scale) ** 2
                    ):
                        color = (20, 20, 20, 255)
                    # mouth
                    if 21 * scale <= x <= 43 * scale and abs(y - 46 * scale) < 1.6 * scale:
                        color = (20, 20, 20, 255)
                put(x, y, color)

    # red badge in the corner (score indicator)
    badge = (26 * scale, 10 * scale, 5 * scale)
    for y in range(size):
        for x in range(size):
            if (x - badge[0]) ** 2 + (y - badge[1]) ** 2 <= badge[2] ** 2:
                put(x, y, (230, 28, 36, 255))
    return bytes(out)


def ico(png_bytes: bytes) -> bytes:
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII",
        32,
        32,
        0,
        0,
        1,
        32,
        len(png_bytes),
        6 + 16,
    )
    return header + entry + png_bytes


def main() -> None:
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    for size in (32, 128, 512):
        (ICON_DIR / f"{size}x{size}.png").write_bytes(png(size, size, draw(size)))
    (ICON_DIR / "icon.png").write_bytes(png(512, 512, draw(512)))
    (ICON_DIR / "icon.ico").write_bytes(ico(png(32, 32, draw(32))))
    print(f"wrote icons to {ICON_DIR}")


if __name__ == "__main__":
    main()
