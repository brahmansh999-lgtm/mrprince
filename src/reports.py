"""checks/room_audit_<F>.csv and checks/openings_<F>.csv (feet-inches)."""
import csv, json, sys
from pathlib import Path
from calibrate import measurements
from units import fmt

ROOT = Path(__file__).resolve().parents[1]
CHECKS, BUILD = ROOT / "checks", ROOT / "build"
TOL = 1.0


def chord(P, pt, axis, big=5000.0):
    """Clear length of the room polygon along an axis through pt (0 = E-W/X, 1 = N-S/Y)."""
    from shapely.geometry import LineString, Point
    x, y = pt
    ln = LineString([(x - big, y), (x + big, y)]) if axis == 0 else LineString([(x, y - big), (x, y + big)])
    inter = P.intersection(ln)
    segs = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString"]
    if not segs:
        return None
    best = min(segs, key=lambda g: g.distance(Point(pt)))
    return best.length


def room_audit(F):
    from shapely.geometry import Polygon
    from units import parse_pair
    plan = json.loads((BUILD / f"{F}_plan.json").read_text())
    out = []
    for r in plan["rooms"]:
        P = Polygon(r["poly"]["outer"], r["poly"]["holes"])
        for lab, pt in zip(r["labels"], r["label_pts"]):
            A, B = parse_pair(lab)
            for axis, ax_name, L in ((0, "E-W", A), (1, "N-S", B)):
                m = chord(P, pt, axis)
                d = (m - L) if m else None
                out.append(dict(room=r["name"], area_sqft=f'{r["area_sqft"]:.1f}', label=lab, axis=ax_name, labelled=fmt(L),
                                modelled=fmt(m) if m else "n/a", delta_in=f"{d:+.2f}" if d is not None else "",
                                flag="OK" if d is not None and abs(d) <= TOL else "CHECK"))
    CHECKS.mkdir(exist_ok=True)
    with open(CHECKS / f"room_audit_{F}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader(); w.writerows(out)
    return out


def openings(F):
    """As built: full-height glazing overrides sill/head (see build.full_height_ids)."""
    from build import full_height_ids, continuous_ids, sill_head
    FULL, CONT = full_height_ids(), continuous_ids()
    plan = json.loads((BUILD / f"{F}_plan.json").read_text())
    out = []
    for o in plan["openings"]:
        sill, head, _, _ = sill_head(F, o, FULL, CONT)
        tag = " (continuous GF+FF glazing)" if o["id"] in CONT else " (full height)" if o["id"] in FULL else ""
        out.append(dict(id=o["id"], floor=F, type=o["type"] + tag,
                        width=fmt(o["width"]), height=fmt(head - sill), sill=fmt(sill), head=fmt(head),
                        shape=(o.get("geom") or {}).get("kind", "straight"),
                        rooms=" | ".join(o["rooms"]), external=o.get("external", "")))
    with open(CHECKS / f"openings_{F}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader(); w.writerows(out)
    return out


if __name__ == "__main__":
    for F in sys.argv[1:] or ["GF"]:
        a = room_audit(F); o = openings(F)
        print(F, "room audit rows", len(a), "flagged", sum(r["flag"] != "OK" for r in a), "| openings", len(o))
        for r in a:
            print(f'  {r["room"]:20s} {r["axis"]}  label {r["labelled"]:>12s}  model {r["modelled"]:>14s}  {r["delta_in"]:>7s}  {r["flag"]}')
