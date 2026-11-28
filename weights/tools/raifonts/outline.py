"""Outline operations on skia paths: read a glyph, erode it, write it back.

Erosion thins every stroke from both sides. It is done by subtracting a band
of width 2*dx that runs along the outline (pathops stroke + difference), so it
is exact for lines and curves, keeps sharp corners sharp (miter joins), and
cannot produce self-intersecting contours. A different vertical amount dy is
obtained by squashing y by dx/dy before eroding and stretching it back after.
"""
from __future__ import annotations

import math

import pathops
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.filterPen import FilterPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables import _g_l_y_f

MITER_LIMIT = 4.0


def path_from_glyph(glyphset, name: str) -> pathops.Path:
    path = pathops.Path()
    glyphset[name].draw(path.getPen(glyphSet=glyphset))
    # union overlapping contours, outer contours clockwise (TrueType order)
    return pathops.simplify(path, fix_winding=True, keep_starting_points=False, clockwise=True)


def erode(path: pathops.Path, dx: float, dy: float, miter_limit: float = MITER_LIMIT) -> pathops.Path:
    if dx <= 0 and dy <= 0:
        return path
    a = dx / dy if dy > 0 else 1.0
    work = path.transform(1, 0, 0, a, 0, 0)
    band = pathops.Path()
    band.addPath(work)
    band.stroke(2 * dx, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, miter_limit)
    thin = pathops.op(work, band, pathops.PathOp.DIFFERENCE, fix_winding=True,
                      keep_starting_points=False, clockwise=True)
    return thin.transform(1, 0, 0, 1 / a, 0, 0)


def contour_census(path: pathops.Path) -> tuple[int, int]:
    """(outer contours, holes) of a simplified clockwise-outer path."""
    outer = holes = 0
    for c in path.contours:
        if c.area == 0:
            continue
        if c.clockwise:
            outer += 1
        else:
            holes += 1
    return outer, holes


def glyph_from_path(path: pathops.Path, max_err: float = 0.5) -> _g_l_y_f.Glyph:
    """TrueType glyph from a skia path; cubics/conics become quadratics."""
    path = pathops.Path(path)  # copy
    path.convertConicsToQuads()
    pen = TTGlyphPen(glyphSet=None)
    path.draw(Cu2QuPen(_SkipTinySegments(pen, MIN_SEGMENT), max_err, reverse_direction=False))
    glyph = pen.glyph()
    glyph.recalcBounds(glyfTable=None)
    return glyph


MIN_SEGMENT = 1.0   # font units


class _SkipTinySegments(FilterPen):
    """Drop segments shorter than `min_len`: rounding their control points to whole
    units can fold them into micro-loops. A contour that would keep fewer than
    three points is dropped whole."""

    def __init__(self, out, min_len):
        super().__init__(out)
        self.min_len = min_len
        self._ops = []
        self._cur = None

    def moveTo(self, pt):
        self._ops = [("moveTo", (pt,))]
        self._cur = pt

    def _far(self, pt):
        return math.hypot(pt[0] - self._cur[0], pt[1] - self._cur[1]) >= self.min_len

    def lineTo(self, pt):
        if self._far(pt):
            self._ops.append(("lineTo", (pt,)))
            self._cur = pt

    def qCurveTo(self, *pts):
        if pts[-1] is not None and self._far(pts[-1]):
            self._ops.append(("qCurveTo", pts))
            self._cur = pts[-1]

    def curveTo(self, *pts):
        if self._far(pts[-1]):
            self._ops.append(("curveTo", pts))
            self._cur = pts[-1]

    def closePath(self):
        npts = sum(len(a) for op, a in self._ops)
        if npts >= 3:
            for op, args in self._ops:
                getattr(self._outPen, op)(*args)
            self._outPen.closePath()
        self._ops = []

    def endPath(self):
        self.closePath()
