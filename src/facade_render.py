"""Render the base model + Facade Option A off-screen (VTK) and compose comparison sheets
against the reference renders.

    python facade_render.py front      -> checks/facade_vs_ref_front.png
                                          checks/facade_front_elevation.png (openings overlay)
"""
import sys

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from PIL import Image, ImageDraw, ImageFont

from export_glb import load_solids, solid_mesh
from facade_build import load_parts
from facade_geom import ROOT, CHECKS, OPT_CHECKS, OPTION, load_params, L

HIDE_BASE = ("SITE::Boundary", "SITE::Gates", "SITE::GuardRoom", "::Rooms")   # hidden in comparison views
BASE_RGB = {"Walls": (214, 210, 202), "Glazing": (62, 74, 82), "Frames": (70, 66, 60), "Slab": (200, 198, 192),
            "Parapet": (214, 210, 202), "Stairs": (180, 170, 150), "Lift": (190, 190, 190),
            "Landscape": (96, 118, 74), "Water": (70, 100, 120), "Driveway": (150, 148, 144)}
FACADE_RGB = {"Shell": (232, 214, 186), "Planters": (226, 206, 176), "Plinth": (214, 200, 178),
              "Fins": (92, 62, 40), "Glazing": (60, 70, 76), "LED": (255, 200, 130)}
SOIL_RGB = (86, 64, 44)

REFS = {"front": ROOT / "OPTION A FRONT ELEVATION.png", "left": ROOT / "option a left elevation 02.png"}


def poly(v, f):
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(v, dtype=np.float64), deep=True))
    cells = np.hstack([np.full((len(f), 1), 3, np.int64), f.astype(np.int64)]).ravel()
    ca = vtk.vtkCellArray()
    ca.SetCells(len(f), numpy_to_vtkIdTypeArray(cells, deep=True))
    p = vtk.vtkPolyData()
    p.SetPoints(pts)
    p.SetPolys(ca)
    return p


def actor(v, f, rgb, smooth=False, opacity=1.0, spec=0.1, emissive=False):
    p = poly(v, f)
    nm = vtk.vtkPolyDataNormals()
    nm.SetInputData(p)
    nm.SetFeatureAngle(55 if smooth else 20)
    nm.SplittingOn()
    nm.ConsistencyOn()
    nm.AutoOrientNormalsOff()
    m = vtk.vtkPolyDataMapper()
    m.SetInputConnection(nm.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(m)
    pr = a.GetProperty()
    pr.SetColor(*(c / 255 for c in rgb))
    pr.SetOpacity(opacity)
    pr.SetAmbient(0.35 if not emissive else 1.0)
    pr.SetDiffuse(0.75 if not emissive else 0.0)
    pr.SetSpecular(spec)
    pr.SetSpecularPower(20)
    return a


STONE_TINT = ("Walls", "Parapet", "Slab", "Lift", "GuardRoom")    # base surfaces that take the shell stone


def base_actors(tint=True):
    groups = {}
    for s in load_solids(["GF", "FF", "SF", "MASSING", "STAIRS", "SITE"]):
        if any(h in s["layer"] for h in HIDE_BASE):
            continue
        m = solid_mesh(s)
        if m is None:
            continue
        leaf = s["layer"].split("::")[-1]
        groups.setdefault(leaf, []).append(m)
    out = []
    import trimesh
    for leaf, ms in groups.items():
        m = trimesh.util.concatenate(ms)
        rgb = FACADE_RGB["Shell"] if tint and leaf in STONE_TINT else BASE_RGB.get(leaf, (200, 200, 200))
        out.append(actor(m.vertices, m.faces, rgb, opacity=1.0))
    return out


def facade_actors():
    parts, meta = load_parts()
    out = []
    for p in parts:
        leaf = p["layer"].split("::")[-1]
        rgb = SOIL_RGB if p["name"].startswith("soil") else FACADE_RGB.get(leaf, (230, 220, 200))
        out.append(actor(p["v"], p["f"], rgb, smooth=True, spec=0.15))
    return out, meta


def render(actors, cam, size=(1536, 1024), bg=((0.55, 0.68, 0.86), (0.93, 0.82, 0.74))):
    r = vtk.vtkRenderer()
    for a in actors:
        r.AddActor(a)
    r.GradientBackgroundOn()
    r.SetBackground(*bg[1])
    r.SetBackground2(*bg[0])
    r.RemoveAllLights()
    for pos, inten in (((-0.5, -1.0, 0.8), 0.75), ((0.8, -0.6, 0.4), 0.35), ((0.0, 0.3, 1.0), 0.25)):
        lt = vtk.vtkLight()
        lt.SetLightTypeToSceneLight()
        lt.SetPosition(*pos)
        lt.SetFocalPoint(0, 0, 0)
        lt.SetPositional(False)
        lt.SetIntensity(inten)
        r.AddLight(lt)
    c = r.GetActiveCamera()
    c.SetPosition(*cam["pos"])
    c.SetFocalPoint(*cam["focal"])
    c.SetViewUp(0, 0, 1)
    if cam.get("ortho"):
        c.ParallelProjectionOn()
        c.SetParallelScale(cam["scale"])
    else:
        c.SetViewAngle(cam["angle"])
        c.SetWindowCenter(*cam.get("shift", (0, 0)))
    c.SetClippingRange(10, 1e5)
    w = vtk.vtkRenderWindow()
    w.SetOffScreenRendering(1)
    w.SetMultiSamples(8)
    w.AddRenderer(r)
    w.SetSize(*size)
    w.Render()
    f = vtk.vtkWindowToImageFilter()
    f.SetInput(w)
    f.SetInputBufferTypeToRGB()
    f.ReadFrontBufferOff()
    f.Update()
    im = f.GetOutput()
    W, H, _ = im.GetDimensions()
    a = vtk_to_numpy(im.GetPointData().GetScalars()).reshape(H, W, 3)[::-1]
    return Image.fromarray(a.copy())


# ----------------------------------------------------------------------------- cameras
def cams_front(peak):
    """Ortho elevation framed like the reference: ground at 78% of the image height, the
    taller peak at 7%  (reference: ground ~800 px, right peak ~70 px of 1024)."""
    H = 1024
    g, t = 800 / H, 70 / H
    span = peak / (g - t)                         # model inches visible over the full image height
    zc = peak + t * span - span / 2               # model Z at image centre
    xc = 442
    ortho = dict(ortho=True, pos=(xc, -3000, zc), focal=(xc, 300, zc), scale=span / 2)
    # street-level camera, horizontal axis with a rising front (shift lens keeps verticals vertical)
    eye = 66
    dist = 1350
    ang = 32.0
    persp = dict(pos=(xc, 200 - dist, eye), focal=(xc, 300, eye), angle=ang, shift=(0, 0.62))
    return ortho, persp


def cams_left(peak):
    """West elevation (looking east), framed like option a left elevation 02
    (ground ~640 px, peaks ~105 px of 793)."""
    H = 793
    g, t = 640 / H, 105 / H
    span = peak / (g - t)
    zc = peak + t * span - span / 2
    yc = 820
    ortho = dict(ortho=True, pos=(-3000, yc, zc), focal=(300, yc, zc), scale=span / 2)
    eye, dist = 66, 2300
    persp = dict(pos=(120 - dist, yc, eye), focal=(300, yc, eye), angle=30.0, shift=(0, 0.55))
    return ortho, persp


def cam_axo():
    return dict(pos=(-1250, -900, 1150), focal=(420, 720, 260), angle=34.0)


def font(sz):
    for f in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def sheet(pairs, title, out):
    """pairs: [(ref_img, model_img, caption)] -> stacked rows, reference left, model right."""
    Hrow = 620
    rows = []
    for ref, mod, cap in pairs:
        a = ref.resize((int(ref.width * Hrow / ref.height), Hrow), Image.LANCZOS)
        b = mod.resize((int(mod.width * Hrow / mod.height), Hrow), Image.LANCZOS)
        row = Image.new("RGB", (a.width + b.width + 30, Hrow + 44), "white")
        row.paste(a, (0, 44))
        row.paste(b, (a.width + 30, 44))
        d = ImageDraw.Draw(row)
        d.text((8, 10), "REFERENCE", fill=(60, 60, 60), font=font(22))
        d.text((a.width + 38, 10), f"MODEL - {cap}", fill=(60, 60, 60), font=font(22))
        rows.append(row)
    W = max(r.width for r in rows)
    S = Image.new("RGB", (W, sum(r.height for r in rows) + 70), "white")
    ImageDraw.Draw(S).text((10, 18), title, fill=(20, 20, 20), font=font(28))
    y = 70
    for r in rows:
        S.paste(r, (0, y))
        y += r.height
    S.save(out)
    return out


def main(side):
    prm = load_params()
    peak = max(L(v) for v in prm["peaks"].values())
    fa, meta = facade_actors()
    ba = base_actors()
    if side in ("front", "both"):
        ortho, persp = cams_front(peak)
        m_or = render(ba + fa, ortho)
        m_ps = render(ba + fa, persp)
        m_or.save(OPT_CHECKS / "facade_front_ortho.png")
        m_ps.save(OPT_CHECKS / "facade_front_persp.png")
        ref = Image.open(REFS["front"]).convert("RGB")
        p = sheet([(ref, m_or, "orthographic south elevation (massing, no fins / texture)"),
                   (ref, m_ps, "street-level perspective, shift lens")],
                  f"Facade Option {OPTION} - FRONT (south) - massing vs reference", OPT_CHECKS / "facade_vs_ref_front.png")
        print("wrote", p)
    if side in ("left", "both"):
        ortho, persp = cams_left(peak)
        size = (1983, 793)
        m_or = render(ba + fa, ortho, size=size)
        m_ps = render(ba + fa, persp, size=size)
        m_or.save(OPT_CHECKS / "facade_left_ortho.png")
        m_ps.save(OPT_CHECKS / "facade_left_persp.png")
        ref = Image.open(REFS["left"]).convert("RGB")
        p = sheet([(ref, m_or, "orthographic west elevation"), (ref, m_ps, "street-level perspective, shift lens")],
                  f"Facade Option {OPTION} - LEFT (west) - massing vs reference", OPT_CHECKS / "facade_vs_ref_left.png")
        print("wrote", p)
    if side in ("axo", "both"):
        render(ba + fa, cam_axo(), size=(1600, 1000)).save(OPT_CHECKS / "facade_axo_SW.png")
        print("wrote", OPT_CHECKS / "facade_axo_SW.png")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "front")


def openings_overlay(rows, side="front"):
    """Orthographic elevation with every plan opening outlined and the floor levels marked."""
    from facade_geom import levels
    prm = load_params()
    peak = max(L(v) for v in prm["peaks"].values())
    ortho, _ = cams_front(peak)
    img = Image.open(OPT_CHECKS / f"facade_{side}_ortho.png").convert("RGB")
    W, H = img.size
    ppi = (H / 2) / ortho["scale"]
    xc, zc = ortho["focal"][0], ortho["focal"][2]
    U = lambda x: W / 2 + (x - xc) * ppi
    V = lambda z: H / 2 - (z - zc) * ppi
    d = ImageDraw.Draw(img)
    col = {"CLEAR": (40, 170, 70), "SCREENED": (235, 160, 20), "BLOCKED": (220, 30, 30)}
    for r in rows:
        x0, x1 = r["_x"]
        z0, z1 = r["_z"]
        d.rectangle([U(x0), V(z1), U(x1), V(z0)], outline=col[r["status"]], width=3)
        d.text((U(x0) + 3, V(z1) + 2), r["id"], fill=col[r["status"]], font=font(13))
    lv = levels()
    for k, z in list(lv.items()) + [(f"peak {n.split('_')[-1]}", L(v)) for n, v in prm["peaks"].items()]:
        y = V(z)
        d.line([U(-20), y, U(860), y], fill=(90, 90, 120), width=1)
        d.text((U(862), y - 8), f"{k}  +{fmt_ftin(z)}", fill=(40, 40, 80), font=font(15))
    f = font(16)
    d.text((14, 14), "Plan openings on the south face:  green = clear   amber = screened (beyond the hard clearance)   red = blocked",
           fill=(20, 20, 20), font=f)
    out = OPT_CHECKS / f"facade_{side}_openings.png"
    img.save(out)
    return out


def fmt_ftin(z):
    from units import fmt
    return fmt(z)
