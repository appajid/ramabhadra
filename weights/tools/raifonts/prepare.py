"""Prepare a source for thinning.

Glyphs drawn as overlapping (or edge-touching) contours are merged into one
outline first: thinning moves each contour toward its own stroke centre, which
would pull such shapes apart. The merge changes the glyph by under a unit, and
every weight (the source weight too) is built from the prepared file.
"""
from __future__ import annotations

from pathlib import Path

import pathops
from fontTools.ttLib import TTFont

from .outline import erode, glyph_from_path


def overlapping(font: TTFont) -> list[str]:
    glyf = font["glyf"]
    out = []
    for name in font.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours <= 0:
            continue
        p = pathops.Path()
        g.draw(p.getPen(), glyf)
        s = pathops.simplify(p, clockwise=True)
        signed = sum((1 if c.clockwise else -1) * c.area for c in p.contours)
        if len(list(s.contours)) != len(list(p.contours)) or abs(abs(s.area) - abs(signed)) > 1:
            out.append(name)
    return out


CLOSE_BY = 1.5   # font units
TINY_AREA = 60.0  # font units^2; real counters and parts are far larger


def _closed(glyph, glyf, by: float = CLOSE_BY) -> pathops.Path:
    """Union of the contours after a small closing (grow, merge, shrink back).

    Shapes that only touch along an edge merge into one outline with a real
    joint instead of a pinch, which thinning would pull apart again.
    """
    raw = pathops.Path()
    glyph.draw(raw.getPen(), glyf)
    # resolve the fill exactly as renderers do (nonzero winding) before closing
    p = pathops.simplify(raw, fix_winding=True, keep_starting_points=False, clockwise=True)
    band = pathops.Path()
    band.addPath(p)
    band.stroke(2 * by, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4.0)
    grown = pathops.op(p, band, pathops.PathOp.UNION, fix_winding=True,
                       keep_starting_points=False, clockwise=True)
    closed = erode(grown, by, by)
    # closing can leave sub-pixel slivers and pin-holes where shapes nearly touch
    out = pathops.Path()
    for c in closed.contours:
        if abs(c.area) >= TINY_AREA:
            out.addPath(c)
    return out


def prepare(src: Path, out: Path, close: dict[str, float] | None = None) -> list[str]:
    """Write the prepared source; returns the glyphs that were changed.

    close: per-glyph closing radius (font units) for glyphs whose parts meet
    only at points, so that the joint becomes solid ink before thinning.
    """
    close = close or {}
    # keep the source's timestamp: the same input gives a byte-identical file, so
    # the thickness cache (keyed by its checksum) is reused between builds
    font = TTFont(src, recalcTimestamp=False)
    glyf = font["glyf"]
    names = overlapping(font)
    names += [n for n in close if n not in names]
    for name in names:
        g = glyph_from_path(_closed(glyf[name], glyf, close.get(name, CLOSE_BY)))
        glyf[name] = g
        adv, _ = font["hmtx"][name]
        font["hmtx"][name] = (adv, g.xMin)
    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(out)
    return names
