# Prince Residence: PDF plans to 3D model and web viewer

This project builds a 3D model of the Prince Residence from the three AutoCAD plan PDFs. It produces a layered Rhino model (.3dm), a glTF model (.glb), check reports, and a local website for viewing, walking through and downloading the model.

## Rebuild everything (one command)

```
.venv\Scripts\python run.py            # about 1.5 min: PDFs -> model -> exports -> checks
.venv\Scripts\python serve.py          # opens http://127.0.0.1:8000/viewer/
```

`python run.py --serve` does both. The site is served on localhost only.

To change a design input, edit `config.yaml` and run `run.py` again. The inputs include levels, slab thickness, door and window sills and heads, parapet height, stair riser target, site wall height, water-body depth and tolerances.

## Online viewer (Vercel) and mobile app

The viewer is a static site, so Vercel serves it without running Python.

- **Deploy:** import this GitHub repo in Vercel. `vercel.json` already sets the build (`npm run build`, which runs `scripts/build-web.mjs`) and the output folder (`dist/`). There are no environment variables to set. The site root opens `/viewer/`.
- **Update:** run `python run.py` locally, commit the new files in `out/` and `build/FACADE_*.glb`, and push. Vercel redeploys on every push.
- **Mobile app:** the viewer is an installable PWA. On Android (Chrome) use *Install app*; on iPhone (Safari) use *Share > Add to Home Screen*. It opens full-screen and works offline after the first visit. On phones the menu folds behind the ☰ button, and Walk mode uses an on-screen joystick (move), a drag to look, and ▲ / ▼ buttons to change level.
- **Test the web build locally:** `npm run build`, then serve `dist/`.

## Setup (first time only)

```
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Pipeline (`src/`)

| Step | Script | Output |
|---|---|---|
| 1. Read PDF vectors by layer, find walls (hatch), glass, door swings, gaps; calibrate scale; build rooms; classify openings | `pdfgeom.py`, `walls.py`, `glass.py`, `openings.py`, `extract.py`, `calibrate.py`, `plan.py` | `build/<F>_plan.json` |
| 2. Walls, headers, sill walls, frames, glass, room floors, platforms | `build.py` | `build/<F>_solids.json` |
| 3. Main curved stair, rear spiral, roof stair | `stairs.py` | `build/STAIRS_solids.json` |
| 4. Slabs with voids, parapets, lift core, roof | `massing.py`, `regions.py` | `build/MASSING_solids.json` |
| 5. Boundary wall, gates, guard room, ground, water body | `site_model.py` | `build/SITE_solids.json` |
| 6. Exports | `export_glb.py`, `export_3dm.py` | `out/Prince_Residence.glb`, `out/Prince_Residence.3dm` |
| 7. Checks | `checks.py`, `check_overlay.py`, `reports.py` | `checks/CHECKS.md` and the files below |

Every element is a vertical prism (a profile extruded between two heights), so all solids are closed by construction. The Rhino readback reports 0 invalid and 0 open objects.

## Outputs

| File | For | Notes |
|---|---|---|
| `out/Prince_Residence.3dm` | design team, engineers, consultants | Inches. Layers `GF::` / `FF::` / `SF::` / `ROOF::` / `SITE::` / `CORE::Lift`, with sub-layers (Walls, Glazing, Frames, Slab, Rooms, Stairs, Parapet, …). Rooms are named groups with area as user text. All config inputs are stored as user text on the `PARAMETERS` layer. |
| `out/Prince_Residence.glb` | web viewer and other 3D tools | Metres, Y-up. |
| `out/Prince_Residence_checks.zip` | QA | All reports below plus ASSUMPTIONS, README and config. |
| `checks/CHECKS.md` | quick read | Calibration, overlays, room audit summary, core alignment, opening counts, slab levels, stairs, Rhino readback. |
| `checks/overlay_<F>.png` | visual check | PDF wall layers underneath, model section at FFL + 4'-0" in red. |
| `checks/room_audit_<F>.csv` | QA | Labelled room size vs modelled room. |
| `checks/openings_<F>.csv` | schedule | Every opening with ID, type, width, sill, head and rooms (as built). |
| `checks/calibration.txt` | QA | Every dimension used for the scale fit, with residuals. |

## Web viewer (`viewer/index.html`)

- **Orbit:** drag to rotate, right-drag to pan, scroll to zoom. Preset views: Axo, Front, Top, Rear. Click an object to see its name, layer, heights and opening data.
- **Walk:** WASD or the arrow keys, mouse to look, Shift to run. Eye height is 5'-3". You collide with walls and glass, follow floors and stairs, and can press Space / C to jump a level. Esc exits.
- **Levels:** toggle GF / FF / SF / Roof / Core / Site, isolate a level, and hide glazing, frames or room floors.
- **Section:** a horizontal cut with a slider (ft-in readout) and one-click plan cuts at 4'-0" above each FFL.
- **Download:** .3dm, .glb, the check reports, CHECKS.md and ASSUMPTIONS.md.

three.js r170 is included in `viewer/vendor/`, so the viewer works offline.

## Assumptions

See `ASSUMPTIONS.md` for levels, opening heights, stair conflicts, site interpretation and known limitations.

## Facade Option A (in progress, stage 1: front massing)

A sculpted ribbon shell over the base model. It is built from `facade_params.yaml` and never edits the base geometry.

| Step | Script | Output |
|---|---|---|
| Shell: one continuous blended skin over the south and west faces (distance field round the building envelope, then meshed). Openings are carved clear by rule | `facade_skin.py` | `build/FACADE_A.npz`, `build/FACADE_A_meta.json` |
| Renders vs the reference images | `facade_render.py both` | `checks/facade_vs_ref_front.png`, `checks/facade_vs_ref_left.png`, `checks/facade_axo_SW.png` |
| Openings clearance, heights, solid health | `facade_checks.py front` / `left` | `checks/facade_openings_clear.csv` (+ `_front` / `_left`), `checks/FACADE_CHECKS_front.md` / `_left.md` |

**To tweak:**

1. Edit `facade_params.yaml`. Each band is a list of elevation control points `[X, Z, H, D, OFF]`: position along the facade, height, visible band height, depth in plan, and offset from the FF balcony edge. `H = 0` makes a pointed tip. Peaks, edge radius, planters, plinth, steps and the clearance rules are named inputs.
2. Rebuild just the facade (about 40 s):

```
cd src
..\.venv\Scripts\python facade_skin.py
..\.venv\Scripts\python facade_export.py
..\.venv\Scripts\python facade_render.py both
..\.venv\Scripts\python facade_checks.py front
..\.venv\Scripts\python facade_checks.py left
```

`python run.py` runs these stages too, after the base model. Decisions and plan-vs-render conflicts are in `FACADE_ASSUMPTIONS.md`.
