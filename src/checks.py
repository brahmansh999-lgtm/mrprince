"""All accuracy checks -> checks/CHECKS.md + checks/summary.json

1. Plan overlay per floor (check_overlay.py)            tolerance config tolerances.overlay
2. Room audit (label dimension vs modelled room)          checks/room_audit_<F>.csv
3. Openings schedule as built                             checks/openings_<F>.csv
4. Vertical alignment of lift + stair cores across sheets tolerance config tolerances.core_alignment
5. Opening counts: PDF door swings / glass pieces vs model
6. Slab levels: every slab top = its level, every solid closed (rhino3dm readback)
"""
import json, math
from collections import Counter
import numpy as np
from build import L, CFG, BUILD, ROOT, SLAB
from units import parse_len, fmt
import reports, check_overlay

CHECKS = ROOT / "checks"
CORE_TOL = parse_len(CFG["tolerances"]["core_alignment"])
FLOORS = ("GF", "FF", "SF")


def calibration():
    """Least-squares scale per sheet (labelled dimensions vs measured). GF is used for all floors."""
    import calibrate
    txt, rows = [], []
    for F in FLOORS:
        fit, _, _, t = calibrate.report(F)
        txt.append(t)
        for axis, nm in ((0, "N-S"), (1, "E-W")):
            f = fit[axis]
            rows.append(dict(floor=F, axis=nm, k=f["k"] * 12, n=len(f["obs"]), rms=f["rms"], max=f["max"]))
    (CHECKS / "calibration.txt").write_text("\n\n".join(txt) + "\n", encoding="utf-8")
    return rows


def core_alignment():
    from pdfgeom import Sheet
    from stairs import main_stair_geometry
    from glass import fit_circle
    from plan import XF
    gp = json.loads((BUILD / "GF_plan.json").read_text())
    xf = XF(gp["xform"]["x0"], gp["xform"]["y0"], *gp["scale_ptft"])
    rows = []
    lift, stair, spiral = {}, {}, {}
    for F in FLOORS:
        p = json.loads((BUILD / f"{F}_plan.json").read_text())
        P = np.array(p["lift"])
        lift[F] = (P[:, 0].min(), P[:, 1].min(), P[:, 0].max(), P[:, 1].max())
        sh = Sheet(str(ROOT / CFG["sheets"][F]))
        g = main_stair_geometry(sh)
        stair[F] = xf.p(g["c"])
        Q = np.array([c for q in sh.paths if q["layer"] == "STAIRS" for c in q["pts"] if 1520 < c[0] < 1620 and 360 < c[1] < 470])
        if len(Q) > 10:
            Q = Q[np.hypot(Q[:, 0] - 1569.4, Q[:, 1] - 415.8) > 25]
            (cx, cy), r, _ = fit_circle(Q)
            spiral[F] = xf.p((cx, cy))
    names = ["SW corner X", "SW corner Y", "NE corner X", "NE corner Y"]
    for k in range(4):
        v = [lift[F][k] for F in FLOORS]
        rows.append(dict(element="Lift shaft (inside face)", measure=names[k], **{F: f"{x:.2f}" for F, x in zip(FLOORS, v)},
                         spread_in=max(v) - min(v)))
    for nm, d in (("Main curved stair centre", stair), ("Rear spiral stair centre", spiral)):
        for k, ax in enumerate("XY"):
            v = [d[F][k] for F in FLOORS if F in d]
            rows.append(dict(element=nm, measure=ax, **{F: f"{d[F][k]:.2f}" for F in FLOORS if F in d},
                             spread_in=max(v) - min(v)))
    for r in rows:
        if r["spread_in"] <= CORE_TOL:
            r["result"] = "OK"
        elif "stair" in r["element"]:
            r["result"] = "drawn %.2f\" apart on the sheets; modelled once (aligned in 3D)" % r["spread_in"]
        else:
            r["result"] = "OVER TOLERANCE"
    return rows


def opening_counts():
    from extract import extract
    out = []
    for F in FLOORS:
        res = extract(F)
        plan = json.loads((BUILD / f"{F}_plan.json").read_text())
        solids = json.loads((BUILD / f"{F}_solids.json").read_text())
        built = {s["attrs"].get("opening") for s in solids if s["attrs"].get("opening")}
        c = Counter(o["type"] for o in plan["openings"])
        swings = len(res["doors"])
        leaves = c["door"] + c["glazed_door"]
        glass_pieces = sum(1 for g in res["glass"] for _ in getattr(g["poly_trim"], "geoms", [g["poly_trim"]]) if _.area >= 4)
        glazed = sum(v for k, v in c.items() if k.startswith("window") or k in ("sliding_door", "glass_partition"))
        out.append(dict(floor=F, pdf_door_swings=swings, model_doors=leaves, pdf_glass_pieces=glass_pieces,
                        model_glazed_openings=glazed, pdf_wall_gaps=len(res["gaps"]), model_openings_total=len(plan["openings"]),
                        openings_without_solids=sorted(o["id"] for o in plan["openings"] if o["id"] not in built),
                        by_type=dict(c)))
    return out


def slab_levels():
    S = json.loads((BUILD / "MASSING_solids.json").read_text())
    rows = []
    for s in S:
        if s["layer"].endswith("::Slab") and "SLAB" in s["name"]:
            F = s["layer"].split("::")[0]
            rows.append(dict(slab=s["name"], level=F, expected_top=fmt(L[F]), model_top=fmt(s["z1"]),
                             thickness=fmt(s["z1"] - s["z0"]), area_sqft=s["attrs"].get("area_sqft"),
                             result="OK" if abs(s["z1"] - L[F]) < 1e-6 and abs(s["z1"] - s["z0"] - SLAB) < 1e-6 else "CHECK"))
    return rows


def readback():
    import rhino3dm as r3
    p = ROOT / "out" / "Prince_Residence.3dm"
    if not p.exists():
        return {}
    m = r3.File3dm.Read(str(p))
    n = bad = opn = 0
    for o in m.Objects:
        g = o.Geometry; n += 1
        if not g.IsValid: bad += 1
        if hasattr(g, "IsSolid") and not g.IsSolid: opn += 1
    return dict(objects=n, invalid=bad, not_closed=opn, layers=len(m.Layers), groups=len(m.Groups),
                units=str(m.Settings.ModelUnitSystem))


def main():
    CHECKS.mkdir(exist_ok=True)
    cal = calibration()
    ov = {F: check_overlay.run(F) for F in FLOORS}
    audit = {F: reports.room_audit(F) for F in FLOORS}
    ops = {F: reports.openings(F) for F in FLOORS}
    core = core_alignment()
    counts = opening_counts()
    slabs = slab_levels()
    rb = readback()
    stairs = json.loads((BUILD / "stairs_meta.json").read_text())["report"]
    summary = dict(calibration=cal, overlay=ov, core_alignment=core, opening_counts=counts, slab_levels=slabs, readback=rb,
                   stairs=stairs, room_audit_flags={F: sum(r["flag"] != "OK" for r in audit[F]) for F in FLOORS})
    (CHECKS / "summary.json").write_text(json.dumps(summary, indent=1, default=str))

    md = ["# Prince Residence – model checks", "",
          "All dimensions feet-inches; deviations in inches. Generated by `python run.py`.", "",
          "## 0. Scale calibration (least squares on labelled dimensions, tolerance %.2f\")" % parse_len(CFG["tolerances"]["scale_residual"]), "",
          "| Sheet | Axis | Scale (pt/ft) | Dimensions used | RMS residual | Max residual |", "|---|---|---|---|---|---|"]
    for r in cal:
        md.append(f"| {r['floor']} | {r['axis']} | {r['k']:.4f} | {r['n']} | {r['rms']:.2f}\" | {r['max']:.2f}\" |")
    md += ["", "All three sheets share one drawing scale and an identical plot rectangle, so the **GF calibration "
           "(which includes the 70'-0\" x 130'-0\" plot dimensions) is applied to every floor**; the per-sheet fits above "
           "are a cross-check. Detail per dimension: `calibration.txt`.", "",
           "## 1. Plan overlay (model section at FFL + 4'-0\" vs PDF wall layers)", "",
          "| Floor | PDF→model max | model→PDF max | Tolerance | Result | Image |", "|---|---|---|---|---|---|"]
    for F, s in ov.items():
        md.append(f"| {F} | {s['pdf_to_model_max']:.3f}\" | {s['model_to_pdf_max']:.3f}\" | {check_overlay.TOL:.2f}\" | "
                  f"{'PASS' if s['pass'] else 'FAIL'} | overlay_{F}.png |")
    md += ["", "The model walls are extruded from the PDF wall polygons, so this check proves the scale, transform and "
           "extrusion are exact. Whether every wall was *found* is checked visually on the overlay images "
           "(PDF linework underneath, model section in red).", "",
           "## 2. Room audit (labelled size vs modelled room)", ""]
    for F in FLOORS:
        n = len(audit[F]); k = sum(r["flag"] != "OK" for r in audit[F])
        md.append(f"- **{F}**: {n} dimension checks, {n - k} within 1\", {k} flagged → `room_audit_{F}.csv`")
    md += ["", "Flags are expected where a label describes a part of an irregular / curved / open-plan room, or where "
           "rooms are not closed by walls in the drawing (see ASSUMPTIONS.md).", "",
           "## 3. Vertical alignment of cores (tolerance %.3f\")" % CORE_TOL, "",
           "| Element | Measure | GF | FF | SF | Spread | Result |", "|---|---|---|---|---|---|---|"]
    for r in core:
        md.append(f"| {r['element']} | {r['measure']} | {r.get('GF','')} | {r.get('FF','')} | {r.get('SF','')} | "
                  f"{r['spread_in']:.2f}\" | {r['result']} |")
    md += ["", "## 4. Opening counts", "",
           "| Floor | PDF door swings | Model door leaves | PDF glass pieces | Model glazed openings | PDF wall gaps | Model openings | Openings without solids |",
           "|---|---|---|---|---|---|---|---|"]
    for c in counts:
        md.append(f"| {c['floor']} | {c['pdf_door_swings']} | {c['model_doors']} | {c['pdf_glass_pieces']} | {c['model_glazed_openings']} | "
                  f"{c['pdf_wall_gaps']} | {c['model_openings_total']} | {', '.join(c['openings_without_solids']) or 'none'} |")
    md += ["", "Door swings that fall in a glazed opening become glazed doors; a swing can share a gap with a fixed pane, so "
           "the two door columns need not match one-to-one. Full schedule: `openings_<F>.csv`.", "",
           "## 5. Slab levels", "", "| Slab | Level | Expected top | Model top | Thickness | Area (sq ft) | Result |", "|---|---|---|---|---|---|---|"]
    for r in slabs:
        md.append(f"| {r['slab']} | {r['level']} | {r['expected_top']} | {r['model_top']} | {r['thickness']} | {r['area_sqft']} | {r['result']} |")
    md += ["", "## 6. Stairs", "", "| Stair | Rise | Risers | Riser | Treads | Tread (walkline) | Width | Sweep drawn / used |", "|---|---|---|---|---|---|---|---|"]
    for r in stairs:
        sw = "" if r["sweep_drawn_deg"] != r["sweep_drawn_deg"] else f"{r['sweep_drawn_deg']:.0f}° / "
        su = "" if r["sweep_used_deg"] != r["sweep_used_deg"] else f"{r['sweep_used_deg']:.0f}°"
        md.append(f"| {r['stair']} | {fmt(r['rise'])} | {r['risers']} | {r['riser']:.2f}\" | {r['treads']} | {r['tread_walkline']:.1f}\" | {fmt(r['width'])} | {sw}{su} |")
    md += ["", "## 7. Rhino file readback (rhino3dm)", ""]
    for k, v in rb.items():
        md.append(f"- {k}: {v}")
    (CHECKS / "CHECKS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    s = main()
    ov = " ".join(f"{F}:{'PASS' if v['pass'] else 'FAIL'}" for F, v in s["overlay"].items())
    print(f"overlay {ov} | readback {s['readback']} | wrote checks/CHECKS.md")
