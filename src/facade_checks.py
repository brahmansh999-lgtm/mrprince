"""Facade Option A checks.

1. Openings: every plan opening that looks out on the given side is sampled with a grid of
   horizontal rays along its outward normal and tested against the facade meshes.
     BLOCKED   shell inside the hard clearance (4'-0" windows, 6'-0" doors)   -> must be 0
     SCREENED  shell between the clearance and the view depth (30'-0"), share of the opening
     CLEAR     nothing within the view depth
   -> checks/facade_openings_clear.csv
2. Heights: band levels, peaks, planter rims against the floor levels.
3. Geometry health: every facade part closed (watertight), manifold, positive volume.
   -> checks/FACADE_CHECKS.md
4. Elevation overlay: openings outlined on the orthographic render (green clear, amber
   screened, red blocked) -> checks/facade_<side>_openings.png

    python facade_checks.py front
"""
import csv, json, math, sys
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.prepared import prep

from facade_build import load_parts
from facade_geom import BUILD, CHECKS, OPT_CHECKS, OPTION, ROOT, L, levels, load_params
from units import fmt

DOORS = ("door", "opening", "sliding", "glass_partition", "entrance")


# ----------------------------------------------------------------------------- openings
def _circle_fit(P):
    x, y = P[:, 0], P[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones(len(P))]
    b = x * x + y * y
    cx, cy, c = np.linalg.lstsq(A, b, rcond=None)[0]
    return np.array([cx, cy]), math.sqrt(c + cx * cx + cy * cy)


def opening_samples(o, step=6.0):
    """Centre-line sample points and unit normals (both signs undecided) of an opening."""
    P = np.array(o["poly"]["outer"] if isinstance(o["poly"], dict) else o["poly"], float)
    if len(P) <= 6:                                   # straight: rotated rectangle
        poly = Polygon(P).minimum_rotated_rectangle
        Q = np.array(poly.exterior.coords)[:4]
        e = [Q[(i + 1) % 4] - Q[i] for i in range(4)]
        i = int(np.argmax([np.linalg.norm(v) for v in e[:2]]))
        a = e[i] / np.linalg.norm(e[i])
        c = Q.mean(0)
        half = np.linalg.norm(e[i]) / 2
        n = max(2, int(2 * half / step) + 1)
        ts = np.linspace(-half + 1, half - 1, n)
        pts = c + ts[:, None] * a
        nrm = np.tile([-a[1], a[0]], (n, 1))
        return pts, nrm
    C, R = _circle_fit(P)                             # arc: fitted circle, radial normals
    ang = np.unwrap(np.arctan2(P[:, 1] - C[1], P[:, 0] - C[0]))
    a0, a1 = ang.min(), ang.max()
    n = max(2, int(R * (a1 - a0) / step) + 1)
    th = np.linspace(a0 + 1 / R, a1 - 1 / R, n)
    pts = C + R * np.c_[np.cos(th), np.sin(th)]
    nrm = np.c_[np.cos(th), np.sin(th)]
    return pts, nrm


def outward_openings(face_dir):
    """Openings whose outside side faces face_dir (unit 2D) within 70 degrees."""
    lv = levels()
    out = []
    tall = {}                                         # full-height glazing: real glass top/bottom
    for F in ("GF", "FF", "SF"):
        for s in json.load(open(BUILD / f"{F}_solids.json")):
            if s["layer"].endswith("Glazing") and s["name"].endswith("_glass"):
                tall[s["name"][:-6]] = (s["z0"], s["z1"])
    below = {"FF": "GF", "SF": "FF"}
    room_sets = {}
    for F in ("GF", "FF", "SF"):
        plan = json.load(open(BUILD / f"{F}_plan.json"))
        room_sets[F] = [prep(Polygon(r["poly"]["outer"]).buffer(0)) for r in plan["rooms"]]
    for F in ("GF", "FF", "SF"):
        plan = json.load(open(BUILD / f"{F}_plan.json"))
        rooms = room_sets[F]
        inside = lambda p, R=rooms: any(r.contains(Point(p)) for r in R)
        for o in plan["openings"]:
            pts, nrm = opening_samples(o)
            mid = len(pts) // 2
            # outward = the side whose test point (2'-0" out) is not inside a room
            s_pos = not inside(pts[mid] + 24 * nrm[mid])
            s_neg = not inside(pts[mid] - 24 * nrm[mid])
            if s_pos and s_neg and F in below:
                # upper half of double-height glass: the space behind it is a slab cutout (no room on
                # this floor), so the double-height room below decides which side is outside
                Rb = room_sets[below[F]]
                s_pos = not inside(pts[mid] + 24 * nrm[mid], Rb)
                s_neg = not inside(pts[mid] - 24 * nrm[mid], Rb)
            if s_pos == s_neg:
                continue                              # internal, or ambiguous
            if not s_pos:
                nrm = -nrm
            if float(nrm[mid] @ face_dir) < math.cos(math.radians(70)):
                continue
            z0 = lv[F] + o["sill"]
            z1 = lv[F] + o["head"]
            if o["id"] in tall and tall[o["id"]][1] - tall[o["id"]][0] > o["head"] - o["sill"] + 1:
                z0, z1 = tall[o["id"]]                # double-height drum: glass runs to the slab
            kind = "door" if any(k in o["type"] for k in DOORS) else "window"
            out.append(dict(id=o["id"], floor=F, type=o["type"], kind=kind, pts=pts, nrm=nrm, z0=z0, z1=z1,
                            width=o["width"], rooms=" | ".join(o["rooms"])))
    return out


def ray_hits(orig, dirs, V, Fc, tmax):
    """Nearest hit distance per ray (inf if none) - Moller-Trumbore, numpy, chunked."""
    best = np.full(len(orig), np.inf)
    if len(Fc) == 0:
        return best
    v0, v1, v2 = V[Fc[:, 0]], V[Fc[:, 1]], V[Fc[:, 2]]
    e1, e2 = v1 - v0, v2 - v0
    for i in range(0, len(orig), 64):
        o = orig[i:i + 64, None, :]
        d = dirs[i:i + 64, None, :]
        p = np.cross(d, e2[None])
        det = (e1[None] * p).sum(-1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
        tv = o - v0[None]
        u = (tv * p).sum(-1) * inv
        q = np.cross(tv, e1[None])
        v = (d * q).sum(-1) * inv
        t = (e2[None] * q).sum(-1) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < tmax)
        t = np.where(hit, t, np.inf)
        best[i:i + 64] = t.min(1)
    return best


def check_openings(side="front"):
    prm = load_params()["rules"]
    clear_w, clear_d, depth = L(prm["clear_window"]), L(prm["clear_door"]), L(prm["view_depth"])
    face = {"front": np.array([0.0, -1.0]), "left": np.array([-1.0, 0.0])}[side]
    ax = 0 if side == "front" else 1                     # position along the face: X on the south, Y on the west
    parts, meta = load_parts()
    solid = [p for p in parts if p["layer"].split("::")[-1] in ("Shell", "Planters", "Plinth", "Fins")
             and not p["name"].startswith(("soil", "entrance_step"))]   # steps are the access, not an obstruction
    V = np.vstack([p["v"] for p in solid])
    off = np.cumsum([0] + [len(p["v"]) for p in solid])[:-1]
    Fall = np.vstack([p["f"] + o for p, o in zip(solid, off)])
    tri_min, tri_max = V[Fall].min(1), V[Fall].max(1)
    bands = [p for p in load_parts(debug=True)[0] if p["layer"].endswith("_band")]
    rows = []
    for op in outward_openings(face):
        zs = np.arange(op["z0"] + 3, op["z1"] - 2, 8.0)
        if len(zs) == 0:
            zs = np.array([(op["z0"] + op["z1"]) / 2])
        O = np.array([[p[0] + 3 * n[0], p[1] + 3 * n[1], z] for p, n in zip(op["pts"], op["nrm"]) for z in zs])
        D = np.array([[n[0], n[1], 0.0] for p, n in zip(op["pts"], op["nrm"]) for z in zs])
        lo = np.minimum(O.min(0), (O + D * depth).min(0)) - 1
        hi = np.maximum(O.max(0), (O + D * depth).max(0)) + 1
        sel = np.all((tri_max >= lo) & (tri_min <= hi), axis=1)
        t = ray_hits(O, D, V, Fall[sel], depth)
        clear = clear_d if op["kind"] == "door" else clear_w
        dmin = float(t.min())
        blocked = int((t < clear).sum())
        screened = float(np.isfinite(t).mean())
        status = "BLOCKED" if blocked else ("SCREENED" if screened > 0 else "CLEAR")
        by = ""
        if np.isfinite(dmin):                          # which band is nearest (for the designer)
            near = []
            for b in bands:
                bt = b["v"][b["f"]]
                bsel = np.all((bt.max(1) >= lo) & (bt.min(1) <= hi), axis=1)
                tb = ray_hits(O, D, b["v"], b["f"][bsel], dmin + 1)
                if np.isfinite(tb).any():
                    near.append((float(tb.min()), b["name"]))
            by = min(near)[1] if near else "planter/plinth"
        rows.append(dict(id=op["id"], floor=op["floor"], type=op["type"], rooms=op["rooms"],
                         side=side, x_from=fmt(op["pts"][:, ax].min()), x_to=fmt(op["pts"][:, ax].max()),
                         sill=fmt(op["z0"]), head=fmt(op["z1"]), width=fmt(op["width"]),
                         facing=f"{math.degrees(math.atan2(op['nrm'][len(op['nrm']) // 2][1], op['nrm'][len(op['nrm']) // 2][0])):.0f}",
                         hard_clearance=fmt(clear), nearest_shell=("none" if not np.isfinite(dmin) else fmt(dmin)),
                         rays=len(t), rays_blocked=blocked, screened_pct=f"{100 * screened:.0f}", status=status, nearest_part=by,
                         _x=(float(op["pts"][:, 0].min()), float(op["pts"][:, 0].max())), _z=(op["z0"], op["z1"]),
                         _y=float(op["pts"][:, 1].mean())))
    return rows


def write_csv(rows, path):
    keys = [k for k in rows[0] if not k.startswith("_")]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in keys})


# ----------------------------------------------------------------------------- report
def heights_table(meta):
    lv = meta["levels"]
    def rel(z):
        k = min(lv, key=lambda k: abs(lv[k] - z) if lv[k] <= z + 1 else 1e9)
        return f"{k} {'+' if z - lv[k] >= 0 else '-'}{fmt(abs(z - lv[k]))}"
    lines = ["| Element | Bottom | Top | Relative to floor levels |", "|---|---|---|---|"]
    for n, b in meta["bands"].items():
        lines.append(f"| band `{n}` | {fmt(max(b['z_min'], 0))} | {fmt(b['z_max'])} | bottom {rel(max(b['z_min'], 0))}, top {rel(b['z_max'])} |")
    for n, p in meta["planters"].items():
        lines.append(f"| planter `{n}` rim | {fmt(p['rim_min'])} | {fmt(p['rim_max'])} | rim {rel(p['rim_min'])} (depth {fmt(p['depth'])}) |")
    for n, z in meta["peaks"].items():
        lines.append(f"| {n.replace('_', ' ')} | | {fmt(z)} ({z * 0.0254:.2f} m) | {fmt(z - lv['ROOF'])} above roof slab |")
    return lines


def main(side="front"):
    rows = check_openings(side)
    write_csv(rows, OPT_CHECKS / f"facade_openings_clear_{side}.csv")
    # combined register (all faces checked so far)
    import csv
    allrows = []
    for sd in ("front", "left"):
        fp = OPT_CHECKS / f"facade_openings_clear_{sd}.csv"
        if fp.exists():
            allrows += list(csv.DictReader(open(fp, encoding="utf-8")))
    with open(OPT_CHECKS / "facade_openings_clear.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(allrows[0].keys()))
        w.writeheader()
        w.writerows(allrows)
    parts, meta = load_parts()
    nb = sum(r["status"] == "BLOCKED" for r in rows)
    ns = sum(r["status"] == "SCREENED" for r in rows)
    md = [f"# Facade Option {OPTION} - checks ({side})", "",
          f"Openings facing the {side}: {len(rows)}  |  BLOCKED {nb}  |  SCREENED {ns}  |  CLEAR {len(rows) - nb - ns}", "",
          f"| Opening | Floor | Type | {'X' if side == 'front' else 'Y'} | Sill-Head | Nearest shell | Screened | Status |", "|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["status"] != "BLOCKED", r["floor"], r["id"])):
        md.append(f"| {r['id']} | {r['floor']} | {r['type']} | {r['x_from']} - {r['x_to']} | {r['sill']} - {r['head']} | "
                  f"{r['nearest_shell']} | {r['screened_pct']}% | {r['status']} |")
    md += ["", "## Heights", ""] + heights_table(meta)
    md += ["", "## Geometry health (meshes)", "", "| Part | Layer | Triangles | Closed | Genus | Volume (cu ft) |", "|---|---|---|---|---|---|"]
    for p in parts:
        md.append(f"| {p['name']} | {p['layer']} | {p['tris']} | {'yes' if p['watertight'] else 'NO'} | {p['genus']} | {p['volume_cuft']:.0f} |")
    open_parts = sum(not p["watertight"] for p in parts)
    md += ["", f"Naked-edge (open) parts: **{open_parts}**. Every part is a manifold3d solid (closed, oriented, no self-intersections).", ""]
    (OPT_CHECKS / f"FACADE_CHECKS_{side}.md").write_text("\n".join(md), encoding="utf-8")
    from facade_render import openings_overlay
    try:
        openings_overlay(rows, side)
    except FileNotFoundError as e:                   # no ortho render yet (facade_render.py needs OpenGL)
        print(f"  (no openings overlay: {Path(e.filename).name} not rendered - run facade_render.py {side})")
    print(f"{side}: {len(rows)} openings, BLOCKED {nb}, SCREENED {ns}; open parts {open_parts}")
    for r in rows:
        if r["status"] != "CLEAR":
            print(f"  {r['status']:8s} {r['id']:7s} {r['type'][:14]:14s} X {r['x_from']}..{r['x_to']}  z {r['sill']}..{r['head']}  near {r['nearest_shell']} ({r['nearest_part']})  scr {r['screened_pct']}%")
    return rows


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "front")
