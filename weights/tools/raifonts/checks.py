"""Outline safety checks for generated glyphs."""
from __future__ import annotations

import copy

import pathops
from fontTools.pens.areaPen import AreaPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from .outline import contour_census


def with_coords(glyph, coords):
    g = copy.deepcopy(glyph)
    g.coordinates = GlyphCoordinates([(float(x), float(y)) for x, y in coords])
    g.recalcBounds(None)
    return g


def _raw_path(glyph, glyf) -> pathops.Path:
    p = pathops.Path()
    glyph.draw(p.getPen(), glyf)
    return p


def _summary(glyph, glyf):
    raw = _raw_path(glyph, glyf)
    orient = [c.clockwise for c in raw.contours]
    simple = pathops.simplify(raw, fix_winding=True, keep_starting_points=False, clockwise=True)
    ap = AreaPen()
    glyph.draw(ap, glyf)
    return orient, contour_census(simple), abs(ap.value), simple.area


def problems(original, generated, glyf, same_points: bool = True) -> list[str]:
    """Reasons the generated glyph is not a safe thinning of the original (empty = safe).

    same_points: the generated glyph has the original's contours in the same
    order (point-preserving thinning), so contour directions can be compared
    one by one. A rebuilt (cleaned) outline is checked without that.
    """
    if original.numberOfContours <= 0:
        return []
    o_orient, o_census, o_area, o_simple = _summary(original, glyf)
    g_orient, g_census, g_area, g_simple = _summary(generated, glyf)
    out = []
    if same_points and o_orient != g_orient:
        out.append("contour direction flipped")
    if o_census != g_census:
        out.append(f"pieces/counters {o_census} -> {g_census}")
    # self-crossing shows as a gap between the signed area and the cleaned-up area,
    # beyond whatever overlap the source already had
    o_gap = abs(o_area - o_simple) / max(o_area, 1)
    g_gap = abs(g_area - g_simple) / max(g_area, 1)
    if g_gap - o_gap > 0.002:
        out.append(f"outline crosses itself ({g_gap:.3%})")
    return out
