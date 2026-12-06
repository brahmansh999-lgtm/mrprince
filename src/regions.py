"""Label-driven regions (balconies, terraces, cutouts, open-to-sky) from drawn outlines."""
import re, math
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union, polygonize
from walls import edge_lines, is_stray

REGION_RE = re.compile(r"CUTOUT|BALCONY|TERRACE|OPEN TO|COURTYARD|LANDSCAPE", re.I)


def region_faces(res, extra_lines=()):
    sheet = res["sheet"]
    pb = box(*res["plot_raw"]).buffer(-1)
    lines = [e for e in edge_lines(sheet) if not is_stray(e) and e.length > 1.0]
    # wall/glass outlines also bound regions
    for g in [res["W"], res["G"]]:
        for P in getattr(g, "geoms", [g]):
            if not P.is_empty:
                lines.append(P.boundary)
    lines += list(extra_lines)
    faces = [f for f in polygonize(unary_union(lines)) if f.area > 50]
    return faces


def merge_x(face, faces, depth=3):
    """Cutouts are drawn with an X: the label sits in one triangle. Merge neighbouring faces
    across straight diagonal edges that run corner to corner."""
    region = face
    for _ in range(depth):
        grown = region
        for f in faces:
            if f.equals(region) or region.contains(f.representative_point()):
                continue
            sh = region.boundary.intersection(f.boundary)
            if sh.length < 20:
                continue
            segs = [g for g in getattr(sh, "geoms", [sh]) if g.geom_type == "LineString"]
            diag = any(abs(math.degrees(math.atan2(s.coords[-1][1] - s.coords[0][1], s.coords[-1][0] - s.coords[0][0])) % 90) > 8
                       and abs(math.degrees(math.atan2(s.coords[-1][1] - s.coords[0][1], s.coords[-1][0] - s.coords[0][0])) % 90) < 82
                       and len(s.coords) == 2 for s in segs)
            if diag:
                grown = grown.union(f)
        if grown.equals(region):
            break
        region = grown
    return region


def outer_outline(res, min_area_sqft=30):
    """Everything enclosed by any drawn loop on the floor (building + balconies/terraces),
    ignoring the plot boundary and the site/landscape layers. Returns a polygon (raw pt)."""
    from shapely.geometry import LineString
    sheet = res["sheet"]
    x0, y0, x1, y1 = res["plot_raw"]
    inner = box(x0, y0, x1, y1).buffer(-14)          # stay off the plot boundary wall
    lines = []
    for p in sheet.paths:
        if p["layer"] in ("A-STAIR", "LANDSCAPE", "FURN", "fixtures", "FORMAT", "TITLE", "DIENHOA",
                          "I-EL-13", "0", ".", "A-Dim", "DIM", "ceiling", "AR-HIDDEN LINE-0.09"):
            continue
        l = LineString(p["pts"]) if len(p["pts"]) > 1 else None
        if l is None or l.length < 0.5 or is_stray(l) or not inner.contains(l):
            continue
        lines.append(l)
    for g in [res["W"], res["G"]]:
        for P in getattr(g, "geoms", [g]):
            if not P.is_empty:
                lines.append(P.boundary)
    faces = [f for f in polygonize(unary_union(lines)) if f.area > 0.5]
    U = unary_union(faces + [res["W"], res["G"]])
    parts = [P for P in getattr(U, "geoms", [U]) if P.area > min_area_sqft * 131.2]
    return unary_union([Polygon(P.exterior) for P in parts])


def fill(g):
    return unary_union([Polygon(P.exterior) for P in getattr(g, "geoms", [g]) if P.geom_type == "Polygon"])


def envelope(res, close_r=18.0, min_sqft=30, chain_min=150.0):
    """Building footprint (closed + filled) and attached balcony/terrace faces. Raw pt."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge
    from extract import build_rooms
    U, holes = build_rooms(res)
    foot = fill(U.buffer(close_r, join_style="mitre").buffer(-close_r, join_style="mitre"))
    foot = unary_union([P for P in getattr(foot, "geoms", [foot]) if P.area > min_sqft * 131.2])
    sheet = res["sheet"]
    x0, y0, x1, y1 = res["plot_raw"]
    inner = box(x0, y0, x1, y1).buffer(-12)
    skip = {"A-STAIR", "FORMAT", "TITLE", "ceiling", "A-Dim", "DIM", "FURN", "fixtures", "I-EL-13", "DIENHOA"}
    L = []
    for p in sheet.paths:
        if p["layer"] in skip or len(p["pts"]) < 2:
            continue
        l = LineString(p["pts"])
        if l.length > 0.3 and not is_stray(l) and inner.contains(l):
            L.append(l)
    merged = linemerge(unary_union(L))
    chains = [g for g in getattr(merged, "geoms", [merged]) if g.length > chain_min]
    faces = list(polygonize(unary_union(chains + [foot.boundary])))
    ext = []
    for f in faces:
        if foot.buffer(0.5).contains(f):
            continue
        shared = f.boundary.intersection(foot.boundary.buffer(0.6)).length
        if shared > 30 and f.area < 3500 * 131.2 and f.difference(foot).area > 20 * 131.2:
            ext.append(f.difference(foot))
    return foot, unary_union(ext) if ext else Polygon(), chains


def voids(res, foot):
    """Slab voids: faces labelled CUTOUT / OPEN TO SKY, merged across their X diagonals."""
    from extract import build_rooms
    U, holes = build_rooms(res)
    T = [t for t in res["sheet"].texts() if re.search(r"CUTOUT|OPEN TO", t["text"])]
    out = []
    for t in T:
        pt = Point(t["cx"], t["cy"])
        h = [h for h in holes if h.contains(pt)]
        if not h:
            continue
        v = h[0]
        if any(v.equals(o) or o.contains(v.representative_point()) for o in out):
            continue
        out.append(v)
    V = unary_union(out) if out else Polygon()
    return V.intersection(foot)


def flood_region(res, seed, extra=(), ppt=3.0, seal=1.2, max_sqft=2500, clear=()):
    """Raster flood fill from `seed` (raw pt) bounded by walls, glass, openings and all
    non-diagonal architectural lines (thickened by `seal` pt). Returns polygon or None."""
    import numpy as np
    from scipy import ndimage
    from matplotlib.path import Path as MPath
    import matplotlib.pyplot as plt
    from extract import build_rooms
    U, _ = build_rooms(res)
    x0, y0, x1, y1 = res["plot_raw"]
    W_, H_ = int((x1 - x0) * ppt) + 3, int((y1 - y0) * ppt) + 3
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    fig = Figure(figsize=(W_ / 100, H_ / 100), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.axis("off")
    lw = seal * 2 * ppt * 72 / 100           # line width in points for `seal` pt half-width
    from shapely.plotting import plot_polygon
    from shapely.plotting import patch_from_polygon
    for P in getattr(U, "geoms", [U]):
        ax.add_patch(patch_from_polygon(P, facecolor="k", edgecolor="k", lw=lw))
    for l in extra:
        ax.plot(*l.xy, color="k", lw=lw)
    for P in clear:      # gaps that are not openings: open them back up (no seal line either)
        ax.add_patch(patch_from_polygon(P.buffer(seal), facecolor="w", edgecolor="w", lw=0))
    fig.canvas.draw()
    img = np.asarray(fig.canvas.buffer_rgba())[:, :, 0] < 128
    free = ~img
    lab, n = ndimage.label(free)
    sx = int((seed[0] - x0) * ppt); sy = int((seed[1] - y0) * ppt)
    sy_img = img.shape[0] - 1 - sy
    k = lab[sy_img, sx]
    if k == 0:
        # seed on ink (label sits on a line): try nearby free pixels
        win = lab[max(0, sy_img - 9):sy_img + 10, max(0, sx - 9):sx + 10]
        vals = [v for v in np.unique(win) if v]
        if not vals:
            flood_region.why = "seed on ink"; return None
        k = max(vals, key=lambda v: (win == v).sum())
    mask = lab == k
    if mask[0, :].any() or mask[-1, :].any() or mask[:, 0].any() or mask[:, -1].any():
        flood_region.why = "escapes to plot edge"; return None
    area = mask.sum() / ppt ** 2
    if area > max_sqft * 131.2:
        flood_region.why = f"too large ({area/131.2:.0f} sf)"; return None
    mask = ndimage.binary_dilation(mask, iterations=int(round(seal * ppt)))   # give back the seal
    f2 = Figure(); FigureCanvasAgg(f2); a2 = f2.add_subplot()
    cs = a2.contour(np.flipud(mask).astype(float), levels=[0.5])
    polys = []
    for seg in cs.allsegs[0]:
        if len(seg) >= 4:
            pts = [(x0 + (c[0]) / ppt, y0 + (c[1]) / ppt) for c in seg]
            polys.append(Polygon(pts).buffer(0))
    return unary_union(polys).simplify(0.3) if polys else None


def voids_flood(res, foot, clear=()):
    from walls import edge_lines
    lines = []
    for e in edge_lines(res["sheet"]):
        if is_stray(e) or e.length < 6:
            continue
        if len(e.coords) == 2:
            (ax_, ay_), (bx_, by_) = e.coords
            ang = math.degrees(math.atan2(by_ - ay_, bx_ - ax_)) % 90
            if 4 < ang < 86:
                continue
        lines.append(e)
    T = [t for t in res["sheet"].texts() if re.search(r"CUTOUT|OPEN TO", t["text"])]
    out, log = [], []
    for t in T:
        if any(o.contains(Point(t["cx"], t["cy"])) for o in out):
            continue
        v = flood_region(res, (t["cx"], t["cy"]), lines, clear=clear)
        log.append((t["text"], (round(t["cx"]), round(t["cy"])), getattr(flood_region, "why", "") if v is None else round(v.area / 131.2, 1)))
        if v is not None:
            out.append(v)
    return (unary_union(out).intersection(foot) if out else Polygon()), log
