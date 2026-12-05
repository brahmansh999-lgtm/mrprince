"""Stairs from the plan geometry -> build/STAIRS_solids.json

Main stair : curved flight (constant-radius stringers R 7'-0" / R 10'-6", same centre on all
             sheets). Drawn sweep and start angle come from the FF tread lines; the riser count
             comes from the floor-to-floor height (target riser in config). If the drawn sweep
             cannot give treads >= min_tread on the walkline, the sweep is extended and reported.
Spiral     : rear service spiral (centre + radius fitted from STAIRS layer), 30 deg treads.
Straight   : SF stair to the roof, from the 23 parallel tread lines on the SF sheet.
            Built as one RCC flight: steps on an inclined waist slab (config stairs.waist_slab),
            a closed side section extruded across the stair width (profile type 'xsec').
Curved/spiral treads are closed prisms (annular sectors), 8" thick, top at their step level.
"""
import json, math
from pathlib import Path
import numpy as np
from pdfgeom import Sheet
from glass import fit_circle
from plan import XF
from build import L, CFG, BUILD, ROOT
from units import parse_len, fmt

TREAD_T = 8.0


def stair_cfg():
    s = CFG["stairs"]
    return parse_len(s.get("target_riser", "7\"")), parse_len(s["min_tread"]), parse_len(s["max_riser"])


def main_stair_geometry(sheet):
    """centre/radii from stringer circles, sweep from tread lines (raw pt, raw angles)."""
    rings = []
    for p in sheet.paths:
        if p["layer"] == "STAIRS" and len(p["pts"]) > 2:
            P = np.array(p["pts"])
            if not (780 < P[:, 0].min() and P[:, 0].max() < 1100 and 580 < P[:, 1].min() and P[:, 1].max() < 780):
                continue
            (cx, cy), r, res = fit_circle(P)
            if res.max() < 0.3 and 60 < r < 140:
                rings.append((cx, cy, r))
    c = (float(np.median([r[0] for r in rings])), float(np.median([r[1] for r in rings])))
    radii = sorted(r[2] for r in rings)
    r_in = max(r for r in radii if r < 100)
    r_out = min(r for r in radii if r > 100)
    angs = []
    for p in sheet.paths:
        if p["layer"] == "STAIRS" and p["kind"] == "l":
            a, b = p["pts"]
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            d = math.dist(m, c)
            if r_in - 3 < d < r_out + 3 and math.dist(a, b) > 0.6 * (r_out - r_in):
                angs.append(math.atan2(m[1] - c[1], m[0] - c[0]))
    angs = np.unwrap(np.sort(np.array(angs)))
    return dict(c=c, r_in=r_in, r_out=r_out, a_start=float(angs.min()), a_end=float(angs.max()), n_drawn=len(angs))


def risers(H, target):
    n = max(2, int(round(H / target)))
    return n, H / n


def main(report):
    target, min_tread, max_riser = stair_cfg()
    gf_plan = json.loads((BUILD / "GF_plan.json").read_text())
    xf = XF(gf_plan["xform"]["x0"], gf_plan["xform"]["y0"], *gf_plan["scale_ptft"])
    s_in = (xf.sx + xf.sy) / 2
    ff = Sheet(str(ROOT / CFG["sheets"]["FF"]))
    g = main_stair_geometry(ff)
    solids = []
    # UP arrow on the FF sheet sits at the start end; climb in increasing raw angle
    r_in, r_out = g["r_in"], g["r_out"]
    r_walk = (r_in + r_out) / 2 * s_in           # inches
    drawn = g["a_end"] - g["a_start"]
    for F, Fn in (("GF", "FF"), ("FF", "SF")):
        H = L[Fn] - L[F]
        n, rz = risers(H, target)
        if rz > max_riser:
            n = math.ceil(H / max_riser); rz = H / n
        nt = n - 1
        need = nt * min_tread / r_walk
        sweep = max(drawn, need)
        tread = sweep * r_walk / nt
        report.append(dict(stair=f"Main curved stair {F}->{Fn}", rise=H, risers=n, riser=rz, treads=nt,
                           tread_walkline=tread, sweep_drawn_deg=math.degrees(drawn), sweep_used_deg=math.degrees(sweep),
                           width=(r_out - r_in) * s_in, r_in=r_in * s_in, r_out=r_out * s_in))
        dth = sweep / nt
        for i in range(nt):
            a0 = g["a_start"] + i * dth
            a1 = a0 + dth
            top = L[F] + (i + 1) * rz
            arc = xf.arc(g["c"], r_in, r_out, a0, a1)
            solids.append(dict(name=f"{F}_MAIN_STAIR_T{i+1:02d}", layer=f"{F}::Stairs", z0=top - TREAD_T, z1=top,
                               profile={"type": "sector", **{k: arc[k] for k in ("c", "r0", "r1", "a0", "a1")}},
                               attrs=dict(stair="main", flight=f"{F}-{Fn}", step=i + 1, riser=rz)))
        # stringers (inner/outer) as thin curved walls following the flight, full flight height band
    # ---- spiral (rear, GF -> FF -> SF)
    gf = Sheet(str(ROOT / CFG["sheets"]["GF"]))
    P = np.array([c for p in gf.paths if p["layer"] == "STAIRS" for c in p["pts"] if 1520 < c[0] < 1620 and 360 < c[1] < 470])
    P = P[np.hypot(P[:, 0] - 1569.4, P[:, 1] - 415.8) > 25]
    (scx, scy), sr, _ = fit_circle(P)
    col_r = 4.0 / s_in
    up = [t for t in gf.texts() if t["text"] == "UP" and math.dist((t["cx"], t["cy"]), (scx, scy)) < 40]
    a = math.atan2(up[0]["cy"] - scy, up[0]["cx"] - scx) if up else 0.0
    step = math.radians(30)
    solids.append(dict(name="SPIRAL_COLUMN", layer="CORE::Stairs", z0=L["GF"], z1=L["SF"] + 42,
                       profile={"type": "sector", **{k: v for k, v in xf.arc((scx, scy), 0.001, col_r, 0, 2 * math.pi - 1e-3).items()}},
                       attrs=dict(stair="spiral")))
    for F, Fn in (("GF", "FF"), ("FF", "SF")):
        H = L[Fn] - L[F]
        n, rz = risers(H, target)
        r_w = (col_r + sr) / 2 * s_in
        report.append(dict(stair=f"Rear spiral stair {F}->{Fn}", rise=H, risers=n, riser=rz, treads=n - 1,
                           tread_walkline=step * r_w, sweep_drawn_deg=float("nan"), sweep_used_deg=math.degrees(step * (n - 1)),
                           width=(sr - col_r) * s_in, r_in=col_r * s_in, r_out=sr * s_in))
        for i in range(n - 1):
            top = L[F] + (i + 1) * rz
            arc = xf.arc((scx, scy), col_r, sr, a, a + step)
            solids.append(dict(name=f"{F}_SPIRAL_T{i+1:02d}", layer=f"{F}::Stairs", z0=top - 2.0, z1=top,
                               profile={"type": "sector", **{k: arc[k] for k in ("c", "r0", "r1", "a0", "a1")}},
                               attrs=dict(stair="spiral", step=i + 1, riser=rz)))
            a += step
    # ---- straight SF stair to roof
    sf = Sheet(str(ROOT / CFG["sheets"]["SF"]))
    xs = sorted({round(p["pts"][0][0], 2) for p in sf.paths if p["layer"] == "TEXT" and p["kind"] == "l"
                 and abs(p["pts"][0][0] - p["pts"][1][0]) < 0.1 and 1140 < p["pts"][0][0] < 1440
                 and 430 < min(p["pts"][0][1], p["pts"][1][1]) < 460 and abs(p["pts"][0][1] - p["pts"][1][1]) > 40})
    ys = [p for p in sf.paths if p["layer"] == "TEXT" and p["kind"] == "l" and abs(p["pts"][0][0] - xs[0]) < 0.2]
    y0r = min(min(q["pts"][0][1], q["pts"][1][1]) for q in ys); y1r = max(max(q["pts"][0][1], q["pts"][1][1]) for q in ys)
    H = L["ROOF"] - L["SF"]
    nt = len(xs)                    # drawn nosing lines
    n = nt + 1
    rz = H / n
    run = (xs[-1] - xs[0]) / (nt - 1) * xf.sy
    report.append(dict(stair="SF straight stair to roof", rise=H, risers=n, riser=rz, treads=nt, tread_walkline=run,
                       sweep_drawn_deg=float("nan"), sweep_used_deg=float("nan"), width=(y1r - y0r) * xf.sx, r_in=0, r_out=0))
    # one RCC flight: steps on an inclined waist slab, as a side section extruded across the width.
    # s = distance along the run from the first riser, z = height above SF FFL.
    waist = parse_len(CFG["stairs"].get("waist_slab", "6\""))
    ym = (y0r + y1r) / 2
    p0 = xf.p((xs[0], ym)); p1 = xf.p((xs[-1] + (xs[-1] - xs[0]) / (nt - 1), ym))
    s_end = math.dist(p0, p1)                     # = nt treads; top riser meets the roof landing here
    run_in = s_end / nt
    cos_t = run_in / math.hypot(run_in, rz)
    w_v = waist / cos_t                           # waist measured square to the pitch -> vertical depth
    slope = rz / run_in
    sec = [(0.0, 0.0)]
    for i in range(nt):                           # riser up, tread across
        sec += [(i * run_in, (i + 1) * rz), ((i + 1) * run_in, (i + 1) * rz)]
    # last riser = this flight up to the landing soffit + the roof landing slab edge above it;
    # the flight bears under the landing with a nib one waist-thickness deep
    slab_t = parse_len(CFG["slab_thickness"])
    nib = waist
    sec += [(s_end, H - slab_t),                  # last riser, up to underside of roof landing
            (s_end + nib, H - slab_t),            # bearing nib under the landing
            (s_end + nib, (s_end + nib) * slope - w_v),
            (w_v / slope, 0.0)]                   # inclined soffit down to the SF slab
    solids.append(dict(name="SF_ROOF_STAIR_FLIGHT", layer="SF::Stairs", z0=L["SF"], z1=L["ROOF"],
                       profile={"type": "xsec", "p0": list(p0), "p1": list(p1), "w": (y1r - y0r) * xf.sx,
                                "z": L["SF"], "section": [list(q) for q in sec]},
                       attrs=dict(stair="straight", risers=n, riser=rz, treads=nt, tread=run_in, waist=waist)))
    roof_stair = dict(x=[xs[0], xs[-1] + (xs[-1] - xs[0]) / (nt - 1)], y=[y0r, y1r])
    (BUILD / "STAIRS_solids.json").write_text(json.dumps(solids))
    (BUILD / "stairs_meta.json").write_text(json.dumps(dict(main=g, spiral=dict(c=(scx, scy), r=sr), roof_stair=roof_stair, report=report)))
    return solids, report


if __name__ == "__main__":
    rep = []
    S, rep = main(rep)
    for r in rep:
        print(f'{r["stair"]:32s} rise {fmt(r["rise"]):>9s}  {r["risers"]} risers @ {r["riser"]:.2f}"  {r["treads"]} treads @ {r["tread_walkline"]:.1f}" (walkline)'
              f'  width {fmt(r["width"])}  sweep drawn {r["sweep_drawn_deg"]:.0f}° used {r["sweep_used_deg"]:.0f}°')
    print(len(S), "stair solids")
