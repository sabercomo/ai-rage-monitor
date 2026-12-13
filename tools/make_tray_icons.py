#!/usr/bin/env python3
"""Package the supplied Windows app PNGs without replacing them with a drawn tray icon."""

from __future__ import annotations

import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / "apps" / "windows" / "src-tauri" / "icons"


def main() -> None:
    sizes = (16, 32, 48, 64, 128, 256)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    entries = bytearray()
    images = bytearray()
    offset = len(header) + 16 * len(sizes)
    for size in sizes:
        image = (ICON_DIR / f"{size}x{size}.png").read_bytes()
        if struct.unpack_from(">IIBB", image, 16) != (size, size, 8, 6):
            raise ValueError(f"Expected a {size}×{size} RGBA PNG")
        side = size % 256  # An ICO directory encodes 256 as zero.
        entries.extend(struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(image), offset))
        images.extend(image)
        offset += len(image)
    (ICON_DIR / "icon.ico").write_bytes(header + entries + images)
    (ICON_DIR / "icon.png").write_bytes((ICON_DIR / "512x512.png").read_bytes())
    print(f"wrote icons to {ICON_DIR}")


if __name__ == "__main__":
    main()
