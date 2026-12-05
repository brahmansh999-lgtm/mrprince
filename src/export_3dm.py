"""Solids JSON -> out/Prince_Residence.3dm (rhino3dm, inches, nested layers).

Profiles become closed planar PolyCurves made of LineCurves and true ArcCurves:
  - 'sector' profiles are exact (two concentric arcs + two radial lines)
  - 'poly' rings: runs of short segments that fit a circle within ARC_TOL are rebuilt as arcs
Each profile is extruded with Extrusion.Create(..., cap=True) -> closed solid.
Polygons with holes are split through each hole into hole-free pieces (no inner
profiles needed, every piece stays a simple closed extrusion).
"""
import json, math, sys
from pathlib import Path
import numpy as np
import rhino3dm as r3
from shapely.geometry import Polygon, LineString, box
from shapely.geometry.polygon import orient
from shapely.ops import split
from geom3d import rect_pts, xsec_frame
from glass import fit_circle

ROOT = Path(__file__).resolve().parents[1]
BUILD, OUT = ROOT / "build", ROOT / "out"
ARC_TOL = 0.02          # inch
LAYER_COLORS = {
    "Walls": (215, 205, 185), "Glazing": (110, 180, 225), "Frames": (50, 50, 55), "Slab": (160, 160, 155),
    "Stairs": (165, 120, 80), "Rooms": (200, 170, 120), "Lift": (120, 120, 140), "Parapet": (200, 190, 170),
    "Boundary": (150, 140, 125), "Landscape": (110, 160, 90), "Water": (70, 140, 200), "Driveway": (120, 120, 120),
    "Gates": (60, 60, 60), "Ramp": (140, 140, 140), "GuardRoom": (215, 205, 185),
}


def P3(x, y, z=0.0):
    return r3.Point3d(float(x), float(y), float(z))


def _turn(a, b, c):
    a1 = math.atan2(b[1] - a[1], b[0] - a[0]); a2 = math.atan2(c[1] - b[1], c[0] - b[0])
    return math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)


def ring_to_curve(pts, z):
    """Closed ring (list of xy, no repeat) -> PolyCurve with arcs re-fitted."""
    pts = [tuple(p) for p in pts]
    n = len(pts)
    seglen = [math.dist(pts[i], pts[(i + 1) % n]) for i in range(n)]
    pc = r3.PolyCurve()
    i = 0
    # start at a vertex that is a corner (long segment before it) to avoid splitting an arc run
    start = int(np.argmax(seglen))
    order = [(start + 1 + k) % n for k in range(n)]
    P = [pts[k] for k in order] + [pts[order[0]]]
    L = [math.dist(P[k], P[k + 1]) for k in range(len(P) - 1)]
    k = 0
    while k < len(L):
        # try to grow an arc run of short segments
        j = k
        while j < len(L) and L[j] < 6.0:
            if j > k and abs(_turn(P[j - 1], P[j], P[j + 1])) > 25.0:
                break
            if j > k + 1 and _turn(P[j - 1], P[j], P[j + 1]) * _turn(P[j - 2], P[j - 1], P[j]) < 0:
                break
            j += 1
        best = None
        if j - k >= 3:
            # largest run k..m (m<=j) that fits a circle
            m = j
            while m - k >= 3:
                Q = np.array(P[k:m + 1])
                (cx, cy), rr, res = fit_circle(Q)
                if res.max() < ARC_TOL and rr < 5000:
                    best = (m, (cx, cy), rr)
                    break
                m -= 1
        if best:
            m, c, rr = best
            mid = P[(k + m) // 2] if (m - k) % 2 == 0 else (
                (P[(k + m) // 2][0] + P[(k + m) // 2 + 1][0]) / 2, (P[(k + m) // 2][1] + P[(k + m) // 2 + 1][1]) / 2)
            # project mid onto circle
            a = math.atan2(mid[1] - c[1], mid[0] - c[0])
            mid = (c[0] + rr * math.cos(a), c[1] + rr * math.sin(a))
            arc = r3.Arc(P3(*P[k], z), P3(*mid, z), P3(*P[m], z))
            pc.Append(arc)
            k = m
        else:
            pc.Append(r3.Line(P3(*P[k], z), P3(*P[k + 1], z)))
            k += 1
    return pc


def sector_curve(c, r0, r1, a0, a1, z):
    am = (a0 + a1) / 2
    pt = lambda r, a: P3(c[0] + r * math.cos(a), c[1] + r * math.sin(a), z)
    pc = r3.PolyCurve()
    pc.Append(r3.Arc(pt(r1, a0), pt(r1, am), pt(r1, a1)))
    pc.Append(r3.Line(pt(r1, a1), pt(r0, a1)))
    pc.Append(r3.Arc(pt(r0, a1), pt(r0, am), pt(r0, a0)))
    pc.Append(r3.Line(pt(r0, a0), pt(r1, a0)))
    return pc


def split_holes(P):
    """Split a polygon with holes into hole-free pieces (vertical cuts through hole centroids)."""
    pieces = [P]
    for h in P.interiors:
        cx = Polygon(h).centroid.x
        x0, y0, x1, y1 = P.bounds
        cut = LineString([(cx, y0 - 10), (cx, y1 + 10)])
        nxt = []
        for q in pieces:
            if q.intersects(cut):
                nxt += [g for g in split(q, cut).geoms if g.area > 1e-6]
            else:
                nxt.append(q)
        pieces = nxt
    out = []
    for q in pieces:
        if len(q.interiors):
            out += split_holes(q)
        else:
            out.append(orient(q, 1.0))
    return out


def profile_curves(prof, z):
    t = prof["type"]
    if t == "sector":
        return [sector_curve(prof["c"], prof["r0"], prof["r1"], prof["a0"], prof["a1"], z)]
    if t == "rect":
        pts = rect_pts(prof["p0"], prof["p1"], prof["w"])
        if not pts:
            return []
        P = orient(Polygon(pts), 1.0)
        return [ring_to_curve(list(P.exterior.coords)[:-1], z)]
    P = Polygon(prof["outer"], prof.get("holes") or [])
    if not P.is_valid:
        P = P.buffer(0)
    polys = [P] if P.geom_type == "Polygon" else list(P.geoms)
    out = []
    for q in polys:
        for piece in (split_holes(q) if len(q.interiors) else [orient(q, 1.0)]):
            ring = list(piece.exterior.coords)[:-1]
            # drop collinear / duplicate points
            out.append(ring_to_curve(ring, z))
    return out


class Writer:
    def __init__(self):
        self.m = r3.File3dm()
        self.m.Settings.ModelUnitSystem = r3.UnitSystem.Inches
        self.m.Settings.ModelAbsoluteTolerance = 0.01
        self.m.Settings.ModelAngleToleranceDegrees = 1.0
        self.layers = {}
        self.groups = {}
        self.stats = dict(objects=0, invalid=0, open=0)

    def layer(self, path):
        if path in self.layers:
            return self.layers[path]
        parts = path.split("::")
        parent = None
        for d in range(len(parts)):
            key = "::".join(parts[:d + 1])
            if key not in self.layers:
                L = r3.Layer()
                L.Name = parts[d]
                col = LAYER_COLORS.get(parts[d], (180, 180, 180))
                L.Color = (*col, 255)
                if parent is not None:
                    L.ParentLayerId = self.m.Layers.FindIndex(parent).Id
                self.layers[key] = self.m.Layers.Add(L)
            parent = self.layers[key]
        return self.layers[path]

    def group(self, name):
        if name not in self.groups:
            g = r3.Group(); g.Name = name
            self.m.Groups.Add(g)
            self.groups[name] = self.m.Groups.FindName(name).Index
        return self.groups[name]

    def add_xsec(self, s):
        """Side section (s, z) drawn in its vertical plane at one edge, extruded across the width."""
        prof = s["profile"]
        M = xsec_frame(prof)
        pl = r3.Polyline()
        for q in list(prof["section"]) + [prof["section"][0]]:
            x, y, z, _ = M @ np.array([q[0], q[1], 0.0, 1.0])
            pl.Add(float(x), float(y), float(z))
        crv = pl.ToPolylineCurve()
        ext = r3.Extrusion.Create(crv, prof["w"], True)
        if ext is not None:
            c = ext.GetBoundingBox().Center
            mid = M @ np.array([0.0, 0.0, prof["w"] / 2, 1.0])
            far = M @ np.array([0.0, 0.0, prof["w"], 1.0])
            # Create() extrudes along the curve-plane normal; flip if it went the wrong way
            v = (far - M[:, 3])[:2]
            if (c.X - mid[0]) * v[0] + (c.Y - mid[1]) * v[1] < -1.0:
                ext = r3.Extrusion.Create(crv, -prof["w"], True)
        return ext

    def add_solid(self, s):
        li = self.layer(s["layer"])
        if s["profile"]["type"] == "xsec":
            ext = self.add_xsec(s)
            if ext is None or not ext.IsValid:
                self.stats["invalid"] += 1
                return
            if not ext.IsSolid:
                self.stats["open"] += 1
            a = r3.ObjectAttributes()
            a.LayerIndex = li
            a.Name = s["name"]
            for kk, v in s["attrs"].items():
                a.SetUserString(str(kk), json.dumps(v) if not isinstance(v, str) else v)
            a.SetUserString("z0", f"{s['z0']:.3f}")
            a.SetUserString("z1", f"{s['z1']:.3f}")
            self.m.Objects.AddExtrusion(ext, a)
            self.stats["objects"] += 1
            return
        h = s["z1"] - s["z0"]
        for k, crv in enumerate(profile_curves(s["profile"], s["z0"])):
            ext = r3.Extrusion.Create(crv, h, True)
            if ext is None:
                self.stats["invalid"] += 1
                continue
            bb = ext.GetBoundingBox()
            if bb.Min.Z < s["z0"] - 1e-6:        # extruded downward -> flip
                ext = r3.Extrusion.Create(crv, -h, True)
            if not ext.IsValid:
                self.stats["invalid"] += 1
            if not ext.IsSolid:
                self.stats["open"] += 1
            a = r3.ObjectAttributes()
            a.LayerIndex = li
            a.Name = s["name"] if k == 0 else f"{s['name']}_{k+1}"
            for kk, v in s["attrs"].items():
                a.SetUserString(str(kk), json.dumps(v) if not isinstance(v, str) else v)
            a.SetUserString("z0", f"{s['z0']:.3f}")
            a.SetUserString("z1", f"{s['z1']:.3f}")
            if "room" in s["attrs"]:
                a.AddToGroup(self.group(s["name"].rsplit("_", 1)[0]))
            self.m.Objects.AddExtrusion(ext, a)
            self.stats["objects"] += 1

    def notes(self, cfg):
        """Parametric inputs as user text on a PARAMETERS layer (rhino3dm cannot write doc notes)."""
        L = r3.Layer(); L.Name = "PARAMETERS"; L.Visible = True
        def flat(d, pre=""):
            for k, v in d.items():
                if isinstance(v, dict):
                    yield from flat(v, pre + k + ".")
                else:
                    yield pre + k, str(v)
        for k, v in flat(cfg):
            L.SetUserString(k, v)
        L.SetUserString("units", "inches (display feet-inches)")
        L.SetUserString("source", "src/run.py - edit config.yaml and rerun")
        self.m.Layers.Add(L)

    def write(self, path):
        OUT.mkdir(exist_ok=True)
        self.m.Write(str(path), 8)


def main(floors):
    W = Writer()
    for F in floors:
        p = BUILD / f"{F}_solids.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            W.add_solid(s)
    import yaml
    W.notes(yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8")))
    out = OUT / "Prince_Residence.3dm"
    W.write(out)
    print("wrote", out, W.stats)
    return W.stats


if __name__ == "__main__":
    main(sys.argv[1:] or ["GF", "FF", "SF", "MASSING", "STAIRS", "SITE"])
