"""Proof images: HarfBuzz shaping + FreeType rendering (no hinting) into PNG."""
from __future__ import annotations

from pathlib import Path

import freetype
import numpy as np
import uharfbuzz as hb
from PIL import Image, ImageDraw, ImageFont


class Renderer:
    def __init__(self, path: Path):
        self.path = str(path)
        blob = hb.Blob.from_file_path(self.path)
        self.face = hb.Face(blob)
        self.hbfont = hb.Font(self.face)
        self.upem = self.face.upem
        self.ft = freetype.Face(self.path)

    def shape(self, text: str):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hbfont, buf, {})
        return buf.glyph_infos, buf.glyph_positions

    def line(self, text: str, px: int, pad: int = 8) -> np.ndarray:
        """Coverage image (0..255) of one line; baseline at ascent."""
        self.ft.set_pixel_sizes(0, px)
        k = px / self.upem
        asc = int(np.ceil(self.ft.ascender * k)) + pad
        desc = int(np.ceil(-self.ft.descender * k)) + pad
        infos, poss = self.shape(text)
        width = int(sum(p.x_advance for p in poss) * k) + 2 * pad + px
        img = np.zeros((asc + desc, width), dtype=np.uint8)
        x = float(pad)
        flags = freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING
        for info, pos in zip(infos, poss):
            self.ft.load_glyph(info.codepoint, flags)
            bm = self.ft.glyph.bitmap
            if bm.width and bm.rows:
                a = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width]
                gx = int(round(x + pos.x_offset * k)) + self.ft.glyph.bitmap_left
                gy = asc - int(round(pos.y_offset * k)) - self.ft.glyph.bitmap_top
                x0, y0 = max(gx, 0), max(gy, 0)
                x1, y1 = min(gx + a.shape[1], width), min(gy + a.shape[0], img.shape[0])
                if x1 > x0 and y1 > y0:
                    sub = a[y0 - gy:y1 - gy, x0 - gx:x1 - gx]
                    img[y0:y1, x0:x1] = np.maximum(img[y0:y1, x0:x1], sub)
            x += pos.x_advance * k
        return img


def _label_font(size=14):
    for f in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def sheet(rows: list[tuple[str, np.ndarray]], out: Path, label_w: int = 150, gap: int = 6,
          baseline_guides: bool = False) -> None:
    """Stack labelled coverage images into one black-on-white PNG."""
    width = label_w + max(img.shape[1] for _, img in rows)
    height = sum(img.shape[0] + gap for _, img in rows)
    canvas = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(canvas)
    font = _label_font()
    y = 0
    for label, img in rows:
        canvas.paste(Image.fromarray(255 - img), (label_w, y))
        draw.text((6, y + img.shape[0] // 2 - 8), label, fill=90, font=font)
        y += img.shape[0] + gap
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)


def mixed_line(renderers: list[tuple[int, Renderer]], words: list[str], px: int) -> np.ndarray:
    """One line whose words cycle through the weights: shows baseline and height match."""
    parts = []
    for i, w in enumerate(words):
        _, r = renderers[i % len(renderers)]
        parts.append(r.line(w + " ", px, pad=8))
    h = max(p.shape[0] for p in parts)
    return np.concatenate([np.pad(p, ((0, h - p.shape[0]), (0, 0))) for p in parts], axis=1)
