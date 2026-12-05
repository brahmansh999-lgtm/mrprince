"""Accuracy check 1 - plan overlay.

Cut the 3D model (meshes built from the solids, exactly what goes into the GLB)
at FFL + 4'-0", take the WALL material in the cut, and compare it with the PDF
wall linework (hatched wall polygons) transformed with the calibrated scale.

Deviation = max distance between the two wall-edge sets (sampled every 1"),
reported both ways (PDF->model and model->PDF). Must be <= tolerance (1").
Writes checks/overlay_<F>.png
"""
import json, sys, math
from pathlib import Path
import numpy as np
import pymupdf
import trimesh
from shapely.geometry import Polygon, MultiPolygon, LineString, Point
from shapely.ops import unary_union
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon

from export_glb import solid_mesh
from build import L, CFG
from units import parse_len

ROOT = Path(__file__).resolve().parents[1]
BUILD, CHECKS = ROOT / "build", ROOT / "checks"
CUT = 48.0                     # FFL + 4'-0" (~1.2 m)
TOL = parse_len(CFG["tolerances"]["overlay"])
WALL_OCGS = {"WALL", "AR-BRICK WALL-1-0.30", "A-HATCH", "hatch", "TEXT", "Glass", "DOORS", "dim."}


def model_section(solids, z, layers):
    polys = []
    for s in solids:
        if s["layer"] not in layers or not (s["z0"] < z < s["z1"]):
            continue
        m = solid_mesh(s)
        if m is None:
            continue
        sec = m.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        if sec is None:
            continue
        # closed section loops in world XY (no frame change); even-odd fill per solid
        # make_valid keeps both lobes of figure-8 loops (a hole touching the outline); buffer(0) would drop one
        from shapely import make_valid
        loops = [unary_union([q for q in getattr(g, "geoms", [g]) if q.geom_type in ("Polygon", "MultiPolygon")])
                 for g in (make_valid(Polygon(np.asarray(d)[:, :2])) for d in sec.discrete if len(d) >= 4)]
        loops = [q for q in loops if not q.is_empty]
        if not loops:
            continue
        loops.sort(key=lambda q: -q.area)
        acc = Polygon()
        for q in loops:
            acc = acc.symmetric_difference(q)
        polys.append(acc)
    return unary_union(polys)


def sample_boundary(g, step=1.0):
    pts = []
    for ln in getattr(g.boundary, "geoms", [g.boundary]):
        n = max(2, int(ln.length / step))
        pts += [ln.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)]
    return np.array(pts)


def dev(a_pts, b_geom):
    b = b_geom.boundary
    from shapely import distance, points
    d = distance(points(a_pts), b)
    return d


def render_pdf_walls(pdf, xf, dpi=200):
    doc = pymupdf.open(pdf)
    ui = {c["text"]: c["number"] for c in doc.layer_ui_configs()}
    for name, num in ui.items():
        doc.set_layer_ui_config(num, action=0 if name in WALL_OCGS else 2)  # 0 = on, 2 = off
    pg = doc[0]
    pg.set_rotation(0)
    pix = pg.get_pixmap(dpi=dpi)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
    # raw page coords: px = x * dpi/72 ; model X = sx*(y - y0), Y = sy*(x - x0)
    s = dpi / 72.0
    H, Wd = img.shape[:2]
    xs = np.arange(Wd) / s        # raw x per column
    ys = np.arange(H) / s         # raw y per row
    X0, X1 = xf["sx"] * (ys[0] - xf["y0"]), xf["sx"] * (ys[-1] - xf["y0"])
    Y0, Y1 = xf["sy"] * (xs[0] - xf["x0"]), xf["sy"] * (xs[-1] - xf["x0"])
    # image indexed [row=y_raw, col=x_raw] -> model [X along rows, Y along cols] => transpose
    return img.transpose(1, 0, 2), (X0, X1, Y0, Y1)


def run(F):
    plan = json.loads((BUILD / f"{F}_plan.json").read_text())
    solids = json.loads((BUILD / f"{F}_solids.json").read_text())
    z = L[F] + CUT
    M_wall = model_section(solids, z, {f"{F}::Walls"})
    M_all = model_section(solids, z, {f"{F}::Walls", f"{F}::Frames", f"{F}::Glazing"})
    # PDF reference walls = hatched wall polygons from the PDF (in model inches) – plan["walls"]
    # are produced from them by the same transform; we recompute from the raw extract to stay independent
    from extract import extract
    from plan import XF
    res = extract(F)
    xf = XF(plan["xform"]["x0"], plan["xform"]["y0"], plan["scale_ptft"][0], plan["scale_ptft"][1])
    pdf_w = unary_union([xf.geom(P).buffer(0) for P in res["walls"]])     # drop zero-width spikes
    # Expected wall section at the cut, derived from the PDF only:
    #   PDF hatched walls  +  openings whose sill is above the cut (solid sill wall there).
    from geom3d import to_shapely
    def op_shape(o):      # same footprint the builder uses for the sill wall
        g = o.get("geom") or {}
        if g.get("kind") == "arc":
            return to_shapely({"type": "sector", **{k: g[k] for k in ("c", "r0", "r1", "a0", "a1")}})
        return Polygon(o["poly"]["outer"])
    sill_above = [op_shape(o) for o in plan["openings"] if o["sill"] > CUT]
    expected = unary_union([pdf_w] + sill_above)
    pa = sample_boundary(expected)
    d1 = dev(pa, M_wall)                        # expected edges -> model section edges
    mb = sample_boundary(M_wall)
    d2 = dev(mb, expected)                      # model section edges -> expected edges
    pw = sample_boundary(pdf_w)                 # raw PDF wall edges that remain exposed
    exposed = np.array([not unary_union(sill_above).buffer(0.05).contains(Point(p)) for p in pw]) if sill_above else np.ones(len(pw), bool)
    d0 = dev(pw[exposed], M_wall)
    stats = dict(floor=F, cut_z=z, n_pdf_pts=len(pa), pdf_to_model_max=float(d1.max()),
                 pdf_to_model_p99=float(np.percentile(d1, 99)), model_to_pdf_max=float(d2.max()),
                 pdf_wall_edges_max=float(d0.max()),
                 area_pdf_sqft=pdf_w.area / 144, area_expected_sqft=expected.area / 144, area_model_sqft=M_wall.area / 144)
    stats_extra = dict(n_sillwalls_in_cut=len(sill_above))
    stats.update(stats_extra)
    stats["pass"] = stats["pdf_to_model_max"] <= TOL and stats["model_to_pdf_max"] <= TOL

    # ---- figure
    img, ext = render_pdf_walls(str(ROOT / CFG["sheets"][F]), plan["xform"])
    fig, ax = plt.subplots(figsize=(13, 22))
    # transposed image: rows = raw x (-> model Y, increasing upward), cols = raw y (-> model X)
    ax.imshow(img, extent=(ext[0], ext[1], ext[2], ext[3]), origin="lower", alpha=0.55, interpolation="bilinear")
    for g in getattr(M_all, "geoms", [M_all]):
        plot_polygon(g, ax=ax, add_points=False, facecolor=(1, 0, 0, 0.18), edgecolor="red", lw=0.6)
    bad = pa[d1 > TOL]
    if len(bad):
        ax.plot(bad[:, 0], bad[:, 1], "x", color="magenta", ms=4)
    ax.set_xlim(-24, plan["plot"]["w"] + 24); ax.set_ylim(-24, plan["plot"]["d"] + 24)
    ax.set_aspect("equal")
    ax.set_title(f"{F} overlay: PDF wall layers (grey) vs model section at FFL+4'-0\" (red)\n"
                 f"max PDF->model {stats['pdf_to_model_max']:.3f}\"   max model->PDF {stats['model_to_pdf_max']:.3f}\"   "
                 f"tol {TOL:.2f}\"  {'PASS' if stats['pass'] else 'FAIL'}", fontsize=11)
    ax.set_xlabel("X east (in)"); ax.set_ylabel("Y north (in)")
    CHECKS.mkdir(exist_ok=True)
    plt.tight_layout(); plt.savefig(CHECKS / f"overlay_{F}.png", dpi=110)
    (CHECKS / f"overlay_{F}.json").write_text(json.dumps(stats, indent=1))
    return stats


if __name__ == "__main__":
    for F in sys.argv[1:] or ["GF"]:
        print(json.dumps(run(F), indent=1))
