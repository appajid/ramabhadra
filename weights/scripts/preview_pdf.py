"""A vector PDF preview of every weight: all characters, the full guninthalu table, the vattu
forms, sentences, numerals and Latin.

    .venv\\Scripts\\python -I scripts\\preview_pdf.py families\\ramabhadra

Text is shaped with HarfBuzz (the engine browsers use), and the shaped glyph outlines are drawn
as vector paths, so conjuncts and vowel signs appear exactly as in an application and the PDF
needs no embedded font. Weight names are provisional, so the weights are labelled neutrally.
Writes families/<family>/preview/<Family>-weights-preview.pdf.
"""
from __future__ import annotations

import sys
import tomllib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import uharfbuzz as hb  # noqa: E402
from fontTools.pens.basePen import BasePen  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.pdfgen import canvas as pdfcanvas  # noqa: E402

from raifonts.metrics import summary  # noqa: E402

LAND = landscape(A4)
PORT = A4
MARGIN = 40
GREY = (0.45, 0.45, 0.45)

SENTENCES = [
    "దేశ భాషలందు తెలుగు లెస్స.",
    "తెలుగు భాష తియ్యనైనది. అక్షరాలు అందంగా ఉండాలి, చదవడానికి సులువుగా ఉండాలి.",
    "శ్రీకృష్ణదేవరాయలు, స్వాతంత్ర్యం, ప్రజ్ఞ, క్షేత్రం, ద్వారం, విద్యార్థులు, రాష్ట్రం, సమ్మేళనం, స్త్రీ.",
]
PARAGRAPH = (
    "ఒక చిన్న గ్రామంలో ఒక రైతు ఉండేవాడు. ప్రతి రోజు ఉదయాన్నే పొలానికి వెళ్ళి పని చేసేవాడు. "
    "వర్షాకాలంలో వరి నాట్లు వేసి, శీతాకాలంలో పంట కోసేవాడు. సాయంత్రం ఇంటికి వచ్చి పిల్లలకు "
    "కథలు చెప్పేవాడు. ఆ కథలు విని పిల్లలు ఎంతో సంతోషించేవారు."
)
NUMERALS = "౦ ౧ ౨ ౩ ౪ ౫ ౬ ౭ ౮ ౯   0 1 2 3 4 5 6 7 8 9"
LATIN = "The quick brown fox jumps over the lazy dog. 0123456789"
SIGNS = ["", "ా", "ి", "ీ", "ు", "ూ", "ృ", "ౄ", "ె", "ే", "ై", "ొ", "ో", "ౌ", "ం", "ః"]
VATTU_BASE = "స"


class _PathPen(BasePen):
    def __init__(self, glyphset, path):
        super().__init__(glyphset)
        self.p = path

    def _moveTo(self, pt):
        self.p.moveTo(*pt)

    def _lineTo(self, pt):
        self.p.lineTo(*pt)

    def _curveToOne(self, a, b, c):
        self.p.curveTo(*a, *b, *c)

    def _closePath(self):
        self.p.close()


class Face:
    def __init__(self, path: Path, label: str, canvas):
        self.label = label
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt["head"].unitsPerEm
        self.hbfont = hb.Font(hb.Face(path.read_bytes()))
        self.cmap = self.tt.getBestCmap()
        self.canvas = canvas
        self.paths = {}
        self.widths = {}

    def _path(self, gid):
        if gid not in self.paths:
            p = self.canvas.beginPath()
            self.gs[self.order[gid]].draw(_PathPen(self.gs, p))
            self.paths[gid] = p
        return self.paths[gid]

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hbfont, buf, {})
        return buf.glyph_infos, buf.glyph_positions

    def width(self, text, size):
        key = (text, size)
        if key not in self.widths:
            _, pos = self.shape(text)
            self.widths[key] = sum(p.x_advance for p in pos) * size / self.upem
        return self.widths[key]

    def ink(self, text, size):
        """Horizontal ink extent (left, right) of the shaped text, in points."""
        k = size / self.upem
        infos, pos = self.shape(text)
        pen, lo, hi = 0, 0.0, 0.0
        glyf = self.tt["glyf"]
        for info, p in zip(infos, pos):
            g = glyf[self.order[info.codepoint]]
            if g.numberOfContours:
                lo = min(lo, (pen + p.x_offset + g.xMin) * k)
                hi = max(hi, (pen + p.x_offset + g.xMax) * k)
            pen += p.x_advance
        return lo, max(hi, pen * k)

    def draw(self, text, x, y, size):
        c = self.canvas
        k = size / self.upem
        infos, pos = self.shape(text)
        pen = 0
        for info, p in zip(infos, pos):
            c.saveState()
            c.translate(x + (pen + p.x_offset) * k, y + p.y_offset * k)
            c.scale(k, k)
            c.drawPath(self._path(info.codepoint), stroke=0, fill=1, fillMode=1)
            c.restoreState()
            pen += p.x_advance
        return pen * k

    def draw_wrapped(self, text, x, y, size, width, leading):
        line, lines = "", []
        for word in text.split(" "):
            trial = (line + " " + word).strip()
            if line and self.width(trial, size) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        for ln in lines:
            self.draw(ln, x, y, size)
            y -= leading
        return y


def label(c, text, x, y, size=9, bold=False, colour=GREY):
    c.setFillColorRGB(*colour)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.drawString(x, y, text)
    c.setFillColorRGB(0, 0, 0)


def new_page(c, size, title, family, page):
    if page[0]:
        c.showPage()
    page[0] += 1
    c.setPageSize(size)
    w, h = size
    label(c, title, MARGIN, h - MARGIN + 6, 13, bold=True, colour=(0.1, 0.1, 0.1))
    label(c, f"{family} - additional weights, preview (provisional names)  ·  page {page[0]}",
          MARGIN, MARGIN - 22, 8)
    return w, h


def main() -> None:
    """preview_pdf.py FAMILY_DIR [FONTS_DIR STYLES OUT_PDF]

    With only FAMILY_DIR: the derived statics of families/<f>/fonts/ttf beside the published
    original, labelled neutrally. With FONTS_DIR and STYLES (comma list, lightest first, the
    last = the published design): fonts built from the sources, labelled by style name.
    """
    fam_dir = Path(sys.argv[1]).resolve()
    cfg = tomllib.loads((fam_dir / "family.toml").read_text(encoding="utf-8"))
    family = cfg["family"]["name"]
    out = Path(sys.argv[4]).resolve() if len(sys.argv) > 4 else fam_dir / "preview" / f"{family}-weights-preview.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    c = pdfcanvas.Canvas(str(out), pagesize=LAND)
    c.setTitle(f"{family} - additional weights (preview)")
    c.setAuthor("Rajesh Yukta")

    source = fam_dir / cfg["source"]["file"]
    src_stroke = summary(TTFont(source))["stroke"]
    faces = []
    if len(sys.argv) > 3:
        ttf = Path(sys.argv[2]).resolve()
        styles = sys.argv[3].split(",")
        for st in styles:
            f = Face(ttf / f"{family}-{st}.ttf", "", c)
            pct = round(100 * summary(f.tt)["stroke"] / src_stroke)
            f.label = f"{st} · stroke {pct}%" if st != styles[-1] else f"{st} (published design)"
            faces.append(f)
    else:
        ttf = fam_dir / "fonts" / "ttf"
        for i, st in enumerate(["Light", "Regular", "Medium", "SemiBold"], 1):
            f = Face(ttf / f"{cfg['family']['ps_name']}-{st}.ttf", "", c)
            pct = round(100 * summary(f.tt)["stroke"] / src_stroke)
            f.label = f"Weight {i} · stroke {pct}%"
            faces.append(f)
        faces.append(Face(source, "Original (published)", c))
    page = [0]

    # 1. cover: a waterfall
    w, h = new_page(c, LAND, f"{family} - additional weights", family, page)
    label(c, "Derived from the original outlines by proportional stroke thinning; stroke = "
             "average stroke width relative to the original. Every weight shapes exactly like "
             "the original.", MARGIN, h - MARGIN - 14, 9)
    y = h - MARGIN - 80
    for f in faces:
        label(c, f.label, MARGIN, y + 14, 8)
        f.draw(SENTENCES[0] + "  " + "తెలుగు అక్షరాలు", MARGIN, y - 22, 40)
        y -= 92
    label(c, f"Generated {date.today().isoformat()} with the tools in weights/. "
             "SIL Open Font License 1.1.", MARGIN, MARGIN, 8)

    # 2. every character, all weights side by side
    tel = [cp for cp in sorted(faces[-1].cmap) if 0x0C00 <= cp <= 0x0C7F]
    marks = {0x0C00, 0x0C01, 0x0C02, 0x0C03, 0x0C04, 0x0C3C} | set(range(0x0C3E, 0x0C57)) | {0x0C62, 0x0C63}
    chars = [("◌" + chr(cp)) if cp in marks else chr(cp) for cp in tel]
    size, gap, left = 20, 9, 110
    # each column as wide as its widest form in any weight (a sign on its dotted circle is wide)
    exts = [[f.ink(ch, size) for f in faces] for ch in chars]
    lefts = [-min(e[0] for e in ex) for ex in exts]            # ink left of the origin
    colw = [max(lefts[i] + max(e[1] for e in ex) + gap, 24) for i, ex in enumerate(exts)]
    shift = dict(zip(chars, lefts))
    usable = LAND[0] - 2 * MARGIN - left
    groups, cur, cur_w = [], [], 0.0
    for ch, cw_ in zip(chars, colw):
        if cur and cur_w + cw_ > usable:
            groups.append(cur)
            cur, cur_w = [], 0.0
        cur.append((ch, cw_))
        cur_w += cw_
    if cur:
        groups.append(cur)
    block = 18 + len(faces) * 32 + 14
    w, h = new_page(c, LAND, "All Telugu characters", family, page)
    y = h - MARGIN - 20
    for g in groups:
        if y - block < MARGIN:
            w, h = new_page(c, LAND, "All Telugu characters (continued)", family, page)
            y = h - MARGIN - 20
        xs, x = [], MARGIN + left
        for _, cw_ in g:
            xs.append(x)
            x += cw_
        for (ch, _), x in zip(g, xs):
            label(c, f"{ord(ch[-1]):04X}", x, y, 6)
        y -= 30
        for f in faces:
            label(c, f.label, MARGIN, y + 4, 7)
            for (ch, _), x in zip(g, xs):
                f.draw(ch, x + shift[ch], y, size)
            y -= 32
        y -= 14

    # 3. guninthalu: every consonant with every vowel sign, one page per weight
    cons = [chr(cp) for cp in range(0x0C15, 0x0C3A) if cp in faces[-1].cmap]
    for f in faces:
        w, h = new_page(c, PORT, f"Guninthalu - {f.label}", family, page)
        cw, rh, size = 32, 20.5, 14
        y = h - MARGIN - 30
        c.setFillColorRGB(*GREY)  # column heads in the font itself (the label font has no Telugu)
        for s_i, sign in enumerate(SIGNS):
            if sign:
                f.draw("◌" + sign, MARGIN + s_i * cw, y + 18, 10)
        c.setFillColorRGB(0, 0, 0)
        for ch in cons:
            for s_i, sign in enumerate(SIGNS):
                f.draw(ch + sign, MARGIN + s_i * cw, y, size)
            y -= rh

    # 4. vattu (subscript) forms
    w, h = new_page(c, LAND, "Vattu forms: sa + virama + every consonant", family, page)
    vattu = [VATTU_BASE + "్" + ch for ch in cons]
    y = h - MARGIN - 30
    half = (len(vattu) + 1) // 2
    for f in faces:
        label(c, f.label, MARGIN, y + 16, 7)
        for part in (vattu[:half], vattu[half:]):
            x = MARGIN
            for v in part:
                f.draw(v, x, y - 10, 24)
                x += 40
            y -= 40
        y -= 10

    # 5. sentences and a paragraph, each weight
    for f in faces:
        w, h = new_page(c, LAND, f"Text - {f.label}", family, page)
        y = h - MARGIN - 40
        for s in SENTENCES:
            y = f.draw_wrapped(s, MARGIN, y, 24, w - 2 * MARGIN, 38) - 6
        y -= 10
        y = f.draw_wrapped(PARAGRAPH, MARGIN, y, 16, w - 2 * MARGIN, 27) - 14
        y = f.draw_wrapped(PARAGRAPH, MARGIN, y, 11, w - 2 * MARGIN, 18) - 18
        f.draw(NUMERALS, MARGIN, y, 20)
        f.draw(LATIN, MARGIN, y - 34, 20)

    # 6. one line in every weight at reading size
    w, h = new_page(c, LAND, "Reading sizes: 12, 16 and 24 point", family, page)
    y = h - MARGIN - 30
    for size, lead in ((12, 20), (16, 25), (24, 36)):
        for f in faces:
            label(c, f.label, MARGIN, y + 2, 7)
            f.draw(SENTENCES[1], MARGIN + 110, y, size)
            y -= lead
        y -= 16

    c.save()
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {page[0]} pages)")


if __name__ == "__main__":
    main()
