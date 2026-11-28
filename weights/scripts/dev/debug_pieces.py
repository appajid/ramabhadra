"""Show the pieces of a thinned glyph after cleanup: bounds, area, direction."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "tools"))
import pathops
from fontTools.ttLib import TTFont
from raifonts import thinning as T
from raifonts.checks import with_coords
f = TTFont(__import__("glob").glob(str(ROOT / "build/cache/prepared-*.ttf"))[0]); glyf = f["glyf"]
g = glyf[sys.argv[1]]; r = float(sys.argv[2]) if len(sys.argv) > 2 else .465
m = T.build_model(g, glyf); T.measure_thickness(m, 60.0); new = with_coords(g, T.thin(m, r, r))
p = pathops.Path(); new.draw(p.getPen(), glyf)
s = pathops.simplify(p, fix_winding=True, keep_starting_points=False, clockwise=True)
for c in s.contours:
    print("cw" if c.clockwise else "ccw", "area", round(c.area, 1), "bounds", [round(v, 1) for v in c.bounds])
