"""Dev tool: thin every glyph of the prepared source and list glyphs failing the checks (no cleanup)."""
import sys, time, statistics
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from fontTools.ttLib import TTFont
from raifonts.thinning import build_model, measure_thickness, thin
from raifonts.checks import with_coords, problems

src = __import__("glob").glob(str(ROOT / "build/cache/prepared-*.ttf"))[0]
font = TTFont(src); glyf = font["glyf"]
r = float(sys.argv[1]) if len(sys.argv) > 1 else 0.465
limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
names = [n for n in font.getGlyphOrder() if glyf[n].numberOfContours > 0][:limit]
t0 = time.time(); bad = []; rhos = []
for name in names:
    g = glyf[name]
    m = build_model(g, glyf)
    rho = measure_thickness(m, rho_cap=60.0)
    rhos.append(float(statistics.median(rho)))
    new = thin(m, r, r)
    p = problems(g, with_coords(g, new), glyf)
    if p:
        bad.append((name, p))
print(f"r={r}: {len(names)} glyphs in {time.time()-t0:.1f}s, median rho {statistics.median(rhos):.1f}, failing {len(bad)}")
for name, p in bad[:40]:
    print(f"   {name:<28} {'; '.join(p)}")
