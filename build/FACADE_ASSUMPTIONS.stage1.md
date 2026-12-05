# Facade Option A: assumptions and plan-vs-render decisions

Status: **Stage 1, front (south) massing study.** No fins, glazing inserts, LED, texture or viewer download yet.
Inputs: `facade_params.yaml`. Base model: unchanged. Rebuild with `python run.py`.

## 1. Engine, units, levels

| Item | Decision |
|---|---|
| Geometry engine | **CadQuery 2.8 / OpenCascade 7.9 in the venv (brief option 2).** Option 1 was not available: Rhino 8 is not installed on this machine (its folder is empty). Only the Rhino 9 WIP is installed, and RhinoCode needs a running Rhino window, so it cannot run unattended inside `run.py`. Your standing instruction was also to keep the pipeline in the venv without driving Rhino. |
| How the shell is made | Each ribbon is **one OpenCascade loft** (C2 B-spline) through rounded-rectangle sections along a C2 spline spine. The ribbons are tessellated and joined with manifold3d. That gives a robust union, with troughs cut and the base trimmed at ground. |
| Units | Inches / ft-in, like the base model. The brief quoted mm levels (FF +6.000, SF +10.500, roof +15.000). The model uses the agreed imperial levels from `config.yaml`: FF +20'-0" (6.096 m), SF +35'-0" (10.668 m), roof +50'-0" (15.24 m). |
| Peaks | Left 56'-6" (17.22 m), right 61'-6" (18.75 m): inside the brief's +17 to +19 m range, right taller. Parameters `peaks.front_left` / `front_right`. |
| Base line | The **FF wavy balcony edge**, traced from `First Floor.pdf` (the outer of the two lines drawn on the PDF `STAIRS` layer). The bands sit on this curve plus a per-point offset, so the shell follows the drawn curves. West of the drum the edge wraps north; `front.y_max` (22'-0" from the plot line) stops the bands receding round the corner there. |

## 2. Where the plan overrides the render (front)

| # | Render shows | Plan has | What the facade does |
|---|---|---|---|
| F1 | Left sail comes down to the ground at the SW corner | The **driveway** runs along the west strip (X 0'-9" to 10'-9"), from the sliding gate to the revolving platform | The left sail stops at **11'-0"** above the drive (rule `drive_headroom` 10'-0"). It springs from the FF balcony band. |
| F2 | Planted ledge and glazing on the left, separate GF and FF | A **double-height curved glass drum** (drawing room), 0 to 34'-4" | Bands cross the drum only at the plan's **FF balcony edge** (the balcony is drawn there) and **above the SF slab**. The drum glass reads as two tall lens recesses. |
| F3 | Double-height fully glazed entrance portal | GF main door (8'-0" head), a **solid header** from 8'-0" to 20'-0", then the FF son's-bedroom sliding door | The portal recess frames both the door and the sliding door. Its arch top sits in the FF header zone, at 28'-0" to 34'-0" (SF band). The header stays solid for now. Stage 2 fins will run continuously across it so the portal reads as one glazed height. |
| F4 | Right sail lands on the ground | GF family-lounge **curved glazing** along the SE, and the house sits **on the east boundary** | The right sail lands on the street-side plinth about 9'-0" in front of the lounge glass, inside the plot (X ≤ 69'-10"). |
| F5 | Glazing in the right middle recess | FF **toilets** with small high windows (sill 5'-0") plus a dry-landscape opening | The right recess frames these openings. They are partly screened by the right sail, which suits toilets. |
| F6 | Roof-garden planting seen through an oval at the top | SF **terrace** (the FF roof) in front of the SF lobby glazing | The crown and SF band part over the middle to make the oval. The SF lobby glass sits behind it (all CLEAR). |
| F7 | House-number monolith, chandelier, cars, street furniture | | Not modelled (brief). |
| F8 | Plinth / planter band at the street | A 6'-0" **boundary wall and gates** on the plot line (base model) | The plinth runs along the facade base, 6'-0" in front of the balcony edge, with gaps for the drive and the entrance steps. The boundary wall is unchanged, but it is hidden in the comparison renders so the facade can be read. |
| F9 | Steps up to the entrance | GF entrance foyer at LVL +1'-6" | Three 6" risers × 1'-0" treads in front of the main door (`front.steps`). |

## 3. Opening clearance rule (how "must not block" is tested)

The rule is applied by `src/facade_checks.py` and reported in `checks/facade_openings_clear.csv`:

1. **Which openings are tested.** Every plan opening is tested where one side lies in a room and the other is outside, facing the elevation within 70°. For the drum, the real glass height is used, not the 8'-0" opening head.
2. **Rays.** A grid of horizontal rays is cast every 6" along the opening and every 8" up it, along its outward normal.
3. **BLOCKED (must be 0).** The shell is closer than **4'-0"** to a window, or **6'-0"** to a door, sliding door or the entrance (`rules.clear_window` / `clear_door`). Current front result: **0 BLOCKED**.
4. **SCREENED.** Shell lies beyond that clearance but within 30'-0". The CSV gives the share of the opening screened, so you can judge it.
5. The entrance steps and soil are not counted as obstructions.

## 4. Support and cantilevers (to be confirmed by the structural engineer)

Assumed ties (not yet modelled as elements):

- **FF bands and planters:** tied to the FF slab and balcony edge. They cantilever at most about 5'-0" past the drawn balcony edge.
- **SF band:** tied to the SF terrace slab edge (the FF roof slab).
- **Left sail and arch leg:** bear on the ground (arch leg) or on the FF band (sail).

Flagged, over 3 m without a tie:

- **Right sail above the SF slab:** a free vertical cantilever of about 26'-6" (8.1 m) up to the 61'-6" peak.
- **Left sail above the SF slab:** about 21'-6" (6.6 m).
- **Crown band:** spans about 64' between the two sails at 47' to 61'. It sits about 25' in front of the roof slab, because the SF is set back. It needs a steel core and outriggers back to the roof slab across the terrace, or posts down through the terrace planter.

These are massing-stage flags, not designs.

## 5. Known gaps in this stage

- Where ribbons meet they are joined by a boolean union, so there is a crease at each junction rather than a blended fillet. Each ribbon on its own is smooth (C2, rounded edges R 5").
- The model is genuinely taller than the render: 50'-0" roof on a 70'-0" frontage. The render reads as a wide two-storey villa. The proportions follow the plans.
- No fins, glazing, LED, texture, west/east/rear sides, or viewer integration yet (stages 2+).
