"""TrueType hinting: strip old instructions, run ttfautohint."""
from __future__ import annotations

import io

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import ttProgram


def strip(font: TTFont) -> None:
    for tag in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX"):
        if tag in font:
            del font[tag]
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours != 0 and hasattr(g, "program"):
            g.program = ttProgram.Program()
            g.program.fromBytecode([])
    font["maxp"].maxSizeOfInstructions = 0


def autohint(font: TTFont, options: dict) -> TTFont:
    """Return a hinted copy. `options` are ttfautohint-py keyword arguments."""
    from ttfautohint import ttfautohint

    buf = io.BytesIO()
    font.save(buf)
    hinted = ttfautohint(in_buffer=buf.getvalue(), **options)
    return TTFont(io.BytesIO(hinted))
