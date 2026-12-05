"""Wall detection from hatched double-line walls.

Method (all in raw PDF points):
 1. Hatch strokes = 45deg lines on A-HATCH. They run edge-to-edge inside every
    hatched wall, so their endpoints sit exactly on the wall faces.
 2. Edge lines = every non-furniture line/curve (layer names are unreliable on
    these sheets: wall outlines live on TEXT, WALL, dim., AR-BRICK, A-HATCH ...).
 3. Node + polygonize the edge lines -> faces. A face is a WALL if hatch strokes
    cover it (stroke-length density close to the hatch pattern's density).
 4. Hatch "closing" (buffer +r / -r of the strokes) is computed as a fallback to
    catch walls whose outline is open; differences are reported, not silently merged.
"""
import math
import numpy as np
from shapely.geometry import LineString, Polygon, MultiPolygon
from shapely.ops import unary_union, polygonize
import shapely

EDGE_LAYERS_EXCLUDE = {"FURN", "fixtures", "LANDSCAPE", "FORMAT", "TITLE", "DIENHOA",
                       "I-EL-13", "0", ".", "AR-HIDDEN LINE-0.09", "A-Dim", "DIM", "ceiling"}


def is_hatch_stroke(p):
    if p["layer"] != "A-HATCH" or p["kind"] != "l":
        return False
    (a, b) = p["pts"]
    L = math.dist(a, b)
    if L < 0.2 or L > 40:
        return False
    ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
    return abs(ang - 45) < 1.0 or abs(ang - 135) < 1.0


def hatch_strokes(sheet):
    return [LineString(p["pts"]) for p in sheet.paths if is_hatch_stroke(p)]


def edge_lines(sheet, bbox=None):
    out = []
    for p in sheet.paths:
        if p["layer"] in EDGE_LAYERS_EXCLUDE or is_hatch_stroke(p):
            continue
        pts = p["pts"]
        if len(pts) < 2:
            continue
        ls = LineString(pts)
        if ls.length < 0.05:
            continue
        if bbox is not None and not ls.intersects(bbox):
            continue
        out.append(ls)
    return out


def is_stray(ls):
    """Very long diagonal construction lines (e.g. corner-to-corner line on WALL)."""
    (x0, y0), (x1, y1) = ls.coords[0], ls.coords[-1]
    ang = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 90
    return ls.length > 600 and 3 < ang < 87


def dangling_caps(lines, strokes, max_gap=14.0):
    """Close open wall bands: pair up dangling endpoints of edge lines that lie
    across a hatched band (cap segment must cross no other edge and its midpoint
    must be within reach of a hatch stroke)."""
    noded = unary_union(lines)
    segs = list(getattr(noded, "geoms", [noded]))
    from collections import Counter
    deg = Counter()
    key = lambda p: (round(p[0], 2), round(p[1], 2))
    for s in segs:
        deg[key(s.coords[0])] += 1
        deg[key(s.coords[-1])] += 1
    dang = [k for k, d in deg.items() if d == 1]
    if not dang:
        return []
    P = np.array(dang)
    st_tree = shapely.STRtree(strokes)
    caps, used = [], set()
    from scipy.spatial import cKDTree  # noqa
    tree = cKDTree(P)
    pairs = sorted(tree.query_pairs(max_gap), key=lambda ij: np.linalg.norm(P[ij[0]] - P[ij[1]]))
    for i, j in pairs:
        if i in used or j in used:
            continue
        cap = LineString([P[i], P[j]])
        if cap.length < 0.3:
            continue
        near = st_tree.query(cap.centroid.buffer(4.0))
        if len(near) == 0:
            continue
        caps.append(cap)
        used.update((i, j))
    return caps


def detect_walls(sheet):
    strokes = hatch_strokes(sheet)
    H = unary_union(strokes)
    region = H.envelope.buffer(20)
    edges = [e for e in edge_lines(sheet, region) if not is_stray(e)]
    caps = dangling_caps(edges, strokes)
    merged = unary_union(edges + caps + strokes)
    faces = list(polygonize(merged))
    hatch_tree = shapely.STRtree(strokes)
    cand = []
    for f in faces:
        if f.area < 0.02:
            continue
        fb = f.buffer(0.25)
        idx = hatch_tree.query(fb)
        if len(idx) == 0:
            continue
        inside = sum(strokes[i].intersection(fb).length for i in idx)
        cand.append((f, inside / max(f.area, 1e-6)))
    return faces, cand, strokes, caps


def wall_union(cand, thr=0.25):
    W = unary_union([f for f, d in cand if d > thr])
    return W.buffer(0.05, join_style="mitre").buffer(-0.05, join_style="mitre")


def hatch_closing(strokes, r=2.6):
    U = unary_union([s.buffer(r, cap_style="flat", join_style="mitre") for s in strokes])
    return U.buffer(-r, join_style="mitre", mitre_limit=10).buffer(0)
