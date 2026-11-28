"""Zoomed view of a region: source (black) and thinned (red) outlines with their points."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "tools"))
from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont
from raifonts import thinning as T
from raifonts.checks import with_coords
sys.argv += []
import glob; f = TTFont(glob.glob(str(ROOT / "build/cache/prepared-*.ttf"))[0]); glyf = f["glyf"]
name, x0, y0, x1, y1 = sys.argv[1], *map(float, sys.argv[2:6])
r = float(sys.argv[6]) if len(sys.argv) > 6 else .465
g = glyf[name]; m = T.build_model(g, glyf); T.measure_thickness(m, 60.0); newc = T.thin(m, r, r)
S = 700 / max(x1 - x0, y1 - y0)
W, H = int((x1-x0)*S), int((y1-y0)*S)
tx = lambda p: ((p[0]-x0)*S, (y1-p[1])*S)
im = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(im)
def draw(coords, col):
    start = 0
    for end in g.endPtsOfContours:
        idx = list(range(start, end+1)); start = end+1
        pts = [tx(coords[i]) for i in idx] + [tx(coords[idx[0]])]
        d.line(pts, fill=col, width=1)  # control polygon
        for i in idx:
            x, y = tx(coords[i]); on = g.flags[i] & 1
            (d.rectangle if on else d.ellipse)([x-4, y-4, x+4, y+4], outline=col, width=2)
            d.text((x+6, y-6), str(i), fill=col)
draw(m.coords, (0, 0, 0)); draw(newc, (220, 0, 0))
out = ROOT / f"build/debug/{name}-zoom.png"; im.save(out); print(out)
