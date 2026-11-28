"""Derive a lighter weight from a heavy source by proportional thinning.

Per weight:
1. Calibrate on the script's letters so the result hits the target stroke
   ratio (2*area/perimeter vs the source) and ink-width ratio, with the
   baseline restored and the body height mostly kept.
2. Thin every glyph; check it (no flipped, vanished, split or merged parts,
   no self-crossing). A failing glyph is first cleaned (specks from the
   offset removed); if it still fails it is thinned less, step by step. Every
   such glyph is reported.
3. Apply the global horizontal scale and vertical map, round to integers.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

import numpy as np
import pathops
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.perimeterPen import PerimeterPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from . import thinning, transform
from .checks import problems, with_coords
from .outline import contour_census, glyph_from_path

SPECK_AREA = 60.0               # font units^2; smaller new pieces are offset debris
JUNK_AREA = 10.0                # font units^2; never a real part of a letter
STRENGTH_STEPS = (0.9, 0.8, 0.7, 0.6, 0.5)


@dataclass
class WeightSpec:
    value: int
    stroke: float       # target stroke ratio vs the source
    width: float        # target ink-width ratio vs the source


@dataclass
class Plan:
    rx: float
    ry: float
    sx: float
    vmap: transform.VerticalMap


@dataclass
class Report:
    weight: int
    plan: Plan | None = None
    measured_stroke: float = 0.0
    measured_width: float = 0.0
    cleaned: list[str] = field(default_factory=list)
    reconnected: list[str] = field(default_factory=list)
    weakened: dict[str, float] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)
    final_census_changed: list[str] = field(default_factory=list)


def _measure(glyph, glyf):
    ap, pp, bp = AreaPen(), PerimeterPen(tolerance=0.5), BoundsPen(None)
    glyph.draw(ap, glyf)
    glyph.draw(pp, glyf)
    glyph.draw(bp, glyf)
    stroke = 2 * abs(ap.value) / pp.value if pp.value else 0.0
    return stroke, bp.bounds


class Deriver:
    def __init__(self, font: TTFont, rho: dict[str, np.ndarray], calib_names: list[str],
                 top_keep: float, log=print):
        self.font = font
        self.glyf = font["glyf"]
        self.log = log
        self.top_keep = top_keep
        self.models: dict[str, thinning.GlyphModel] = {}
        for name, r in rho.items():
            m = thinning.build_model(self.glyf[name], self.glyf)
            m.rho = r
            self.models[name] = m
        self.calib = [n for n in calib_names if n in self.models]
        self.src = {n: _measure(self.glyf[n], self.glyf) for n in self.calib}
        bottoms = [b[1] for _, b in self.src.values()]
        tops = [b[3] for _, b in self.src.values()]
        self.base_names = [n for n in self.calib if -25 <= self.src[n][1][1] <= 5]
        t_med = statistics.median(tops)
        self.top_names = [n for n in self.calib if abs(self.src[n][1][3] - t_med) <= 30]
        self.body_top = statistics.median(self.src[n][1][3] for n in self.top_names)
        self.log(f"calibration: {len(self.calib)} letters, baseline set {len(self.base_names)}, "
                 f"top set {len(self.top_names)}, body top {self.body_top:.0f}, "
                 f"median bottom {statistics.median(bottoms):.0f}")

    # ------------------------------------------------------------ calibration

    def _thin_glyph(self, name, rx, ry, strength=1.0):
        g = self.glyf[name]
        return with_coords(g, thinning.thin(self.models[name], rx, ry, strength))

    def calibrate(self, spec: WeightSpec, iterations: int = 4) -> Plan:
        r = spec.stroke
        sx, sy_body = 1.0, 1.0
        stretch, shift = 1.0, 0.0
        for it in range(iterations):
            rx = min(1.0, r / sx)
            ry = min(1.0, r / sy_body)
            thin = {n: self._thin_glyph(n, rx, ry) for n in self.calib}
            bounds = {n: _measure(thin[n], self.glyf)[1] for n in self.calib}
            w_thin = statistics.median(
                (bounds[n][2] - bounds[n][0]) / (self.src[n][1][2] - self.src[n][1][0]) for n in self.calib)
            d_b = statistics.median(bounds[n][1] - self.src[n][1][1] for n in self.base_names)
            d_t = statistics.median(self.src[n][1][3] - bounds[n][3] for n in self.top_names)
            sx = spec.width / w_thin
            if it == 0:
                shift = d_b
                stretch = 1 + (d_t + d_b) * self.top_keep / (self.body_top - d_t)
            vmap = transform.VerticalMap(shift=shift, stretch=stretch, top=self.body_top)
            # measure the finished letters
            fin = {}
            for n in self.calib:
                c = np.array(thin[n].getCoordinates(self.glyf)[0], dtype=float)
                fin[n] = with_coords(thin[n], transform.apply(c, sx, vmap))
            fm = {n: _measure(fin[n], self.glyf) for n in self.calib}
            stroke = statistics.median(fm[n][0] / self.src[n][0] for n in self.calib)
            bottom_err = statistics.median(fm[n][1][1] - self.src[n][1][1] for n in self.base_names)
            top_target = {n: self.src[n][1][3] - (1 - self.top_keep) * (d_t + d_b) for n in self.top_names}
            top_err = statistics.median(fm[n][1][3] - top_target[n] for n in self.top_names)
            self.log(f"  {spec.value} it{it}: r={r:.3f} rx={rx:.3f} ry={ry:.3f} sx={sx:.3f} "
                     f"shift={shift:.1f} stretch={stretch:.4f} -> stroke {stroke:.3f} "
                     f"(target {spec.stroke}), bottom err {bottom_err:+.1f}, top err {top_err:+.1f}")
            # corrections for the next round
            r *= spec.stroke / stroke
            shift += bottom_err
            span = self.body_top - d_t
            stretch -= top_err / span
            sy_body = stretch
        plan = Plan(rx=min(1.0, r / sx), ry=min(1.0, r / sy_body), sx=sx,
                    vmap=transform.VerticalMap(shift=shift, stretch=stretch, top=self.body_top))
        return plan

    # ------------------------------------------------------------ all glyphs

    def _clean(self, name, glyph):
        src_census = contour_census(pathops.simplify(_raw(self.glyf[name], self.glyf), clockwise=True))
        p = pathops.simplify(_raw(glyph, self.glyf), fix_winding=True,
                             keep_starting_points=False, clockwise=True)
        kept = pathops.Path()
        for c in p.contours:
            if abs(c.area) >= SPECK_AREA:
                kept.addPath(c)
        if contour_census(kept) != src_census:
            return None
        g = glyph_from_path(kept)
        return g if not problems(self.glyf[name], g, self.glyf, same_points=False) else None

    def _reconnect(self, name, glyph):
        """Rejoin parts that thinning separated, using the source's own ink.

        Glyphs whose parts are joined by a small overlap (a tail touching a bowl)
        come apart when both sides thin. Add back only the source ink that lies
        within t of two different parts, for the smallest t that rejoins them.
        """
        src_glyph = self.glyf[name]
        src_path = pathops.simplify(_raw(src_glyph, self.glyf), clockwise=True)
        src_census = contour_census(src_path)
        thin = pathops.simplify(_raw(glyph, self.glyf), fix_winding=True,
                                keep_starting_points=False, clockwise=True)
        pieces = []
        for c in thin.contours:
            if c.clockwise and abs(c.area) >= SPECK_AREA:
                pieces.append(c)
        if len(pieces) <= src_census[0]:
            return None
        # holes belong to the piece that contains them; keep them with the union
        holes = pathops.Path()
        for c in thin.contours:
            if not c.clockwise and abs(c.area) >= SPECK_AREA:
                holes.addPath(c)
        for t in (4.0, 8.0, 12.0, 16.0, 24.0, 32.0):
            grown = [_dilate(p, t) for p in pieces]
            bridge = pathops.Path()
            for i in range(len(grown)):
                for j in range(i + 1, len(grown)):
                    both = pathops.op(grown[i], grown[j], pathops.PathOp.INTERSECTION, clockwise=True)
                    bridge = pathops.op(bridge, both, pathops.PathOp.UNION, clockwise=True)
            bridge = pathops.op(bridge, src_path, pathops.PathOp.INTERSECTION, clockwise=True)
            joined = pathops.op(thin, bridge, pathops.PathOp.UNION, fix_winding=True,
                                keep_starting_points=False, clockwise=True)
            kept = pathops.Path()
            for c in joined.contours:
                if abs(c.area) >= SPECK_AREA:
                    kept.addPath(c)
            if contour_census(kept) == src_census:
                g = glyph_from_path(kept)
                if not problems(src_glyph, g, self.glyf, same_points=False):
                    return g
        return None

    def derive(self, spec: WeightSpec, plan: Plan) -> tuple[dict, Report]:
        rep = Report(spec.value, plan)
        out = {}
        for name in self.font.getGlyphOrder():
            src = self.glyf[name]
            if src.numberOfContours <= 0:
                out[name] = None
                continue
            chosen = None
            for strength in (1.0, *STRENGTH_STEPS):
                g = self._thin_glyph(name, plan.rx, plan.ry, strength)
                if not problems(src, g, self.glyf):
                    chosen = g
                else:
                    chosen = self._clean(name, g)
                    if chosen is not None and strength == 1.0:
                        rep.cleaned.append(name)
                    if chosen is None:
                        chosen = self._reconnect(name, g)
                        if chosen is not None:
                            rep.reconnected.append(name)
                if chosen is not None:
                    if strength < 1.0:
                        rep.weakened[name] = strength
                    break
            if chosen is None:
                chosen = src
                rep.unchanged.append(name)
            coords = np.array(chosen.getCoordinates(self.glyf)[0], dtype=float)
            fin = transform.apply(coords, plan.sx, plan.vmap)
            g = with_coords(chosen, np.round(fin))
            src_census = contour_census(pathops.simplify(_raw(src, self.glyf), clockwise=True))
            for _ in range(3):
                # rounding to whole units can pinch off specks or fold a sliver into a
                # zero-width spike: drop them and round again, until none is left
                # (junk-sized pieces always; offset-debris-sized ones when they are new)
                simple = pathops.simplify(_raw(g, self.glyf), fix_winding=True,
                                          keep_starting_points=False, clockwise=True)
                census = contour_census(simple)
                if census == src_census and not any(abs(c.area) < JUNK_AREA for c in simple.contours):
                    break
                limit = SPECK_AREA if census != src_census else JUNK_AREA
                kept = pathops.Path()
                for c in simple.contours:
                    if abs(c.area) >= limit:
                        kept.addPath(c)
                g = glyph_from_path(kept)
                g = _drop_flat_contours(
                    with_coords(g, np.round(np.array(g.getCoordinates(self.glyf)[0], dtype=float))))
            if contour_census(pathops.simplify(_raw(g, self.glyf), clockwise=True)) != src_census:
                rep.final_census_changed.append(name)
            out[name] = g
        ms = [(_measure(out[n], self.glyf), self.src[n]) for n in self.calib]
        rep.measured_stroke = statistics.median(a[0] / b[0] for a, b in ms)
        rep.measured_width = statistics.median(
            (a[1][2] - a[1][0]) / (b[1][2] - b[1][0]) for a, b in ms)
        return out, rep


def _drop_flat_contours(glyph):
    """Remove contours whose points enclose no area (rounding can flatten a sliver)."""
    coords = np.array(glyph.coordinates, dtype=float)
    flags = list(glyph.flags)
    keep, ends, start = [], [], 0
    for end in glyph.endPtsOfContours:
        pts = coords[start:end + 1]
        x, y = pts[:, 0], pts[:, 1]
        area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        if area >= 1.0:
            keep.extend(range(start, end + 1))
            ends.append(len(keep) - 1)
        start = end + 1
    if len(ends) == len(glyph.endPtsOfContours):
        return glyph
    g = with_coords(glyph, coords[keep])
    g.flags = bytearray(flags[i] for i in keep)
    g.endPtsOfContours = ends
    g.numberOfContours = len(ends)
    g.recalcBounds(None)
    return g


def _dilate(path: pathops.Path, t: float) -> pathops.Path:
    band = pathops.Path()
    band.addPath(path)
    band.stroke(2 * t, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4.0)
    band.convertConicsToQuads()
    return pathops.op(path, band, pathops.PathOp.UNION, clockwise=True)


def _raw(glyph, glyf) -> pathops.Path:
    p = pathops.Path()
    glyph.draw(p.getPen(), glyf)
    return p


def write_weight(font: TTFont, glyphs: dict, sx: float) -> None:
    """Put derived outlines and scaled advances into `font` (a copy of the source)."""
    glyf, hmtx = font["glyf"], font["hmtx"]
    for name, g in glyphs.items():
        adv, lsb = hmtx[name]
        new_adv = int(round(adv * sx))
        if g is not None:
            g.coordinates = GlyphCoordinates([(int(x), int(y)) for x, y in g.coordinates])
            g.recalcBounds(glyf)
            glyf[name] = g
            hmtx[name] = (new_adv, g.xMin)
        else:
            hmtx[name] = (new_adv, int(round(lsb * sx)))
