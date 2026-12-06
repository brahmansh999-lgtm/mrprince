"""Convert an extract() result (raw PDF points) into a floor-plan JSON in model inches.

Model axes: X = east (from page y), Y = north (from page x), origin = SW plot corner.
Per-axis scales come from calibrate.fit() (least squares on labelled dimensions).
"""
import json, math, re, sys
import numpy as np
from shapely.geometry import Polygon, Point, LineString, box, mapping
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely import affinity

from extract import extract, build_rooms, room_labels, polys_of, CFG, BUILD, ROOT
from calibrate import measurements, fit, lift_hole_dims
from units import parse_len, parse_pair, fmt

WET = re.compile(r"TOILET|WC|SHOWER|BATH|P\.?D\.?R", re.I)
KITCHEN = re.compile(r"KITCHEN|UTILITY|PANTRY|WASHING", re.I)


class XF:
    def __init__(self, x0, y0, kx_ptft, ky_ptft):
        self.x0, self.y0 = x0, y0
        self.sx = 12.0 / ky_ptft      # inches per pt along page y -> model X
        self.sy = 12.0 / kx_ptft      # inches per pt along page x -> model Y

    def p(self, q):
        return ((q[1] - self.y0) * self.sx, (q[0] - self.x0) * self.sy)

    def geom(self, g):
        # X = sx*(y - y0) ; Y = sy*(x - x0)   -> affine [a b d e xoff yoff]
        return affinity.affine_transform(g, [0, self.sx, self.sy, 0, -self.sx * self.y0, -self.sy * self.x0])

    def arc(self, c, r0, r1, a0, a1):
        """Transform an arc given in raw (centre, radii, angles). The swap x<->y mirrors
        angles: theta' = pi/2 - theta.  Scales are equal to 1e-4 so radius uses the mean."""
        s = (self.sx + self.sy) / 2
        C = self.p(c)
        b0, b1 = math.pi / 2 - a1, math.pi / 2 - a0
        return dict(c=C, r0=r0 * s, r1=r1 * s, a0=b0, a1=b1)

    def as_dict(self):
        return dict(x0=self.x0, y0=self.y0, sx=self.sx, sy=self.sy)


def ring_list(P):
    P = orient(P, 1.0)
    return dict(outer=[list(map(float, c)) for c in P.exterior.coords[:-1]],
                holes=[[list(map(float, c)) for c in r.coords[:-1]] for r in P.interiors])


def piece_angles(c, poly):
    P = np.array(poly.exterior.coords)
    ang = np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0])
    a = np.sort(ang % (2 * math.pi))
    gaps = np.diff(np.r_[a, a[0] + 2 * math.pi])
    k = int(np.argmax(gaps))
    a0, a1 = a[(k + 1) % len(a)], a[k]
    if a1 < a0:
        a1 += 2 * math.pi
    return a0, a1


def build_plan(floor, scale=None, origin=None):
    """scale/origin: pass the GF calibration for upper floors. All sheets share one drawing scale
    and an identical plot rectangle, so one transform registers every floor (lift/stair cores align)."""
    res = extract(floor)
    sheet = res["sheet"]
    if scale is None:
        rows, _ = measurements(floor, res)
        F = fit(rows, lift_hole_dims(res))
        scale = (F[0]["k"] * 12, F[1]["k"] * 12)
    # origin: GF plot boundary SW corner. Upper floors are registered later (register.py)
    x0, y0, x1, y1 = res["plot_raw"]
    if origin is not None:
        x0, y0 = origin
    xf = XF(x0, y0, scale[0], scale[1])
    pb = box(*res["plot_raw"])
    U, holes = build_rooms(res)
    names, sizes, levels = room_labels(sheet, pb)
    texts = sheet.texts()
    sliding = [t for t in texts if t["text"].lower() == "sliding"]

    # ---------------- rooms
    rooms = []
    for h in holes:
        nm = [n for n in names if h.contains(Point(n["cx"], n["cy"]))]
        if not nm:
            continue
        nm_sorted = sorted(nm, key=lambda n: (-n["cx"], n["cy"]))
        # multi-line names: lines stacked in raw x (DOUBLE HTD. / DRAWING ROOM, OPEN TO / SKY / COURTYARD)
        name = " ".join(n["text"] for n in nm_sorted)
        sz = [s for s in sizes if h.contains(Point(s["cx"], s["cy"]))]
        lv = [l for l in levels if h.contains(Point(l["cx"], l["cy"]))]
        H = xf.geom(h)
        rooms.append(dict(name=name, labels=[s["text"] for s in sz],
                          label_pts=[xf.p((s["cx"], s["cy"])) for s in sz],
                          names=[n["text"] for n in nm_sorted],
                          level=parse_len(re.sub(r"LVL\s*\+?\s*", "", lv[0]["text"])) if lv else 0.0,
                          area_sqft=H.area / 144.0, poly=ring_list(H)))

    def room_at(pt_raw):
        for h, r in zip([h for h in holes], rooms):
            pass
        best = None
        for r in rooms:
            P = Polygon(r["poly"]["outer"])
            d = P.distance(Point(xf.p(pt_raw)))
            if best is None or d < best[0]:
                best = (d, r["name"])
        return best[1] if best else ""

    def rooms_touching(poly_raw):
        Pm = xf.geom(poly_raw).buffer(14)   # within 14" either side
        return [r["name"] for r in rooms if Polygon(r["poly"]["outer"], r["poly"]["holes"]).intersects(Pm)]

    def dominant_room(poly_raw):
        """Room the opening mainly serves: largest overlap with a 14" band either side."""
        Pm = xf.geom(poly_raw).buffer(14)
        best = max(((Polygon(r["poly"]["outer"], r["poly"]["holes"]).intersection(Pm).area, r["name"]) for r in rooms
                    if not re.search(r"OPEN TO|CUTOUT|COURTYARD|TERRACE|^(DRY )?LANDSCAPE$", r["name"])), default=(0, ""))
        return best[1] if best[0] > 0 else ""

    footprint = unary_union([U] + [Polygon(r) for P in polys_of(U) for r in [P.exterior]])

    open_sky = unary_union([h for h in holes if any(h.contains(Point(n["cx"], n["cy"])) and re.search("OPEN TO|SKY|COURTYARD", n["text"]) for n in names)])

    def is_external(poly_raw):
        # outside (or open-to-sky courtyard) on at least one side
        Pm = poly_raw.buffer(10).difference(footprint.difference(open_sky))
        return Pm.area > 5

    # ---------------- walls
    # buffer(0) removes zero-width spikes in a few hatch outlines (area unchanged)
    #             and degenerate holes (< 1 sq in) that would break the solids
    def _clean(q):
        return Polygon(q.exterior, [h for h in q.interiors if Polygon(h).area > 1.0])
    walls = [ring_list(_clean(q)) for P in res["walls"] for q in polys_of(xf.geom(P).buffer(0))]

    hd = CFG["doors"]; wd = CFG["windows"]
    door_head = parse_len(hd["head_GF"] if floor == "GF" else hd["head_upper"])

    openings = []
    oid = 0

    def add_op(kind, poly_raw, width_pt, sill, head, extra=None):
        nonlocal oid
        oid += 1
        rm = rooms_touching(poly_raw)
        s = (xf.sx + xf.sy) / 2
        o = dict(id=f"{floor}-{oid:03d}", floor=floor, type=kind, width=width_pt * s, sill=sill, head=head,
                 height=head - sill, rooms=rm, poly=ring_list(orient(xf.geom(poly_raw).buffer(0), 1.0)))
        if extra:
            o.update(extra)
        openings.append(o)
        return o

    glass_gaps = [g for g in res["gaps"] if g["glass_frac"] > 0.5]
    for g in res["gaps"]:
        if g["glass_frac"] > 0.5:
            continue
        kind = "door" if g.get("doors") else "opening"
        add_op(kind, g["poly"], g["width"], 0.0, door_head)
    for o in res["door_ops"]:
        add_op("glazed_door", o["poly"], o["width"], 0.0, door_head)

    # ---------------- glass pieces
    glass = []
    for g in res["glass"]:
        pieces = polys_of(g["poly_trim"])
        for pc in pieces:
            if pc.area < 4:
                continue
            near_sliding = any(pc.distance(Point(t["cx"], t["cy"])) < 22 for t in sliding)
            ext = is_external(pc)
            rm = rooms_touching(pc)
            dom = dominant_room(pc)
            kit = bool(KITCHEN.search(dom))
            wet = (not kit) and bool(WET.search(dom))
            if near_sliding:
                kind, sill, head = "sliding_door", 0.0, door_head
            elif ext:
                if wet:
                    kind, sill, head = "window_toilet", parse_len(wd["toilet_sill"]), parse_len(wd["toilet_head"])
                elif kit:
                    kind, sill, head = "window_kitchen", parse_len(wd["kitchen_sill"]), parse_len(wd["kitchen_head"])
                else:
                    kind, sill, head = "window", parse_len(wd["sill"]), parse_len(wd["head"])
            else:
                kind, sill, head = "glass_partition", 0.0, door_head
            if g["kind"] == "arc":
                a0, a1 = piece_angles(g["c"], pc)
                geo = xf.arc(g["c"], g["r0"], g["r1"], a0, a1)
                geo["kind"] = "arc"
                width = (a1 - a0) * (g["r0"] + g["r1"]) / 2
            else:
                mrr = pc.minimum_rotated_rectangle
                cs = list(mrr.exterior.coords)
                e1, e2 = math.dist(cs[0], cs[1]), math.dist(cs[1], cs[2])
                if e1 >= e2:
                    p0 = ((cs[1][0] + cs[2][0]) / 2, (cs[1][1] + cs[2][1]) / 2); p1 = ((cs[3][0] + cs[0][0]) / 2, (cs[3][1] + cs[0][1]) / 2)
                    th = e2
                else:
                    p0 = ((cs[0][0] + cs[1][0]) / 2, (cs[0][1] + cs[1][1]) / 2); p1 = ((cs[2][0] + cs[3][0]) / 2, (cs[2][1] + cs[3][1]) / 2)
                    th = e1
                s = (xf.sx + xf.sy) / 2
                geo = dict(kind="straight", p0=xf.p(p0), p1=xf.p(p1), thick=max(th * s, 1.0))
                width = max(e1, e2)
            extra = dict(geom=geo, external=ext)
            if g["kind"] != "arc":
                host = max(glass_gaps, key=lambda gg: gg["poly"].intersection(pc).area, default=None)
                if host is not None and host["poly"].intersection(pc).area > 0.5 * pc.area:
                    # window sits in a wall gap: sill wall / header take the full wall thickness
                    hp = host["poly"].intersection(pc.minimum_rotated_rectangle.buffer(0.01, join_style="mitre")
                                                   .union(host["poly"]).envelope)
                    extra["host"] = ring_list(orient(xf.geom(host["poly"]).buffer(0), 1.0))
                    host["used"] = True
            op = add_op(kind, pc, width, sill, head, extra)
            if "host" in op:
                op["poly"] = op["host"]
            glass.append(op["id"])

    plot = dict(w=(y1 - y0) * xf.sx, d=(x1 - x0) * xf.sy)
    # lift shaft polygon (for registration)
    lift = None
    for r in rooms:
        if r["name"].startswith("LIFT"):
            lift = r["poly"]["outer"]
    # config `not_openings`: gaps that are not openings (e.g. inside a slab cutout). Kept aside
    # (IDs of the rest unchanged) so massing can let the slab void flood through them.
    skip = set(CFG.get("not_openings", []))
    not_openings = [o for o in openings if o["id"] in skip]
    dup = set(CFG.get("duplicate_openings", []))
    openings = [o for o in openings if o["id"] not in skip | dup]
    out = dict(floor=floor, xform=xf.as_dict(), scale_ptft=scale, plot=plot, walls=walls,
               openings=openings, not_openings=not_openings, rooms=rooms, lift=lift,
               footprint=[ring_list(xf.geom(P)) for P in polys_of(footprint)])
    return out, res, xf


if __name__ == "__main__":
    floors = sys.argv[1:] or ["GF"]
    floors = sorted(floors, key=lambda f: f != "GF")         # GF first: it carries the calibration
    for fl in floors:
        ref = None
        if fl != "GF" and (BUILD / "GF_plan.json").exists():
            ref = json.loads((BUILD / "GF_plan.json").read_text())
        if ref:
            own_rows, _ = measurements(fl)
            own = fit(own_rows, None)
            (BUILD / f"{fl}_own_scale.json").write_text(json.dumps(dict(kx=own[0]["k"] * 12, ky=own[1]["k"] * 12)))
            plan, res, xf = build_plan(fl, scale=tuple(ref["scale_ptft"]), origin=(ref["xform"]["x0"], ref["xform"]["y0"]))
        else:
            plan, res, xf = build_plan(fl)
        (BUILD / f"{fl}_plan.json").write_text(json.dumps(plan, indent=1))
        from collections import Counter
        print(fl, "walls", len(plan["walls"]), "rooms", len(plan["rooms"]), "openings", Counter(o["type"] for o in plan["openings"]))
