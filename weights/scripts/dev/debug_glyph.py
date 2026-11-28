"""Draw a glyph: source outline (black), thinned outline (red), rho per sample (colour)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import numpy as np
from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from raifonts.thinning import build_model, measure_thickness, thin
from raifonts.checks import with_coords

def polylines(glyph, glyf):
    rp = RecordingPen(); glyph.draw(rp, glyf)
    out, cur, last = [], [], None
    for op, args in rp.value:
        if op == "moveTo": cur = [args[0]]; last = args[0]
        elif op == "lineTo": cur.append(args[0]); last = args[0]
        elif op == "qCurveTo":
            pts = list(args); start = last
            offs, end = pts[:-1], pts[-1]
            if end is None: end = None
            seq = [start]
            for i, q in enumerate(offs):
                nxt = offs[i+1] if i+1 < len(offs) else end
                e = nxt if i+1 == len(offs) else ((q[0]+nxt[0])/2, (q[1]+nxt[1])/2)
                for t in np.linspace(0,1,12)[1:]:
                    cur.append(((1-t)**2*seq[-1][0]+2*(1-t)*t*q[0]+t*t*e[0], (1-t)**2*seq[-1][1]+2*(1-t)*t*q[1]+t*t*e[1]))
                seq.append(e)
            last = end
        elif op in ("closePath","endPath"):
            if cur: cur.append(cur[0]); out.append(cur); cur=[]
    return out

import glob; font = TTFont(glob.glob(str(ROOT / "build/cache/prepared-*.ttf"))[0]); glyf = font["glyf"]
name = sys.argv[1]; r = float(sys.argv[2]) if len(sys.argv) > 2 else 0.465
g = glyf[name]; m = build_model(g, glyf); rho = measure_thickness(m, 60.0); new = with_coords(g, thin(m, r, r))
S = 1.6; pad = 40
xs = m.P[:,0]; ys = m.P[:,1]
W = int((xs.max()-xs.min())*S)+2*pad; H = int((ys.max()-ys.min())*S)+2*pad
tx = lambda p: ((p[0]-xs.min())*S+pad, (ys.max()-p[1])*S+pad)
im = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(im)
for pl in polylines(g, glyf): d.line([tx(p) for p in pl], fill=(0,0,0), width=2)
for pl in polylines(new, glyf): d.line([tx(p) for p in pl], fill=(220,0,0), width=2)
lo, hi = np.percentile(rho, 5), np.percentile(rho, 95)
for p, v, n in zip(m.P[::2], rho[::2], m.N[::2]):
    a = float(np.clip((v-lo)/(hi-lo+1e-9),0,1)); col = (int(255*a), 80, int(255*(1-a)))
    x, y = tx(p); d.ellipse([x-2,y-2,x+2,y+2], fill=col)
    q = tx(p + n*8); d.line([tx(p), q], fill=(150,150,150))
out = ROOT / f"build/debug/{name}.png"; im.save(out); print(out, "rho 5/50/95%:", np.percentile(rho,[5,50,95]).round(1))
