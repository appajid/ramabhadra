"""Export editable sources for Ramabhadra: two point-compatible UFO masters + a designspace.

    .venv\\Scripts\\python -I scripts\\export_sources.py families\\ramabhadra ..\\sources

- Regular master  = the published Ramabhadra-Regular.ttf, glyph for glyph (TrueType quadratic
  outlines kept as they are, same glyph order and names).
- Thin master     = the same glyphs thinned proportionally (tools/raifonts), every point kept, so
  the masters are compatible. A glyph that cannot be thinned fully without breaking is thinned
  less (orange mark) or left as the original (red mark): those are for the designer.
- features.fea    = the font's GSUB rules decompiled into feature code (shared by both masters).
- Ramabhadra.designspace = the weight axis 100-400 with named instances (provisional names).

Writes <out>/Ramabhadra-Regular.ufo, Ramabhadra-Thin.ufo, Ramabhadra.designspace,
marked-glyphs.tsv.
"""
from __future__ import annotations

import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np  # noqa: E402
import ufoLib2  # noqa: E402
from fontTools.designspaceLib import AxisDescriptor, DesignSpaceDocument, InstanceDescriptor, SourceDescriptor  # noqa: E402
from fontTools.pens.pointPen import ReverseContourPointPen  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

from raifonts import derive, thickcache, thinning, transform  # noqa: E402
from raifonts.checks import problems, with_coords  # noqa: E402

FAMILY = "Ramabhadra"
STRENGTHS = (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2)
YELLOW, ORANGE, RED = "1,0.9,0,1", "1,0.6,0,1", "1,0,0,1"
SPECK = 60.0   # font units^2: a new piece smaller than this is a speck to clean, not a break
# provisional named instances: user weight -> target stroke vs the Regular (original)
INSTANCES = [("Thin", 100, 0.465), ("ExtraLight", 200, 0.63), ("Light", 300, 0.80), ("Regular", 400, 1.0)]


# ---------------------------------------------------------------- GSUB -> feature code

def _name(g: str) -> str:
    return g


def _cls(glyphs) -> str:
    glyphs = list(glyphs)
    return _name(glyphs[0]) if len(glyphs) == 1 else "[" + " ".join(_name(g) for g in glyphs) + "]"


def gsub_to_fea(font: TTFont) -> str:
    gsub = font["GSUB"].table
    lines = ["# Decompiled from the published Ramabhadra-Regular.ttf (GSUB), rule for rule.",
             "languagesystem telu dflt;", ""]
    # lookups only called from chained rules come first (feature syntax needs them defined
    # before use); the lookups features use keep their original relative order
    in_features = {li for fr in gsub.FeatureList.FeatureRecord for li in fr.Feature.LookupListIndex}
    n = len(gsub.LookupList.Lookup)
    order = [i for i in range(n) if i not in in_features] + [i for i in range(n) if i in in_features]
    for i in order:
        lk = gsub.LookupList.Lookup[i]
        lines.append(f"lookup L{i} {{")
        if lk.LookupFlag:
            lines.append(f"    lookupflag {lk.LookupFlag};")
        for k, st in enumerate(lk.SubTable):
            if k:
                lines.append("    subtable;")
            t = lk.LookupType
            if t == 1:
                for a, b in st.mapping.items():
                    lines.append(f"    sub {_name(a)} by {_name(b)};")
            elif t == 2:
                for a, seq in st.mapping.items():
                    lines.append(f"    sub {_name(a)} by {' '.join(_name(g) for g in seq)};")
            elif t == 4:
                seen = set()
                for first, ligs in st.ligatures.items():
                    for lig in ligs:
                        key = (first, *lig.Component)
                        if key in seen:     # a repeated sequence never applies (the first wins)
                            lines.append(f"    # duplicate in the source, never applied: "
                                         f"{' '.join(key)} -> {lig.LigGlyph}")
                            continue
                        seen.add(key)
                        comps = " ".join(_name(g) for g in key)
                        lines.append(f"    sub {comps} by {_name(lig.LigGlyph)};")
            elif t == 6 and st.Format == 3:
                back = [_cls(c.glyphs) for c in reversed(st.BacktrackCoverage)]
                ins = [_cls(c.glyphs) for c in st.InputCoverage]
                ahead = [_cls(c.glyphs) for c in st.LookAheadCoverage]
                recs = {}
                for r in st.SubstLookupRecord:
                    recs.setdefault(r.SequenceIndex, []).append(f"lookup L{r.LookupListIndex}")
                marked = [f"{c}' {' '.join(recs.get(j, []))}".rstrip() for j, c in enumerate(ins)]
                lines.append("    sub " + " ".join([*back, *marked, *ahead]) + ";")
            else:
                raise ValueError(f"lookup {i}: type {t} not handled")
        lines.append(f"}} L{i};")
        lines.append("")
    for fr in gsub.FeatureList.FeatureRecord:
        lines.append(f"feature {fr.FeatureTag} {{")
        lines.append("    script telu;")
        for li in fr.Feature.LookupListIndex:
            lines.append(f"    lookup L{li};")
        lines.append(f"}} {fr.FeatureTag};")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- TTF -> UFO

def info_from(font: TTFont, ufo: ufoLib2.Font, style: str, weight: int, cfg: dict) -> None:
    head, hhea, os2, name = font["head"], font["hhea"], font["OS/2"], font["name"]
    i = ufo.info
    i.familyName = FAMILY
    i.styleName = style
    i.unitsPerEm = head.unitsPerEm
    i.ascender, i.descender = hhea.ascent, hhea.descent
    i.xHeight = getattr(os2, "sxHeight", None) or None
    i.capHeight = getattr(os2, "sCapHeight", None) or None
    i.italicAngle = 0
    i.copyright = cfg["family"]["copyright"]
    i.openTypeNameDesigner = cfg["family"]["designer"]
    i.openTypeNameManufacturer = cfg["family"]["manufacturer"]
    i.openTypeNameManufacturerURL = cfg["family"]["url"]
    i.openTypeNameLicense = ("This Font Software is licensed under the SIL Open Font License, Version 1.1. "
                             "This license is available with a FAQ at: https://openfontlicense.org")
    i.openTypeNameLicenseURL = "https://openfontlicense.org"
    major, minor = cfg["family"]["version"].split(".")
    i.versionMajor, i.versionMinor = int(major), int(minor)
    i.openTypeOS2VendorID = cfg["family"]["vendor"].strip()
    i.openTypeOS2WeightClass = weight
    i.openTypeOS2Type = []
    i.openTypeOS2Selection = [7]                     # USE_TYPO_METRICS (typo == win)
    i.openTypeHheaAscender, i.openTypeHheaDescender, i.openTypeHheaLineGap = hhea.ascent, hhea.descent, hhea.lineGap
    i.openTypeOS2TypoAscender, i.openTypeOS2TypoDescender = os2.sTypoAscender, os2.sTypoDescender
    i.openTypeOS2TypoLineGap = os2.sTypoLineGap
    i.openTypeOS2WinAscent, i.openTypeOS2WinDescent = os2.usWinAscent, os2.usWinDescent
    i.postscriptFontName = f"{FAMILY}-{style}"
    i.postscriptUnderlinePosition = font["post"].underlinePosition
    i.postscriptUnderlineThickness = font["post"].underlineThickness
    i.openTypeGaspRangeRecords = None


def glyphs_to_ufo(font: TTFont, coords_for, widths_for) -> ufoLib2.Font:
    """A UFO with the font's glyphs; coords_for(name) gives the point coordinates to use."""
    glyf, hmtx = font["glyf"], font["hmtx"]
    rev: dict[str, list[int]] = {}
    for cp, g in font.getBestCmap().items():
        rev.setdefault(g, []).append(cp)
    ufo = ufoLib2.Font()
    order = font.getGlyphOrder()
    for name in order:
        src = glyf[name]
        g = ufo.newGlyph(name)
        g.width = widths_for(name)
        g.unicodes = sorted(rev.get(name, []))
        if src.numberOfContours > 0:
            glyph = with_coords(src, coords_for(name))
            # UFO keeps PostScript direction (outer contours counter-clockwise); the TrueType
            # build reverses it back, so the compiled font gets the original direction
            glyph.drawPoints(ReverseContourPointPen(g.getPointPen()), glyf)
        elif src.numberOfContours < 0:
            raise ValueError(f"{name}: composite glyphs are not handled")
    ufo.lib["public.glyphOrder"] = order
    # (no cu2qu curve_type key: fontmake then reverses direction the same way for statics and the VF)
    cats = {}
    gdef = font["GDEF"].table.GlyphClassDef.classDefs if "GDEF" in font else {}
    for name in order:
        cats[name] = {1: "base", 2: "ligature", 3: "mark", 4: "component"}.get(gdef.get(name), None)
    ufo.lib["public.openTypeCategories"] = {k: v for k, v in cats.items() if v}
    ufo.lib["public.postscriptNames"] = {n: n for n in order}
    return ufo


# ---------------------------------------------------------------- the light master

def light_master(font: TTFont, rho, calib, top_keep, log=print):
    glyf = font["glyf"]
    d = derive.Deriver(font, rho, calib, top_keep, log=lambda m: None)
    plan = d.calibrate(derive.WeightSpec(100, INSTANCES[0][2], 0.84))
    log(f"  light master plan: rx={plan.rx:.3f} ry={plan.ry:.3f} sx={plan.sx:.3f}")
    coords, marks = {}, {}
    for name in font.getGlyphOrder():
        src = glyf[name]
        if src.numberOfContours <= 0:
            continue
        model = d.models[name]
        chosen, used, specks = None, 0.0, False
        for s in STRENGTHS:
            pts = thinning.thin(model, plan.rx, plan.ry, s)
            fin = np.round(transform.apply(pts, plan.sx, plan.vmap))
            cand = with_coords(src, fin)
            if not problems(src, cand, glyf, same_points=True):
                chosen, used = fin, s
                break
            if s == 1.0 and _only_specks(src, cand, glyf):
                chosen, used, specks = fin, 1.0, True    # full weight; the designer cleans the speck
                break
        if chosen is None:          # keep the original shape, only scaled and moved like the rest
            chosen = np.round(transform.apply(np.array(src.coordinates, dtype=float), plan.sx, plan.vmap))
        coords[name] = chosen
        if specks:
            marks[name] = -1.0      # yellow: full weight, a tiny speck to clean
        elif used < 1.0:
            marks[name] = used      # orange (thinned less) or red (0 = original shape)
    return coords, marks, plan


def _only_specks(src, cand, glyf) -> bool:
    """True when the only fault is tiny new pieces: dropping those restores the source's census."""
    import pathops
    from raifonts.outline import contour_census

    def simple(g):
        p = pathops.Path()
        g.draw(p.getPen(), glyf)
        return pathops.simplify(p, fix_winding=True, keep_starting_points=False, clockwise=True)

    kept = pathops.Path()
    for c in simple(cand).contours:
        if abs(c.area) >= SPECK:
            kept.addPath(c)
    return contour_census(kept) == contour_census(simple(src))


def main() -> None:
    fam_dir = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]).resolve()
    cfg = tomllib.loads((fam_dir / "family.toml").read_text(encoding="utf-8"))
    src_path = fam_dir / cfg["source"]["file"]
    font = TTFont(src_path)
    glyf, hmtx = font["glyf"], font["hmtx"]
    cmap = font.getBestCmap()
    calib = [cmap[c] for lo, hi in cfg["calibration"]["codepoints"] for c in range(lo, hi + 1) if c in cmap]

    out.mkdir(parents=True, exist_ok=True)
    fea = gsub_to_fea(font)

    print("Regular master: the published font")
    regular = glyphs_to_ufo(font, lambda n: np.array(glyf[n].coordinates, dtype=float), lambda n: hmtx[n][0])
    info_from(font, regular, "Regular", 400, cfg)
    regular.features.text = fea

    print("Thin master: proportional thinning, every point kept")
    rho = thickcache.load_or_measure(src_path, ROOT / "build" / "cache", cfg["calibration"]["rho_cap"])
    coords, marks, plan = light_master(font, rho, calib, cfg["calibration"]["top_keep"])
    thin_ufo = glyphs_to_ufo(font, lambda n: coords[n], lambda n: int(round(hmtx[n][0] * plan.sx)))
    info_from(font, thin_ufo, "Thin", 100, cfg)
    thin_ufo.features.text = fea
    for name, s in marks.items():
        thin_ufo[name].lib["public.markColor"] = YELLOW if s < 0 else RED if s == 0.0 else ORANGE

    # one Windows clipping box for the whole family (line spacing stays on the typo metrics)
    lo = min(min(c[:, 1].min() for c in coords.values()), font["head"].yMin)
    hi = max(max(c[:, 1].max() for c in coords.values()), font["head"].yMax)
    for u in (regular, thin_ufo):
        u.info.openTypeOS2WinDescent = max(u.info.openTypeOS2WinDescent, int(-lo))
        u.info.openTypeOS2WinAscent = max(u.info.openTypeOS2WinAscent, int(hi))

    # compatibility: same contours, points and point types in both masters
    bad = [n for n in regular.keys() if len(regular[n].contours) != len(thin_ufo[n].contours)
           or any(len(a) != len(b) or any(p.type != q.type for p, q in zip(a, b))
                  for a, b in zip(regular[n].contours, thin_ufo[n].contours))]
    if bad:
        sys.exit(f"incompatible masters: {bad[:10]}")

    for p in out.glob("*.ufo"):
        shutil.rmtree(p)
    regular.save(out / f"{FAMILY}-Regular.ufo", overwrite=True)
    thin_ufo.save(out / f"{FAMILY}-Thin.ufo", overwrite=True)

    # designspace: design coordinate = stroke in % of the Regular (provisional mapping)
    ds = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.tag, axis.name = "wght", "Weight"
    axis.minimum, axis.default, axis.maximum = 100, 400, 400
    axis.map = [(w, round(s * 100, 1)) for _, w, s in INSTANCES]
    ds.addAxis(axis)
    for style, w, s in ((INSTANCES[0][0], 100, INSTANCES[0][2]), ("Regular", 400, 1.0)):
        src = SourceDescriptor()
        src.filename = f"{FAMILY}-{style}.ufo"
        src.familyName, src.styleName = FAMILY, style
        src.location = {"Weight": round(s * 100, 1)}
        ds.addSource(src)
    for style, w, s in INSTANCES:
        inst = InstanceDescriptor()
        inst.familyName, inst.styleName = FAMILY, style
        inst.location = {"Weight": round(s * 100, 1)}
        inst.postScriptFontName = f"{FAMILY}-{style}"
        inst.filename = f"instances/{FAMILY}-{style}.ufo"
        ds.addInstance(inst)
    ds.write(out / f"{FAMILY}.designspace")

    with open(out / "marked-glyphs.tsv", "w", encoding="utf-8") as f:
        f.write("glyph\tunicode\tthin_strength\tmark\twhat to do\n")
        rev = {g: cp for cp, g in cmap.items()}
        todo = {"yellow": "full weight; remove the tiny speck the thinning left",
                "orange": "thinned less than the rest; thin it to match its neighbours",
                "red": "the original shape (could not be thinned); draw the thin form"}
        for name, s in sorted(marks.items(), key=lambda x: (x[1] >= 0, x[1])):
            u = f"U+{rev[name]:04X}" if name in rev else ""
            kind = "yellow" if s < 0 else "red" if s == 0.0 else "orange"
            f.write(f"{name}\t{u}\t{1.0 if s < 0 else s:.1f}\t{kind}\t{todo[kind]}\n")
    red = sum(1 for s in marks.values() if s == 0.0)
    yellow = sum(1 for s in marks.values() if s < 0)
    print(f"wrote {out}: 2 masters ({len(regular)} glyphs, compatible), designspace, {len(marks)} marked "
          f"({yellow} yellow = full weight with a speck, {len(marks) - red - yellow} orange = thinned less, "
          f"{red} red = original shape)")


if __name__ == "__main__":
    main()
