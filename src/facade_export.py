"""Facade Option A -> build/FACADE_A.glb for the localhost viewer (metres, Y-up, like the base GLB).

This is a viewer asset only. It is not a deliverable; downloads come later, through the viewer.
Material names follow the base convention "<LEVEL>_<Sub>" -> FACADE_Shell, FACADE_Planters, ...

    python facade_export.py
"""
import numpy as np
import trimesh

from facade_build import load_parts
from facade_geom import BUILD

IN2M = 0.0254
RGBA = {"Shell": (232, 214, 186, 255), "Planters": (226, 206, 176, 255), "Plinth": (214, 200, 178, 255),
        "Soil": (86, 64, 44, 255)}


def main():
    parts, _ = load_parts()
    scene = trimesh.Scene()
    Zup_to_Yup = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)
    S = np.diag([IN2M, IN2M, IN2M, 1.0])
    for p in parts:
        sub = "Soil" if p["name"].startswith("soil") else p["layer"].split("::")[-1]
        m = trimesh.Trimesh(p["v"], p["f"], process=False)
        m.apply_transform(Zup_to_Yup @ S)
        m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            name=f"FACADE_{sub}", baseColorFactor=RGBA.get(sub, (230, 220, 200, 255)),
            metallicFactor=0.0, roughnessFactor=0.7))
        _ = m.vertex_normals                          # smooth normals are written with the mesh
        scene.add_geometry(m, node_name=p["name"], geom_name=p["name"])
    from facade_geom import opt_file
    out = opt_file("FACADE_A", ".glb")
    scene.export(out)
    print(f"wrote {out}  ({out.stat().st_size / 1e6:.1f} MB, {len(parts)} parts)")


if __name__ == "__main__":
    main()
