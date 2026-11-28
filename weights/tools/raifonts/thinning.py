"""Proportional thinning of TrueType outlines.

Every point of the outline moves into the ink by (1 - r) times the local
half-thickness of the stroke it sits on, so a stroke of width w becomes r*w:
thick strokes lose more, thin necks lose less, and no stroke can break or
cross itself (a point never passes the stroke's middle).

The point structure is kept: every on-curve and off-curve point of the source
moves, none is added or removed, so all weights stay interpolation-compatible.

Local half-thickness (rho) at a boundary point p with inward normal n is the
radius of the largest circle that touches the outline at p and stays inside
the ink. Against a boundary sample q it is |p-q|^2 / (2 n.(q-p)); rho is the
minimum over all samples. Next to convex corners and tight convex curves that
radius is limited by the outline's own bend, not by the stroke width; such
samples (whose limiting q lies just along the same contour) take the value of
the nearest genuinely measured samples on either side.

Offsets keep tangents: a node moves to the intersection of its two offset
tangent lines (a plain normal move when smooth), and a quadratic off-curve
point moves to the intersection of the offset tangent lines of its two ends,
with a correction so the curve's midpoint lands on its target.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pathops

SAMPLE_STEP = 2.0          # font units between thickness samples
LOCAL_ARC_FACTOR = 4.0     # limiting q within this * rho along the contour = bend-limited
CORNER_COS = math.cos(math.radians(3))
PARALLEL_SIN = math.sin(math.radians(2))
TANGENT_SIN = math.sin(math.radians(12))
MITER_LIMIT = 4.0
MID_TOLERANCE = 1.0        # font units
SMOOTH_HALF_WINDOW = 2     # samples on each side for the rho moving average
CHUNK = 384


def _unit(vx: float, vy: float):
    n = math.hypot(vx, vy)
    return (vx / n, vy / n) if n > 1e-9 else None


def _intersect(p1, d1, p2, d2):
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(cross) < PARALLEL_SIN:
        return None
    wx, wy = p2[0] - p1[0], p2[1] - p1[1]
    s = (wx * d2[1] - wy * d2[0]) / cross
    return (p1[0] + s * d1[0], p1[1] + s * d1[1])


@dataclass
class Node:
    x: float
    y: float
    index: int | None          # glyph point index, None for an implied on-curve point
    tin: tuple = (0.0, 0.0)
    tout: tuple = (0.0, 0.0)
    corner: bool = False
    sample: int = 0            # index of this node's sample in the glyph sample arrays
    bis_chord: float | None = None  # concave corners: ink straight ahead along the bisector


@dataclass
class Contour:
    nodes: list[Node]
    ctrls: list[int | None]    # ctrls[k]: off-curve point between node k and node k+1
    sign: float = 1.0          # +1 when the ink lies right of the travel direction
    mids: list[int] = field(default_factory=list)  # sample index at each segment's middle


@dataclass
class GlyphModel:
    coords: np.ndarray         # (n, 2) source points
    contours: list[Contour]
    P: np.ndarray              # (M, 2) samples
    N: np.ndarray              # (M, 2) inward unit normals
    cid: np.ndarray            # (M,) contour of each sample
    arc: np.ndarray            # (M,) arc position along its contour
    clen: np.ndarray           # (n_contours,) contour lengths
    rho: np.ndarray | None = None


# ---------------------------------------------------------------- parsing

def _parse_contour(pts: np.ndarray, on: list[bool], base: int) -> Contour:
    n = len(pts)
    raw = []
    if not any(on):
        for i in range(n):
            j = (i + 1) % n
            raw.append(("c", base + i))
            raw.append(("n", (pts[i] + pts[j]) / 2, None))
        raw = raw[1:] + raw[:1]
    else:
        k0 = on.index(True)
        prev_off = None
        for s in range(n):
            i = (k0 + s) % n
            if on[i]:
                raw.append(("n", pts[i], base + i))
                prev_off = None
            else:
                if prev_off is not None:
                    raw.append(("n", (pts[prev_off] + pts[i]) / 2, None))
                raw.append(("c", base + i))
                prev_off = i
    nodes, ctrls = [], []
    for el in raw:
        if el[0] == "n":
            nodes.append(Node(float(el[1][0]), float(el[1][1]), el[2]))
            ctrls.append(None)
        else:
            ctrls[-1] = el[1]
    return Contour(nodes, ctrls)


def _tangents(c: Contour, coords: np.ndarray) -> None:
    nn = len(c.nodes)
    for k, node in enumerate(c.nodes):
        prev_node, next_node = c.nodes[k - 1], c.nodes[(k + 1) % nn]
        cands_in = []
        if c.ctrls[k - 1] is not None:
            q = coords[c.ctrls[k - 1]]
            cands_in.append((node.x - q[0], node.y - q[1]))
        cands_in.append((node.x - prev_node.x, node.y - prev_node.y))
        cands_out = []
        if c.ctrls[k] is not None:
            q = coords[c.ctrls[k]]
            cands_out.append((q[0] - node.x, q[1] - node.y))
        cands_out.append((next_node.x - node.x, next_node.y - node.y))
        node.tin = next((u for u in map(lambda v: _unit(*v), cands_in) if u), (1.0, 0.0))
        node.tout = next((u for u in map(lambda v: _unit(*v), cands_out) if u), node.tin)
        dot = node.tin[0] * node.tout[0] + node.tin[1] * node.tout[1]
        node.corner = node.index is not None and dot < CORNER_COS


def build_model(glyph, glyf) -> GlyphModel:
    coords = np.array(glyph.getCoordinates(glyf)[0], dtype=float)
    flags = glyph.flags
    ends = glyph.endPtsOfContours
    contours, start = [], 0
    for end in ends:
        pts = coords[start:end + 1]
        on = [bool(flags[i] & 1) for i in range(start, end + 1)]
        c = _parse_contour(pts, on, start)
        _tangents(c, coords)
        contours.append(c)
        start = end + 1

    P, T, cid, arc, clen = [], [], [], [], []
    for ci, c in enumerate(contours):
        nn = len(c.nodes)
        pts_c, tan_c, mids = [], [], []
        for k, node in enumerate(c.nodes):
            nxt = c.nodes[(k + 1) % nn]
            A = np.array([node.x, node.y])
            B = np.array([nxt.x, nxt.y])
            node.sample = len(P) + len(pts_c)
            if c.ctrls[k] is None:
                L = float(np.hypot(*(B - A)))
                m = max(1, math.ceil(L / SAMPLE_STEP))
                tu = _unit(*(B - A)) or node.tout
                for j in range(m):
                    t = j / m
                    pts_c.append(A + t * (B - A))
                    tan_c.append(tu)
                mids.append(node.sample + m // 2)
            else:
                Q = coords[c.ctrls[k]]
                tt = np.linspace(0, 1, 9)[:, None]
                poly = (1 - tt) ** 2 * A + 2 * (1 - tt) * tt * Q + tt ** 2 * B
                L = float(np.sum(np.hypot(*np.diff(poly, axis=0).T)))
                m = max(2, math.ceil(L / SAMPLE_STEP))
                for j in range(m):
                    t = j / m
                    pts_c.append((1 - t) ** 2 * A + 2 * (1 - t) * t * Q + t ** 2 * B)
                    d = 2 * (1 - t) * (Q - A) + 2 * t * (B - Q)
                    tan_c.append(_unit(*d) or _unit(*(B - A)) or node.tout)
                mids.append(node.sample + m // 2)
        c.mids = mids
        pts_c = np.array(pts_c)
        seg = np.hypot(*np.diff(np.vstack([pts_c, pts_c[:1]]), axis=0).T)
        arc.extend(np.concatenate([[0.0], np.cumsum(seg[:-1])]))
        clen.append(float(seg.sum()))
        P.extend(pts_c)
        T.extend(tan_c)
        cid.extend([ci] * len(pts_c))

    P = np.array(P)
    T = np.array(T)
    N = np.stack([T[:, 1], -T[:, 0]], axis=1)
    model = GlyphModel(coords, contours, P, N, np.array(cid), np.array(arc), np.array(clen))
    _orient(model, glyph, glyf)
    return model


def _orient(model: GlyphModel, glyph, glyf) -> None:
    """Make every normal point into the ink, whatever the contour direction."""
    path = pathops.Path()
    glyph.draw(path.getPen(), glyf)
    for ci, c in enumerate(model.contours):
        idx = np.flatnonzero(model.cid == ci)
        votes = 0
        for i in idx[:: max(1, len(idx) // 12)]:
            px, py = model.P[i]
            nx, ny = model.N[i]
            votes += 1 if path.contains((px + 0.6 * nx, py + 0.6 * ny)) else -1
        c.sign = 1.0 if votes >= 0 else -1.0
        model.N[idx] *= c.sign


# ---------------------------------------------------------------- thickness

def _neighbourhoods(P: np.ndarray, reach: float):
    """Chunks of samples (x-sorted) with the samples within `reach` of the chunk's box."""
    order = np.argsort(P[:, 0], kind="stable")
    xs = P[order, 0]
    for s in range(0, len(P), CHUNK):
        rows = order[s:s + CHUNK]
        lo = np.searchsorted(xs, P[rows, 0].min() - reach, side="left")
        hi = np.searchsorted(xs, P[rows, 0].max() + reach, side="right")
        cand = order[lo:hi]
        y0, y1 = P[rows, 1].min() - reach, P[rows, 1].max() + reach
        cand = cand[(P[cand, 1] >= y0) & (P[cand, 1] <= y1)]
        yield rows, cand


def measure_thickness(model: GlyphModel, rho_cap: float) -> np.ndarray:
    P, N, M = model.P, model.N, len(model.P)
    rho = np.full(M, np.inf)
    arg = np.full(M, -1)
    # a circle of radius <= rho_cap touches the outline within 2*rho_cap of p
    for rows, cand in _neighbourhoods(P, 2 * rho_cap + 2):
        dx = P[None, cand, 0] - P[rows, 0, None]
        dy = P[None, cand, 1] - P[rows, 1, None]
        d2 = dx * dx + dy * dy
        proj = N[rows, 0, None] * dx + N[rows, 1, None] * dy
        valid = (proj > 1e-6 * np.sqrt(d2)) & (d2 > 1e-4)
        r = np.where(valid, d2 / (2 * np.where(valid, proj, 1.0)), np.inf)
        a = r.argmin(axis=1)
        best = r[np.arange(len(rows)), a]
        rho[rows] = best
        arg[rows] = np.where(np.isfinite(best), cand[a], -1)

    # bend-limited: the circle is stopped by the outline right around the bend
    # (corners, stroke ends), not by the far side of the stroke. A sample whose
    # circle outgrows the cap is simply thick (genuine, capped).
    found = arg >= 0
    a = np.where(found, arg, 0)
    same = found & (model.cid[a] == model.cid)
    darc = np.abs(model.arc[a] - model.arc)
    darc = np.minimum(darc, model.clen[model.cid] - darc)
    limited = same & (darc <= LOCAL_ARC_FACTOR * rho)

    rho = np.minimum(np.where(np.isfinite(rho), rho, rho_cap), rho_cap)
    # a genuine sample never moves further than (1-r) of half the way straight
    # across the ink (this protects junctions)
    rho = np.where(limited, rho, np.minimum(rho, _chords(model, 2 * rho_cap + 2) / 2))
    out = np.empty_like(rho)
    for ci in range(len(model.contours)):
        idx = np.flatnonzero(model.cid == ci)
        vals = _fill_convex_dips(rho[idx], limited[idx], model.arc[idx], model.N[idx],
                                 model.P[idx], model.clen[ci])
        w = SMOOTH_HALF_WINDOW
        if w and len(vals) > 2 * w:
            # smoothing may only lower a value: averaging across a notch must
            # never hand a thin place the thickness of its neighbour
            k = np.ones(2 * w + 1) / (2 * w + 1)
            smooth = np.convolve(np.concatenate([vals[-w:], vals, vals[:w]]), k, mode="valid")
            vals = np.minimum(vals, smooth)
        out[idx] = vals
    model.rho = out
    return out


CONCAVE_BARRIER_DEG = 10.0


LEND_REACH = 3.5          # covers the dip next to corners down to ~32 deg (1/tan(half angle))


def _fill_convex_dips(rho, limited, arc, normals, points, clen):
    """Give bend-limited samples the thickness of the stroke they belong to.

    A sample lends its value to bend-limited samples within LEND_REACH * its
    value along the contour, across convex outline only: an inward (concave)
    bend of more than CONCAVE_BARRIER_DEG blocks it. Genuinely thin places
    (necks) never receive, so they are never raised.
    """
    n = len(rho)
    if n < 3:
        return rho.copy()
    # travel direction in sample order and the turn at each sample; a turn toward
    # the inward normal is convex, a turn away from it concave
    d = np.roll(points, -1, axis=0) - points
    t = d / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
    t_next = np.roll(t, -1, axis=0)
    turn = np.degrees(np.arctan2(t[:, 0] * t_next[:, 1] - t[:, 1] * t_next[:, 0],
                                 (t * t_next).sum(axis=1)))
    ink_left = np.sign(t[:, 0] * normals[:, 1] - t[:, 1] * normals[:, 0])
    concave = np.maximum(-turn * ink_left, 0.0)   # turning away from the ink
    cum = np.concatenate([[0.0], np.cumsum(concave)])  # cum[i] = concave turning before sample i
    total = cum[-1]
    out = rho.copy()
    if not limited.any():
        return out
    # any sample may lend (the middle of a stroke end measures the stroke well even
    # though its circle is stopped by the stroke's own sides); only bend-limited
    # samples receive, so a genuinely thin place is never raised
    lender = rho
    max_reach = int(np.ceil(LEND_REACH * rho.max() / SAMPLE_STEP)) + 2
    pos = np.arange(n)
    for k in range(1, min(max_reach, n // 2) + 1):
        for direction in (1, -1):
            j = (pos + direction * k) % n
            d = np.abs(arc[j] - arc)
            d = np.minimum(d, clen - d)
            if direction == 1:
                between = np.where(j > pos, cum[j] - cum[pos + 1], total - cum[pos + 1] + cum[j])
            else:
                between = np.where(j < pos, cum[pos] - cum[j + 1], total - cum[j + 1] + cum[pos])
            ok = limited & (d <= LEND_REACH * lender[j]) & (between <= CONCAVE_BARRIER_DEG)
            out = np.where(ok & (lender[j] > out), lender[j], out)
    return out


def _chords(model: GlyphModel, reach: float) -> np.ndarray:
    """Distance from each sample straight along its inward normal to the next
    outline crossing (inf when it is further than `reach`)."""
    P, N, M = model.P, model.N, len(model.P)
    nxt = np.empty(M, dtype=int)
    for ci in range(len(model.contours)):
        idx = np.flatnonzero(model.cid == ci)
        nxt[idx] = np.roll(idx, -1)
    E = P[nxt] - P                       # segment from each sample to the next
    out = np.full(M, np.inf)
    for rows, cand in _neighbourhoods(P, reach + 2 * SAMPLE_STEP):
        p = P[rows, None, :]
        n = N[rows, None, :]
        Ec = E[cand][None, :, :]
        w = P[cand][None, :, :] - p
        denom = n[..., 0] * Ec[..., 1] - n[..., 1] * Ec[..., 0]
        safe = np.where(np.abs(denom) > 1e-12, denom, np.nan)
        tray = (w[..., 0] * Ec[..., 1] - w[..., 1] * Ec[..., 0]) / safe
        tseg = (w[..., 0] * n[..., 1] - w[..., 1] * n[..., 0]) / safe
        hit = (tray > 0.5) & (tseg >= 0) & (tseg <= 1)
        out[rows] = np.where(hit, tray, np.inf).min(axis=1)
    out[out > reach] = np.inf
    return out


# ---------------------------------------------------------------- offsetting

def _collapse_consumed(c: Contour, target: list, lines: list) -> None:
    """Merge the ends of short segments that thinning turned backwards.

    A tiny bevel between two convex corners is swallowed by the offset (as in
    true erosion): both its ends go to the meeting point of the neighbouring
    sides. Points are kept (the segment becomes zero-length), so the outline
    stays compatible with the source.
    """
    nn = len(c.nodes)
    for _ in range(3):
        changed = False
        for k in range(nn):
            kb = (k + 1) % nn
            A, B = c.nodes[k], c.nodes[kb]
            if A.index is None or B.index is None:
                continue
            ox, oy = B.x - A.x, B.y - A.y
            nx, ny = target[kb][0] - target[k][0], target[kb][1] - target[k][1]
            if ox * nx + oy * ny >= 0 or (nx == 0 and ny == 0):
                continue
            p_in, t_in = lines[k][0], A.tin
            p_out, t_out = lines[kb][2], B.tout
            pt = _intersect(p_in, t_in, p_out, t_out)
            mid = ((target[k][0] + target[kb][0]) / 2, (target[k][1] + target[kb][1]) / 2)
            if pt is None or math.hypot(pt[0] - mid[0], pt[1] - mid[1]) > \
                    MITER_LIMIT * math.hypot(ox, oy) + 2 * math.hypot(nx, ny) + 2.0:
                pt = mid
            target[k] = target[kb] = pt
            changed = True
        if not changed:
            break


def _along(p, a, b):
    """Position of p projected on the chord a-b (0 at a, 1 at b)."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    if L2 < 1e-6:
        return None
    return ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L2


def _convex(node: Node, sign: float) -> bool:
    """A turn toward the ink (ink lies right of travel when sign is +1)."""
    cross = node.tin[0] * node.tout[1] - node.tin[1] * node.tout[0]
    return cross * sign < 0


def _r_along(n, rx: float, ry: float) -> float:
    return rx * n[0] * n[0] + ry * n[1] * n[1]


def _delta(rho: float, n, rx: float, ry: float) -> float:
    return (1.0 - _r_along(n, rx, ry)) * rho


def _ray(model: GlyphModel, origin, direction, reach: float = 1e9) -> float:
    """Distance from origin along direction to the next outline crossing."""
    P = model.P
    nxt = np.empty(len(P), dtype=int)
    for ci in range(len(model.contours)):
        idx = np.flatnonzero(model.cid == ci)
        nxt[idx] = np.roll(idx, -1)
    E = P[nxt] - P
    w = P - np.asarray(origin)
    dx, dy = direction
    denom = dx * E[:, 1] - dy * E[:, 0]
    safe = np.where(np.abs(denom) > 1e-12, denom, np.nan)
    tray = (w[:, 0] * E[:, 1] - w[:, 1] * E[:, 0]) / safe
    tseg = (w[:, 0] * dy - w[:, 1] * dx) / safe
    hit = (tray > 0.5) & (tseg >= 0) & (tseg <= 1)
    d = float(np.where(hit, tray, np.inf).min()) if len(P) else np.inf
    return min(d, reach)


def thin(model: GlyphModel, rx: float, ry: float, strength: float = 1.0) -> np.ndarray:
    """New point coordinates with strokes thinned to rx (vertical stems) / ry (horizontals)."""
    assert model.rho is not None, "measure_thickness first"
    rx = 1.0 - (1.0 - rx) * strength
    ry = 1.0 - (1.0 - ry) * strength
    new = model.coords.copy()
    rho = model.rho
    for c in model.contours:
        nn = len(c.nodes)
        sg = c.sign
        target = []          # new position of every node (implied ones too)
        lines = []           # (offset point on incoming line, tin, offset point on outgoing line, tout)
        for node in c.nodes:
            r = rho[node.sample]
            n_in = (sg * node.tin[1], -sg * node.tin[0])
            n_out = (sg * node.tout[1], -sg * node.tout[0])
            d_in, d_out = _delta(r, n_in, rx, ry), _delta(r, n_out, rx, ry)
            p_in = (node.x + d_in * n_in[0], node.y + d_in * n_in[1])
            p_out = (node.x + d_out * n_out[0], node.y + d_out * n_out[1])
            lines.append((p_in, node.tin, p_out, node.tout))
            if node.corner and _convex(node, sg):
                # convex corner: stays sharp, at the meeting of the two offset sides
                pt = _intersect(p_in, node.tin, p_out, node.tout)
                lim = MITER_LIMIT * max(d_in, d_out, 1e-6)
                if pt is None:
                    pt = ((p_in[0] + p_out[0]) / 2, (p_in[1] + p_out[1]) / 2)
                dx, dy = pt[0] - node.x, pt[1] - node.y
                dist = math.hypot(dx, dy)
                if dist > lim:
                    pt = (node.x + dx / dist * lim, node.y + dy / dist * lim)
            elif node.corner:
                # concave corner (notch, crotch): to the meeting point of the two
                # offset sides, so the sides stay parallel - but never further than
                # (1-r) of half the ink straight ahead along the bisector, so a notch
                # cannot cut through a thin neck behind it
                b = _unit(n_in[0] + n_out[0], n_in[1] + n_out[1]) or n_out
                d = (d_in + d_out) / 2
                if node.bis_chord is None:
                    node.bis_chord = _ray(model, (node.x, node.y), b)
                allowed = max(d, (1.0 - _r_along(b, rx, ry)) * node.bis_chord / 2)
                pt = _intersect(p_in, node.tin, p_out, node.tout)
                if pt is None:
                    pt = (node.x + d * b[0], node.y + d * b[1])
                dx, dy = pt[0] - node.x, pt[1] - node.y
                dist = math.hypot(dx, dy)
                lim = min(allowed, MITER_LIMIT * max(d_in, d_out, 1e-6))
                if dist > lim:
                    pt = (node.x + dx / dist * lim, node.y + dy / dist * lim)
            else:
                t = _unit(node.tin[0] + node.tout[0], node.tin[1] + node.tout[1]) or node.tout
                n = (sg * t[1], -sg * t[0])
                d = _delta(r, n, rx, ry)
                pt = (node.x + d * n[0], node.y + d * n[1])
            target.append(pt)

        _collapse_consumed(c, target, lines)
        for node, pt in zip(c.nodes, target):
            if node.index is not None:
                new[node.index] = pt

        for k in range(nn):
            q_idx = c.ctrls[k]
            if q_idx is None:
                continue
            kb = (k + 1) % nn
            A, B = c.nodes[k], c.nodes[kb]
            pa, ta = lines[k][2], lines[k][3]
            pb, tb = lines[kb][0], lines[kb][1]
            Q = model.coords[q_idx]
            # the meeting point of the offset tangents is only trustworthy when the
            # tangents differ enough; for flatter curves it slides wildly
            q_new = None
            if abs(ta[0] * tb[1] - ta[1] * tb[0]) > TANGENT_SIN:
                q_new = _intersect(pa, ta, pb, tb)
            # where the curve's middle should go
            mi = c.mids[k]
            Mx = (A.x + 2 * Q[0] + B.x) / 4
            My = (A.y + 2 * Q[1] + B.y) / 4
            nm = model.N[mi]
            dm = _delta(rho[mi], nm, rx, ry)
            m_target = (Mx + dm * nm[0], My + dm * nm[1])
            at, bt = target[k], target[kb]
            moved_a = math.hypot(at[0] - A.x, at[1] - A.y)
            moved_b = math.hypot(bt[0] - B.x, bt[1] - B.y)
            if q_new is not None and math.hypot(q_new[0] - Q[0], q_new[1] - Q[1]) > \
                    MITER_LIMIT * max(moved_a, moved_b, abs(dm)) + 1.0:
                q_new = None  # the meeting point runs away
            if q_new is not None:
                # the off-curve point must keep its place between the two ends
                s0 = _along(Q, (A.x, A.y), (B.x, B.y))
                s1 = _along(q_new, at, bt)
                if s0 is not None and s1 is not None and (
                        abs(s1 - s0) > 0.3
                        or s1 < min(0.0, s0) - 0.02 or s1 > max(1.0, s0) + 0.02):
                    q_new = None
            if q_new is None:
                # (nearly) straight: carry the off-curve point with its two ends,
                # following the nearer end more (a corner can slide past it)
                s = _along(Q, (A.x, A.y), (B.x, B.y))
                s = 0.5 if s is None else min(1.0, max(0.0, s))
                q_new = (Q[0] + (1 - s) * (at[0] - A.x) + s * (bt[0] - B.x),
                         Q[1] + (1 - s) * (at[1] - A.y) + s * (bt[1] - B.y))
            # put the curve's middle at its offset distance, correcting only across
            # the curve (the ends may legitimately have slid along it)
            mx = (at[0] + 2 * q_new[0] + bt[0]) / 4
            my = (at[1] + 2 * q_new[1] + bt[1]) / 4
            err = (m_target[0] - mx) * nm[0] + (m_target[1] - my) * nm[1]
            if abs(err) > MID_TOLERANCE:
                q_new = (q_new[0] + 2 * err * nm[0], q_new[1] + 2 * err * nm[1])
            new[q_idx] = q_new
    return new
