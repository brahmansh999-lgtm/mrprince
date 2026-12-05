"""Site -> build/SITE_solids.json  (GF sheet, model inches, top of ground = 0'-0")

Boundary wall : 9" thick, outer face on the plot line, 6'-0" high (config site.boundary_wall_height).
                Front gaps read from the A-STAIR layer: sliding gate and wicket gate.
                On the east side the wall stops where the building sits on the boundary (as drawn).
Guard room    : walls traced from the A-STAIR wall faces at the front, 9'-0" high + 6" roof slab,
                street-side gap as a window (sill 3'-0", head 7'-0").
Gates         : 2" steel leaves, full gap width, height = boundary wall.
Ground        : flat at 0'-0" (6" thick):  landscape (green hatch), hardscape/driveway (the rest).
Water body    : teal hatch region recessed 1'-0" (config site.water_body_depth); 4 1/2" kerb,
                water surface 3" below ground, basin floor 6" thick.
Revolving car platform: flush disc in the driveway (circle fitted from the drawing).
No trees / planting (brief).
"""
import json, math
import numpy as np
import pymupdf
from shapely.geometry import Polygon, Point, LineString, box, MultiPoint
from shapely.ops import unary_union, polygonize
from plan import XF, ring_list
from extract import polys_of
from glass import fit_circle
from pdfgeom import Sheet
from build import CFG, BUILD, ROOT
from units import parse_len

WALL_T = 9.0
BW_H = parse_len(CFG["site"]["boundary_wall_height"])
WATER_D = parse_len(CFG["site"]["water_body_depth"])
GR_H = parse_len(CFG["site"].get("guard_room_height", "9'-0\""))
GROUND_T = 6.0
GREEN = (0.28, 0.59, 0.13)
TEAL = (0.0, 0.68, 0.68)


def hatch_region(page, xf, color, grow, min_sqft, clip):
    """Region covered by a dash/dot hatch of one colour (strokes merged by `grow` inches)."""
    pts = []
    for dr in page.get_drawings():
        if dr.get("layer") != "LANDSCAPE" or dr.get("fill") is not None:
            continue
        c = dr.get("color") or ()
        if len(c) != 3 or max(abs(a - b) for a, b in zip(c, color)) > 0.02:
            continue
        r = dr["rect"]
        if max(r.width, r.height) > 8:          # skip tree / shrub outlines
            continue
        pts.append(xf.p(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)))
    if not pts:
        return Polygon()
    g = 4.0                                   # snap to a 4" grid first (fast union)
    cells = {(int(x // g), int(y // g)) for x, y in pts}
    U = unary_union([box(i * g, j * g, (i + 1) * g, (j + 1) * g) for i, j in cells])
    U = U.buffer(grow, join_style="mitre").buffer(-grow * 1.2, join_style="mitre")
    keep = [Polygon(P.exterior) for P in polys_of(U) if P.area > min_sqft * 144]
    return unary_union(keep).intersection(clip) if keep else Polygon()


def main():
    gp = json.loads((BUILD / "GF_plan.json").read_text())
    xf = XF(gp["xform"]["x0"], gp["xform"]["y0"], *gp["scale_ptft"])
    W, D = gp["plot"]["w"], gp["plot"]["d"]
    m = json.loads((BUILD / "massing_meta.json").read_text())
    foot = unary_union([Polygon(r["outer"], r["holes"]) for r in m["slab_polys"]["GF"]])
    sheet = Sheet(str(ROOT / CFG["sheets"]["GF"]))
    page = pymupdf.open(str(ROOT / CFG["sheets"]["GF"]))[0]
    solids = []

    def add(name, layer, z0, z1, P, **attrs):
        for i, q in enumerate(P if isinstance(P, list) else polys_of(P)):
            if q.area < 4 or z1 - z0 < 0.01:
                continue
            q = q.simplify(0.2)
            solids.append(dict(name=f"{name}_{i+1}" if i else name, layer=layer, z0=z0, z1=z1,
                               profile={"type": "poly", **ring_list(q)}, attrs=attrs))

    # ---------------- A-STAIR faces (front wall pieces + guard room)
    L = [LineString([xf.p(a) for a in q["pts"]]) for q in sheet.paths if q["layer"] == "A-STAIR" and len(q["pts"]) > 1]
    faces = [f for f in polygonize(unary_union(L)) if f.area > 144]
    gr_box = box(245, -1, 336, 79)
    room = max([f for f in faces if f.intersection(gr_box).area > 0.9 * f.area], key=lambda f: f.area)
    gr_walls = unary_union([f for f in faces if f is not room]).intersection(gr_box)
    front_faces = unary_union([f for f in faces if f is not room]).difference(gr_box)

    # front gaps from the drawn wall ends on the street line (inner face y = 9")
    ends = sorted({round(c[0], 1) for l in L for c in l.coords if abs(c[1] - 9.0) < 0.5 and c[0] < W - 20})
    gates = dict(sliding=(17.1, 179.2), wicket=(507.5, 561.4))
    for k, (a, b) in list(gates.items()):            # snap to drawn ends if present
        a2 = min(ends, key=lambda e: abs(e - a)); b2 = min(ends, key=lambda e: abs(e - b))
        gates[k] = (a2 if abs(a2 - a) < 3 else a, b2 if abs(b2 - b) < 3 else b)

    # east boundary: wall only where the building does not sit on the line (drawn inner face x = W-9)
    east = [(c0, c1) for l in L for (c0, c1) in [(l.coords[0], l.coords[-1])]
            if abs(c0[0] - (W - WALL_T)) < 0.5 and abs(c1[0] - (W - WALL_T)) < 0.5]
    east_runs = sorted({(round(min(a[1], b[1]), 1), round(max(a[1], b[1]), 1)) for a, b in east})
    bw = [box(0, 0, gates["sliding"][0], WALL_T),                       # front, west of sliding gate
          box(gates["wicket"][1], 0, W, WALL_T),                        # front, east of wicket
          box(0, 0, WALL_T, D), box(0, D - WALL_T, W, D),               # west, rear
          front_faces]
    for y0, y1 in east_runs:
        bw.append(box(W - WALL_T, max(0, y0 - (WALL_T if y0 < 20 else 0)), W, min(D, y1 + (WALL_T if y1 > D - 70 else 0))))
    rear_div = [l for l in L if abs(l.coords[0][1] - l.coords[-1][1]) > 60 and 300 < l.coords[0][0] < 500 and min(l.coords[0][1], l.coords[-1][1]) > 1400]
    if len(rear_div) >= 2:
        xs = sorted(l.coords[0][0] for l in rear_div)
        ys = [c[1] for l in rear_div for c in l.coords]
        bw.append(box(xs[0], min(ys), xs[-1], D))
    boundary = unary_union(bw).difference(gr_box).difference(foot)
    add("SITE_BOUNDARY_WALL", "SITE::Boundary", 0, BW_H, boundary, element="boundary wall", height=BW_H)

    # ---------------- guard room
    win = box(266.4, -1, 290.5, WALL_T + 0.5).intersection(box(245, 0, 336, 78))
    add("SITE_GUARD_ROOM_WALLS", "SITE::GuardRoom", 0, GR_H, gr_walls, element="guard room wall")
    add("SITE_GUARD_ROOM_SILL", "SITE::GuardRoom", 0, 36, win, element="guard room window sill")
    add("SITE_GUARD_ROOM_HEADER", "SITE::GuardRoom", 84, GR_H, win, element="guard room window header")
    add("SITE_GUARD_ROOM_ROOF", "SITE::GuardRoom", GR_H, GR_H + 6, Polygon(room.exterior).union(gr_walls).envelope,
        element="guard room roof slab")
    add("SITE_GUARD_ROOM_FLOOR", "SITE::GuardRoom", -GROUND_T, 0, room, element="guard room floor",
        area_sqft=round(room.area / 144, 1))

    # ---------------- gates
    for k, (a, b) in gates.items():
        add(f"SITE_{k.upper()}_GATE", "SITE::Gates", 0, BW_H, box(a, WALL_T / 2 - 1, b, WALL_T / 2 + 1),
            element=f"{k} gate", width=round(b - a, 1))

    # ---------------- ground: water, landscape, hardscape
    inner = box(WALL_T, WALL_T, W - WALL_T, D - WALL_T).difference(foot.buffer(0.01)).difference(unary_union(bw).buffer(0.01)).difference(gr_box)
    water = hatch_region(page, xf, TEAL, 6.0, 20, inner)
    green = hatch_region(page, xf, GREEN, 8.0, 15, inner.difference(water.buffer(6)))
    hard = inner.difference(water).difference(green)
    hard = unary_union([q for q in polys_of(hard.buffer(-1, join_style="mitre").buffer(1, join_style="mitre")) if q.area > 144])
    # revolving car platform: circle fitted to the drawn ring around its label
    lab = [t for t in sheet.texts() if t["text"] == "REVOLVING"]
    disc = Polygon()
    if lab:
        c0 = xf.p((lab[0]["cx"], lab[0]["cy"]))
        best = None
        for q in sheet.paths:
            if len(q["pts"]) < 6:
                continue
            P = np.array([xf.p(a) for a in q["pts"]])
            if np.hypot(*(P.mean(0) - c0)) > 200:
                continue
            (cx, cy), r, res = fit_circle(P)
            if 60 < r < 130 and res.max() < 1.0 and math.dist((cx, cy), c0) < r:
                best = max(best or (0, None), (len(P), ((cx, cy), r)), key=lambda t: t[0])
        if best and best[1]:
            (cx, cy), r = best[1]
            disc = Point(cx, cy).buffer(r, 128).intersection(inner)
    add("SITE_HARDSCAPE_DRIVEWAY", "SITE::Driveway", -GROUND_T, 0, hard.difference(disc), element="driveway / hardscape",
        area_sqft=round(hard.area / 144, 1))
    add("SITE_REVOLVING_PLATFORM", "SITE::Driveway", -GROUND_T, 0.5, disc, element="revolving car platform",
        diameter=round(2 * math.sqrt(disc.area / math.pi), 1) if not disc.is_empty else 0)
    add("SITE_LANDSCAPE", "SITE::Landscape", -GROUND_T, 0, green, element="landscape (flat)", area_sqft=round(green.area / 144, 1))
    kerb = water.difference(water.buffer(-4.5, join_style="mitre"))
    pool = water.buffer(-4.5, join_style="mitre")
    add("SITE_WATER_KERB", "SITE::Water", -WATER_D - GROUND_T, 0, kerb, element="water body kerb")
    add("SITE_WATER_BASIN", "SITE::Water", -WATER_D - GROUND_T, -WATER_D, pool, element="water body basin floor")
    add("SITE_WATER", "SITE::Water", -WATER_D, -3.0, pool, element="water (surface 3\" below ground)",
        area_sqft=round(water.area / 144, 1), depth=WATER_D)
    (BUILD / "SITE_solids.json").write_text(json.dumps(solids))
    meta = dict(gates={k: dict(x0=a, x1=b, width=b - a) for k, (a, b) in gates.items()},
                water_sqft=water.area / 144, landscape_sqft=green.area / 144, hardscape_sqft=hard.area / 144,
                guard_room_sqft=room.area / 144, revolving_diameter=2 * math.sqrt(disc.area / math.pi) if not disc.is_empty else 0,
                east_runs=east_runs)
    (BUILD / "site_meta.json").write_text(json.dumps(meta, indent=1))
    return solids, meta


if __name__ == "__main__":
    S, meta = main()
    from collections import Counter
    print(len(S), Counter(s["layer"] for s in S))
    print(json.dumps(meta, indent=1))
