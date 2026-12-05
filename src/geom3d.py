"""Profile helpers shared by the exporters."""
import math
import numpy as np
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient


def sector_pts(c, r0, r1, a0, a1, step_deg=1.0):
    n = max(2, int(math.ceil(math.degrees(abs(a1 - a0)) / step_deg)) + 1)
    ts = np.linspace(a0, a1, n)
    outer = [(c[0] + r1 * math.cos(t), c[1] + r1 * math.sin(t)) for t in ts]
    inner = [(c[0] + r0 * math.cos(t), c[1] + r0 * math.sin(t)) for t in ts[::-1]]
    return outer + inner


def rect_pts(p0, p1, w):
    d = math.dist(p0, p1)
    if d < 1e-9:
        return None
    u = ((p1[0] - p0[0]) / d, (p1[1] - p0[1]) / d)
    n = (-u[1] * w / 2, u[0] * w / 2)
    return [(p0[0] + n[0], p0[1] + n[1]), (p1[0] + n[0], p1[1] + n[1]),
            (p1[0] - n[0], p1[1] - n[1]), (p0[0] - n[0], p0[1] - n[1])]


def xsec_frame(prof):
    """'xsec' profile = closed side section (s along p0->p1, z up) extruded across width w.
    Returns a 4x4 matrix mapping local (X=s, Y=z, Z=t in [0, w]) to model (x, y, z), right-handed."""
    p0, p1, w = prof["p0"], prof["p1"], prof["w"]
    d = math.dist(p0, p1)
    u = ((p1[0] - p0[0]) / d, (p1[1] - p0[1]) / d)
    v = (u[1], -u[0])                     # u x Z-up = v  -> det(+1), faces keep outward normals
    M = np.eye(4)
    M[:3, 0] = [u[0], u[1], 0]
    M[:3, 1] = [0, 0, 1]
    M[:3, 2] = [v[0], v[1], 0]
    M[:3, 3] = [p0[0] - v[0] * w / 2, p0[1] - v[1] * w / 2, prof.get("z", 0.0)]
    return M


def to_shapely(prof, step_deg=1.0):
    t = prof["type"]
    if t == "poly":
        P = Polygon(prof["outer"], [h for h in (prof.get("holes") or []) if len(h) > 2 and Polygon(h).area > 1.0])
    elif t == "sector":
        P = Polygon(sector_pts(prof["c"], prof["r0"], prof["r1"], prof["a0"], prof["a1"], step_deg))
    elif t in ("rect", "xsec"):          # xsec -> its plan footprint
        pts = rect_pts(prof["p0"], prof["p1"], prof["w"])
        P = Polygon(pts) if pts else Polygon()
    else:
        raise ValueError(t)
    if not P.is_valid:
        P = P.buffer(0)
    return orient(P, 1.0) if P.geom_type == "Polygon" else P
