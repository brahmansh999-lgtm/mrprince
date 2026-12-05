"""PDF -> per-floor plan JSON (model units: inches; X east, Y north, origin SW plot corner).

Usage: python src/extract.py GF [FF SF]
Writes build/<FLOOR>_plan.json and build/<FLOOR>_raw.pkl (raw-pt geometry for checks).
"""
import json, math, pickle, sys, re
from pathlib import Path
import numpy as np
import yaml
import shapely
from shapely.geometry import Polygon, LineString, Point, MultiPolygon, box, mapping
from shapely.ops import unary_union, polygonize
from shapely import affinity

from pdfgeom import Sheet, Xform
from walls import detect_walls, wall_union, edge_lines, is_stray
from glass import glass_bands, merge_arcs, fit_circle, _sagitta, dedupe_straight
from openings import end_faces, pair_faces
from units import parse_len, parse_pair, fmt

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)

DOOR_SWING_MAX_R = 6.0 * 11.52     # arcs up to 6 ft radius are door leaves
RAY_MAX = 16 * 11.52               # max opening width searched from a wall end


def polys_of(g):
    if g.is_empty:
        return []
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area > 1e-6]


# --------------------------------------------------------------------------- doors
SWING_LAYERS = {"DOORS", "TEXT", "Glass", "WALL", "AR-BRICK WALL-1-0.30", "A-HATCH", "hatch", ""}


def chain_lines(lines, tol=0.08, max_seg=10.0, max_turn=25.0):
    """Join short 2-pt segments into smooth polylines: at each end pick the
    unused neighbour segment with the smallest turn angle (< max_turn deg)."""
    from collections import defaultdict
    key = lambda p: (round(p[0] / tol), round(p[1] / tol))
    segs = [list(l.coords) for l in lines if len(l.coords) == 2 and l.length < max_seg]
    other = [l for l in lines if not (len(l.coords) == 2 and l.length < max_seg)]
    adj = defaultdict(list)
    for i, c in enumerate(segs):
        adj[key(c[0])].append(i)
        adj[key(c[-1])].append(i)

    def turn(u, v):
        a1 = math.atan2(u[1], u[0]); a2 = math.atan2(v[1], v[0])
        return abs(math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi))

    used = [False] * len(segs)
    out = []
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = True
        chain = list(segs[i])
        for _ in range(2):
            while True:
                end, prev = chain[-1], chain[-2]
                din = (end[0] - prev[0], end[1] - prev[1])
                best, bt = None, max_turn
                for j in adj[key(end)]:
                    if used[j]:
                        continue
                    c = segs[j] if key(segs[j][0]) == key(end) else segs[j][::-1]
                    t = turn(din, (c[1][0] - c[0][0], c[1][1] - c[0][1]))
                    if t < bt:
                        best, bt = (j, c), t
                if best is None:
                    break
                used[best[0]] = True
                chain.append(best[1][1])
            chain = chain[::-1]
        out.append(LineString(chain))
    return out + other


def door_swings(sheet, glass_small_arcs, plot_box):
    """Door swing arcs: chained polylines / beziers that fit a circle of radius
    1.5'..6' with a 45..100 deg sweep, on architectural layers."""
    raw = []
    for p in sheet.paths:
        if p["layer"] not in SWING_LAYERS:
            continue
        l = LineString(p["pts"])
        if l.length < 0.05 or not plot_box.contains(l.centroid):
            continue
        if l.length > 80:
            continue
        raw.append(l)
    cands = chain_lines(raw) + glass_small_arcs
    out = []
    for c in cands:
        if _sagitta(c) < 0.8 or len(c.coords) < 4:
            continue
        P = np.array(c.coords)
        (cx, cy), r, res = fit_circle(P)
        if not (1.5 * 11.52 * 0.96 <= r <= DOOR_SWING_MAX_R) or res.max() > 0.25:
            continue
        ang = np.unwrap(np.arctan2(P[:, 1] - cy, P[:, 0] - cx))
        sweep = math.degrees(abs(ang[-1] - ang[0]))
        if not (40 <= sweep <= 100 or 160 <= sweep <= 190):
            continue
        out.append(dict(hinge=(cx, cy), r=r, sweep=sweep, geom=c,
                        kind="swing" if sweep <= 100 else "swing180"))
    # dedupe (same hinge & radius)
    ded = []
    for d in out:
        if not any(math.dist(d["hinge"], e["hinge"]) < 1 and abs(d["r"] - e["r"]) < 1 for e in ded):
            ded.append(d)
    return ded


# --------------------------------------------------------------------------- openings by ray-cast
def ray_openings(faces, paired_idx, obstacles, max_d=RAY_MAX):
    """From each unpaired wall end face, sweep along its outward normal until the
    swept rectangle first touches an obstacle (walls / glass)."""
    out = []
    for k, f in enumerate(faces):
        if k in paired_idx:
            continue
        a, b, n = np.array(f["a"]), np.array(f["b"]), np.array(f["n"])
        # inset the face slightly so the ray rectangle does not touch its own wall sides
        d_ab = (b - a) / np.linalg.norm(b - a)
        a2, b2 = a + d_ab * 0.25, b - d_ab * 0.25
        ray = Polygon([a2 + n * 0.05, b2 + n * 0.05, b2 + n * max_d, a2 + n * max_d])
        hit = obstacles.intersection(ray)
        if hit.is_empty:
            continue
        # distance along n to first hit
        pts = np.array([c for g in getattr(hit, "geoms", [hit]) for c in (g.exterior.coords if g.geom_type == "Polygon" else g.coords)])
        dist = float(((pts - a) @ n).min())
        if dist < 0.5:
            continue
        rect = Polygon([a, b, b + n * dist, a + n * dist])
        out.append(dict(face=k, width=dist, poly=rect, faces=(f,)))
    return out


# --------------------------------------------------------------------------- main
def extract(floor):
    sheet = Sheet(str(ROOT / CFG["sheets"][floor]))
    # --- calibration frame: plot boundary rectangle on A-STAIR (largest closed rect)
    xs = [c[0] for p in sheet.layer("A-STAIR") for c in p["pts"]]
    ys = [c[1] for p in sheet.layer("A-STAIR") for c in p["pts"]]
    plot_raw = (min(xs), min(ys), max(xs), max(ys)) if xs else None

    faces_all, cand, strokes, caps = detect_walls(sheet)
    W = wall_union(cand)
    walls = polys_of(W)

    bands = dedupe_straight(merge_arcs(glass_bands(sheet)))
    small_arcs, gbands = [], []
    for g in bands:
        if g["kind"] == "arc" and g["thick"] < 0.5 and g["r1"] < DOOR_SWING_MAX_R:
            # single-line small arc on Glass = glass door swing
            c = g["c"]; r = g["r1"]
            ts = np.linspace(g["a0"], g["a1"], 24)
            small_arcs.append(LineString([(c[0] + r * math.cos(t), c[1] + r * math.sin(t)) for t in ts]))
        elif g["length"] > 6:
            gbands.append(g)
    plot_box = box(*plot_raw).buffer(-2)
    doors = door_swings(sheet, small_arcs, plot_box)

    # glass polygons trimmed by walls
    for g in gbands:
        g["poly_trim"] = g["poly"].difference(W)
    G = unary_union([g["poly"] for g in gbands]) if gbands else Polygon()

    ef = end_faces(walls)
    pairs = pair_faces(ef, W)
    paired = {k for p in pairs for k in (p["i"], p["j"])}
    obstacles = unary_union([W, G])
    rays = ray_openings(ef, paired, obstacles)
    gaps = pairs + rays
    # drop gaps that are fully glass (glazing already represented)
    for gp in gaps:
        gp["glass_frac"] = gp["poly"].intersection(G).area / max(gp["poly"].area, 1e-6)
    # tiny gaps (< 6") are drafting slivers -> solid wall
    sliver = [g for g in gaps if g["width"] < 6 * 0.96]
    gaps = [g for g in gaps if g["width"] >= 6 * 0.96]
    if sliver:
        W = unary_union([W] + [g["poly"] for g in sliver])
        walls = polys_of(W)
    # door leaves -> opening rectangles
    host = unary_union([W, G] + [g["poly"] for g in gaps])
    door_ops = []
    for d in doors:
        hx, hy = d["hinge"]
        cs = list(d["geom"].coords) if d["geom"].geom_type == "LineString" else [c for gg in d["geom"].geoms for c in gg.coords]
        ends = [cs[0], cs[-1]]
        if d.get("kind") == "swing180":
            # centre-pivot leaf: opening = the semicircle's diameter
            seg = LineString(ends)
            E = ends[1]
        else:
            E = min(ends, key=lambda e: host.distance(Point(e)))
            seg = None
        if host.distance(Point(E)) > 3 or host.distance(Point(hx, hy)) > 3:
            d["host"] = None
            continue
        if seg is None:
            seg = LineString([(hx, hy), E])
        # host thickness: probe perpendicular
        th = 8.64
        for g in gbands:
            if g["poly"].distance(seg.centroid) < 1:
                th = max(min(g["thick"] if g["thick"] > 1 else 4.32, 10), 4.32)
        rect = seg.buffer(th / 2 + 0.3, cap_style="flat")
        # inside an existing gap?
        gap = next((g for g in gaps if g["poly"].buffer(2).intersection(seg).length > 0.4 * seg.length), None)
        if gap is not None:
            gap["doors"] = gap.get("doors", []) + [d]
            d["host"] = "gap"
            continue
        door_ops.append(dict(poly=rect, width=seg.length, door=d, faces=(), cut=seg.buffer(12, cap_style="flat")))
        d["host"] = "glass"
    # cut door openings out of glazing
    if door_ops:
        D = unary_union([o["cut"] for o in door_ops])
        for g in gbands:
            g["poly_trim"] = g["poly_trim"].difference(D)
    return dict(sheet=sheet, plot_raw=plot_raw, door_ops=door_ops, walls=walls, W=W, strokes=strokes, caps=caps,
                glass=gbands, G=G, doors=doors, end_faces=ef, gaps=gaps)


if __name__ == "__main__":
    for fl in sys.argv[1:] or ["GF"]:
        r = extract(fl)
        print(fl, "walls", len(r["walls"]), "glass", len(r["glass"]), "doors", len(r["doors"]), "gaps", len(r["gaps"]))


# --------------------------------------------------------------------------- rooms + labels
LABEL_SKIP = {"UP", "DN", "sliding", "N", "sink", "W.B.", "WM", "TV UNIT", "DRESSER", "CONSOLE", "VANITY",
              "ISLAND", "VEGGIE", "BOWL", "FRIDGE", "WORK TOP", "SINK", "T.V CONSOLE", "BAR", "COUNTER"}


def room_labels(sheet, plot_box):
    """Group text lines into labels: a name line followed (in reading order) by a size line."""
    T = [t for t in sheet.texts() if plot_box.contains(Point(t["cx"], t["cy"]))]
    names, sizes, levels = [], [], []
    for t in T:
        tx = t["text"].strip()
        if parse_pair(tx):
            sizes.append(t)
        elif re.match(r"LVL\s*\+", tx):
            levels.append(t)
        elif (re.search(r"[A-Z]{3,}", tx) or re.match(r"^([A-Z]\.){2,}[A-Z]?\.?$", tx)) and tx not in LABEL_SKIP and not re.match(r"^\d", tx):
            names.append(t)
    return names, sizes, levels


def build_rooms(res, partitions=True):
    W, G = res["W"], res["G"]
    parts = [W, G] + [g["poly"] for g in res["gaps"]] + [o["poly"] for o in res["door_ops"]]
    if partitions:
        # unhatched partitions / screens: long architectural lines inside the building
        env = unary_union(parts).convex_hull
        for e in edge_lines(res["sheet"]):
            if is_stray(e) or e.length < 2.5 * 11.45 or not env.contains(e.centroid):
                continue
            if len(e.coords) == 2:
                (ax_, ay_), (bx_, by_) = e.coords
                ang = math.degrees(math.atan2(by_ - ay_, bx_ - ax_)) % 90
                if 4 < ang < 86:       # cutout X-diagonals / leaders, not partitions
                    continue
            parts.append(e.buffer(0.15, cap_style="flat"))
    U = unary_union(parts).buffer(0.02, join_style="mitre")
    holes = []
    for P in polys_of(U):
        for ring in P.interiors:
            h = Polygon(ring)
            if h.area > 4 * 11.52 ** 2 * 0.9:     # > ~4 sq ft
                holes.append(h)
    return U, holes
