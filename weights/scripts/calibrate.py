"""Measure stroke, height and width across the weights of reference Telugu families.

    .venv\\Scripts\\python -I scripts\\calibrate.py

The weight targets in families/*/family.toml come from this table: stroke and
width of each weight as a ratio to the family's Bold. The reference fonts are
other foundries' files, fetched into reference/ on demand and never committed.
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from fontTools.ttLib import TTFont  # noqa: E402
from fontTools.varLib.instancer import instantiateVariableFont  # noqa: E402

from raifonts.metrics import summary  # noqa: E402

REF = ROOT / "reference" / "fonts"
COLS = ["stroke", "yMax", "yMin", "inkWidth", "advance", "lsb"]
GF = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
FILES = {f"HindGuntur-{w}.ttf": f"hindguntur/HindGuntur-{w}.ttf"
         for w in ["Light", "Regular", "Medium", "SemiBold", "Bold"]}
FILES["NotoSansTelugu-VF.ttf"] = "notosanstelugu/NotoSansTelugu%5Bwdth,wght%5D.ttf"


def row(label, s):
    print(f"{label:<26}" + "".join(f"{s[c]:>10.1f}" for c in COLS) + f"{s['glyphs']:>6}")


REF.mkdir(parents=True, exist_ok=True)
for local, remote in FILES.items():
    if not (REF / local).exists():
        print(f"fetching {local}")
        urllib.request.urlretrieve(GF + remote, REF / local)

print(f"{'font':<26}" + "".join(f"{c:>10}" for c in COLS) + f"{'n':>6}")
for w in ["Light", "Regular", "Medium", "SemiBold", "Bold"]:
    row(f"HindGuntur {w}", summary(TTFont(REF / f"HindGuntur-{w}.ttf")))
for w in [300, 400, 500, 600, 700, 800]:
    inst = instantiateVariableFont(TTFont(REF / "NotoSansTelugu-VF.ttf"), {"wght": w, "wdth": 100})
    row(f"NotoSansTelugu {w}", summary(inst))
src = ROOT / "families/ramabhadra/source/upstream/Ramabhadra-Regular.ttf"
row("Ramabhadra (upstream)", summary(TTFont(src)))
