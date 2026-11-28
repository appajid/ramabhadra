"""List nodes of a glyph: thickness at the node, corner kind, movement."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "tools"))
import numpy as np
from fontTools.ttLib import TTFont
from raifonts import thinning as T
f = TTFont(__import__("glob").glob(str(ROOT / "build/cache/prepared-*.ttf"))[0]); glyf = f["glyf"]
g = glyf[sys.argv[1]]; r = float(sys.argv[2]) if len(sys.argv) > 2 else .465
m = T.build_model(g, glyf); rho = T.measure_thickness(m, 60.0); new = T.thin(m, r, r)
P,N=m.P,m.N
dx=P[None,:,0]-P[:,0,None]; dy=P[None,:,1]-P[:,1,None]; d2=dx*dx+dy*dy
proj=N[:,0,None]*dx+N[:,1,None]*dy; valid=(proj>1e-6*np.sqrt(d2))&(d2>1e-4)
rr=np.where(valid,d2/(2*np.where(valid,proj,1)),np.inf); arg=rr.argmin(1); raw=rr.min(1)
ch=T._chords(m, 122.0)
for ci,c in enumerate(m.contours):
    for k, nd in enumerate(c.nodes):
        s = nd.sample
        kind = ("convex" if T._convex(nd, c.sign) else "concave") if nd.corner else ""
        mv = (new[nd.index] - m.coords[nd.index]).round(1) if nd.index is not None else None
        da = abs(m.arc[arg[s]]-m.arc[s]); da=min(da, m.clen[ci]-da)
        print(f"c{ci} n{k:2d} idx={nd.index} ({nd.x:6.1f},{nd.y:6.1f}) {kind:7} raw={raw[s]:5.1f} argarc={da:6.1f} chord/2={ch[s]/2:6.1f} rho={rho[s]:5.1f} moved={mv}")
