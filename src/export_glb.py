"""Solids JSON -> GLB (metres, Y-up for glTF/three.js) + per-floor mesh cache (inches, Z-up).

glTF is metric by spec, so the GLB is written in metres; the viewer converts back
to feet-inches for display. Node names = solid names; extras carry layer/attrs.
"""
import json, sys
from pathlib import Path
import numpy as np
import trimesh
from shapely.geometry import Polygon
from geom3d import to_shapely, xsec_frame

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
OUT = ROOT / "out"
IN2M = 0.0254

COLORS = {
    "Walls": (235, 228, 214, 255), "Glazing": (120, 190, 230, 90), "Frames": (60, 60, 64, 255),
    "Slab": (190, 190, 186, 255), "Stairs": (170, 150, 120, 255), "Rooms": (205, 185, 150, 255),
    "Lift": (150, 150, 160, 255), "Parapet": (225, 220, 205, 255),
    "Boundary": (200, 195, 185, 255), "Landscape": (140, 175, 110, 255), "Water": (90, 150, 200, 200),
    "Driveway": (150, 150, 150, 255), "Gates": (80, 80, 80, 255), "Ramp": (160, 160, 160, 255),
    "GuardRoom": (225, 218, 204, 255),
}


def color_for(layer):
    leaf = layer.split("::")[-1]
    return COLORS.get(leaf, (200, 200, 200, 255))


def solid_mesh(s):
    if s["profile"]["type"] == "xsec":        # side section extruded horizontally (e.g. waist-slab stair)
        prof = s["profile"]
        sec = Polygon(prof["section"])
        if not sec.is_valid:
            sec = sec.buffer(0)
        m = trimesh.creation.extrude_polygon(sec, prof["w"])
        m.apply_transform(xsec_frame(prof))
        return m
    P = to_shapely(s["profile"])
    polys = [P] if P.geom_type == "Polygon" else list(getattr(P, "geoms", []))
    meshes = []
    pieces = []
    for p in polys:
        # polygons with holes are split into hole-free pieces (earcut fails on holes touching the shell)
        if len(p.interiors):
            from export_3dm import split_holes
            pieces += split_holes(p)
        else:
            pieces.append(p)
    for p in pieces:
        if p.is_empty or p.area < 1e-4:
            continue
        m = trimesh.creation.extrude_polygon(p, s["z1"] - s["z0"])
        m.apply_translation([0, 0, s["z0"]])
        meshes.append(m)
    if not meshes:
        return None
    return trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]


def build_scene(solids):
    scene = trimesh.Scene()
    Zup_to_Yup = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)
    S = np.diag([IN2M, IN2M, IN2M, 1.0])
    for s in solids:
        m = solid_mesh(s)
        if m is None:
            continue
        m = m.copy()
        m.apply_transform(Zup_to_Yup @ S)
        c = color_for(s["layer"])
        m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            name=s["layer"].replace("::", "_"), baseColorFactor=c,
            alphaMode="BLEND" if c[3] < 255 else "OPAQUE", metallicFactor=0.0, roughnessFactor=0.9))
        m.metadata["extras"] = dict(layer=s["layer"], **{k: v for k, v in s["attrs"].items() if isinstance(v, (int, float, str))})
        scene.add_geometry(m, node_name=s["name"], geom_name=s["name"],
                           metadata=dict(layer=s["layer"]))
    return scene


def load_solids(floors):
    S = []
    for F in floors:
        p = BUILD / f"{F}_solids.json"
        if p.exists():
            S += json.loads(p.read_text())
    return S


if __name__ == "__main__":
    floors = sys.argv[1:] or ["GF", "FF", "SF", "MASSING", "STAIRS", "SITE"]
    OUT.mkdir(exist_ok=True)
    solids = load_solids(floors)
    scene = build_scene(solids)
    out = OUT / "Prince_Residence.glb"
    scene.export(out)
    print("wrote", out, len(scene.geometry), "meshes")
