"""Global geometric maps applied after thinning.

Both maps are the same for every glyph of a weight, so everything that is
positioned by advance widths and outline overlap (marks drawn left of their
origin, vowel signs reaching back over the letter before them, below-base
forms) keeps its exact relation to its neighbours.

Horizontal: x' = sx * x, advance' = sx * advance (sx <= 1 condenses).

Vertical: thinning moves every edge toward its stroke's centre, so bottoms of
letters rise off the baseline and tops drop. The vertical map moves the
baseline back (shift down) and stretches the body zone [0, top] so its top
recovers `top_keep` of what it lost. Outside the body zone the slope is 1 (a
plain shift), so tall marks and deep below-base forms are not stretched beyond
the font's line metrics. The slope changes smoothly over `blend` units.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


@dataclass
class VerticalMap:
    shift: float          # how far the thinned baseline edge moves down
    stretch: float        # slope inside the body zone
    top: float            # top of the body zone (source units)
    blend: float = 40.0
    lo: float = -2000.0
    hi: float = 3000.0

    def __post_init__(self):
        step = 0.25
        ys = np.arange(self.lo, self.hi + step, step)
        b = self.blend
        w = _smoothstep((ys + b) / (2 * b)) * (1 - _smoothstep((ys - self.top + b) / (2 * b)))
        ramp = np.cumsum(w) * step
        ramp -= np.interp(0.0, ys, ramp)
        self._ys = ys
        self._f = ys - self.shift + (self.stretch - 1.0) * ramp

    def __call__(self, y):
        return np.interp(y, self._ys, self._f)


def apply(coords: np.ndarray, sx: float, vmap: VerticalMap | None) -> np.ndarray:
    out = coords.astype(float).copy()
    out[:, 0] *= sx
    if vmap is not None:
        out[:, 1] = vmap(out[:, 1])
    return out
