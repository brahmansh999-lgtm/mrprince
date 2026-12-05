"""FACADE OPTION A - build the sculpted shell from facade_params.yaml.

Engine: CadQuery / OpenCascade (in the venv) for the smooth lofts (each ribbon is ONE
B-spline loft through rounded sections), tessellated and combined with manifold3d
(robust mesh booleans: union of the ribbons, planter troughs cut out, trim at ground).

Output: build/FACADE_A.npz   mesh per part (inches, Z-up) + layer + name
        build/FACADE_A_meta.json   band levels, peaks, planter rims, solid checks

    python facade_build.py          (run from src/, or via run.py)
"""
import json, math, sys, time

import numpy as np
import cadquery as cq
import manifold3d as m3d
import trimesh
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.gp import gp_Pnt
from OCP.GeomAbs import GeomAbs_C2
from scipy.interpolate import make_interp_spline, PchipInterpolator

from facade_geom import BUILD, L, FrontBase, load_params, levels

UP = np.array([0.0, 0.0, 1.0])


# ----------------------------------------------------------------------------- sections
def rounded_rect(b0, b1, n0, n1, r, k=40):
    """Closed polyline (b, n) of a rounded rectangle, k points, fixed start point."""
    r = max(0.05, min(r, (b1 - b0) / 2 * 0.98, (n1 - n0) / 2 * 0.98))
    cb, cn = (b0 + b1) / 2, (n0 + n1) / 2
    hb, hn = (b1 - b0) / 2 - r, (n1 - n0) / 2 - r
    # perimeter parametrised by arc length so every section has matching vertex spacing
    segs = [("l", (cb + hb + r, cn - hn), (cb + hb + r, cn + hn)),
            ("a", (cb + hb, cn + hn), 0.0),
            ("l", (cb + hb, cn + hn + r), (cb - hb, cn + hn + r)),
            ("a", (cb - hb, cn + hn), 0.5 * math.pi),
            ("l", (cb - hb - r, cn + hn), (cb - hb - r, cn - hn)),
            ("a", (cb - hb, cn - hn), math.pi),
            ("l", (cb - hb, cn - hn - r), (cb + hb, cn - hn - r)),
            ("a", (cb + hb, cn - hn), 1.5 * math.pi)]
    lens = [math.dist(s[1], s[2]) if s[0] == "l" else r * math.pi / 2 for s in segs]
    tot = sum(lens)
    out = []
    for i in range(k):
        t = (i + 0.5) / k * tot
        for s, ln in zip(segs, lens):
            if t <= ln + 1e-9:
                f = t / ln if ln > 0 else 0
                if s[0] == "l":
                    out.append((s[1][0] + (s[2][0] - s[1][0]) * f, s[1][1] + (s[2][1] - s[1][1]) * f))
                else:
                    a = s[2] + f * math.pi / 2
                    out.append((s[1][0] + r * math.cos(a), s[1][1] + r * math.sin(a)))
                break
            t -= ln
    return out


# ----------------------------------------------------------------------------- spines
class Spine:
    """Smooth spine from elevation control points. X, Z use a C2 cubic spline over chord
    length; H, D, OFF use PCHIP (no overshoot). Plan Y = base(X) - OFF, or a fixed y."""

    def __init__(self, pts, base, off=0.0, y=None, peaks=None, y_max=None, y_soft=24.0):
        P = []
        for p in pts:
            p = [peaks.get(v, v) if isinstance(v, str) else v for v in p]
            P.append([float(v) for v in p] + ([off] if len(p) < 5 else []))
        self.P = np.array(P)
        X, Z = self.P[:, 0], self.P[:, 1]
        s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(X), np.diff(Z)))])
        self.s, self.len = s, s[-1]
        k = min(3, len(s) - 1)
        self.fX = make_interp_spline(s, X, k=k, bc_type="natural" if k == 3 else None)
        self.fZ = make_interp_spline(s, Z, k=k, bc_type="natural" if k == 3 else None)
        self.fH, self.fD, self.fO = (PchipInterpolator(s, self.P[:, i]) for i in (2, 3, 4))
        self.base, self.y, self.y_max, self.y_soft = base, y, y_max, y_soft
        self.tip0, self.tip1 = self.P[0, 2] < 1, self.P[-1, 2] < 1

    def point(self, t):
        X, Z, O = float(self.fX(t)), float(self.fZ(t)), float(self.fO(t))
        if self.y is not None:
            Y = self.y - O
            n = np.array([0.0, -1.0])
        else:
            Y = float(self.base.y(X)) - O
            n = self.base.normal(X)
            if self.y_max is not None:                 # smooth min: don't recede behind y_max
                k = self.y_soft
                w = 1 / (1 + math.exp(-(Y - self.y_max) / (k / 4)))
                Y = Y - k * math.log1p(math.exp((Y - self.y_max) / k)) if Y - self.y_max < 30 * k else self.y_max
                n = (1 - w) * n + w * np.array([0.0, -1.0])
                n /= np.linalg.norm(n)
        return np.array([X, Y, Z]), np.array([n[0], n[1], 0.0])

    def frames(self, ts):
        """Origins, tangent T, outward N (horizontal-ish, square to T), B = T x N (in facade)."""
        O = np.array([self.point(t)[0] for t in ts])
        Nh = np.array([self.point(t)[1] for t in ts])
        T = np.gradient(O, axis=0)
        T /= np.linalg.norm(T, axis=1)[:, None]
        N = Nh - (Nh * T).sum(1)[:, None] * T
        N /= np.linalg.norm(N, axis=1)[:, None]
        B = np.cross(T, N)
        # keep B pointing 'up/left' consistently along the band (no flips)
        ref = B[len(B) // 2] if abs(B[len(B) // 2] @ UP) > 0.3 else B[len(B) // 2]
        if ref @ UP < 0 and abs(ref @ UP) > 0.3:
            B = -B
        for i in range(1, len(B)):
            if B[i] @ B[i - 1] < 0:
                B[i] = -B[i]
        return O, T, N, B

    def samples(self, per100, t0=0.0, t1=None):
        t1 = self.len if t1 is None else t1
        n = max(8, int(math.ceil((t1 - t0) / 100 * per100)) + 1)
        # cluster samples toward the ends (tips need more sections)
        u = (1 - np.cos(np.linspace(0, math.pi, n))) / 2
        return t0 + (t1 - t0) * (0.15 * u + 0.85 * np.linspace(0, 1, n))

    def t_at_x(self, x):
        ts = np.linspace(0, self.len, 2000)
        xs = self.fX(ts)
        return float(ts[np.argmin(np.abs(xs - x))])


# ----------------------------------------------------------------------------- loft
def loft(O, B, N, secs, tip0=False, tip1=False):
    """OCC ThruSections through 3D section wires (smooth, one face). secs[i] = [(b, n)...]."""
    ts = BRepOffsetAPI_ThruSections(True, False, 1e-4)
    ts.SetContinuity(GeomAbs_C2)                 # (SetSmoothing crashes OCC 7.9 with many sections)
    ts.CheckCompatibility(False)
    keep = []                                   # OCP: keep python refs alive until Build()
    for i in range(len(O)):
        if (i == 0 and tip0) or (i == len(O) - 1 and tip1):
            v = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, O[i]))).Vertex()
            keep.append(v)
            ts.AddVertex(v)
            continue
        pts = [cq.Vector(*map(float, O[i] + b * B[i] + n * N[i])) for b, n in secs[i]]
        w = cq.Wire.assembleEdges([cq.Edge.makeSpline(pts, periodic=True)])
        keep.append(w)
        ts.AddWire(w.wrapped)
    ts.Build()
    return cq.Shape.cast(ts.Shape())


def to_manifold(shape, tol):
    v, f = shape.tessellate(tol, 0.2)
    v = np.array([(p.x, p.y, p.z) for p in v])
    f = np.array(f, dtype=np.int64)
    tm = trimesh.Trimesh(v, f, process=True, validate=True)
    tm.merge_vertices(digits_vertex=4)
    tm.update_faces(tm.nondegenerate_faces())
    tm.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(tm)
    M = m3d.Manifold(m3d.Mesh(vert_properties=tm.vertices.astype(np.float32),
                              tri_verts=tm.faces.astype(np.uint32)))
    if M.status() != m3d.Error.NoError or M.is_empty():
        raise RuntimeError(f"tessellation not manifold ({M.status()}), watertight={tm.is_watertight}")
    return M


def mesh_of(M):
    m = M.to_mesh()
    return np.asarray(m.vert_properties)[:, :3].astype(np.float64), np.asarray(m.tri_verts).astype(np.int64)


# ----------------------------------------------------------------------------- build
def build(side="front"):
    t0 = time.time()
    prm = load_params()
    lv = levels()
    sh = prm["shell"]
    R, K, per100, tol = L(sh["edge_radius"]), int(sh["section_points"]), float(sh["sections_per_100in"]), L(sh["mesh_tolerance"])
    peaks = {"peak_front_left": L(prm["peaks"]["front_left"]), "peak_front_right": L(prm["peaks"]["front_right"])}
    F = prm[side]
    base = FrontBase("FF")

    spines, parts, meta = {}, [], dict(bands={}, planters={}, peaks=peaks, levels=lv)
    shell_ms, cav_ms, planter_ms, debug = [], [], [], []

    for name, b in F["bands"].items():
        sp = Spine(b["pts"], base, off=float(b.get("offset", 0)), y=b.get("y"), peaks=peaks,
                   y_max=b.get("y_max", F.get("y_max")), y_soft=float(F.get("y_soft", 24)))
        spines[name] = sp
        ts = sp.samples(per100)
        O, T, N, B = sp.frames(ts)
        secs = []
        for t in ts:
            h, d = max(float(sp.fH(t)), 0.6), max(float(sp.fD(t)), 0.6)
            secs.append(rounded_rect(-h / 2, h / 2, -d / 2, d / 2, R, K))
        shp = loft(O, B, N, secs, sp.tip0, sp.tip1)
        if not shp.isValid():
            print(f"  ! {name}: OCC loft not valid", file=sys.stderr)
        M = to_manifold(shp, tol)
        shell_ms.append(M)
        debug.append((name, M))
        zs = O[:, 2]
        hs = np.array([float(sp.fH(t)) for t in ts])
        meta["bands"][name] = dict(layer=b.get("layer", "Shell"), z_min=float((zs - hs / 2).min()),
                                   z_max=float((zs + hs / 2).max()), x=[float(O[:, 0].min()), float(O[:, 0].max())],
                                   y=[float(O[:, 1].min()), float(O[:, 1].max())], occ_valid=bool(shp.isValid()))

    # planters: trough = outer lens-shaped tub along part of a band, cavity cut, soil inside
    for name, p in F.get("planters", {}).items():
        sp = spines[p["band"]]
        ta, tb = sorted((sp.t_at_x(p["x"][0]), sp.t_at_x(p["x"][1])))
        ts = sp.samples(per100 * 2, ta, tb)
        O, T, N, B = sp.frames(ts)
        dep, hgt, wall, drop = L(p["depth"]), L(p["height"]), L(p["wall"]), L(p["soil_drop"])
        u = (ts - ta) / (tb - ta)
        taper = np.sin(np.pi * u) ** 0.6                          # 0 at the ends -> lens plan shape
        outer, cav, soil = [], [], []
        for i, t in enumerate(ts):
            h, d = float(sp.fH(t)), float(sp.fD(t))
            k = taper[i]
            D = d + (dep - d) * k
            top = h / 2 + (hgt - h / 2) * k
            bot = -h / 2
            outer.append(rounded_rect(bot, top, -D / 2 - 0.0, D / 2, R, K))
            cw = max(0.8, (D - 2 * wall) * k)
            cbot = top - max(0.8, (top - bot - wall) * k)
            cav.append(rounded_rect(cbot, top + 30, -cw / 2, cw / 2, min(R, 3), K))
            soil.append(rounded_rect(cbot + 0.05, max(cbot + 0.6, top - drop), -cw / 2 + 0.05, cw / 2 - 0.05, min(R, 3) * 0.9, K))
        Mo = to_manifold(loft(O, B, N, outer), tol)
        Mc = to_manifold(loft(O, B, N, cav), tol)
        Ms = to_manifold(loft(O[1:-1], B[1:-1], N[1:-1], soil[1:-1]), tol)
        planter_ms.append((name, Mo, Ms))
        cav_ms.append(Mc)
        rim = O[:, 2] + np.array([s[0] for s in [(max(b for b, n in sec),) for sec in outer]])
        meta["planters"][name] = dict(on=p["band"], x=p["x"], rim_min=float(rim[len(rim) // 4: -len(rim) // 4].min()),
                                      rim_max=float(rim.max()), depth=dep)

    # plinth: constant section along the base line, rounded tips
    pl = F.get("plinth")
    if pl:
        for i, (xa, xb) in enumerate(pl["runs"]):
            h, d = L(pl["height"]), L(pl["depth"])
            pts = [[xa, h / 2 - 2, 0, d, pl["offset"]], [xa + 12, h / 2 - 2, h, d, pl["offset"]],
                   [(xa + xb) / 2, h / 2 - 2, h, d, pl["offset"]], [xb - 12, h / 2 - 2, h, d, pl["offset"]],
                   [xb, h / 2 - 2, 0, d, pl["offset"]]]
            sp = Spine(pts, base)
            ts = sp.samples(per100 * 2)
            O, T, N, B = sp.frames(ts)
            secs = [rounded_rect(-max(sp.fH(t), .6) / 2, max(sp.fH(t), .6) / 2, -d / 2, d / 2, R, K) for t in ts]
            parts.append(("Plinth", f"plinth_{i + 1}", to_manifold(loft(O, B, N, secs, True, True), tol)))

    st = F.get("steps")
    if st:
        xa, xb = st["x"]
        n, rz, tr, yd = int(st["risers"]), L(st["riser"]), L(st["tread"]), float(st["y_door"])
        for k in range(n):                                       # top step = foyer level, lowest = 1 riser
            depth = tr * (n - k)
            M = m3d.Manifold.cube([xb - xa, depth, rz * (k + 1)]).translate([xa, yd - depth, 0])
            parts.append(("Plinth", f"entrance_step_{k + 1}", M))

    # booleans
    gz = L(sh["ground_cut"])
    cut = m3d.Manifold.batch_boolean(cav_ms, m3d.OpType.Add) if cav_ms else None
    shell = m3d.Manifold.batch_boolean(shell_ms, m3d.OpType.Add)
    if cut:
        shell = shell - cut
    shell = shell.trim_by_plane([0, 0, 1], gz)
    parts.insert(0, ("Shell", "shell_front", shell))
    for name, Mo, Ms in planter_ms:
        parts.append(("Planters", f"planter_{name}", (Mo - cut).trim_by_plane([0, 0, 1], gz)))
        parts.append(("Planters", f"soil_{name}", Ms))

    # individual bands (before the union) - for the checks only, never exported
    parts += [("_band", n, M) for n, M in debug]

    # write
    arrays, info = {}, []
    for i, (layer, name, M) in enumerate(parts):
        v, f = mesh_of(M)
        tm = trimesh.Trimesh(v, f, process=False)
        arrays[f"v{i}"], arrays[f"f{i}"] = v.astype(np.float32), f.astype(np.int32)
        info.append(dict(i=i, layer=f"FACADE::{layer}", name=name, tris=len(f), watertight=bool(tm.is_watertight),
                         volume_cuft=float(M.volume() / 1728), genus=int(M.genus()),
                         bbox=[[float(a) for a in v.min(0)], [float(a) for a in v.max(0)]]))
    np.savez_compressed(BUILD / "FACADE_A.npz", **arrays)
    meta["parts"] = info
    json.dump(meta, open(BUILD / "FACADE_A_meta.json", "w"), indent=1)
    print(f"facade {side}: {len(parts)} parts, {sum(p['tris'] for p in info)} tris, "
          f"all watertight={all(p['watertight'] for p in info)}  ({time.time() - t0:.0f}s)")
    return meta


def load_parts(debug=False):
    from facade_geom import opt_file
    meta = json.load(open(opt_file("FACADE_A_meta", ".json")))
    z = np.load(opt_file("FACADE_A", ".npz"))
    ps = [p for p in meta["parts"] if debug or not p["layer"].endswith("_band")]
    return [dict(p, v=z[f"v{p['i']}"].astype(np.float64), f=z[f"f{p['i']}"]) for p in ps], meta


if __name__ == "__main__":
    build("front")
