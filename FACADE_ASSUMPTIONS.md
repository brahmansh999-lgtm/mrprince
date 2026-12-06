# Facade Option A: assumptions and plan-vs-render decisions

Status: **Stage 1c: one continuous, smoothed skin over the south (front) and west (long side) faces, recomposed from the reference elevations.** No fins, glazing inserts, LED, texture or viewer download yet. East and rear are untouched (to be asked before detailing).
Inputs: `facade_params.yaml`. Base model: unchanged. Rebuild with `python run.py`.

## 1. Engine, units, levels

| Item | Decision |
|---|---|
| Geometry engine | **CadQuery 2.8 / OpenCascade 7.9 in the venv (brief option 2).** Option 1 was not available: Rhino 8 is not installed on this machine (its folder is empty). Only the Rhino 9 WIP is installed, and RhinoCode needs a running Rhino window, so it cannot run unattended inside `run.py`. Your standing instruction was also to keep the pipeline in the venv without driving Rhino. |
| How the shell is made | **Stage 1b replaces the separate lofted ribbons with one blended skin.** The facade is described as a distance field around a *guide line*: the building envelope (slabs plus the FF/SF wavy balcony edges) offset 6" and smoothed. It is unrolled into one long elevation (s = distance from the SE end, round the SW corner, to the NW end; z = height). On that elevation it carries the skyline (sails/peaks), the lens recesses, the ribbons (FF band, SF band, crown, entrance portal, west sweep), the planter ledges and the balcony decks. All of these are unioned with **smooth blends (R 1'-6")**, so there are no creases where they meet and the skin flows into the slab edges. A mesh is extracted (marching cubes at 2½" resolution, field smoothed before meshing), decimated within 3" of the true surface, and trimmed at ground. **Result: closed, oriented solids.** Note: this is a **mesh, not NURBS**. It is fine for the viewer, .glb and .3dm display/coordination, but it is not editable as surfaces in Rhino. The stage-1 CadQuery loft engine (`facade_build.py`) is kept for reference. |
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

## 2b. Stage 1b decisions (both faces)

| # | Decision |
|---|---|
| S1 | **One skin, both faces.** It runs continuously from the SE corner, along the front, round the SW drum and down the whole west side to the NW end. Its peaks are front-right 61'-6", front-left 56'-6" and west-north 58'-0". |
| S2 | **Walls blend with the facade.** In *Facade Option A* the viewer shows the base walls, parapets, slab edges and lift core in the same stone as the skin (Base mode restores the layer colours). The skin overlaps the wall face by 1" so no gap shows. |
| S3 | **Lens recesses come from the plans.** Every real opening within 12'-0" behind the skin gets a pointed lens cut-out (10" side / 8" top margin). Openings on the same floor less than 1'-0" apart merge into one lens. Two "feature" lenses (front roof garden, west NW) are design moves, not openings. |
| S4 | **Balcony / terrace decks** that the plans draw but the base model lacks: the area between the slab outline and the wavy FF/SF edge. They are modelled 5" thick with the top at floor level, kept inside the 8" slab zone so they never drop in front of the glass heads below. |
| S5 | **West drive:** the skin keeps 10'-0" headroom over the driveway (X < 9'-0") and over the revolving platform. |
| S6 | **Plan wins, built into the geometry.** In front of every real south- and west-facing window/door, a clearance zone of 4'-0" (window) or 6'-0" (door), plus a 1'-0" smoothing allowance and 6" side margins, is **carved out of the skin**. Ribbons thin or notch automatically where glass sits close behind them (e.g. the FF band in front of the son's-bedroom doors). Parameter: `skin.carve_tolerance`. |
| S7 | FF front planter is split (s 160–250 and 470–900) so it breaks for the son's-bedroom glass doors FF-047/048. The west FF ribbon is a slim 6" line at 19'-5"–19'-11", between the GF glass heads (19'-4") and the FF sills (20'-0"). |

## 2c. Stage 1c: smoother, closer to the reference

| # | Decision |
|---|---|
| C1 | **Ribbons are part of the shell, not tubes on a wall** (`ribbon_mode: flush`). Every shell edge rolls forward 6" over the last 1'-6" (`rim_depth` / `rim_width`), like the thick lips in the renders. The sails lean out 1'-6" above the roof (`flare`). The field is smoothed before meshing (`field_smoothing`). |
| C2 | **Front = ribbons only** (`ribbon_only_until`). Traced from the front reference: the C-shaped right sail landing by the steps, the long diagonal falling from the right peak to the left FF planter, a double-height entrance portal whose legs rise into the diagonal, the left (SW) sail, and a broad crown. Everything between them is open. |
| C3 | **The shell stands off the building** (`standoff`): 4'-6" to 5'-6" on the front and at the SW corner, 4'-6" on the west. This is what lets the ribbons cross in front of glass and still keep the 4'-0"/6'-0" clearance. On the front, the **FF balcony is extended out to meet the shell** (`deck_extend: [FF]`, front only). That is new floor area the plan does not draw: please confirm. |
| C4 | **West** = solid upper shell above the FF band (`upper_shell`), cut by four pointed openings traced from the west reference (`design_lenses`): a tall lens in each end sail and two big ovals (the south one frames the SF-037 glazing). Below the FF band the west is open over the drive. On the west the stand-off returns to 0 at ground (`standoff_ground`), so the north sail lands outside the drive and keeps 10'-0" headroom. |
| C5 | The automatic lenses (one per opening) are switched off (`auto_lenses: false`). Openings are protected by the clearance carve (S6) instead. Result: **0 BLOCKED on both faces**. |
| C6 | **Engineer flags (new):** the stood-off shell (up to 5'-6" from the slab edge) needs brackets/outriggers at FF, SF and roof on both faces. The west upper shell spans about 97' between the end sails. The front portal legs and the right sail bear on the ground in front of the plinth. |

## 3. Opening clearance rule (how "must not block" is tested)

The rule is applied by `src/facade_checks.py` and reported in `checks/facade_openings_clear.csv`:

1. **Which openings are tested.** Every plan opening is tested where one side lies in a room and the other is outside, facing the elevation within 70°. For the drum, the real glass height is used, not the 8'-0" opening head.
2. **Rays.** A grid of horizontal rays is cast every 6" along the opening and every 8" up it, along its outward normal.
3. **BLOCKED (must be 0).** The shell is closer than **4'-0"** to a window, or **6'-0"** to a door, sliding door or the entrance (`rules.clear_window` / `clear_door`). Current result: **south 0 BLOCKED (21 SCREENED, 13 CLEAR); west 0 BLOCKED (9 SCREENED, 28 CLEAR).** Per face: `checks/facade_openings_clear_front.csv` / `_left.csv`, combined in `facade_openings_clear.csv`; summaries in `checks/FACADE_CHECKS_front.md` / `_left.md`.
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

- Ribbons now meet in blended fillets (stage 1b). The skin is a mesh (≈0.5 M triangles), not NURBS.
- **Flags for the engineer (new in 1b):** the west NW sail (58'-0" peak) and the continuous west crown need ties back to the roof slab, as the front sails do.
- The model is genuinely taller than the render: 50'-0" roof on a 70'-0" frontage. The render reads as a wide two-storey villa. The proportions follow the plans.
- No fins, glazing inserts, LED, stone texture, east/rear sides, or download menu yet (stages 2+).

## Stage 1d - shell attached to the building (all options A-D)

Feedback: the shell "protrudes out weirdly" - it read as a separate cage standing in front of the house.

| # | Change | Why |
|---|--------|-----|
| D1 | `skin.standoff` and `standoff_ground` set to 0 (was 3'-0" to 5'-6") | The shell now sits on the slab / balcony edge (6" gap, back face 1" into the envelope), so it reads as the house's own balustrade and wall cladding. |
| D2 | `skin.flare` 0 (was 1'-6"; Option D was 0'-9") | Sails stay in the wall plane instead of leaning out above the roof. |
| D3 | Skyline between the peaks at 53'-8" (5" over the roof parapet top at +53'-3") | The shell caps the parapet, so there's no gap or step between the shell and the roof line. |
| D4 | Peaks lowered to 55'-0" to 58'-0" (A: 56'-0" / 55'-6" / 55'-6"; C's SW sail 58'-0", was 62'-0") | The sails are a gentle lift at the corners, not towers. |
| D5 | Balcony extensions (`deck_extend`) become inactive because the shell is now at the deck edge | No new deck area is added. |

Backups of the stage-1c params: `build/backup_before_attach/`.
| D6 | **Base model change (asked for by the user):** entrance door GF-020 gets a glazed transom (8'-0" to 19'-6") in place of the solid header strip | The door sits in the double-height drawing-room glass wall (GF-029); the solid 4'-0" header read as a stray wall. This is set by `config.yaml -> glazed_transom_openings`, built in `src/build.py`. Backups are in `build/backup_before_transom/`. |

## Stage 2 - Options E and F: the shell wraps the actual SF walls (front only, 06-12-26)

Brief: two more options, after B and C. The FF shell should carry on and wrap the real SF walls, not
fill the facade like a flat screen. It covers the front (south) face only, with nothing on the west side.
There is no shell on the terraces or slabs.

| # | Rule | Parameter |
|---|---|---|
| W1 | **Two skins on real walls.** On the FF line the skin stops at the SF floor line, with an 8" rounded top. Above that it lies on the actual SF walls (SF walls + glazing + enclosed rooms, closed; terraces excluded), from the SF floor up to the skyline. Nothing lies on a terrace, slab or parapet. | `skin.wrap.ff_cap`, `cap_round` |
| W2 | **Lined up as seen from the street.** On an SF wall a ribbon takes the elevation coordinate of the FF line straight in front of it (same plan X). Each SF part therefore sits directly above its FF ribbon in the front view, and the bands read as one wrap over the stepped house. | `skin.wrap.front_s_max` |
| W3 | **Front only.** An SF wall carries the shell only if all of these hold: it faces the street (outward normal within ~70 deg of south), it stands behind a front terrace, it is within 56'-0" of the front line, and it is east of X 27'-6". West of that, the west end of the lobby curve faces the side and stays bare. Bands stop at the SW corner (s ~1000). | `skin.wrap.facing`, `reach`, `x_min` |
| W4 | E = **Cascade wrap** (after C). Diagonal ribbons rise from the FF band and carry on up the SE block and the curved lobby glass into a crown on the SF parapet. F = **Wave wrap** (after B). The FF wave stays; the upper wave becomes a belt on the SF walls; S-ties climb from the FF wave through the belt into the crown. | `options/option_E.yaml`, `option_F.yaml` |
| W5 | As in Stage 1f, the shell is kept whole and clear zones are only reported. Ribbons on the SF lobby glass show as BLOCKED / SCREENED in `checks/option_E|F/FACADE_CHECKS_*.md`. The openings overlay PNGs need `facade_render.py` (OpenGL) and are not generated in this environment. | |

## Stage 1f - full facade coverage restored (all options A-D, 06-12-26 review)

Review comment: after Stage 1e the shell "doesn't cover the full facade". The trim removed the FF band and
the planters in front of the double-height glass, and the carve cut box-shaped holes in the west panels.
Decision: **the shell is kept whole.** Every ribbon, panel, lens and planter runs as designed. Where a
ribbon crosses an opening's clear zone, it passes in front of the glass as a continuous band, with no slice.

| # | Rule | Parameter |
|---|---|---|
| F1 | `skin.trim.mode: bridge` (default). No band trimming, no planter trimming, no clearance carve on the shell or soil. The Stage 1e rules (E1-E4) stay in the code and come back with `trim.mode: stop`. | `skin.trim.mode` |
| F2 | The clear zones (E5 included) are still **checked and reported**. The bands now in front of glass show as BLOCKED in `checks/FACADE_CHECKS_*.md`, mainly the drum / west-bay double-height glass (GF-029/032/034, FF-026/027/028) and the FF west openings (FF-008/011/050-052). Architect, 06-12-26: **accepted**. The facade may cover the drum and the west-bay double-height glass. These BLOCKED entries are intended design, not model errors. | `facade_checks` |
| F3 | Loose-piece clean-up (E2: under 2 cu ft after meshing, under 400 cu ft per shell piece) stays on. | `skin.min_piece_cuft` |

## Stage 1e - clean ends where the plan wins (all options A-D, 06-12-26 review)

Review comment: options B and D looked unfinished. Ribbons were sliced off flat at window clear zones, and posts and planters were left floating. After the glazing changes (continuous GF + FF glass at the drum and the west bay, full-height SF lobby glass) the clear zones are larger, so these rules now apply to every option:

| # | Rule | Parameter |
|---|---|---|
| E1 | **Bands are trimmed before meshing, not sliced by the carve.** In the unrolled elevation, a horizontal band narrows smoothly to the clear strip beside a window (ramp ~2'-6"). Where less than 1'-6" would remain, the band stops short of the zone with a **rounded end** (or a pointed tip with `trim.end: point`). Posts stop short in the same way. | `skin.trim` (`min_width`, `ramp`, `end`, `min_run`, `min_free`) |
| E2 | **Nothing is left hanging.** Band pieces under 8'-0" are dropped, as are pieces under 25'-0" that touch nothing (ground, skin end, crown or another band). After meshing, loose shell pieces under 400 cu ft are dropped. | `trim.min_run`, `trim.min_free`, `skin.min_piece_cuft` |
| E3 | **Planters never cross glass.** A planter ledge loses any stretch in front of an opening at its height. FF planters in front of the drum and the west bay are therefore removed: no ledge or "beam" across the double-height glass. | (always on) |
| E4 | **Cuts get a proper rim.** Each clear zone is also cut out of the elevation as a rounded opening (corner radius 1'-6"), so the shell rolls its normal rim round the cut, like a designed lens. The 3D carve stays as the guarantee, with a 9" blend instead of 3", which removes thin horns. Cuts that nearly meet (within 2'-6") are joined, so no drip of shell is left between them. | `skin.cut_corner_radius`, `skin.carve_blend`, `skin.zone_bridge` |
| E5 | **Double-height glass is protected on both floors.** The FF half of double-height glass faces a slab cutout (no FF room), so the outward-side test falls back to the room below. FF-026 / FF-027 / FF-028 now have clear zones. Before, the shell could sit in front of them. | `facade_checks.outward_openings` |

Result for D: with E4 and E5, the veil now starts above the drum roof. The drum's double-height glass is fully open, in line with the "keep full glazing" comment.
