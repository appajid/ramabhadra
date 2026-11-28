"""Measure stroke thickness for every glyph once, in parallel, and cache it.

Thickness depends only on the source outlines, never on the weight being
built, so it is measured once per source (and per algorithm version) and
reused by every weight and every rebuild.
"""
from __future__ import annotations

import hashlib
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

from . import thinning

ALGORITHM_VERSION = "thin-7"


def _work(args):
    src, names, rho_cap = args
    font = TTFont(src)
    glyf = font["glyf"]
    out = {}
    for name in names:
        model = thinning.build_model(glyf[name], glyf)
        out[name] = thinning.measure_thickness(model, rho_cap)
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_or_measure(src: Path, cache_dir: Path, rho_cap: float, log=print) -> dict[str, np.ndarray]:
    src = Path(src)
    key = f"{sha256(src)[:16]}-{ALGORITHM_VERSION}-cap{rho_cap:g}"
    cache = Path(cache_dir) / f"thickness-{key}.npz"
    font = TTFont(src)
    glyf = font["glyf"]
    names = [n for n in font.getGlyphOrder() if glyf[n].numberOfContours > 0]
    if cache.exists():
        data = np.load(cache)
        if set(data.files) == set(names):
            log(f"thickness: cached ({cache.name})")
            return {n: data[n] for n in names}
    # biggest glyphs first so the workers finish together
    names.sort(key=lambda n: -len(glyf[n].coordinates))
    workers = max(1, (os.cpu_count() or 2) - 1)
    chunks = [names[i::workers * 4] for i in range(workers * 4)]
    log(f"thickness: measuring {len(names)} glyphs on {workers} processes ...")
    result: dict[str, np.ndarray] = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(_work, [(str(src), c, rho_cap) for c in chunks if c]):
            result.update(part)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, **result)
    log(f"thickness: cached to {cache.name}")
    return result
