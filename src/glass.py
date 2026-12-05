"""Glazing bands from the Glass layer.

Glass is drawn as 2-3 parallel frame lines (straight) or concentric arcs (curved).
Each connected cluster becomes either
  - a straight band: minimum rotated rectangle of the cluster, or
  - a curved band: annular sector (centre/radius fitted by least squares),
    stored analytically so Rhino gets true arcs.
"""
import math
import numpy as np
from shapely.geometry import LineString, Polygon, MultiLineString
from shapely.ops import unary_union


def fit_circle(P):
    P = np.asarray(P)
    A = np.c_[2 * P[:, 0], 2 * P[:, 1], np.ones(len(P))]
    b = (P ** 2).sum(1)
    cx, cy, c = np.linalg.lstsq(A, b, rcond=None)[0]
    r = math.sqrt(c + cx * cx + cy * cy)
    res = np.abs(np.hypot(P[:, 0] - cx, P[:, 1] - cy) - r)
    return (cx, cy), r, res


def annulus_sector(c, r0, r1, a0, a1, n=96):
    """Polygon of an annular sector, angles in radians, a0->a1 ccw (a1>a0)."""
    ts = np.linspace(a0, a1, n)
    outer = [(c[0] + r1 * math.cos(t), c[1] + r1 * math.sin(t)) for t in ts]
    inner = [(c[0] + r0 * math.cos(t), c[1] + r0 * math.sin(t)) for t in ts[::-1]]
    return Polygon(outer + inner)


def _angles_span(c, P):
    ang = np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0])
    a = np.sort(ang % (2 * math.pi))
    gaps = np.diff(np.r_[a, a[0] + 2 * math.pi])
    k = int(np.argmax(gaps))          # biggest empty gap -> span is the rest
    a0 = a[(k + 1) % len(a)]
    a1 = a[k]
    if a1 < a0:
        a1 += 2 * math.pi
    return a0, a1


def glass_bands(sheet, join=1.2, min_len=6.0):
    paths = [p for p in sheet.paths if p["layer"] == "Glass" and len(p["pts"]) >= 2]
    lines = [LineString(p["pts"]) for p in paths]
    lines = [l for l in lines if l.length > 0.3]
    blobs = unary_union([l.buffer(join) for l in lines])
    blobs = list(getattr(blobs, "geoms", [blobs]))
    bands = []
    for B in blobs:
        mem = [l for l in lines if B.contains(l.interpolate(0.5, normalized=True))]
        if not mem:
            continue
        curved = [l for l in mem if _sagitta(l) > 0.4]
        straight = [l for l in mem if _sagitta(l) <= 0.4]
        if curved:
            bands.extend(arc_groups(curved))
        if straight:
            bands.extend(split_straight(straight, min_len))
    return bands


def _sagitta(l):
    """max deviation of a polyline from its chord (pt)."""
    if len(l.coords) <= 2:
        return 0.0
    ch = LineString([l.coords[0], l.coords[-1]])
    return max(ch.distance(__import__("shapely").geometry.Point(c)) for c in l.coords)


def split_straight(mem, min_len, max_off=6.0):
    """Group straight lines by direction + perpendicular offset + overlap -> bands."""
    segs = []
    for l in mem:
        (x0, y0), (x1, y1) = l.coords[0], l.coords[-1]
        ang = math.atan2(y1 - y0, x1 - x0) % math.pi
        segs.append((l, ang))
    groups = []
    for l, ang in segs:
        placed = False
        for g in groups:
            if abs((ang - g["ang"] + math.pi / 2) % math.pi - math.pi / 2) > math.radians(3):
                continue
            # perpendicular offset & overlap along direction
            d = (math.cos(g["ang"]), math.sin(g["ang"]))
            nrm = (-d[1], d[0])
            c = l.interpolate(0.5, normalized=True)
            off = (c.x - g["p"][0]) * nrm[0] + (c.y - g["p"][1]) * nrm[1]
            if abs(off) > max_off:
                continue
            ts = [(x - g["p"][0]) * d[0] + (y - g["p"][1]) * d[1] for x, y in (l.coords[0], l.coords[-1])]
            if max(ts) < g["t0"] - 1 or min(ts) > g["t1"] + 1:
                continue
            g["lines"].append(l); g["t0"] = min(g["t0"], *ts); g["t1"] = max(g["t1"], *ts)
            placed = True
            break
        if not placed:
            c = l.coords[0]
            d = (math.cos(ang), math.sin(ang))
            ts = [(x - c[0]) * d[0] + (y - c[1]) * d[1] for x, y in (l.coords[0], l.coords[-1])]
            groups.append(dict(ang=ang, p=c, lines=[l], t0=min(ts), t1=max(ts)))
    out = []
    for g in groups:
        geom = unary_union(g["lines"])
        mrr = geom.minimum_rotated_rectangle
        if mrr.geom_type != "Polygon":
            mrr = geom.buffer(0.3, cap_style="flat")
        cs = list(mrr.exterior.coords)
        e1, e2 = math.dist(cs[0], cs[1]), math.dist(cs[1], cs[2])
        if max(e1, e2) < min_len:
            continue
        out.append(dict(kind="straight", poly=mrr, length=max(e1, e2), thick=min(e1, e2), n_lines=len(g["lines"])))
    return out


def merge_arcs(bands, ctol=6.0, rgap=12.0):
    """Merge concentric arc bands (same centre, adjacent radii, overlapping angles)."""
    arcs = [b for b in bands if b["kind"] == "arc"]
    rest = [b for b in bands if b["kind"] != "arc"]
    merged = True
    while merged:
        merged = False
        for i in range(len(arcs)):
            for j in range(i + 1, len(arcs)):
                A, B = arcs[i], arcs[j]
                if math.dist(A["c"], B["c"]) > ctol:
                    continue
                if B["r0"] > A["r1"] + rgap or A["r0"] > B["r1"] + rgap:
                    continue
                c = ((A["c"][0] + B["c"][0]) / 2, (A["c"][1] + B["c"][1]) / 2)
                def samp(X):
                    ts = np.linspace(X["a0"], X["a1"], 64)
                    return np.c_[c[0] + np.cos(ts) * X["r1"], c[1] + np.sin(ts) * X["r1"]]
                SA, SB = samp(A), samp(B)
                # require angular adjacency: closest sample points within 3 deg on the circle
                angA = np.arctan2(SA[:, 1] - c[1], SA[:, 0] - c[0])
                angB = np.arctan2(SB[:, 1] - c[1], SB[:, 0] - c[0])
                dmin = np.min(np.abs((angA[:, None] - angB[None, :] + np.pi) % (2 * np.pi) - np.pi))
                if dmin > math.radians(12):
                    continue
                a0, a1 = _angles_span(c, np.r_[SA, SB])
                r0, r1 = min(A["r0"], B["r0"]), max(A["r1"], B["r1"])
                M = dict(kind="arc", c=c, r0=r0, r1=r1, a0=a0, a1=a1,
                         poly=annulus_sector(c, r0, r1, a0, a1),
                         length=(a1 - a0) * (r0 + r1) / 2, thick=r1 - r0,
                         n_lines=A["n_lines"] + B["n_lines"])
                arcs = [x for k, x in enumerate(arcs) if k not in (i, j)] + [M]
                merged = True
                break
            if merged:
                break
    return rest + arcs


def dedupe_straight(bands, frac=0.35):
    """Union straight bands that overlap (same glazing drawn as frame + pane groups)."""
    st = [b for b in bands if b["kind"] == "straight"]
    rest = [b for b in bands if b["kind"] != "straight"]
    changed = True
    while changed:
        changed = False
        for i in range(len(st)):
            for j in range(i + 1, len(st)):
                A, B = st[i]["poly"], st[j]["poly"]
                inter = A.intersection(B).area
                if inter > frac * min(A.area, B.area) or (A.distance(B) < 0.6 and _collinear(A, B)):
                    U = unary_union([A, B]).minimum_rotated_rectangle
                    cs = list(U.exterior.coords)
                    e1, e2 = math.dist(cs[0], cs[1]), math.dist(cs[1], cs[2])
                    M = dict(kind="straight", poly=U, length=max(e1, e2), thick=min(e1, e2),
                             n_lines=st[i]["n_lines"] + st[j]["n_lines"])
                    if M["thick"] > 12:      # not actually the same band
                        continue
                    st = [x for k, x in enumerate(st) if k not in (i, j)] + [M]
                    changed = True
                    break
            if changed:
                break
    return rest + st


def _collinear(A, B, tol_deg=2.0):
    def ang(P):
        cs = list(P.exterior.coords)
        e = [(cs[k], cs[k + 1]) for k in range(2)]
        a, b = max(e, key=lambda ab: math.dist(*ab))
        return math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi
    d = abs(ang(A) - ang(B)) % math.pi
    return min(d, math.pi - d) < math.radians(tol_deg)


def arc_groups(curved, ctol=6.0, rtol=8.0):
    """Group curved polylines by their own fitted circle; each group -> one arc band.
    (S-curves = several arcs with different centres.)"""
    fits = []
    for l in curved:
        P = np.array(l.coords)
        (cx, cy), r, res = fit_circle(P)
        fits.append(((cx, cy), r, res.max(), l))
    groups = []
    for c, r, rm, l in fits:
        if rm > 1.0 or r > 3000:
            continue
        for g in groups:
            if math.dist(g["c"], c) < ctol and abs(g["r"] - r) < rtol + 12:
                g["lines"].append(l); break
        else:
            groups.append(dict(c=c, r=r, lines=[l]))
    out = []
    for g in groups:
        P = np.array([c for l in g["lines"] for c in l.coords])
        (cx, cy), r, res = fit_circle(P)
        rr = np.hypot(P[:, 0] - cx, P[:, 1] - cy)
        r0, r1 = rr.min(), rr.max()
        a0, a1 = _angles_span((cx, cy), P)
        if (a1 - a0) * r1 < 6:
            continue
        out.append(dict(kind="arc", poly=annulus_sector((cx, cy), r0, r1, a0, a1), c=(cx, cy),
                        r0=r0, r1=r1, a0=a0, a1=a1, length=(a1 - a0) * (r0 + r1) / 2,
                        thick=r1 - r0, n_lines=len(g["lines"])))
    return out
