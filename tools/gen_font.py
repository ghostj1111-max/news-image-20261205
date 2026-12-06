#!/usr/bin/env python3
"""Pre-render the glyphs main.py draws, and write them into main.py.

This is a build-time helper only: the entry itself never runs it, never reads a
font file and never imports Pillow.  It renders printable ASCII plus the em dash
from the DejaVu fonts (Bitstream Vera licence, see FONT-LICENSE) at the few
sizes the page uses, packs each glyph's 8-bit coverage mask, compresses the lot
with zlib and writes it as one line of base85 text: the FONT_DATA line of main.py.

Usage:  python3 tools/gen_font.py [path/to/main.py]
"""

from __future__ import annotations

import base64
import struct
import sys
import zlib
from pathlib import Path

from PIL import ImageFont

DEJAVU = Path("/usr/share/fonts/truetype/dejavu")

# name -> (file, pixel size).  main.py looks faces up by these names.
FACES = {
    "title": ("DejaVuSerif-Bold.ttf", 44),
    "lead": ("DejaVuSerif-Bold.ttf", 37),
    "head": ("DejaVuSerif-Bold.ttf", 22),
    "body": ("DejaVuSerif.ttf", 17),
    "tag": ("DejaVuSans-Bold.ttf", 13),
}

CHARS = [chr(c) for c in range(32, 127)] + ["—", "·"]


def pack_face(path: Path, size: int) -> bytes:
    font = ImageFont.truetype(str(path), size)
    ascent, descent = font.getmetrics()
    out = [struct.pack(">HhhH", size, ascent, descent, len(CHARS))]
    for ch in CHARS:
        advance = round(font.getlength(ch) * 64)
        mask, (ox, oy) = font.getmask2(ch, mode="L")
        w, h = mask.size
        data = bytes(mask) if w and h else b""
        out.append(struct.pack(">HihhHH", ord(ch), advance, ox, oy, w, h))
        out.append(data)
    return b"".join(out)


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "main.py")
    parts = []
    for name, (fname, size) in FACES.items():
        blob = pack_face(DEJAVU / fname, size)
        parts.append(struct.pack(">B", len(name)) + name.encode() + struct.pack(">I", len(blob)) + blob)
    packed = base64.b85encode(zlib.compress(b"".join(parts), 9)).decode("ascii")
    # base85 never uses '"' or '\\', so the data sits safely in one literal
    marker = "  # filled in by tools/gen_font.py\n"
    out = []
    hits = 0
    for line in target.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.startswith("FONT_DATA = ") and line.endswith(marker):
            line = f'FONT_DATA = "{packed}"{marker}'
            hits += 1
        out.append(line)
    if hits != 1:
        raise SystemExit(f"expected one FONT_DATA line in {target}, found {hits}")
    target.write_text("".join(out), encoding="utf-8")
    print(f"wrote {len(packed)} chars of font data into {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
