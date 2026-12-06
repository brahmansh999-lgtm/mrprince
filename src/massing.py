"""Slabs, voids, parapets, lift core and roof -> build/MASSING_solids.json

Design logic (all levels from config.yaml):
  GF slab   top 0'-0"   = GF building envelope (slab on grade)
  FF slab   top +20'-0" = (GF envelope U FF envelope) - FF voids - lift - spiral stair well
  SF slab   top +35'-0" = (FF envelope U SF envelope) - SF voids - lift - spiral stair well
  ROOF slab top +50'-0" = SF envelope - courtyard - lift - roof-stair opening
  Voids     = regions labelled CUTOUT / OPEN TO SKY on each sheet (flood-filled inside
              the drawn walls / glass / edge lines). The courtyard stays open to the sky.
  Parapet   = 4 1/2" x 3'-3" on every slab edge that is open to the outside (terraces, roof).
  Lift      = shaft cut through every slab, overrun walls + cap above the roof.
  Roof stair landing = 3'-6" at +50'-0" at the top of the SF -> roof stair (no roof plan drawn).
Every element is a vertical prism (closed solid).
"""
import json, math
from shapely.geometry import Polygon, Point, box
from shapely.ops import unary_union
from extract import extract, polys_of
from regions import envelope, voids_flood
from plan import XF, ring_list
from build import L, CFG, BUILD, SLAB
from units import parse_len

PARAPET_H = parse_len(CFG["parapet_height"])
PARAPET_T = 4.5
LIFT_OVERRUN = parse_len(CFG["lift"]["overrun"])
MUMTY_H = parse_len(CFG.get("mumty_height", "9'-0\""))
COURTYARD_RAW = (967, 806)          # OPEN TO SKY label (FF sheet) – same point on all sheets
SPIRAL_CLEAR = 2.0                  # clearance around the spiral stair well


def floor_regions(F, xf, clear=()):
    """Envelope + voids for one sheet, in model inches (cached)."""
    cache = BUILD / f"{F}_regions.json"
    if cache.exists():
        d = json.loads(cache.read_text())
        mk = lambda L_: unary_union([Polygon(r["outer"], r["holes"]) for r in L_])
        return mk(d["foot"]), mk(d["voids"]), d["log"]
    res = extract(F)
    foot, _, _ = envelope(res)
    V, log = voids_flood(res, foot, clear=clear)
    footm, Vm = xf.geom(foot), xf.geom(V) if not V.is_empty else Polygon()
    cache.write_text(json.dumps(dict(foot=[ring_list(P) for P in polys_of(footm)],
                                     voids=[ring_list(P) for P in polys_of(Vm)], log=log)))
    return footm, Vm, log


OUTDOOR = ("TERRACE", "LANDSCAPE", "OPEN TO", "CUTOUT", "COURTYARD", "SKY")


def building_outline(plan, close_r=18.0):
    """Footprint = walls + openings + enclosed rooms (not open terraces), closed by `close_r`
    and filled. Built from the model plan, so driveway paving lines cannot leak into it."""
    parts = [Polygon(w["outer"], w["holes"]) for w in plan["walls"]]
    parts += [Polygon(o["poly"]["outer"]) for o in plan["openings"]]
    parts += [Polygon(r["poly"]["outer"]) for r in plan["rooms"] if r["name"].strip() not in ("TERRACE", "LANDSCAPE")]
    U = unary_union([q.buffer(0) for q in parts])
    U = U.buffer(close_r, join_style="mitre").buffer(-close_r, join_style="mitre")
    return unary_union([Polygon(P.exterior) for P in polys_of(U) if P.area > 30 * 144])


def glass_zone(plans, ids, setback, reach=48.0):
    """Plan zone the FF slab must stay out of for continuous GF + FF glazing: from `setback`
    inside the glass line out to `reach` beyond it, over the opening's length. Arc openings use
    their exact sector; the room side is found from the GF + FF room polygons."""
    import numpy as np
    parts = []
    # room side: GF + FF rooms together (an FF room polygon can stop short of its curved glass)
    rooms = unary_union([Polygon(r["poly"]["outer"]).buffer(0) for F in ("GF", "FF") for r in plans[F]["rooms"]])
    for F in ("GF", "FF"):
        for o in plans[F]["openings"]:
            if o["id"] not in ids:
                continue
            g = o.get("geom") or {}
            if g.get("kind") == "arc":
                c, rm = g["c"], (g["r0"] + g["r1"]) / 2
                pad = 3.0 / rm
                a0, a1 = g["a0"] - pad, g["a1"] + pad
                am = (a0 + a1) / 2
                inward = rooms.contains(Point(c[0] + (rm - 24) * math.cos(am), c[1] + (rm - 24) * math.sin(am)))
                r_in, r_out = (rm - setback, rm + reach) if inward else (rm - reach, rm + setback)
                A = np.linspace(a0, a1, 96)
                ring = [(c[0] + r_out * math.cos(t), c[1] + r_out * math.sin(t)) for t in A] + \
                       [(c[0] + max(r_in, 0) * math.cos(t), c[1] + max(r_in, 0) * math.sin(t)) for t in A[::-1]]
                parts.append(Polygon(ring).buffer(0))
            else:
                parts.append(Polygon(o["poly"]["outer"]).buffer(setback, join_style="mitre"))
    return unary_union(parts) if parts else Polygon()


def clean(g, min_sqin=36.0, opening=0.0):
    g = g.buffer(0.01, join_style="mitre").buffer(-0.01, join_style="mitre")
    if opening:      # drop slivers narrower than 2*opening
        g = g.buffer(-opening, join_style="mitre").buffer(opening, join_style="mitre")
    return [P.simplify(0.25) for P in polys_of(g) if P.area > min_sqin]


def main():
    plans = {F: json.loads((BUILD / f"{F}_plan.json").read_text()) for F in ("GF", "FF", "SF")}
    gp = plans["GF"]
    xf = XF(gp["xform"]["x0"], gp["xform"]["y0"], *gp["scale_ptft"])
    foot, V, log = {}, {}, {}
    for F in ("GF", "FF", "SF"):
        # gaps in config `not_openings` (model inches) -> raw sheet points, cleared for the flood
        raw = lambda q: ((q[1] / xf.sy) + xf.x0, (q[0] / xf.sx) + xf.y0)
        clear = [Polygon([raw(q) for q in o["poly"]["outer"]]) for o in plans[F].get("not_openings", [])]
        foot[F], V[F], log[F] = floor_regions(F, xf, clear)
        foot[F] = building_outline(plans[F])
    meta = json.loads((BUILD / "stairs_meta.json").read_text())
    court_pt = Point(xf.p(COURTYARD_RAW))
    courtyard = unary_union([P for P in polys_of(V["FF"]) if P.buffer(1).contains(court_pt)])
    lift = {F: Polygon(plans[F]["lift"]) for F in plans}
    lift_all = unary_union(list(lift.values()))
    s_in = (xf.sx + xf.sy) / 2
    sc = meta["spiral"]
    spiral_well = Point(xf.p(sc["c"])).buffer(sc["r"] * s_in + SPIRAL_CLEAR, 64)
    rs = meta["roof_stair"]
    stair_raw = box(rs["x"][0], rs["y"][0], rs["x"][1], rs["y"][1])
    roof_stair = xf.geom(stair_raw)

    solids, notes = [], []

    def add(name, layer, z0, z1, P, **attrs):
        for i, q in enumerate(clean(P) if not isinstance(P, list) else P):
            solids.append(dict(name=f"{name}_{i+1}" if i else name, layer=layer, z0=z0, z1=z1,
                               profile={"type": "poly", **ring_list(q)}, attrs=attrs))

    # ---------------- slabs
    slab = {}
    slab["GF"] = foot["GF"]
    slab["FF"] = unary_union([foot["GF"], foot["FF"]]).difference(V["FF"]).difference(lift["FF"]).difference(spiral_well)
    slab["SF"] = unary_union([foot["FF"], foot["SF"]]).difference(V["SF"]).difference(lift["SF"]).difference(spiral_well)
    # roof-access stair (SF -> roof) is drawn outside the enclosed SF rooms; no roof plan exists,
    # so a 3'-6" landing at roof level is added at its top end (ASSUMPTIONS.md)
    sx0, sy0, sx1, sy1 = roof_stair.bounds
    landing = box(sx0, sy1, sx1, sy1 + 42)
    slab["ROOF"] = foot["SF"].difference(courtyard).difference(lift_all).difference(roof_stair).union(landing)
    # continuous GF + FF glazing (config `continuous_glazing_openings`): no slab edge in front of
    # or inside the glass line, so nothing crosses the glass between GF and FF
    cont = set(CFG.get("continuous_glazing_openings", []))
    if cont:
        zone = glass_zone(plans, cont, parse_len(CFG.get("glass_slab_setback", "3\"")))
        slab["FF"] = slab["FF"].difference(zone)
        notes.append(("FF", "slab cut behind continuous glazing", round(zone.area / 144, 1), 0))
    for F in slab:
        slab[F] = unary_union(clean(slab[F], opening=3.0))
    for F, P in slab.items():
        add(f"{F}_SLAB", f"{F}::Slab", L[F] - SLAB, L[F], P, element="slab", top=L[F],
            area_sqft=round(P.area / 144, 1))
        notes.append((F, "slab", round(P.area / 144, 1), round(V.get(F, Polygon()).area / 144, 1)))

    # ---------------- parapets on slab edges open to the outside
    above = {"FF": foot["FF"], "SF": foot["SF"], "ROOF": Polygon()}
    for F in ("FF", "SF", "ROOF"):
        outer = unary_union([Polygon(P.exterior) for P in polys_of(slab[F])])
        ring = outer.difference(outer.buffer(-PARAPET_T, join_style="mitre"))
        ring = ring.difference(above[F].buffer(1.0, join_style="mitre"))
        ring = ring.difference(lift_all.buffer(10, join_style="mitre"))
        if F == "ROOF":
            ring = ring.difference(roof_stair.buffer(10, join_style="mitre"))
        pieces = [q for q in clean(ring) if q.area > PARAPET_T * 12]
        add(f"{F}_PARAPET", f"{F}::Parapet", L[F], L[F] + PARAPET_H, pieces, element="parapet")

    # ---------------- lift core: shaft walls above the roof (overrun) + cap
    LW = 9.0
    shaft = lift_all.envelope
    ow = shaft.buffer(LW, join_style="mitre").difference(shaft)
    add("LIFT_OVERRUN_WALLS", "CORE::Lift", L["ROOF"], L["ROOF"] + LIFT_OVERRUN, ow, element="lift overrun")
    add("LIFT_OVERRUN_CAP", "CORE::Lift", L["ROOF"] + LIFT_OVERRUN, L["ROOF"] + LIFT_OVERRUN + SLAB,
        shaft.buffer(LW, join_style="mitre"), element="lift overrun cap")
    add("LIFT_PIT_FLOOR", "CORE::Lift", L["GF"] - SLAB - 1, L["GF"] - SLAB, shaft, element="lift pit (not drawn, nominal)")

    (BUILD / "MASSING_solids.json").write_text(json.dumps(solids))
    summary = dict(voids_log=log, slabs=notes,
                   courtyard_sqft=round(courtyard.area / 144, 1),
                   lift={F: [round(v, 2) for v in lift[F].bounds] for F in lift},
                   slab_polys={F: [ring_list(q) for q in clean(P)] for F, P in slab.items()},
                   voids={F: [ring_list(q) for q in polys_of(V[F])] for F in V})
    (BUILD / "massing_meta.json").write_text(json.dumps(summary))
    return solids, summary


if __name__ == "__main__":
    S, sm = main()
    from collections import Counter
    print(len(S), "solids", Counter(s["layer"] for s in S))
    for n in sm["slabs"]:
        print("  %-5s %s %7.1f sf   voids %6.1f sf" % (n[0], n[1], n[2], n[3]))
    print("  courtyard", sm["courtyard_sqft"], "sf")
    print("  voids log", sm["voids_log"])
