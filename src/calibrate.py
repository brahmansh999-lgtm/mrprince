"""Scale calibration: least squares of measured (pt) vs labelled (in) dimensions.

Measurements per sheet:
  * plot boundary (A-STAIR outer rectangle) : 130'-0" (raw x) and 70'-0" (raw y)
  * every room label 'A x B': clear size measured by casting rays from the label
    point along raw +/-x and +/-y to the first bounding element (walls, glazing,
    openings, and long architectural lines).
Label order convention is checked: A is tested against the raw-y (E-W) extent.
"""
import math, sys, json
import numpy as np
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union
from extract import extract, build_rooms, room_labels, ROOT, BUILD, edge_lines, is_stray
from units import parse_pair, parse_len, fmt


def ray_extent(obst, p, axis, maxd=60 * 11.5):
    """Clear distance between hits on both sides of p along axis (0 = raw x, 1 = raw y)."""
    out = []
    for sgn in (-1, 1):
        q = (p[0] + sgn * maxd * (axis == 0), p[1] + sgn * maxd * (axis == 1))
        seg = LineString([p, q])
        hit = obst.intersection(seg)
        if hit.is_empty:
            return None
        pts = [c for g in getattr(hit, "geoms", [hit]) for c in (g.coords if hasattr(g, "coords") else g.exterior.coords)]
        out.append(min(abs(c[axis] - p[axis]) for c in pts))
    return out[0] + out[1], out


def measurements(floor, res=None):
    res = res or extract(floor)
    sheet = res["sheet"]
    pb = box(*res["plot_raw"])
    U, holes = build_rooms(res)
    lines = [e for e in edge_lines(sheet) if not is_stray(e) and e.length > 2.5 * 11.45]
    obst = unary_union([U.boundary] + lines)
    names, sizes, levels = room_labels(sheet, pb)
    rows = []
    x0, y0, x1, y1 = res["plot_raw"]
    if floor == "GF":
        rows.append(dict(room="PLOT (N-S)", axis=0, pt=x1 - x0, inch=130 * 12, kind="plot"))
        rows.append(dict(room="PLOT (E-W)", axis=1, pt=y1 - y0, inch=70 * 12, kind="plot"))
    for s in sizes:
        A, B = parse_pair(s["text"])
        # room name = nearest name text above (reading order: name line is at larger raw x)
        nm = min(names, key=lambda n: math.dist((n["cx"], n["cy"]), (s["cx"], s["cy"])) if n["cx"] >= s["cx"] - 1 else 1e9)
        p = (s["cx"], s["cy"])
        ey = ray_extent(obst, p, 1)
        ex = ray_extent(obst, p, 0)
        rows.append(dict(room=nm["text"], label=s["text"], A=A, B=B, ex=ex and ex[0], ey=ey and ey[0], p=p, kind="room"))
    return rows, res


if __name__ == "__main__":
    floor = sys.argv[1] if len(sys.argv) > 1 else "GF"
    rows, res = measurements(floor)
    k0 = 11.4554 / 12
    for r in rows:
        if r["kind"] == "plot":
            print(f'{r["room"]:22s} {r["pt"]:8.2f} pt -> {fmt(r["pt"]/k0)}  label {fmt(r["inch"])}')
        else:
            ex = fmt(r["ex"] / k0) if r["ex"] else "-"
            ey = fmt(r["ey"] / k0) if r["ey"] else "-"
            print(f'{r["room"]:22s} label {r["label"]:18s}  E-W(raw y) {ey:>12s}  N-S(raw x) {ex:>12s}')


def fit(rows, lift_hole=None, sel_tol=0.012):
    """LS per axis: pt = k * inch  ->  k = sum(pt*in)/sum(in^2). Selection: rays
    within sel_tol relative of the nominal scale (rejects obstructed rays)."""
    k0 = 11.4554 / 12
    obs = {0: [], 1: []}
    for r in rows:
        if r["kind"] == "plot":
            obs[r["axis"]].append((r["room"], r["pt"], r["inch"]))
            continue
        for axis, lab, meas in ((1, r["A"], r["ey"]), (0, r["B"], r["ex"])):
            if meas and abs(meas / k0 - lab) / lab < sel_tol:
                obs[axis].append((f'{r["room"]} {"E-W" if axis else "N-S"}', meas, lab))
    if lift_hole:
        for axis in (0, 1):
            obs[axis].append(("LIFT (shaft polygon) " + ("E-W" if axis else "N-S"), lift_hole[axis], 84.0))
    out = {}
    tol = 1.0
    for axis in (0, 1):
        O = list(obs[axis]); rejected = []
        while True:
            pt = np.array([o[1] for o in O]); inch = np.array([o[2] for o in O])
            k = (pt * inch).sum() / (inch ** 2).sum()
            resid = pt / k - inch
            j = int(np.abs(resid).argmax())
            # robust: drop the worst label beyond tolerance while >= 6 dimensions remain
            if abs(resid[j]) > tol and len(O) > 6 and not O[j][0].startswith("PLOT"):
                rejected.append((O[j][0], O[j][2], O[j][1] / k, float(resid[j])))
                O.pop(j); continue
            break
        out[axis] = dict(k=k, obs=[(o[0], o[2], o[1] / k, r_) for o, r_ in zip(O, resid)], rms=float(np.sqrt((resid ** 2).mean())),
                         max=float(np.abs(resid).max()), rejected=rejected)
    return out


def lift_hole_dims(res):
    U, holes = build_rooms(res)
    from shapely.geometry import Point
    lab = [t for t in res["sheet"].texts() if t["text"] == "LIFT"]
    for h in holes:
        if lab and h.contains(Point(lab[0]["cx"], lab[0]["cy"])):
            x0, y0, x1, y1 = h.bounds
            return (x1 - x0, y1 - y0)
    return None


def report(floor):
    rows, res = measurements(floor)
    F = fit(rows, lift_hole_dims(res))
    lines = []
    for axis, name in ((0, "N-S (page x -> model Y)"), (1, "E-W (page y -> model X)")):
        f = F[axis]
        lines.append(f"{floor} {name}: k = {f['k']*12:.4f} pt/ft  ({len(f['obs'])} dims)  RMS {f['rms']:.2f}\"  max {f['max']:.2f}\"")
        for nm, lab, meas, r_ in f["obs"]:
            lines.append(f"    {nm:34s} label {fmt(lab):>12s}  measured {fmt(meas):>14s}  resid {r_:+.2f}\"")
        for nm, lab, meas, r_ in f.get("rejected", []):
            lines.append(f"    REJECTED {nm:25s} label {fmt(lab):>12s}  measured {fmt(meas):>14s}  resid {r_:+.2f}\"  (label does not match drawing)")
    return F, rows, res, "\n".join(lines)


if __name__ == "__main__" and "--fit" in sys.argv:
    F, rows, res, txt = report(sys.argv[1])
    print(txt)
