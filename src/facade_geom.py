"""Facade helpers: read the base-model data the facade has to respect.

- Plan curves the shell grows from: the FF wavy balcony edge and the SF landscape-terrace
  edge (drawn on the PDF 'STAIRS' layer as double lines; the outer line is used).
- External openings per floor (plan polygon + sill/head) for the clearance checks.
- Levels from config.yaml.

All units inches, model axes X east, Y north, Z up (same as the base model).
"""
import csv, json, math, os
from pathlib import Path

import numpy as np
import yaml
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, unary_union

from units import parse_len

ROOT = Path(__file__).resolve().parent.parent
BUILD, CHECKS, OUT = ROOT / "build", ROOT / "checks", ROOT / "out"

# Facade options: A is facade_params.yaml; B, C, D... are overlays in options/option_<X>.yaml,
# deep-merged over it. Pick one with the environment variable FACADE_OPTION (default A).
OPTION = os.environ.get("FACADE_OPTION", "A").upper()
OPT_CHECKS = CHECKS if OPTION == "A" else CHECKS / f"option_{OPTION}"
OPT_CHECKS.mkdir(parents=True, exist_ok=True)


def opt_file(stem, ext):
    """build/FACADE_<X>.<ext>-style paths per option (Option A keeps its original names)."""
    return BUILD / f"{stem.replace('FACADE_A', 'FACADE_' + OPTION)}{ext}"


def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict) and not v.get("_replace"):
            _merge(a[k], v)
        else:
            a[k] = {kk: vv for kk, vv in v.items() if kk != "_replace"} if isinstance(v, dict) else v
    return a


def L(v):
    """ft-in string or number -> inches."""
    return float(parse_len(v)) if isinstance(v, str) else float(v)


def load_cfg():
    return yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))


def load_params():
    p = yaml.safe_load(open(ROOT / "facade_params.yaml", encoding="utf-8"))
    if OPTION != "A":
        p = _merge(p, yaml.safe_load(open(ROOT / "options" / f"option_{OPTION}.yaml", encoding="utf-8")))
    return p


def levels():
    c = load_cfg()["levels"]
    return {k: L(v) for k, v in c.items()}


# ----------------------------------------------------------------------------- plan edges
def _sheet_lines(floor, layer="STAIRS"):
    from pdfgeom import Sheet
    cfg = load_cfg()
    xf = json.load(open(BUILD / f"{floor}_plan.json"))["xform"]
    S = Sheet(str(ROOT / cfg["sheets"][floor]))
    P = lambda q: ((q[1] - xf["y0"]) * xf["sx"], (q[0] - xf["x0"]) * xf["sy"])
    out = []
    for p in S.paths:
        if p["layer"] != layer:
            continue
        pts = [P(q) for q in p["pts"]]
        if len(pts) > 1:
            out.append(LineString(pts))
    return out


def outer_edge(floor, ymax=1100.0, min_len=100.0):
    """The wavy balcony / terrace edge in front of the building, as one LineString.

    The PDF draws it as a pair of parallel lines (a kerb); pieces of both are merged,
    paired up (Hausdorff < 8") and the line further from the house centre is kept."""
    cache = BUILD / f"FACADE_edge_{floor}.json"
    if cache.exists():
        return LineString(json.load(open(cache)))
    ls = [g for g in _sheet_lines(floor) if g.bounds[1] < 700 and g.bounds[3] < ymax]
    m = linemerge(unary_union(ls))
    G = [g for g in getattr(m, "geoms", [m]) if g.length > min_len and g.bounds[1] < 320]
    centre = Point(560, 700)
    keep = []
    for g in G:
        twin = [h for h in G if h is not g and g.hausdorff_distance(h) < 8]
        if twin and centre.distance(twin[0].centroid) > centre.distance(g.centroid):
            continue                                   # the twin is the outer line
        keep.append(g)
    # drop the vertical return on the east boundary (x > 830) - not part of the front edge
    keep = [g for g in keep if g.bounds[0] < 830]
    c = _chain([list(g.coords) for g in keep], tol=3.0)
    json.dump(c, open(cache, "w"))
    return LineString(c)


def _chain(pieces, tol=3.0):
    """Join polylines end-to-end (endpoints within tol), starting from the west-most free end."""
    pieces = [list(p) for p in pieces]
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    # start with the piece owning the end that touches nothing else, preferring the north-west one
    ends = []
    for i, p in enumerate(pieces):
        for e, q in ((0, p[0]), (1, p[-1])):
            if not any(d(q, r) < tol for j, o in enumerate(pieces) if j != i for r in (o[0], o[-1])):
                ends.append((q[0] - q[1] * 0.0, i, e))
    _, i, e = min(ends) if ends else (0, 0, 0)
    cur = pieces.pop(i)
    if e == 1:
        cur = cur[::-1]
    while pieces:
        tail = cur[-1]
        best = min([(d(tail, p[0]), k, False) for k, p in enumerate(pieces)] +
                   [(d(tail, p[-1]), k, True) for k, p in enumerate(pieces)], key=lambda t: t[0], default=None)
        if not best or best[0] > tol:
            break
        p = pieces.pop(best[1])
        cur += (p[::-1] if best[2] else p)[1:]
    return cur


class FrontBase:
    """Front (south) base line y(X): lower envelope of the FF balcony edge, sampled on a grid.
    West of the drum the edge turns north (it wraps the drawing-room drum); the envelope
    follows it, so bands pushed to the west end recede around the corner."""

    def __init__(self, floor="FF", x0=0.0, x1=840.0, step=2.0):
        edge = outer_edge(floor)
        pts = np.array(edge.coords)
        dense = np.array([edge.interpolate(t).coords[0] for t in np.arange(0, edge.length, 1.0)])
        xs = np.arange(x0, x1 + step, step)
        ys = np.full_like(xs, np.nan)
        for i, x in enumerate(xs):
            sel = dense[np.abs(dense[:, 0] - x) < step * 0.75]
            if len(sel):
                ys[i] = sel[:, 1].min()
        ok = ~np.isnan(ys)
        # extrapolate flat-slope at the ends
        ys = np.interp(xs, xs[ok], ys[ok])
        # light smoothing (3" window) to remove polyline kinks
        k = np.ones(3) / 3
        ys = np.convolve(np.pad(ys, 1, mode="edge"), k, mode="valid")
        self.xs, self.ys, self.edge = xs, ys, edge
        self.xmin_edge = pts[:, 0].min()

    def y(self, x):
        return np.interp(x, self.xs, self.ys)

    def normal(self, x):
        """Horizontal outward (street-side) unit normal at X."""
        h = 3.0
        dy = (self.y(x + h) - self.y(x - h)) / (2 * h)
        n = np.array([dy, -1.0])
        n /= np.linalg.norm(n)
        return n


# ----------------------------------------------------------------------------- openings
def external_openings(floors=("GF", "FF", "SF")):
    lv = levels()
    out = []
    for F in floors:
        plan = json.load(open(BUILD / f"{F}_plan.json"))
        ext = {r["id"]: r for r in csv.DictReader(open(CHECKS / f"openings_{F}.csv", encoding="utf-8"))}
        z0 = lv[F]
        for o in plan["openings"]:
            row = ext.get(o["id"])
            if not row or row.get("external") != "True":
                continue
            out.append(dict(id=o["id"], floor=F, type=o["type"], poly=o["poly"]["outer"],
                            z0=z0 + o["sill"], z1=z0 + o["head"], rooms=o["rooms"], width=o["width"]))
    return out


def full_height_glazing():
    """Glazing solids taller than a normal window (the double-height drawing-room drum etc.)."""
    out = []
    for F in ("GF", "FF", "SF"):
        for s in json.load(open(BUILD / f"{F}_solids.json")):
            if s["layer"].endswith("Glazing") and s["z1"] - s["z0"] > 100:
                out.append(dict(name=s["name"], floor=F, profile=s["profile"], z0=s["z0"], z1=s["z1"]))
    return out


if __name__ == "__main__":
    b = FrontBase()
    print("FF edge length", round(b.edge.length), "west-most X", round(b.xmin_edge))
    for x in range(40, 841, 40):
        print(f"X {x:4d}  y {b.y(x):6.1f}  n {np.round(b.normal(x), 2)}")
    for g in full_height_glazing():
        print(g["name"], g["floor"], g["z0"], g["z1"], {k: (np.round(v, 1).tolist() if k != "outer" else len(v))
                                                       for k, v in g["profile"].items() if k != "holes"})
