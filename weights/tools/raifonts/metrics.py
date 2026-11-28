"""Outline measurements used to calibrate and check weights.

Stroke width is measured as 2 * ink area / outline length. For a stroke of
length L and width w, area ~= L*w and the outline runs along both sides, so
perimeter ~= 2L and 2A/P ~= w. It needs no knowledge of the script, which is
what we want for Telugu, where there are few straight stems to measure.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.perimeterPen import PerimeterPen
from fontTools.ttLib import TTFont

TELUGU_VOWELS = range(0x0C05, 0x0C15)      # independent vowels
TELUGU_CONSONANTS = range(0x0C15, 0x0C3A)  # ka .. ha


@dataclass
class GlyphMeasure:
    name: str
    area: float
    perimeter: float
    bounds: tuple | None
    advance: int

    @property
    def stroke(self) -> float:
        return 2 * abs(self.area) / self.perimeter if self.perimeter else 0.0


def measure_glyph(font: TTFont, glyph_name: str, glyphset=None) -> GlyphMeasure:
    gs = glyphset if glyphset is not None else font.getGlyphSet()
    g = gs[glyph_name]
    ap, pp, bp = AreaPen(gs), PerimeterPen(gs, tolerance=0.5), BoundsPen(gs)
    g.draw(ap)
    g.draw(pp)
    g.draw(bp)
    return GlyphMeasure(glyph_name, ap.value, pp.value, bp.bounds, font["hmtx"][glyph_name][0])


def telugu_letters(font: TTFont, codepoints=None) -> list[str]:
    cmap = font.getBestCmap()
    cps = codepoints if codepoints is not None else [*TELUGU_VOWELS, *TELUGU_CONSONANTS]
    return [cmap[c] for c in cps if c in cmap]


def summary(font: TTFont, glyphset=None, codepoints=None) -> dict:
    """Median measures over the Telugu letters, in units per 1000 em."""
    upm = font["head"].unitsPerEm
    k = 1000 / upm
    ms = [measure_glyph(font, n, glyphset) for n in telugu_letters(font, codepoints)]
    ms = [m for m in ms if m.bounds]
    med = statistics.median
    return {
        "glyphs": len(ms),
        "stroke": med(m.stroke for m in ms) * k,
        "yMax": med(m.bounds[3] for m in ms) * k,
        "yMin": med(m.bounds[1] for m in ms) * k,
        "inkWidth": med(m.bounds[2] - m.bounds[0] for m in ms) * k,
        "advance": med(m.advance for m in ms) * k,
        "lsb": med(m.bounds[0] for m in ms) * k,
    }
