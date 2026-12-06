# Prince Residence: modelling assumptions

Proposed Residence for Mr. Prince, Plot 1129, Sector-15, Urban Estate, Faridabad. Atrey & Associates, Option 4 (09-10-26).
Source: `Ground Floor.pdf`, `First Floor.pdf`, `Second Floor.pdf` (vector AutoCAD PDFs). No sections, elevations or roof plan were used for geometry.

Every value below is a named input in `config.yaml` unless marked *(code)*. Change it and run `python run.py`.

## 1. Units, origin, scale

| Item | Value |
|---|---|
| Units | Feet-inches throughout. Model base unit is inches; the .glb is metres (glTF standard). |
| Origin | SW corner of the plot (front-left, standing on the street). X = east, Y = north, Z = up. |
| Plot | 70'-0" (E-W) × 130'-0" (N-S) |
| Scale | Least-squares fit on labelled dimensions, about 11.45 PDF pt per foot. Outliers over 1" are rejected while at least 6 dimensions remain (the drawing room and wardrobe labels do not match the drawn walls). See `checks/calibration.txt`. |
| Registration | All three sheets have an identical plot rectangle, so the GF calibration and origin are used for every floor. Fitting each sheet separately drifted by about 2" across the house; the shared transform aligns the lift to 0.00". |

## 2. Levels and heights

| Item | Value | Source |
|---|---|---|
| GF FFL | ±0'-0" | your instruction (rounded) |
| FF FFL | +20'-0" | your instruction (rounded) |
| SF FFL | +35'-0" | your instruction (rounded) |
| Roof (top of slab) | +50'-0" | your instruction (rounded) |
| Slab thickness | 6" (top of slab = FFL) | assumed |
| Walls | FFL to underside of the slab above (19'-6" GF, 14'-6" FF/SF) | assumed |
| Raised platforms | +1'-6" where the plan says `LVL +1'-6"`: dining, puja room, double-height drawing room, entrance foyer, family lounge (GF) | PDF labels |
| Plinth | 0" (site and GF at the same level) | assumed |

## 3. Openings

| Type | Sill | Head | Rule |
|---|---|---|---|
| Doors, openings, glazed doors, sliding doors | 0" | 8'-0" | your instruction |
| Windows (general) | 6" | 8'-0" | your instruction |
| Kitchen / utility / pantry / washing windows | 3'-6" | 8'-0" | my default (counter height) |
| Toilet / shower / bath / P.D.R. windows | 5'-0" | 8'-0" | my default (privacy) |
| Internal glass partitions | 0" | 8'-0" | treated like doors |
| Double-height drawing-room curved glazing (GF-029/030/034/035 and FF-026/027 above) | 0" | underside of slab | full-height curtain wall (`full_height_glazing_rooms`) |
| SF lobby curved wall behind the drum terrace (SF-034 / SF-036 / SF-038; door SF-026 with glazed transom) | 0" | underside of roof slab | architect's mark-up 06-12-26 ("I" = full height, "G" = glazing). PDR toilet windows on the same wall keep the 5'-0" sill (`full_height_openings`) |
| Continuous GF + FF glazing: drawing-room drum (GF-029/030/034 + FF-026/027) and west curved bay (GF-032 + FF-028) | 0" (GF) | FF ceiling | architect's mark-up 06-12-26: double-height areas, no beam, full glazing. One glass wall from GF floor to the FF ceiling: no header, slab edge, head or sill rail at FF level. The FF slab stops 3" behind the glass (`continuous_glazing_openings`, `glass_slab_setback`) |
| Main entrance door into the entrance foyer (GF-006, 8'-0" wide) | 0" | 18'-0" | architect 06-12-26: main door lintel raised to 18'-0" (`doors.head_main_entrance`, `main_entrance_openings`) |
| Glazed door into the double-height drawing room (GF-020) | 0" | underside of FF slab | architect 06-12-26 ("remove these grills"): one frameless glass pane, floor to slab. No jambs, head, transom bar or header (`frameless_openings`) |

- **Kitchen or toilet window:** decided by the room the window mainly opens onto (largest overlap within 14"). Voids, terraces and landscape don't count.
- **External vs internal:** a window is external if it touches the outside or the open-to-sky courtyard.
- **Sliding doors:** glass within about 2' of a `sliding` label.
- **Headers and sills:** a solid wall piece above the head and below the sill of every opening, so walls stay closed solids.
- **Frames and glass:** 2" frames (jambs, head, bottom rail on windows only) and 3/8" glass, centred in the wall. Door leaves are not modelled; doors are framed openings.
- **Counts:** every opening is listed in `checks/openings_<F>.csv` with ID, type, width, sill, head and rooms.

## 4. Slabs, voids and roof

- **GF slab:** the building outline (walls, openings and enclosed rooms, closed by 18").
- **FF slab:** GF outline ∪ FF outline, minus the FF voids (drawing-room cutout, lobby cutout, main-stair well, open-to-sky courtyard), the lift and the spiral-stair well.
- **SF slab:** FF outline ∪ SF outline, minus the SF voids (main-stair well, courtyard), the lift and the spiral-stair well. The SF terraces are therefore the roof of the FF.
- **Roof slab:** SF outline minus the courtyard and lift, plus a 3'-6" landing at the top of the SF → roof stair.
- **Voids:** found by flood-filling from each `CUTOUT` / `OPEN TO SKY` label inside the drawn walls, glass and edge lines. The courtyard stays open to the sky through all levels.
- **Cutouts have no slab (06-12-26 review):** every `CUTOUT` / `OPEN TO SKY` region on the FF and SF sheets is a void through the full slab, with no floor finish. Checked by overlaying the slabs on each PDF:
  - FF: drawing-room drum, the west cutout between the study and the drum (now including the wedge over the GF puja room), the stair cutout, and the open-to-sky courtyard.
  - SF: the stair cutout and the courtyard.
- **Gaps that are not openings (config `not_openings`):** FF-016, the 9" gap between the wall stub and the drum inside the west cutout. It was read as a doorway, which built a header across the void and stopped the void fill (slab was left over the puja room).
- **Duplicate glass lines (config `duplicate_openings`):** FF-043 / FF-045 are the outer lines of one FF glass screen, FF-044, between the drum and the west cutout. FF-044 is modelled once, full height (`full_height_openings`), on top of the GF drawing-room / puja wall.
- **Parapets:** 4½" × 3'-3" on every slab edge that is open to the outside (FF and SF terraces, roof).

## 5. Stairs

| Stair | Rise | Risers | Treads | Notes |
|---|---|---|---|---|
| Main curved, GF → FF | 20'-0" | 34 @ 7.06" | 33 @ 10.0" on the walkline | **Conflict:** the drawn sweep (165°) can't give 10" treads for a 20' rise. The sweep is extended to 180° and starts at the drawn first riser. Headroom under the FF slab at the extended top end has not been checked. |
| Main curved, FF → SF | 15'-0" | 26 @ 6.92" | 25 @ 12.1" | Fits the drawn 165°. |
| Rear spiral, GF → FF → SF | 20'-0" + 15'-0" | 34 + 26 | 30° per tread, 10.1" on the walkline | Centre and radius fitted from the drawing; 8"-diameter central column. |
| SF → roof, straight | 15'-0" | 24 @ 7.5" | 23 @ 12.5" | Positions taken from the 23 drawn tread lines. Built as one RCC flight: steps on a 6" inclined waist slab (config `stairs.waist_slab`), bearing on the SF slab at the foot and under the roof landing with a 6" nib at the head. |

- Riser count = floor-to-floor ÷ target riser 7", rounded, and never over 7½" (config `stairs`).
- The main stair is built once from the FF sheet geometry (centre, R 7'-0" / R 10'-6"). Its centre is drawn up to 0.4" apart between sheets; the spiral's up to 0.9".
- Stair railings are not modelled.

## 6. Lift

- **Shaft:** 7'-0" × 7'-0" clear, using the drawn lift walls on each floor. The shaft is cut through every slab.
- **Overrun:** 5'-0" above the roof (9" walls and a 6" cap). The pit is a nominal 1" plate, because no pit depth is drawn.

## 7. Site (GF sheet)

- **Boundary wall:** 9" thick, 6'-0" high, outer face on the plot line. On the east side it stops where the building sits on the boundary, as drawn.
- **Gates:**
  - sliding gate 13'-6" wide (X 1'-5" to 14'-11")
  - wicket gate 4'-6" wide
  - both modelled as 2" leaves the height of the wall
- **Guard room:**
  - walls traced from the drawing, 9'-0" high, 6" roof slab
  - street-side opening modelled as a window (sill 3'-0", head 7'-0")
- **Ground:** flat at 0'-0", split into:
  - landscape (green hatch)
  - water body (teal hatch): recessed 1'-0", 4½" kerb, water surface 3" below ground
  - hardscape / driveway (everything else)
  - revolving car platform: a flush 15'-8" disc
- **Not modelled:** trees and planting (brief), stepping-stone pavers, the rear `UP` steps (no level given) and a ramp. The site and GF are both at 0'-0", so no ramp is needed. Confirm whether there is a plinth.

## 8. Known limitations and drawing conflicts

1. **Wavy balcony / terrace edges:** the FF balcony and SF landscape-terrace edges are drawn as open curves, not closed outlines. They aren't modelled beyond the slab outline described above.
2. **Rooms not closed by walls are merged:**
   - P.D.R. + entrance foyer on GF
   - kitchen + utility + washing on GF
   - the open-plan lobby

   Their names in the model join the labels found inside them. Rectangular walled rooms agree with their labels within ½" (`checks/room_audit_<F>.csv`).
3. **Labels vs drawing:**
   - The walk-in wardrobe and drawing-room labels differ from the drawn walls by about 2–4".
   - Some wet-room labels are about 2–3" larger than the walls drawn.

   The model follows the drawn walls.
4. **Layer names:** the PDF layers are not reliable (for example, the boundary wall sits on `A-STAIR`). Walls are found from the 45° wall hatch, not from layer names.
5. **Not modelled:** railings at voids, stairs and the roof-stair sides; furniture and fixtures (brief).
6. **Roof access:** there is no roof plan. The roof-access stair is modelled as an open stair arriving at a roof landing. A stair cover (mumty) would need your design input.
