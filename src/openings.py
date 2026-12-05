"""Opening detection: pair wall end-faces that face each other across a gap.

A wall 'end face' is a short polygon edge (length ~ a wall thickness) whose two
neighbouring edges are roughly perpendicular to it. Two end faces form an
opening when they are parallel, face each other (opposite outward normals), are
laterally aligned (same wall line) and the gap is < MAX_GAP.
"""
import math
import numpy as np
from shapely.geometry import Polygon, LineString, Point
from shapely.ops import unary_union

THICK = (4.32, 8.64)          # pt, measured (4.5" and 9" at 0.96 pt/in)
MAX_GAP = 30 * 11.52          # 30 ft


def _unit(v):
    n = math.hypot(*v)
    return (v[0] / n, v[1] / n) if n else (0, 0)


def end_faces(polys, tmin=3.0, tmax=10.5):
    out = []
    for pi, P in enumerate(polys):
        P = P.simplify(0.03)
        rings = [P.exterior] + list(P.interiors)
        for ring in rings:
            c = list(ring.coords)[:-1]
            n = len(c)
            if n < 3:
                continue
            ccw = ring.is_ccw
            for i in range(n):
                a, b = c[i], c[(i + 1) % n]
                L = math.dist(a, b)
                if not (tmin < L < tmax):
                    continue
                pa, nb = c[i - 1], c[(i + 2) % n]
                d = _unit((b[0] - a[0], b[1] - a[1]))
                d0 = _unit((a[0] - pa[0], a[1] - pa[1]))
                d1 = _unit((nb[0] - b[0], nb[1] - b[1]))
                if abs(d[0] * d0[0] + d[1] * d0[1]) > 0.25 or abs(d[0] * d1[0] + d[1] * d1[1]) > 0.25:
                    continue
                # neighbours must be long-ish (wall faces), at least 1.5 pt
                if math.dist(pa, a) < 1.5 or math.dist(b, nb) < 1.5:
                    continue
                # outward normal: exterior ring CCW (shapely y-down raw coords: just test)
                nrm = (d[1], -d[0])
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                test = Point(mid[0] + nrm[0] * 0.5, mid[1] + nrm[1] * 0.5)
                if P.buffer(0.01).contains(test):
                    nrm = (-nrm[0], -nrm[1])
                out.append(dict(poly=pi, a=a, b=b, mid=mid, n=nrm, L=L))
    return out


def pair_faces(faces, walls_union, max_gap=MAX_GAP):
    pairs = []
    used = set()
    cands = []
    for i, f in enumerate(faces):
        for j, g in enumerate(faces):
            if j <= i:
                continue
            # opposite normals
            if f["n"][0] * g["n"][0] + f["n"][1] * g["n"][1] > -0.98:
                continue
            v = (g["mid"][0] - f["mid"][0], g["mid"][1] - f["mid"][1])
            dist = v[0] * f["n"][0] + v[1] * f["n"][1]
            if dist <= 0.5 or dist > max_gap:
                continue
            lat = abs(v[0] * f["n"][1] - v[1] * f["n"][0])
            if lat > 0.6 * min(f["L"], g["L"]):
                continue
            if abs(f["L"] - g["L"]) > 1.2:
                continue
            quad = Polygon([f["a"], f["b"], g["a"], g["b"]]).convex_hull
            # bridge must not pass through other walls
            inner = quad.buffer(-0.3)
            if inner.is_empty or inner.intersects(walls_union):
                continue
            cands.append((dist, i, j, quad))
    for dist, i, j, quad in sorted(cands):
        if i in used or j in used:
            continue
        used.update((i, j))
        pairs.append(dict(i=i, j=j, width=dist, poly=quad, faces=(faces[i], faces[j])))
    return pairs
