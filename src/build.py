"""Plan JSON -> list of prismatic solids (profile + z-range + layer), model inches.

A solid = {name, layer, z0, z1, profile, attrs}
profile = {"type": "poly", "outer": [[x,y],...], "holes": [...]}       (lines, arcs re-fitted on export)
        | {"type": "sector", "c": [x,y], "r0", "r1", "a0", "a1"}       (exact annular sector)
        | {"type": "rect", "p0", "p1", "w"}                             (centre-line box, w = depth)

Every solid is a vertical prism, so it is closed by construction (no booleans):
walls stop at openings; each opening adds its own sill wall / header / frame / glass.
"""
import json, math, sys
from pathlib import Path
import numpy as np
import yaml
from shapely.geometry import Polygon
from units import parse_len

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
BUILD = ROOT / "build"

L = {k: parse_len(v) for k, v in CFG["levels"].items()}
SLAB = parse_len(CFG["slab_thickness"])
FRAME = parse_len(CFG["frame_width"])
GLASS_T = parse_len(CFG["glass_thickness"])
PLATFORM = parse_len(CFG["raised_platform"])
NEXT = {"GF": "FF", "FF": "SF", "SF": "ROOF"}


def ceiling(floor):
    return L[NEXT[floor]] - SLAB


def poly_profile(r):
    return {"type": "poly", "outer": r["outer"], "holes": r.get("holes", [])}


def rect_from_poly(ring):
    """Opening rectangle -> (p0, p1, depth): p0->p1 runs ALONG the opening width."""
    P = Polygon(ring).minimum_rotated_rectangle
    cs = list(P.exterior.coords)
    e1, e2 = math.dist(cs[0], cs[1]), math.dist(cs[1], cs[2])
    if e1 >= e2:   # cs0-cs1 is the long side -> width direction
        p0 = ((cs[0][0] + cs[3][0]) / 2, (cs[0][1] + cs[3][1]) / 2)
        p1 = ((cs[1][0] + cs[2][0]) / 2, (cs[1][1] + cs[2][1]) / 2)
        return p0, p1, e2
    p0 = ((cs[0][0] + cs[1][0]) / 2, (cs[0][1] + cs[1][1]) / 2)
    p1 = ((cs[3][0] + cs[2][0]) / 2, (cs[3][1] + cs[2][1]) / 2)
    return p0, p1, e1


def rect(p0, p1, w):
    return {"type": "rect", "p0": list(p0), "p1": list(p1), "w": w}


def along(p0, p1, t0, t1):
    """sub-segment of p0->p1 between distances t0..t1 from p0."""
    d = math.dist(p0, p1)
    u = ((p1[0] - p0[0]) / d, (p1[1] - p0[1]) / d)
    return (p0[0] + u[0] * t0, p0[1] + u[1] * t0), (p0[0] + u[0] * t1, p0[1] + u[1] * t1)


def frame_and_glass(F, op, base, sill, head, p0=None, p1=None, depth=None, sector=None, glazed=True, rail_bottom=True,
                    rail_top=True, frameless=False):
    """Frame members (2") + glass pane (3/8") for a straight or curved opening.
    frameless: one clear glass pane over the whole opening, no jambs or rails."""
    out = []
    if frameless and sector is None and glazed:
        w = math.dist(p0, p1)
        a, b = along(p0, p1, 0, w)
        return [(f"{op['id']}_glass", f"{F}::Glazing", base + sill, base + head, rect(a, b, GLASS_T))]
    z_s, z_h = base + sill, base + head
    fw = FRAME
    if sector is not None:
        c, r0, r1, a0, a1 = sector["c"], sector["r0"], sector["r1"], sector["a0"], sector["a1"]
        rm = (r0 + r1) / 2
        fd = min(r1 - r0, 4.0) / 2
        da = fw / rm
        jamb = lambda a, b: {"type": "sector", "c": c, "r0": rm - fd, "r1": rm + fd, "a0": a, "a1": b}
        out.append((f"{op['id']}_jambL", f"{F}::Frames", z_s, z_h, jamb(a0, a0 + da)))
        out.append((f"{op['id']}_jambR", f"{F}::Frames", z_s, z_h, jamb(a1 - da, a1)))
        if rail_top:
            out.append((f"{op['id']}_head", f"{F}::Frames", z_h - fw, z_h, jamb(a0 + da, a1 - da)))
        if rail_bottom:
            out.append((f"{op['id']}_sill", f"{F}::Frames", z_s, z_s + fw, jamb(a0 + da, a1 - da)))
        if glazed:
            g = {"type": "sector", "c": c, "r0": rm - GLASS_T / 2, "r1": rm + GLASS_T / 2, "a0": a0 + da, "a1": a1 - da}
            out.append((f"{op['id']}_glass", f"{F}::Glazing", z_s + (fw if rail_bottom else 0), z_h - (fw if rail_top else 0), g))
        return out
    w = math.dist(p0, p1)
    if w <= 2 * fw + 0.5:
        return out
    fd = min(depth, 4.0)
    a, b = along(p0, p1, 0, fw); out.append((f"{op['id']}_jambL", f"{F}::Frames", z_s, z_h, rect(a, b, fd)))
    a, b = along(p0, p1, w - fw, w); out.append((f"{op['id']}_jambR", f"{F}::Frames", z_s, z_h, rect(a, b, fd)))
    a, b = along(p0, p1, fw, w - fw)
    if rail_top:
        out.append((f"{op['id']}_head", f"{F}::Frames", z_h - fw, z_h, rect(a, b, fd)))
    if rail_bottom:
        out.append((f"{op['id']}_sill", f"{F}::Frames", z_s, z_s + fw, rect(a, b, fd)))
    if glazed:
        out.append((f"{op['id']}_glass", f"{F}::Glazing", z_s + (fw if rail_bottom else 0), z_h - (fw if rail_top else 0),
                    rect(a, b, GLASS_T)))
    return out


def full_height_ids():
    """Glazing that runs floor-to-slab with no header: external glass of the rooms listed in
    config `full_height_glazing_rooms` on GF, plus the glass directly above it on FF
    (the double-height drawing-room curtain wall)."""
    keys = [k.upper() for k in CFG.get("full_height_glazing_rooms", [])]
    gf = json.loads((BUILD / "GF_plan.json").read_text())
    ids, polys = set(), []
    for o in gf["openings"]:
        if o["type"].startswith("window") and any(any(k in r or r in k for k in keys) or "DRAWING" in r for r in o["rooms"]):
            ids.add(o["id"]); polys.append(Polygon(o["poly"]["outer"]).buffer(3))
    fp = BUILD / "FF_plan.json"
    if fp.exists() and polys:
        from shapely.ops import unary_union
        U = unary_union(polys)
        for o in json.loads(fp.read_text())["openings"]:
            P = Polygon(o["poly"]["outer"])
            if o["type"].startswith("window") and P.intersection(U).area > 0.5 * P.area:
                ids.add(o["id"])
    return ids | continuous_ids() | set(CFG.get("full_height_openings", []))


def continuous_ids():
    """config `continuous_glazing_openings`: GF + FF glass stacked as one curtain wall."""
    return set(CFG.get("continuous_glazing_openings", []))


def sill_head(F, op, FULL=None, CONT=None):
    """As-built sill / head (inches above FFL) and the rails kept at the bottom / top.
    Continuous glazing: the lower floor's glass runs up through the slab zone to the FFL above,
    and the upper floor's glass starts there with no sill rail, so nothing crosses the glass."""
    FULL = full_height_ids() if FULL is None else FULL
    CONT = continuous_ids() if CONT is None else CONT
    base, top = L[F], ceiling(F)
    sill, head = (0.0, top - base) if op["id"] in FULL else (op["sill"], op["head"])
    if op["id"] in CFG.get("main_entrance_openings", []):
        head = parse_len(CFG["doors"]["head_main_entrance"])
    if op["id"] in CFG.get("frameless_openings", []):
        sill, head = 0.0, top - base
    rail_bottom = rail_top = True
    if op["id"] in CONT:
        nxt = NEXT[F]
        if F == "GF" and nxt in L:
            head, rail_top = L[nxt] - base, False
        else:
            rail_bottom = False
    return sill, head, rail_bottom, rail_top


def build_floor(plan):
    F = plan["floor"]
    base = L[F]
    top = ceiling(F)
    solids = []
    FULL = full_height_ids()
    CONT = continuous_ids()

    def add(name, layer, z0, z1, prof, **attrs):
        if z1 - z0 > 0.01:
            solids.append(dict(name=name, layer=layer, z0=z0, z1=z1, profile=prof, attrs=attrs))

    for i, w in enumerate(plan["walls"]):
        add(f"{F}_WALL_{i+1:03d}", f"{F}::Walls", base, top, poly_profile(w))

    for op in plan["openings"]:
        t = op["type"]
        sill, head, rb, rt = sill_head(F, op, FULL, CONT)
        g = op.get("geom")
        attrs = dict(opening=op["id"], type=t, width=op["width"], sill=sill, head=head, full_height=op["id"] in FULL,
                     continuous=op["id"] in CONT)
        if g and g["kind"] == "arc":
            sec = {"type": "sector", "c": g["c"], "r0": g["r0"], "r1": g["r1"], "a0": g["a0"], "a1": g["a1"]}
            add(f"{op['id']}_header", f"{F}::Walls", base + head, top, sec, **attrs)
            add(f"{op['id']}_sillwall", f"{F}::Walls", base, base + sill, sec, **attrs)
            for n, lay, z0, z1, prof in frame_and_glass(F, op, base, sill, head, sector=g, rail_bottom=rb, rail_top=rt):
                add(n, lay, z0, z1, prof, **attrs)
            continue
        if g and g["kind"] == "straight":
            p0, p1, depth = g["p0"], g["p1"], g["thick"]
            prof = poly_profile(op["host"]) if op.get("host") else poly_profile(op["poly"])
        else:
            p0, p1, depth = rect_from_poly(op["poly"]["outer"])
            prof = poly_profile(op["poly"])
        frameless = op["id"] in CFG.get("frameless_openings", [])
        if frameless:
            pass                     # frameless glass runs floor to slab: no header, no transom
        elif op["id"] in CFG.get("glazed_transom_openings", []):
            # glazed transom: the zone above the door is glass (framed), continuous with the
            # curtain wall beside it, instead of a solid header strip
            for n, lay, z0, z1, pr in frame_and_glass(F, op, base, head, top - base, p0, p1, depth,
                                                       glazed=True, rail_bottom=True):
                add(n.replace(op["id"], op["id"] + "_transom"), lay, z0, z1, pr, **attrs)
        else:
            add(f"{op['id']}_header", f"{F}::Walls", base + head, top, prof, **attrs)
        if sill > 0:
            add(f"{op['id']}_sillwall", f"{F}::Walls", base, base + sill, prof, **attrs)
        if t == "opening":
            continue
        glazed = t not in ("door",)
        rail = rb and t not in ("door", "glazed_door", "sliding_door", "glass_partition")
        for n, lay, z0, z1, pr in frame_and_glass(F, op, base, sill, head, p0, p1, depth, glazed=glazed,
                                                  rail_bottom=rail, rail_top=rt, frameless=frameless):
            add(n, lay, z0, z1, pr, **attrs)

    # rooms: floor finish surfaces + raised platforms
    for r in plan["rooms"]:
        if F != "GF" and any(k in r["name"].upper() for k in ("CUTOUT", "OPEN TO")):
            continue        # slab cutouts / open to sky: no floor (the void is double height)
        nm = f"{F}_" + "_".join(r["name"].replace(".", "").split())
        lvl = r["level"]
        if lvl > 0:
            add(nm + "_PLATFORM", f"{F}::Slab", base, base + lvl, poly_profile(r["poly"]), room=r["name"],
                area_sqft=r["area_sqft"], level=lvl)
        add(nm + "_FLOOR", f"{F}::Rooms", base + lvl, base + lvl + 0.25, poly_profile(r["poly"]),
            room=r["name"], area_sqft=round(r["area_sqft"], 2), labels=r["labels"], level=lvl)

    # floor slabs are built in massing.py (envelopes + voids)
    return solids


if __name__ == "__main__":
    for F in sys.argv[1:] or ["GF"]:
        plan = json.loads((BUILD / f"{F}_plan.json").read_text())
        S = build_floor(plan)
        (BUILD / f"{F}_solids.json").write_text(json.dumps(S))
        from collections import Counter
        print(F, len(S), "solids", Counter(s["layer"] for s in S))
