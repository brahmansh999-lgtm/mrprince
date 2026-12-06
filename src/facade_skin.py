"""FACADE OPTION A - continuous blended skin over the SOUTH and WEST faces.

Design model
------------
* Guide line in plan: the outer envelope of the building (slabs + FF balcony edge + SF
  terrace edge), offset by `skin.gap` and smoothed. It runs from the SE end of the front,
  round the SW corner, up the west side to the NW corner.  `s` = distance along it.
* The facade is designed on the UNROLLED elevation (s, z):
    - skyline with pointed peaks (sails),
    - lens recesses, generated from every plan opening that looks out through the skin
      (so every shell opening lines up with a real opening), plus designed feature lenses,
    - ribbons: bands that stand proud of the skin and blend into it,
    - planter ledges with troughs.
* Everything is a smooth signed-distance field; unions are SMOOTH (blend radius), edges are
  rounded (edge radius). Marching cubes -> Taubin smoothing -> decimation -> closed mesh.

    python facade_skin.py            -> build/FACADE_A.npz + build/FACADE_A_meta.json
    python facade_skin.py --dev      -> also build/_skin_development.png (design canvas)
"""
import json, math, sys, time

import numpy as np
import shapely
import trimesh
from scipy.interpolate import PchipInterpolator
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from facade_geom import BUILD, CHECKS, L, levels, load_params, outer_edge, opt_file


# ----------------------------------------------------------------------------- guide
def envelope():
    from export_glb import load_solids
    from geom3d import to_shapely
    sl = [to_shapely(s["profile"]) for s in load_solids(["MASSING"]) if s["layer"].endswith("Slab")]
    E = [outer_edge("FF"), outer_edge("SF")]
    env = unary_union(sl + [e.buffer(1) for e in E]).buffer(70, join_style=1).buffer(-70, join_style=1)
    env = max(getattr(env, "geoms", [env]), key=lambda g: g.area)
    return Polygon(env.exterior)


def guide(sk):
    env = envelope()
    gap, sm = L(sk["gap"]), L(sk["plan_smoothing"])
    ring = env.buffer(gap, join_style=1).buffer(-sm, join_style=1).buffer(sm, join_style=1)
    ring = Polygon(ring.exterior)
    ext = LineString(ring.exterior.coords)
    a = ext.project(Point(*sk["start"]))
    b = ext.project(Point(*sk["end"]))
    # walk the way that passes the SW corner
    via = ext.project(Point(*sk["via"]))
    if (a <= via <= b) or (b <= via <= a):
        g = substring(ext, a, b)
    else:                                            # wrap through the ring start
        g1, g2 = (substring(ext, a, ext.length), substring(ext, 0, b)) if a > b else \
                 (substring(ext, b, ext.length), substring(ext, 0, a))
        g = LineString(list(g1.coords) + list(g2.coords)[1:])
    c = np.array(g.coords)
    if np.hypot(*(c[0] - np.array(sk["start"]))) > np.hypot(*(c[-1] - np.array(sk["start"]))):
        c = c[::-1]
    g = LineString(c)
    g = g.simplify(0.25)
    return env, ring, g


def sf_footprint():
    """Built SF volume in plan: SF walls + glazing + enclosed rooms (terraces / landscape excluded),
    closed. The `wrap` options lay the shell onto these walls above the SF floor."""
    from export_glb import load_solids
    from geom3d import to_shapely
    S = load_solids(["SF"])
    W = [to_shapely(s["profile"]).buffer(1) for s in S if s["layer"] in ("SF::Walls", "SF::Glazing", "SF::Frames")]
    R = [to_shapely(s["profile"]) for s in S if s["layer"] == "SF::Rooms"
         and not any(k in s["attrs"].get("room", "") for k in ("TERRACE", "LANDSCAPE"))]
    U = unary_union(W + R).buffer(30, join_style=2).buffer(-30, join_style=2)
    return unary_union([Polygon(g.exterior) for g in getattr(U, "geoms", [U]) if g.area > 50 * 144])


def sf_slab():
    """SF floor slab (the terraces the wrapped shell crosses), voids included."""
    from export_glb import load_solids
    from geom3d import to_shapely
    return unary_union([to_shapely(s["profile"]) for s in load_solids(["MASSING"]) if s["layer"] == "SF::Slab"])


def decks():
    """Balcony / terrace decks the plans draw but the base model does not: the area between
    each slab outline and its wavy FF / SF edge (internal voids excluded)."""
    from export_glb import load_solids
    from geom3d import to_shapely
    sl = {s["layer"]: to_shapely(s["profile"]) for s in load_solids(["MASSING"]) if s["layer"].endswith("Slab")}
    out = {}
    for F in ("FF", "SF"):
        slab = sl[f"{F}::Slab"]
        solid = unary_union([Polygon(g.exterior) for g in getattr(slab, "geoms", [slab])])
        e = outer_edge(F)
        clo = unary_union([solid, e.buffer(1)]).buffer(70, join_style=1).buffer(-70, join_style=1)
        d = clo.difference(solid.buffer(0.5))
        parts = [g for g in getattr(d, "geoms", [d]) if g.area > 400 and g.intersects(e.buffer(4))]
        out[F] = unary_union(parts).buffer(1.0)                 # 1" overlap into the slab edge
    return out


def landmarks(g):
    pts = {"SE end": (836, 185), "entrance": (512, 300), "drum S": (372, 255), "SW corner": (60, 470),
           "dining arc W": (130, 950), "kitchen W": (125, 1200), "NW end": (125, 1500)}
    return {k: round(g.project(Point(p)), 1) for k, p in pts.items()}


# ----------------------------------------------------------------------------- openings
def projected_openings(g, ring, lv, max_dist=144.0):
    """Every outward-facing plan opening whose view line crosses the guide -> (s0, s1, z0, z1, dist)."""
    from facade_checks import outward_openings
    out = []
    for face in (np.array([0.0, -1.0]), np.array([-1.0, 0.0])):
        for op in outward_openings(face):
            ss, ds = [], []
            for p, n in zip(op["pts"], op["nrm"]):
                ray = LineString([p, p + n * 600])
                hit = ray.intersection(g)
                if hit.is_empty:
                    continue
                hp = min(getattr(hit, "geoms", [hit]), key=lambda h: Point(p).distance(h))
                if Point(p).distance(hp) > max_dist:     # glass far behind the skin: no auto lens
                    continue
                ss.append(g.project(hp))
                ds.append(Point(p).distance(hp))
            if ss:
                keep = [i for i, d in enumerate(ds) if d <= min(ds) + 60]
                ss, ds = [ss[i] for i in keep], [ds[i] for i in keep]
            if len(ss) >= max(1, len(op["pts"]) // 4):
                out.append(dict(id=op["id"], floor=op["floor"], kind=op["kind"], s0=min(ss), s1=max(ss),
                                z0=op["z0"], z1=op["z1"], dist=float(np.median(ds))))
    seen, uniq = set(), []
    for o in sorted(out, key=lambda o: o["id"]):
        if o["id"] not in seen:
            seen.add(o["id"])
            uniq.append(o)
    return uniq


def lens_rects(ops, sk, lv):
    """Merge projected openings on the same floor into lens rectangles in (s, z)."""
    guard = L(sk["setback_guard"])
    extra = L(sk["setback_extra_top"])
    setback = L(sk["setback_distance"])
    rects = []
    for o in ops:
        z0, z1 = o["z0"], o["z1"]
        F = o["floor"]
        if o["dist"] > setback and F != "GF":         # glass set back behind a balcony / terrace:
            z0 = max(z0, lv[F] + guard)               #   keep a guard-height parapet at the edge
            z1 = z1 + extra                           #   and open the lens higher for the view
        rects.append([o["s0"], o["s1"], z0, z1, F, [o["id"]]])
    merge = L(sk["lens_merge_gap"])
    rects.sort(key=lambda r: (r[4], r[0]))
    out = []
    for r in rects:
        for q in out:
            if q[4] == r[4] and r[0] <= q[1] + merge and q[0] <= r[1] + merge:
                q[0], q[1], q[2], q[3] = min(q[0], r[0]), max(q[1], r[1]), min(q[2], r[2]), max(q[3], r[3])
                q[5] += r[5]
                break
        else:
            out.append(list(r))
    # second pass: merging may have created new overlaps
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if a[4] == b[4] and a[0] <= b[1] + merge and b[0] <= a[1] + merge:
                    a[0], a[1], a[2], a[3] = min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3])
                    a[5] += b[5]
                    out.pop(j)
                    changed = True
                    break
            if changed:
                break
    return out


# ----------------------------------------------------------------------------- 2D shapes in (s, z)
def lens_from_rect(r, ms, mz, tilt, taper=2.2):
    """Lens = full height over the opening (+ margins), then pointed parabolic tips.
    Returns dict(c, a, T, B, th): core half-length a, tip length T, half-height B."""
    s0, s1, z0, z1 = r[:4]
    c = np.array([(s0 + s1) / 2, (z0 + z1) / 2])
    th = math.radians(tilt)
    R = np.array([[math.cos(th), math.sin(th)], [-math.sin(th), math.cos(th)]])
    corners = np.array([[s0 - ms, z0 - mz], [s1 + ms, z0 - mz], [s1 + ms, z1 + mz], [s0 - ms, z1 + mz]]) - c
    uv = np.abs(corners @ R.T)
    B = uv[:, 1].max() / 0.92
    T = taper * B
    a = max(0.0, uv[:, 0].max() - 0.283 * T)          # w(u) >= 0.92 at the corners
    return dict(c=c.tolist(), a=float(a), T=float(T), B=float(B), th=th, A=float(a + T))


def lens_sdf(S, Z, ln):
    """Approximate signed distance (negative inside) of a pointed lens."""
    c, a, T, B, th = np.array(ln["c"]), ln["a"], ln["T"], ln["B"], ln["th"]
    du, dv = S - c[0], Z - c[1]
    u = np.abs(math.cos(th) * du + math.sin(th) * dv)
    v = np.abs(-math.sin(th) * du + math.cos(th) * dv)
    t = np.clip((u - a) / T, 0, 1)
    w = 1 - t * t
    dw = np.where((u > a) & (u < a + T), -2 * t / T, 0.0)
    d_side = (v - B * w) / np.sqrt(1 + (B * dw) ** 2)
    d_tip = np.hypot(u - (a + T), v)
    return np.where(u >= a + T, d_tip, d_side)


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def ribbon(name, P, follow=False, sky=None):
    """Ribbon centre-line in (s, z): C2 spline through the points (chord-length parameter),
    sampled every ~1"; H and proud interpolated along it (PCHIP)."""
    from scipy.interpolate import make_interp_spline
    from scipy.spatial import cKDTree
    t = np.concatenate([[0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
    k = min(3, len(P) - 1)
    fs = make_interp_spline(t, P[:, 0], k=k)
    fz = make_interp_spline(t, P[:, 1], k=k)
    tt = np.linspace(0, t[-1], max(50, int(t[-1])))
    C = np.column_stack([fs(tt), fz(tt)])
    H = np.maximum(PchipInterpolator(t, P[:, 2])(tt), 0.0)
    PR = PchipInterpolator(t, P[:, 3])(tt)
    hmax = float(H.max())
    return dict(name=name, C=C, H=H, PR=PR, tree=cKDTree(C), hmax=hmax, follow=follow,
                smin=float(C[:, 0].min() - hmax), smax=float(C[:, 0].max() + hmax))


def _rect_dist(P, r):
    """Distance from points P (n,2) in (s, z) to the rectangle r = (s0, s1, z0, z1); 0 inside."""
    ds = np.maximum(np.maximum(r[0] - P[:, 0], P[:, 0] - r[1]), 0.0)
    dz = np.maximum(np.maximum(r[2] - P[:, 1], P[:, 1] - r[3]), 0.0)
    return np.hypot(ds, dz)


def _arclen(C):
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(C, axis=0).T))])


def _taper(H, t, at_start, at_end, Lt):
    """Narrow H to a pointed tip over the last Lt inches at the chosen ends (smoothstep)."""
    H = H.copy()
    for on, d in ((at_start, t - t[0]), (at_end, t[-1] - t)):
        if on:
            u = np.clip(d / max(Lt, 1e-6), 0.0, 1.0)
            H *= np.sqrt(u * u * (3 - 2 * u))
    return H


def trim_bands(bands, keep_out, sky, L_skin, prm_trim):
    """Plan wins, cleanly: a ribbon that would run through an opening's clear zone is stopped short of it
    and given a rounded end (or tapered to a point, trim.end: point) instead of being sliced off flat by
    the carve. Ends left hanging in mid-air (e.g. a post whose wave was removed) are treated the same; scraps shorter than
    `min_run`, and pieces shorter than `min_free` that touch nothing (ground, another band, the crown),
    are dropped. Works in the unrolled elevation (s, z); the 3D carve still runs afterwards as the
    guarantee. Returns the new band list and a log."""
    pad = float(prm_trim.get("pad", 3.0))
    Lt = float(prm_trim.get("taper", 48.0))
    min_run = float(prm_trim.get("min_run", 96.0))
    min_free = float(prm_trim.get("min_free", 300.0))
    min_w = float(prm_trim.get("min_width", 18.0))
    ramp = float(prm_trim.get("ramp", 30.0))
    runs, log = [], []
    from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d
    for b in bands:
        C, H, PR = b["C"].copy(), b["H"].copy(), b["PR"]
        bad = np.zeros(len(C), bool)
        if not b["follow"] and keep_out:                     # the crown follows the skyline: never trimmed
            T = np.gradient(C, axis=0)
            flat = np.abs(T[:, 1]) <= np.abs(T[:, 0])        # mostly horizontal samples
            lo, hi = C[:, 1] - H / 2, C[:, 1] + H / 2
            nlo, nhi = lo.copy(), hi.copy()
            for k in np.where(flat)[0]:                      # horizontal: keep the largest clear strip
                blk = [(r[2] - pad, r[3] + pad) for r in keep_out if r[0] - pad <= C[k, 0] <= r[1] + pad]
                if not blk:
                    continue
                free = [(lo[k], hi[k])]
                for z0, z1 in blk:
                    free = [q for a, b_ in free for q in ((a, min(b_, z0)), (max(a, z1), b_)) if q[1] > q[0]]
                if not free:
                    bad[k] = True
                    continue
                a, b_ = max(free, key=lambda q: q[1] - q[0])
                nlo[k], nhi[k] = a, b_
            # smooth ramps that only ever narrow: widen the cut by the ramp, then soften it
            w = max(3, int(ramp))
            nlo = np.maximum(nlo, gaussian_filter1d(maximum_filter1d(nlo, w), w / 4))
            nhi = np.minimum(nhi, gaussian_filter1d(minimum_filter1d(nhi, w), w / 4))
            changed = (nlo > lo + 0.5) | (nhi < hi - 0.5)
            narrow = flat & ((nhi - nlo) < np.minimum(min_w, H))
            bad |= narrow & changed
            keep = flat & ~bad
            C[keep, 1] = (nlo[keep] + nhi[keep]) / 2
            H[keep] = (nhi[keep] - nlo[keep])
            for r in keep_out:                                # steep (posts): stop short of the zone
                bad |= (~flat) & (_rect_dist(C, r) < H / 2 + pad)
            if changed.any() or bad.any():
                log.append(f"{b['name']}: narrowed over {int((changed & ~bad).sum())}\", "
                           f"removed {int(bad.sum())}\" inside opening clear zones")
        i = 0
        while i < len(C):
            if bad[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(C) and not bad[j + 1]:
                j += 1
            runs.append(dict(name=b["name"], C=C[i:j + 1], H=H[i:j + 1], PR=PR[i:j + 1], follow=b["follow"],
                             cut=(i > 0, j < len(C) - 1)))
            i = j + 1
    for r in runs:
        r["len"] = float(_arclen(r["C"])[-1]) if len(r["C"]) > 1 else 0.0
    runs = [r for r in runs if r["len"] >= min_run or r["follow"]]

    def anchored(r, k, others):
        """Is sample k of run r held by the ground, the skin ends, the skyline or another run?"""
        c, h = r["C"][k], r["H"][k]
        if c[1] - h / 2 <= 6.0 or c[0] <= 6.0 or c[0] >= L_skin - 6.0:
            return True
        if c[1] + h / 2 >= float(sky(np.array([c[0]]))[0]) - 6.0:
            return True
        for o in others:
            if o is r:
                continue
            d = np.hypot(*(o["C"] - c).T)
            if (d < o["H"] / 2 + max(h / 4, 2.0)).any():
                return True
        return False

    for _ in range(2):                                         # removing a run can free another one
        keep = []
        for r in runs:
            if r["follow"]:
                keep.append(r)
                continue
            hold = [anchored(r, k, runs) for k in range(0, len(r["C"]), 6)]
            if not any(hold) and r["len"] < min_free:
                log.append(f"{r['name']}: dropped a {r['len'] / 12:.0f}' piece that touches nothing")
                continue
            keep.append(r)
        runs = keep
    out = []
    pointed = prm_trim.get("end", "round") == "point"
    for r in runs:
        if not r["follow"] and pointed:
            t = _arclen(r["C"])
            a0 = r["cut"][0] or not anchored(r, 0, runs)
            a1 = r["cut"][1] or not anchored(r, len(r["C"]) - 1, runs)
            r["H"] = _taper(r["H"], t, a0, a1, min(Lt, 0.4 * t[-1]))
        out.append(ribbon_from_samples(r["name"], r["C"], r["H"], r["PR"], r["follow"]))
    return out, log


def ribbon_from_samples(name, C, H, PR, follow=False):
    from scipy.spatial import cKDTree
    hmax = float(H.max()) if len(H) else 0.0
    return dict(name=name, C=C, H=H, PR=PR, tree=cKDTree(C), hmax=hmax, follow=follow,
                smin=float(C[:, 0].min() - hmax), smax=float(C[:, 0].max() + hmax))


def trim_planters(planters, ops, min_len=60.0, margin=12.0):
    """Planter ledges never cross glass: each ledge loses the stretch in front of any opening whose
    height overlaps the ledge (its band may have been trimmed there, so it would float across the
    glass), and splits into separate ledges; pieces under `min_len` are dropped."""
    out, log = {}, []
    for name, p in planters.items():
        zr = L(p["rim"]) if isinstance(p["rim"], str) else float(p["rim"])
        za = zr - L(p["height"])
        segs = [tuple(map(float, p["s"]))]
        for o in ops:
            if o["z1"] < za or o["z0"] > zr:
                continue
            a, b = o["s0"] - margin, o["s1"] + margin
            segs = [q for s0, s1 in segs for q in ((s0, min(s1, a)), (max(s0, b), s1)) if q[1] - q[0] > 1]
        segs = [q for q in segs if q[1] - q[0] >= min_len]
        if segs != [tuple(map(float, p["s"]))]:
            log.append(f"planter {name}: kept {[(round(a), round(b)) for a, b in segs]} of s {p['s']} (clear of glass)")
        for k, (a, b) in enumerate(segs):
            out[name if k == 0 else f"{name}_{k + 1}"] = dict(p, s=[a, b])
    return out, log


def keep_out_from_zones(zones, g, prm, margin):
    """(s0, s1, z0, z1) of the exact 3D clearance zones the carve uses, where they reach the band of the
    skin (guide line to front face + rim), projected onto the unrolled elevation."""
    sk = prm["skin"]
    reach = L(sk["depth_out"]) + L(sk.get("rim_depth", "0'-8\"")) + 6.0
    band = g.buffer(reach, cap_style="flat").union(g.buffer(L(sk["gap"]) + L(sk["back_overlap"]) + 2))
    out = []
    for poly, z0, z1 in zones:
        hit = poly.intersection(band)
        if hit.is_empty or hit.area < 1:
            continue
        pts = []
        for q in getattr(hit, "geoms", [hit]):
            if hasattr(q, "exterior"):
                pts += list(q.exterior.coords)
        if not pts:
            continue
        ss = shapely.line_locate_point(g, shapely.points(np.array(pts)))
        out.append((float(ss.min()) - margin, float(ss.max()) + margin, z0 - margin * 0.5, z1 + margin * 0.5))
    # cuts that nearly meet side by side: bridge the gap at their common height, or the shell between
    # them is left as a thin drip
    gap = L(sk.get("zone_bridge", "2'-6\"")) + 2 * margin
    extra = []
    for i in range(len(out)):
        for j in range(len(out)):
            a, b = out[i], out[j]
            z0, z1 = max(a[2], b[2]), min(a[3], b[3])
            if i != j and z1 - z0 >= 12 and 0 < b[0] - a[1] < gap:
                extra.append((a[1] - 6, b[0] + 6, z0, z1))
    return out + extra


def keep_out_rects(ops, prm):
    """(s0, s1, z0, z1) of each opening's clear zone where it reaches the skin face, in the unrolled
    elevation: the opening's width + side margin, its sill-to-head height (the same zones the carve uses)."""
    r, sk = prm["rules"], prm["skin"]
    tol = L(sk.get("carve_tolerance", "1'-0\""))
    reach_face = L(sk["gap"]) + L(sk["depth_out"]) + L(sk.get("rim_depth", "0'-8\""))
    m = 6.0 + float(prm["skin"].get("trim_margin", 6.0))
    out = []
    for o in ops:
        c = (L(r["clear_door"]) if o["kind"] == "door" else L(r["clear_window"])) + tol
        if o["dist"] - reach_face > c + 6.0:                   # zone stops short of the skin
            continue
        out.append((o["s0"] - m, o["s1"] + m, o["z0"] + 1.0, o["z1"] - 1.0))
    return out


class Curve:
    """z(s) or value(s) from control points; pointed (C0) at listed cusp indices, PCHIP elsewhere."""

    def __init__(self, pts, cusps=()):
        P = np.array(pts, float)
        o = np.argsort(P[:, 0])
        P = P[o]
        self.parts = []
        idx = sorted(set([0, len(P) - 1] + [i for i in range(len(P)) if any(abs(P[i, 0] - c) < 1e-6 for c in cusps)]))
        for a, b in zip(idx[:-1], idx[1:]):
            seg = P[a:b + 1]
            f = PchipInterpolator(seg[:, 0], seg[:, 1]) if len(seg) > 2 else \
                (lambda x, s=seg: np.interp(x, s[:, 0], s[:, 1]))
            self.parts.append((seg[0, 0], seg[-1, 0], f))
        self.lo, self.hi = P[0], P[-1]

    def __call__(self, s):
        s = np.asarray(s, float)
        out = np.interp(s, [self.lo[0], self.hi[0]], [self.lo[1], self.hi[1]])
        for a, b, f in self.parts:
            m = (s >= a) & (s <= b)
            if m.any():
                out[m] = f(s[m])
        out[s < self.lo[0]] = self.lo[1]
        out[s > self.hi[0]] = self.hi[1]
        return out


# ----------------------------------------------------------------------------- the field
class Skin:
    def __init__(self, prm):
        self.prm = prm
        self.sk = sk = prm["skin"]
        self.lv = levels()
        self.env, self.ring, self.g = guide(sk)
        self.L = self.g.length
        peaks = {f"peak_{k}": L(v) for k, v in prm["peaks"].items()}
        sub = lambda v: peaks[v] if isinstance(v, str) and v in peaks else (L(v) if isinstance(v, str) else v)
        self.sky = Curve([[sub(a), sub(b)] for a, b in sk["skyline"]], cusps=[sub(c) for c in sk.get("cusps", [])])
        self.ops = projected_openings(self.g, self.ring, self.lv, L(sk["lens_max_distance"]))
        self.rects = lens_rects(self.ops, sk, self.lv)
        ms, mz = L(sk["lens_margin_s"]), L(sk["lens_margin_z"])
        tilts = sk.get("lens_tilt", {})
        self.lenses = []
        for r in (self.rects if sk.get("auto_lenses", True) else []):
            t = float(tilts.get(r[4], 0.0)) * (1 if (r[0] // 300) % 2 == 0 else -1)
            ln = lens_from_rect(r, ms, mz, t)
            ln["openings"], ln["floor"] = r[5], r[4]
            self.lenses.append(ln)
        for f in sk.get("feature_lenses", []):          # designed lenses (s0, s1, z0, z1, tilt)
            self.lenses.append(dict(lens_from_rect(f[:4] + ["X"], 0, 0, f[4] if len(f) > 4 else 0,
                                                   f[5] if len(f) > 5 else 2.2), openings=[], floor="feature"))
        for f in sk.get("design_lenses", []):           # overall extents tip-to-tip (s0, s1, z0, z1, tilt, taper)
            s0, s1, z0, z1 = map(float, f[:4])
            A, B = (s1 - s0) / 2, (z1 - z0) / 2
            T = min((f[5] if len(f) > 5 else 1.6) * B, A)
            self.lenses.append(dict(c=[(s0 + s1) / 2, (z0 + z1) / 2], a=A - T, T=T, B=B, A=A,
                                    th=math.radians(f[4] if len(f) > 4 else 0.0), openings=[], floor="design"))
        self.bands = []
        for name, b in sk.get("bands", {}).items():
            P = np.array(b["pts"], float)
            if b.get("follow_skyline"):                               # z = drop below the skyline
                ss = np.arange(P[0, 0], P[-1, 0] + 1, 20.0)
                cols = [np.interp(ss, P[:, 0], P[:, j]) for j in range(4)]
                P = np.column_stack([ss, self.sky(ss) - cols[2] / 2 - cols[1], cols[2], cols[3]])
            self.bands.append(ribbon(name, P, follow=bool(b.get("follow_skyline")), sky=self.sky))
        self.trim_log = []
        self.ko_holes = []
        tmode = (sk.get("trim") or {}).get("mode", "bridge")
        self.bridge = tmode == "bridge" and sk.get("carve_clearance", True)
        if self.bridge:
            # full coverage (architect, 06-12-26): every ribbon, panel and planter is kept whole and runs
            # its full length, passing in front of the glass where it crosses an opening's clear zone.
            # The clear zones are still checked and reported (facade_checks: BLOCKED / SCREENED).
            # trim.mode: stop  -> the earlier behaviour (ribbons stopped short of every clear zone)
            self.trim_log.append("shell kept whole: ribbons bridge the opening clear zones (trim.mode: bridge)")
        elif sk.get("trim_bands", True) and sk.get("carve_clearance", True):
            ko = keep_out_rects(self.ops, prm) + keep_out_from_zones(
                clearance_zones(prm), self.g, prm, L(sk.get("carve_blend", "9\"")))
            self.ko_holes = keep_out_from_zones(clearance_zones(prm), self.g, prm, L(sk.get("carve_blend", "9\"")))
            self.bands, self.trim_log = trim_bands(self.bands, ko, self.sky, self.L, sk.get("trim", {}))
        self.planters = sk.get("planters", {})
        if not self.bridge and sk.get("trim_bands", True) and sk.get("carve_clearance", True):
            self.planters, plog = trim_planters(self.planters, self.ops)
            self.trim_log += plog
        self.drive = [Polygon(p) for p in sk.get("drive_zones", [])]
        self.decks = decks() if sk.get("decks") else {}
        self.deck_t = {F: L(v) for F, v in (sk.get("decks") or {}).items()}
        self.drive_h = L(prm["rules"]["drive_headroom"])
        self.zones = clearance_zones(prm) if sk.get("carve_clearance", True) else []
        # blend radius of the clearance carve: rounds every cut edge (a 3" blend left thin horns
        # where two cuts nearly meet)
        self.carve_blend = L(sk.get("carve_blend", "9\""))
        so = sk.get("standoff") or [[0, 0], [self.L, 0]]
        so = np.array([[float(a), L(b) if isinstance(b, str) else float(b)] for a, b in so])
        self.standoff = PchipInterpolator(so[:, 0], so[:, 1], extrapolate=True)
        sg = sk.get("standoff_ground")                                   # stand-off at ground level (legs
        if sg:                                                           #   come back to the wall there)
            sg = np.array([[float(a), L(b) if isinstance(b, str) else float(b)] for a, b in sg])
            self.standoff_g = PchipInterpolator(sg[:, 0], sg[:, 1], extrapolate=True)
        else:
            self.standoff_g = self.standoff
        self.standoff_rise = L(sk.get("standoff_rise", "10'-0\""))
        # WRAP (options E / F): the shell lies on the real walls of the stepped house - on the FF face up
        # to the SF terrace parapet, then on the actual SF walls from the SF floor up - and never on a
        # terrace or slab. Ribbons keep their elevation coordinates, so FF and SF parts line up.
        self.wrap = sk.get("wrap") or None
        if self.wrap:
            w = self.wrap
            self.w_cap = self.lv["SF"] + L(w.get("ff_cap", "0\""))           # top of the FF-face skin
            self.w_rout = L(w.get("cap_round", "8\""))
            self.w_reach = L(w.get("reach", "45'-0\""))
            self.sf_foot = sf_footprint().buffer(L(sk["gap"]), join_style=1)
            self.sf_slab = sf_slab().buffer(L(sk["gap"]), join_style=2)
            self._terrace_map()
            # s of the front (south) part of the FF line as a function of plan X, for the SF walls
            smax_f = float(w.get("front_s_max", 1000))
            ss = np.linspace(0, min(smax_f, self.L), 800)
            xs = np.array([self.g.interpolate(v).x for v in ss])
            o = np.argsort(xs)
            xs, ss = xs[o], ss[o]
            keep = np.concatenate([[True], np.diff(xs) > 1e-6])
            self._fx, self._fs = xs[keep], ss[keep]
            self.g_front = substring(self.g, 0, min(smax_f, self.L))

    def _terrace_map(self, res=6.0):
        """Elevation coordinate s across the SF terraces, for the wrap. s is fixed on the terrace lip
        (= the FF line) and spread over the terrace as a harmonic field (Laplace, free edges elsewhere):
        its level lines run from the lip back to the SF walls and meet them square, so a ribbon that
        reaches the lip carries on across the terrace and lands on the wall without converging
        (radial projection would pinch everything behind the drum into one point)."""
        import scipy.sparse as sp
        from scipy.sparse.linalg import spsolve
        from scipy.ndimage import distance_transform_edt, label
        x0, y0, x1, y1 = self.ring.bounds
        xs, ys = np.arange(x0 - 12, x1 + 12, res), np.arange(y0 - 12, y1 + 12, res)
        X, Y = np.meshgrid(xs, ys, indexing="ij")
        x, y = X.ravel(), Y.ravel()
        P = shapely.points(x, y)
        inring = shapely.contains_xy(self.ring, x, y)
        dg = shapely.distance(P, self.g)
        sg = shapely.line_locate_point(self.g, P)
        # the terrace, plus the strip between the FF line and the SF slab edge where the SF slab is set
        # back from the FF balcony line (the ribbons bridge it)
        terr = inring & (shapely.contains_xy(self.sf_slab.buffer(24.0), x, y) | (dg <= 120.0)) & \
            ~shapely.contains_xy(self.sf_foot, x, y)
        lip = inring & (dg <= 3.0 * res) & (sg > 0.5) & (sg < self.L - 0.5)
        dom = (terr | lip).reshape(X.shape)
        lab, _ = label(dom)
        keep = np.unique(lab[lip.reshape(X.shape) & dom])
        dom &= np.isin(lab, keep[keep > 0]) & (dg.reshape(X.shape) <= self.w_reach)
        idx = -np.ones(X.shape, int)
        ii = np.argwhere(dom)
        idx[dom] = np.arange(len(ii))
        fix = lip.reshape(X.shape)[dom]
        sval = sg.reshape(X.shape)[dom]
        rows, cols, vals = [], [], []
        b = np.zeros(len(ii))
        nx, ny = X.shape
        for k, (i, j) in enumerate(ii):
            if fix[k]:
                rows.append(k); cols.append(k); vals.append(1.0); b[k] = sval[k]
                continue
            nb = [idx[a, c] for a, c in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1))
                  if 0 <= a < nx and 0 <= c < ny and idx[a, c] >= 0]
            rows.append(k); cols.append(k); vals.append(float(len(nb)) or 1.0)
            for m in nb:
                rows.append(k); cols.append(m); vals.append(-1.0)
        A = sp.csr_matrix((vals, (rows, cols)), shape=(len(ii), len(ii)))
        sol = spsolve(A, b)
        S = np.full(X.shape, np.nan)
        S[dom] = sol
        # extend the values a short way past the domain (onto the SF wall faces) by nearest neighbour
        d, (ai, aj) = distance_transform_edt(~dom, return_indices=True)
        Sx = S[ai, aj]
        self.tmap = dict(x0=xs[0], y0=ys[0], res=res, S=Sx, near=(d * res) <= 48.0, dom=dom)

    def front_s(self, x):
        out = np.interp(x, self._fx, self._fs)
        return np.where((x < self._fx[0]) | (x > self._fx[-1]), np.nan, out)

    def terrace_s(self, x, y):
        tm = self.tmap
        fi = (x - tm["x0"]) / tm["res"]
        fj = (y - tm["y0"]) / tm["res"]
        S = tm["S"]
        i0 = np.clip(np.floor(fi).astype(int), 0, S.shape[0] - 2)
        j0 = np.clip(np.floor(fj).astype(int), 0, S.shape[1] - 2)
        u, v = np.clip(fi - i0, 0, 1), np.clip(fj - j0, 0, 1)
        s = (S[i0, j0] * (1 - u) * (1 - v) + S[i0 + 1, j0] * u * (1 - v) + S[i0, j0 + 1] * (1 - u) * v
             + S[i0 + 1, j0 + 1] * u * v)
        ii = np.clip(np.rint(fi).astype(int), 0, S.shape[0] - 1)
        jj = np.clip(np.rint(fj).astype(int), 0, S.shape[1] - 1)
        return s, tm["near"][ii, jj]

    # 2D plan quantities
    def plan_fields(self, X, Y):
        P = shapely.points(X.ravel(), Y.ravel())
        dring = shapely.distance(P, self.ring.exterior)
        inside = shapely.contains_xy(self.ring, X.ravel(), Y.ravel())
        n = np.where(inside, -dring, dring)
        dg = shapely.distance(P, self.g)
        s = shapely.line_locate_point(self.g, P)
        valid = (dg <= dring + 0.75) & (s > 0.5) & (s < self.L - 0.5)
        self.nsf = None
        if self.wrap:
            # inside the FF line (the SF terraces and the SF wall faces): s from the terrace map
            dsf = shapely.distance(P, self.sf_foot.boundary)
            insf = shapely.contains_xy(self.sf_foot, X.ravel(), Y.ravel())
            nsf = np.where(insf, -dsf, dsf)
            _, near = self.terrace_s(X.ravel(), Y.ravel())
            wall_band = L(self.sk["depth_out"]) + L(self.sk.get("rim_depth", "0'-8\"")) + 24.0
            # only SF walls that face the street (outward normal within ~70 deg of south) and stand
            # behind a front terrace carry the shell
            G = nsf.reshape(X.shape)
            dx = float(X[1, 0] - X[0, 0]) if X.shape[0] > 1 else 1.0
            dy = float(Y[0, 1] - Y[0, 0]) if X.shape[1] > 1 else 1.0
            gx, gy = np.gradient(G, dx, dy)
            gn = np.hypot(gx, gy) + 1e-9
            facing = (-(gy / gn)).ravel() >= float(self.wrap.get("facing", 0.35))
            # elevation coordinate on the SF walls: the s of the FF line straight in front (same X, as
            # seen from the street), so every SF part sits exactly above its FF ribbon in the front view
            sx = self.front_s(X.ravel())
            dfront = shapely.distance(P, self.g_front)                   # behind the FRONT line only
            xmin = L(self.wrap.get("x_min", 0)) if isinstance(self.wrap.get("x_min"), str) else float(self.wrap.get("x_min", 0))
            front_in = inside & near & facing & np.isfinite(sx) & (dfront <= self.w_reach) & (X.ravel() >= xmin) & \
                (nsf > -L(self.sk["gap"]) - 12) & (nsf < wall_band)
            s = np.where(front_in, sx, s)
            valid = np.where(inside, front_in, valid)
            self.nsf = nsf.reshape(X.shape)
        drive = np.zeros(len(n), bool)
        for d in self.drive:
            drive |= shapely.contains_xy(d, X.ravel(), Y.ravel())
        shp = X.shape
        self.deck_d = {}
        for F, poly in self.decks.items():
            dd = shapely.distance(P, poly.boundary)
            ins = shapely.contains_xy(poly, X.ravel(), Y.ravel())
            self.deck_d[F] = np.where(ins, -dd, dd).reshape(shp)
        self.zone_d = []                                                 # opening clearance zones (plan SDF)
        for poly, z0, z1 in self.zones:
            dd = shapely.distance(P, poly.boundary)
            ins = shapely.contains_xy(poly, X.ravel(), Y.ravel())
            self.zone_d.append((np.where(ins, -dd, dd).reshape(shp), z0, z1))
        return n.reshape(shp), s.reshape(shp), valid.reshape(shp), drive.reshape(shp)

    def carve(self, f, Z, zones):
        """Plan wins: clear the 4'-0" (window) / 6'-0" (door) zone in front of every real opening."""
        Zb = Z[None, :]
        for d, z0, z1 in zones or []:
            if d.min() > 6:
                continue
            box = smax(d[:, None] * np.ones((1, Z.size)), np.abs(Zb - (z0 + z1) / 2) - (z1 - z0) / 2, 2.0)
            f = smax(f, -box, self.carve_blend)
        return f

    def field(self, n, s, Z, drive, deck=None, valid=None, zones=None, nsf=None):
        """SDF (negative = solid) for arrays n, s (per column) broadcast against Z."""
        sk = self.sk
        back = -(L(sk["gap"]) + L(sk["back_overlap"]))
        dout = L(sk["depth_out"])
        er = L(sk["edge_radius"])
        bl = L(sk["blend_radius"])
        n0 = n
        so = np.clip(self.standoff(s), 0.0, None)
        sg = np.clip(self.standoff_g(s), 0.0, None)
        u0 = np.clip(Z / self.standoff_rise, 0.0, 1.0)[None, :]
        so2 = sg[:, None] + (so - sg)[:, None] * u0 * u0 * (3 - 2 * u0)  # ground value -> full by standoff_rise
        n = n[:, None] - so2                                             # the shell stands off the slab edge
        s2 = s[:, None]
        Zb = Z[None, :]
        # elevation mask: below the skyline, above ground, minus lenses
        top = self.sky(s)[:, None]
        m2 = Zb - top
        m2 = smax(m2, -Zb - 8.0, er)                                     # runs 8" below ground; trimmed at 0
        ends = np.maximum(-s + 1.0, s - (self.L - 1.0))[:, None]        # rounded ends of the skin
        m2 = smax(m2, np.broadcast_to(ends, m2.shape), er)
        holes = np.full(m2.shape, 1e3)
        for ln in self.lenses:
            c = ln["c"]
            ext = ln["A"] + ln["B"] + 40
            sel = np.abs(s - c[0]) < ext
            if not sel.any():
                continue
            d = lens_sdf(np.broadcast_to(s2[sel], (sel.sum(), Z.size)), np.broadcast_to(Zb, (sel.sum(), Z.size)), ln)
            holes[sel] = smin(holes[sel], d, bl * 0.5)
        # opening clear zones cut out of the elevation too, as rounded openings: the shell then gets its
        # normal rolled rim round every cut (the 3D carve below stays as the guarantee)
        rc = L(sk.get("cut_corner_radius", "1'-6\""))
        for r in self.ko_holes:
            sel = (s > r[0] - 40) & (s < r[1] + 40)
            if not sel.any():
                continue
            hs, hz = (r[1] - r[0]) / 2, (r[3] - r[2]) / 2
            rr = min(rc, hs, hz)
            qs = np.abs(s2[sel] - (r[0] + r[1]) / 2) - (hs - rr)
            qz = np.abs(Zb - (r[2] + r[3]) / 2) - (hz - rr)
            qs, qz = np.broadcast_arrays(qs, qz)
            d = np.hypot(np.maximum(qs, 0), np.maximum(qz, 0)) + np.minimum(np.maximum(qs, qz), 0) - rr
            holes[sel] = smin(holes[sel], d, bl * 0.5)
        outer = m2.copy()                                                # skyline / ground / ends only
        m2 = smax(m2, -holes, er * 0.6)                                  # lenses (+ clear-zone holes when trimming)
        flush = sk.get("ribbon_mode", "flush") == "flush"
        bandsdf = []
        rib = np.full(m2.shape, 1e3)
        for b in self.bands:
            sel = (s > b["smin"]) & (s < b["smax"])
            if not sel.any():
                continue
            ns = int(sel.sum())
            q = np.column_stack([np.repeat(s[sel], Z.size), np.tile(Z, ns)])
            d, i = b["tree"].query(q, distance_upper_bound=b["hmax"] + 4 * er)
            ok = np.isfinite(d)
            i = np.where(ok, i, 0)
            dz = np.where(ok, d - b["H"][i] / 2, 1e3).reshape(ns, Z.size)
            dz = smax(dz, Zb - top[sel], er * 0.5)                       # never above the skyline
            pr = np.where(ok, b["PR"][i], 0).reshape(ns, Z.size)
            if flush:                                                    # ribbons are part of the shell:
                rib[sel] = smin(rib[sel], dz, bl)                        #   they bridge the lenses
            else:
                bandsdf.append((sel, dz, pr))
        ru = sk.get("ribbon_only_until")                                 # front: only the ribbons are solid
        if ru is not None:
            lens_part = smax(m2, float(ru) - s2, bl)
            us = sk.get("upper_shell")                                   # west: solid shell with designed
            if us:                                                       #   lenses above the FF band
                up = smax(smax(m2, float(us["s"]) - s2, bl), L(us["z"]) - Zb, er)
                lens_part = smin(lens_part, up, er)
            m2 = smin(lens_part, smax(rib, outer, er), bl)
        else:
            m2 = smin(m2, rib, bl)
        # section: back face sits on the wall; the front face rolls forward at every edge (rim) and
        # the sails flare outward above the roof, as the reference shell does
        e = np.clip(-m2, 0.0, None)
        rimA, rimW = L(sk.get("rim_depth", "0'-8\"")), L(sk.get("rim_width", "2'-6\""))
        F = dout + rimA * np.exp(-(e / rimW) ** 2)
        fl = L(sk.get("flare", "1'-6\""))
        roof = self.lv.get("ROOF", 600.0)
        u = np.clip((Zb - roof) / np.maximum(top - roof, 60.0), 0.0, 1.0)
        nn = n - fl * u * u * (3 - 2 * u)                                # smoothstep lean-out
        slab = smax(back - nn, nn - F, er)
        if self.wrap and nsf is not None:
            # WRAP: two skins on the real walls, nothing on the terraces / slabs.
            # FF face: the skin on the FF line stops at the top of the SF terrace parapet (rounded top).
            # SF walls: the skin lies on the actual SF walls, from the SF floor up to the skyline, at the
            # same elevation coordinates, so each ribbon reads as one band wrapping the stepped house.
            slab = smax(slab, Zb - self.w_cap, self.w_rout)
            ns = np.broadcast_to(nsf[:, None], slab.shape)
            wall = smax(smax(back - ns, ns - F, er), self.lv["SF"] - Zb, er)
            slab = np.minimum(slab, wall)
        skin = smax(slab, m2, er)
        for sel, dz, pr in bandsdf:                                      # legacy proud ribbons
            dn = np.abs(n[sel] - (back + dout + pr) / 2) - (dout + pr - back) / 2
            skin[sel] = smin(skin[sel], smax(dn, dz, er), bl)
        # planter ledges with a trough
        for name, p in self.planters.items():
            sel = (s > p["s"][0] - 20) & (s < p["s"][1] + 20)
            if not sel.any():
                continue
            ss = s[sel]
            zr = L(p["rim"]) if isinstance(p["rim"], str) else p["rim"]
            dep, hgt, wall = L(p["depth"]), L(p["height"]), L(p["wall"])
            u = np.clip((ss - p["s"][0]) / (p["s"][1] - p["s"][0]), 0, 1)
            k = (np.sin(np.pi * u) ** 0.5)[:, None]                     # lens-shaped in plan
            D = dout + dep * k
            ends = np.maximum(p["s"][0] - ss, ss - p["s"][1])[:, None]
            body = smax(smax(np.abs(n[sel] - (back + D) / 2) - (D - back) / 2,
                             np.abs(Zb - (zr - hgt / 2)) - hgt / 2, er), np.broadcast_to(ends, (sel.sum(), Z.size)), er)
            skin[sel] = smin(skin[sel], body, bl)
            trough = smax(smax(np.abs(n[sel] - (dout + D) / 2) - ((D - dout) / 2 - wall),
                               -(Zb - (zr - hgt + wall)), er * 0.4), np.broadcast_to(ends + wall * 2, (sel.sum(), Z.size)), er * 0.4)
            trough = np.where(k > 0.25, trough, 1e3)
            skin[sel] = smax(skin[sel], -trough, er * 0.4)
        if valid is not None:                                           # off the south/west faces:
            skin[~valid] = 1e3                                          #   decks only
        # balcony / terrace decks, blended into the bands (top of deck = finished floor level)
        for F, dd in (deck or {}).items():
            # balconies reach out to the shell where it stands off the building
            ext = np.maximum(-n0 - 6.0, n0 - so - L(sk["depth_out"]) * 0.5)
            es = sk.get("deck_extend_s", [0, 1e9])
            if F in (sk.get("deck_extend") or ["FF", "SF"]):
                reach = (so > 3.0) & (s >= es[0]) & (s <= es[1])
                reach = reach if valid is None else (reach & valid)
                dd = np.where(reach, np.minimum(dd, ext), dd)
            t = self.deck_t[F]
            zc = self.lv[F] - t / 2
            dk = smax(dd[:, None] * np.ones((1, Z.size)), np.abs(Zb - zc) - t / 2, 1.0)
            skin = smin(skin, dk, bl * 0.6)
        if not self.bridge:                                             # bridge: shell kept whole (the clear
            skin = self.carve(skin, Z, zones)                            #   zones are only checked / reported)
        # drive / turning platform: keep headroom
        if drive.any():
            cut = Zb - self.drive_h
            skin[drive] = smax(skin[drive], -cut[0][None, :] * np.ones((drive.sum(), 1)), er)
        return skin

    def soil_field(self, n, s, Z, zones=None):
        soil = self._soil_field(n, s, Z)
        return soil if self.bridge else self.carve(soil, Z, zones)

    def _soil_field(self, n, s, Z):
        sk = self.sk
        n = n - np.clip(self.standoff(s), 0.0, None)
        dout = L(sk["depth_out"])
        out = np.full((len(n), Z.size), 1e3)
        Zb = Z[None, :]
        for name, p in self.planters.items():
            sel = (s > p["s"][0]) & (s < p["s"][1])
            if not sel.any():
                continue
            ss = s[sel]
            zr = L(p["rim"]) if isinstance(p["rim"], str) else p["rim"]
            dep, hgt, wall, drop = L(p["depth"]), L(p["height"]), L(p["wall"]), L(p["soil_drop"])
            u = np.clip((ss - p["s"][0]) / (p["s"][1] - p["s"][0]), 0, 1)
            k = (np.sin(np.pi * u) ** 0.5)[:, None]
            D = dout + dep * k
            ends = np.maximum(p["s"][0] - ss, ss - p["s"][1])[:, None] + wall * 2
            d = np.maximum(np.maximum(np.abs(n[sel, None] - (dout + D) / 2) - ((D - dout) / 2 - wall - 0.3),
                                      np.abs(Zb - (zr - hgt + wall + (hgt - wall - drop) / 2)) - (hgt - wall - drop) / 2),
                           np.broadcast_to(ends, (sel.sum(), Z.size)))
            out[sel] = np.minimum(out[sel], np.where(k > 0.3, d, 1e3))
        return out


def clearance_zones(prm):
    """Plan polygons (+ z range) swept from each real south/west-facing opening out to the clear
    distance of the rules: 4'-0" for windows, 6'-0" for doors (+ carve_tolerance). The skin is carved
    out of these, so the facade can never sit in front of the plan's glass - the plan wins."""
    from facade_checks import outward_openings
    r = prm["rules"]
    tol = L(prm["skin"].get("carve_tolerance", "1'-0\""))          # covers field smoothing + fillets
    cw, cd = L(r["clear_window"]) + tol, L(r["clear_door"]) + tol
    out, seen = [], set()
    for face in (np.array([0.0, -1.0]), np.array([-1.0, 0.0])):
        for op in outward_openings(face):
            if op["id"] in seen:
                continue
            seen.add(op["id"])
            c = cd if op["kind"] == "door" else cw
            pts, nrm = np.asarray(op["pts"], float), np.asarray(op["nrm"], float)
            poly = Polygon(np.vstack([pts, (pts + nrm * c)[::-1]])).buffer(6.0)   # 6" side margin
            if not poly.is_valid or poly.area < 1:
                poly = LineString(np.vstack([pts, pts + nrm * c])).buffer(6.0)
            out.append((poly, op["z0"] + 1.0, op["z1"] - 1.0))
    # zones that nearly meet (side by side, overlapping heights): clear the thin strip between them too,
    # or the shell is left as a drip / sliver hanging between two cuts
    gap = L(prm["skin"].get("zone_bridge", "2'-6\""))
    bridges = []
    for i in range(len(out)):
        for j in range(i + 1, len(out)):
            (pa, a0, a1), (pb, b0, b1) = out[i], out[j]
            z0, z1 = max(a0, b0), min(a1, b1)
            if z1 - z0 < 12 or pa.distance(pb) > gap or pa.intersects(pb):
                continue
            br = pa.buffer(gap / 2 + 1).intersection(pb.buffer(gap / 2 + 1)).buffer(gap / 2)
            if not br.is_empty:
                bridges.append((br, z0, z1))
    return out + bridges


# ----------------------------------------------------------------------------- meshing
def mesh_field(sk_obj, which="skin", res=2.5):
    from skimage.measure import marching_cubes
    g = sk_obj.g
    x0, y0, x1, y1 = g.buffer(130).bounds
    x0, y0 = max(x0, -4), max(y0, -4)
    x1, y1 = min(x1, 844), min(y1, 1564)
    zt = float(max(sk_obj.sky(np.linspace(0, sk_obj.L, 400)))) + 20
    xs = np.arange(x0, x1 + res, res)
    ys = np.arange(y0, y1 + res, res)
    zs = np.arange(-res * 6, zt + res, res)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    n, s, valid, drive = sk_obj.plan_fields(X, Y)
    lo = sk_obj.w_reach + 30 if sk_obj.wrap else L(sk_obj.sk["gap"]) + 30
    near = valid & (n > -lo) & (n < 110 + np.clip(sk_obj.standoff(s), 0, None))
    for dd in sk_obj.deck_d.values():
        near |= dd < 6
    vol = np.full((len(xs), len(ys), len(zs)), 50.0, np.float32)
    idx = np.argwhere(near)
    for a in range(0, len(idx), 4000):
        ii = idx[a:a + 4000]
        nn, ss, dd = n[ii[:, 0], ii[:, 1]], s[ii[:, 0], ii[:, 1]], drive[ii[:, 0], ii[:, 1]]
        dk = {F: d[ii[:, 0], ii[:, 1]] for F, d in sk_obj.deck_d.items()}
        zn = [(d[ii[:, 0], ii[:, 1]], z0, z1) for d, z0, z1 in sk_obj.zone_d]
        vv = valid[ii[:, 0], ii[:, 1]]
        nf = sk_obj.nsf[ii[:, 0], ii[:, 1]] if sk_obj.nsf is not None else None
        f = sk_obj.field(nn, ss, zs, dd, dk, vv, zn, nf) if which == "skin" else sk_obj.soil_field(nn, ss, zs, zn)
        vol[ii[:, 0], ii[:, 1], :] = f
    # truncated distance field: the 1e3 "off-face" flags and hard jumps are clipped to a few voxels so
    # marching cubes never meets a cliff; then a light Gaussian on the field does the smoothing
    # (smoothing the field, not the mesh, cannot pull vertices into spikes)
    from scipy.ndimage import gaussian_filter
    band = 3.0 * res
    vol = np.clip(vol, -band, band)
    vol = gaussian_filter(vol, sigma=float(sk_obj.sk.get("field_smoothing", 1.2)), mode="nearest")
    vol[:, :, 0] = np.maximum(vol[:, :, 0], 1.0)                     # close at the bottom
    vol = np.pad(vol, 1, constant_values=band)                       # closed on all six sides
    if vol.min() > 0:
        return None
    v, f, _, _ = marching_cubes(vol, 0.0, spacing=(res, res, res))
    v += np.array([xs[0], ys[0], zs[0]]) - res
    tm = trimesh.Trimesh(v, f[:, ::-1], process=True)
    tm.update_faces(tm.nondegenerate_faces())
    tm.remove_unreferenced_vertices()
    tm.merge_vertices()
    return tm


def finish(tm, target, smooth_iter=8):
    if smooth_iter and tm.is_watertight:                             # mesh smoothing only on a closed mesh
        trimesh.smoothing.filter_taubin(tm, lamb=0.5, nu=-0.53, iterations=smooth_iter)
    else:
        print(f"  mesh smoothing skipped (watertight {tm.is_watertight}); field smoothing only")
    if len(tm.faces) > target:
        try:
            import fast_simplification
            from scipy.spatial import cKDTree
            v, f = fast_simplification.simplify(tm.vertices.astype(np.float32), tm.faces.astype(np.int32),
                                                target_reduction=1 - target / len(tm.faces), agg=3)
            t2 = trimesh.Trimesh(v, f, process=True)
            # fidelity: every decimated vertex must lie on the original surface (within 3")
            dev = cKDTree(tm.vertices).query(t2.vertices)[0].max()
            if t2.is_watertight and t2.is_winding_consistent and dev < 3.0:
                tm = t2
            else:
                print(f"  decimation rejected (max deviation {dev:.1f}\", watertight {t2.is_watertight})")
        except Exception as e:                                       # keep the full mesh
            print("  decimation skipped:", e)
    tm.fix_normals()
    # loose scraps (left where the carve nearly cuts a ribbon through): drop pieces under 2 cu ft
    parts = tm.split(only_watertight=False)
    if len(parts) > 1:
        big = [q for q in parts if abs(q.volume) >= 2 * 1728]
        if big and len(big) < len(parts):
            print(f"  dropped {len(parts) - len(big)} loose scrap(s) under 2 cu ft")
            tm = trimesh.util.concatenate(big)
    # ground trim (nothing below z = 0) through manifold3d, which also re-validates the solid
    import manifold3d as m3d
    M = m3d.Manifold(m3d.Mesh(vert_properties=tm.vertices.astype(np.float32), tri_verts=tm.faces.astype(np.uint32)))
    if M.status() != m3d.Error.NoError:
        print("  ! skin mesh not manifold:", M.status())
        return tm
    M = M.trim_by_plane([0, 0, 1], 0.0)
    m = M.to_mesh()
    return trimesh.Trimesh(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), process=True)


def build(dev=False):
    t0 = time.time()
    prm = load_params()
    S = Skin(prm)
    meta = dict(skin_length=S.L, landmarks=landmarks(S.g), levels=S.lv,
                peaks={k: L(v) for k, v in prm["peaks"].items()},
                lenses=[dict(floor=l["floor"], openings=l["openings"], s=[l["c"][0] - l["A"], l["c"][0] + l["A"]],
                             z=[l["c"][1] - l["B"], l["c"][1] + l["B"]]) for l in S.lenses],
                guide=list(map(list, S.g.coords)))
    if dev:
        development_plot(S)
    res = L(S.sk["resolution"])
    shell = finish(mesh_field(S, "skin", res), int(S.sk["max_triangles"]))
    # loose pieces: the shell keeps its main body and any separate piece of at least `min_piece`;
    # smaller loose bits (a ribbon end left between two clear zones, a leg with nothing to meet)
    # read as unfinished and are dropped
    pieces = shell.split(only_watertight=False)
    if len(pieces) > 1:
        lim = float(S.sk.get("min_piece_cuft", 400)) * 1728
        vol = [abs(q.volume) for q in pieces]
        keep = [q for q, v in zip(pieces, vol) if v >= lim or v == max(vol)]
        for q, v in zip(pieces, vol):
            if v < lim and v != max(vol):
                S.trim_log.append(f"dropped a loose piece of {v / 1728:.0f} cu ft at "
                                  f"{[round(x) for x in q.bounds[0]]}..{[round(x) for x in q.bounds[1]]}")
        shell = trimesh.util.concatenate(keep)
    parts = [("Shell", "shell_skin", shell)]
    soil = mesh_field(S, "soil", res)
    if soil is not None:
        parts.append(("Planters", "soil", finish(soil, 60000, 4)))
    # entrance steps (kept from stage 1)
    st = prm["front"].get("steps")
    if st:
        xa, xb = st["x"]
        nst, rz, tr, yd = int(st["risers"]), L(st["riser"]), L(st["tread"]), float(st["y_door"])
        for k in range(nst):
            depth = tr * (nst - k)
            parts.append(("Plinth", f"entrance_step_{k + 1}",
                          trimesh.creation.box(bounds=[[xa, yd - depth, 0], [xb, yd, rz * (k + 1)]])))
    arrays, info = {}, []
    for i, (layer, name, tm) in enumerate(parts):
        arrays[f"v{i}"], arrays[f"f{i}"] = tm.vertices.astype(np.float32), tm.faces.astype(np.int32)
        info.append(dict(i=i, layer=f"FACADE::{layer}", name=name, tris=len(tm.faces), watertight=bool(tm.is_watertight),
                         volume_cuft=float(abs(tm.volume) / 1728), genus=int(tm.euler_number),
                         bbox=[[float(a) for a in tm.bounds[0]], [float(a) for a in tm.bounds[1]]]))
    np.savez_compressed(opt_file("FACADE_A", ".npz"), **arrays)
    meta["parts"] = info
    meta["bands"] = {}
    meta["band_trim"] = S.trim_log
    meta["planters"] = {}
    json.dump(meta, open(opt_file("FACADE_A_meta", ".json"), "w"), indent=1)
    for line in S.trim_log:
        print("  trim:", line)
    print(f"skin: length {S.L:.0f}\", {len(S.lenses)} lenses from {len(S.ops)} openings, "
          f"{sum(p['tris'] for p in info)} tris, watertight={all(p['watertight'] for p in info)} ({time.time() - t0:.0f}s)")
    return meta


def development_plot(S):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ss = np.linspace(0, S.L, 1500)
    zz = np.arange(-6, 760, 3.0)
    SS, ZZ = np.meshgrid(ss, zz)
    m = ZZ - S.sky(ss)[None, :]
    hol = np.full(m.shape, 1e3)
    for ln in S.lenses:
        hol = np.minimum(hol, lens_sdf(SS, ZZ, ln))
    m = np.maximum(m, -hol)
    fig, ax = plt.subplots(figsize=(22, 7))
    ax.contourf(SS, ZZ, m, levels=[-1e4, 0], colors=["#e8d6ba"])
    for b in S.bands:
        C, H = b["C"], b["H"]
        T = np.gradient(C, axis=0)
        T /= np.linalg.norm(T, axis=1)[:, None] + 1e-9
        Nn = np.column_stack([-T[:, 1], T[:, 0]])
        up, dn = C + Nn * H[:, None] / 2, C - Nn * H[:, None] / 2
        ax.fill(np.r_[up[:, 0], dn[::-1, 0]], np.r_[up[:, 1], dn[::-1, 1]], color="#c9a97a", alpha=.6, lw=0)
    for o in S.ops:
        ax.add_patch(plt.Rectangle((o["s0"], o["z0"]), o["s1"] - o["s0"], o["z1"] - o["z0"], fill=False,
                                   ec="tab:blue" if o["dist"] < L(S.sk["setback_distance"]) else "tab:cyan", lw=.8))
        ax.text(o["s0"], o["z1"] + 2, o["id"], fontsize=5, color="tab:blue")
    for k, z in S.lv.items():
        ax.axhline(z, color="0.6", lw=.5, ls=":")
        ax.text(2, z + 3, k, fontsize=7, color="0.4")
    for k, s0 in landmarks(S.g).items():
        ax.axvline(s0, color="tab:red", lw=.5, ls="--")
        ax.text(s0 + 3, 740, k, fontsize=7, color="tab:red", rotation=90, va="top")
    ax.set_aspect("equal")
    ax.set_xlim(0, S.L)
    ax.set_ylim(-10, 760)
    ax.set_xlabel("s: distance along the skin from the SE end (in)  -  front (south) then west")
    plt.tight_layout()
    plt.savefig(BUILD / "_skin_development.png", dpi=110)
    plt.close()


if __name__ == "__main__":
    if "--dev-only" in sys.argv:
        S = Skin(load_params())
        print("length", round(S.L), landmarks(S.g))
        for o in S.ops:
            print(f"  {o['id']:7s} {o['floor']} {o['kind']:6s} s {o['s0']:6.0f}-{o['s1']:6.0f}  z {o['z0']:4.0f}-{o['z1']:4.0f}  dist {o['dist']:5.0f}")
        development_plot(S)
    else:
        build(dev="--dev" in sys.argv)
