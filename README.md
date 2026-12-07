# HandrailTools (pyRevit extension)

Design your own handrails and stair railings, then build them in Revit.
You draw the top rail, infill and bottom rail profiles, shape the plates and
rosettes, click the bolts in, and pick a finish for every part. Revit then
builds the railing on a stair, along a Revit railing or along model lines,
with quantities and spec sheets for the fabricator.

Same base as CladdingTools: DirectShape Generic Models, shared parameters
with fixed GUIDs, data stored in the model so a railing can be edited later.

`preview.html` is a standalone browser mock-up of the designer (it works on a
phone too). Revit doesn't use it.

## Install
Put the folder in pyRevit's extensions folder, named with the `.extension`
suffix:

```
%APPDATA%\pyRevit\Extensions\HandrailTools.extension\
```
(or clone it there from Git). Reload pyRevit. A **HandrailTools** tab appears.
Keep it on a shared path (S:) if the design library should be shared.

## Buttons
- **How It Works**: the six-step guide. It also opens with the designer
  until you tick "Don't show this when the designer opens".
- **Design**: the designer on its own. Save designs to the library;
  **Place in Revit** carries on into Place Railing with that design.
- **Place Railing**: select a stair, a Revit railing or model lines (or pick
  after clicking), then the designer opens. **Build railing** builds it.
  - *Stair*: choose both sides, left or right (walking up). HandrailTools lets
    Revit put a temporary railing on the stair, reads the 3D path of its top
    rail and deletes it again, so landings and turns follow the stair. The
    project needs at least one railing type with a top rail (any will do).
  - *Revit railing*: follows its top rail. Choose to hide it in the view,
    delete it or keep it.
  - *Model lines*: say whether they are the nosing line (rail height is
    added) or the top of the rail, and which side the stair is on.
- **Edit Path**: select a piece, click: the railing's path appears as model
  lines (top of the rail, as placed). Drag their ends to change where the
  rail starts and ends, trim or split them, delete pieces, or draw new lines
  joined to them. Click **Edit Path** again (with a piece, a path line, or the
  path lines plus your new lines selected) to rebuild along them. Shift+Click
  throws the lines away.
- **Edit Railing**: select any piece, click: the designer opens with that
  railing's design. Change anything, **Update railing** rebuilds it on the
  same path. Several railings selected: all get the new design.
- **Flip Side**: plates and wall brackets on the wrong side? Select a piece,
  click.
- **Select Railing**: select one piece, click: every piece of that railing is
  selected.
- **Railing Schedule**: creates (or opens) a schedule of all pieces: mark,
  part, section, finish, length, count, bolts and weight, with totals.
  Shift+Click: one row per piece.
- **Export Specs**: one file per design, opened in your browser (print to
  PDF, A3 landscape). Sheet 1: elevation of a typical flight with labels,
  design concept, finishes. Sheet 2: dimensioned sections of every profile
  with area and kg/m, the post plate with chain dimensions to every bolt, the
  fixing in section, the wall bracket, the rosette, the bolt head. Sheet 3:
  parts list from the model with quantities, lengths and weights. With pieces
  selected: just those railings; otherwise every railing in the model. Files
  go to `Documents\HandrailTools Specs\<project>\`.

## The designer
Left: saved designs, then the parts. Centre: the drawing grid and an
elevation of a typical flight that updates as you go. Right: settings,
finish swatches and the section's area and weight.

| Part | What you draw | Settings |
|---|---|---|
| 01 Top rail | Rail profile | Height (nosing to top of rail), material, finish |
| 02 Infill | Baluster / bar profile | Balusters, horizontal bars or none, max clear gap, number of bars, gap above nosing |
| 03 Bottom rail | Profile | On/off, height to its centre |
| 04 Posts & plates | Plate outline + bolts, post profile | Max spacing; at corners: set back (mm), on the corner or none; on flights: centred on a tread or even spacing; side plate on the stringer or base plate on the tread; drop below the slab and, separately, below the nosing on flights; plate thickness |
| 05 Wall brackets | Rosette outline + bolts | Max spacing, wall face to rail centre, rail underside to arm, arm Ø, rosette thickness |
| 06 Bolts | Head shape | Hex, dome, countersunk, star, flower, square, or draw your own; thread size |
| 07 Ends & bends | | Return to wall, bend down or straight; horizontal extension; corners bent (with radius) or mitred (welded, sharp) |
| 08 Position | | Move out from the stair edge (− = in), raise or lower the whole railing, "side posts clear the stair edge", extend (+) or trim (−) the start and the end |

Drawing: start from a preset or **Draw custom**. Click adds a point (it goes
into the nearest edge), drag moves it, right-click deletes it. Clicking a
round or rectangular preset turns it into a drawn shape. Exact sizes go in the
boxes above the grid (Ø, W, H, corner R, tube wall). **Snap** sets the grid
step for clicks. On plates switch to **Place bolts**: click inside the plate
to add a bolt, drag to move, right-click to remove.

Profile axes: x = across the rail, positive away from the stair; y = up.
Plate axes: x = along the rail, y = up (base plates: y = away from the stair).

Tube wall is used for weights only; the model is solid so it sweeps reliably.

## Posts at corners and on flights
Corners are turns in plan and changes of slope (flight to landing). By
default no post stands on a corner: one is set back 150 mm on each side, so
the plates land on the slab or stair face instead of floating past a slab
corner. On flights, posts move to the middle of the nearest tread (read from
the stair's runs), so side plates land on solid stair rather than a step
corner; flights get their own drop below the nosing. Snapping can make one
space up to half a tread longer than the max spacing. Railings placed on
model lines have no treads, so they keep even spacing.

## Position next to the stair
Revit's path for a stair runs along the tread edge. With **Side posts clear
the stair edge** on (default), side-fixed railings are moved out by the plate
thickness plus half the post, so the plate sits on the edge of the stair or
slab instead of inside it. **Move out** and **Raise** come on top of that.
The Position part shows a section at the rail and at the fixing.
To adjust a placed railing: select a piece > **Edit Railing** > 08 Position >
**Update railing**.

Placing on a stair now uses a temporary copy of a railing type set to the
design height, so the height doesn't depend on the railing types in the
project. Short jogs Revit adds at landings (goosenecks, small steps) are
straightened so the rail meets the landing in one clean corner.

## What gets built
One Generic Model (DirectShape) per piece: top rail, bottom rail, each infill
bar, each baluster, each post, each post plate (with its bolt heads), each
wall bracket (arm, rosette and bolt heads). Rails are swept along the path
with every corner bent to the bend radius, so they are one continuous piece.

Each piece gets a type `Handrail - <part> - <section> - <finish>` and a
material `HR - <material> - <finish>` with the finish colour (shaded views).
For renders, give those materials an appearance once; they are reused.

Parameters (Generic Models, created the first time, fixed GUIDs):

| Parameter | |
|---|---|
| HR_Railing | Railing id, shared by every piece of one railing |
| HR_Design | Design name |
| HR_Part | Top rail, Bottom rail, Infill bar, Baluster, Post, Post plate, Wall bracket |
| HR_Section | e.g. Ø42×2.5, 100×160 R8 t8 |
| HR_Finish / HR_Material | Finish name / the HR material |
| HR_Length | Cut length (centreline, bends included) |
| HR_Bolts / HR_BoltType | Bolts on the piece, e.g. 4 / M8 hex |
| HR_Weight | kg |
| HR_Mark | TR01, BA01, PO01, PP01, WB01...: identical pieces share a mark across the project |

The railing's design and path are stored in the model, so Edit Railing and
Flip Side rebuild it exactly. Changing values in Properties does not rebuild
(unlike CladdingTools' live CT_ edits); use Edit Railing.

## Library
Designs are JSON files in `library/designs/`. Five come with it: Patina
tube, Wall handrail patina, Oak on white, Galvanized balcony, Orange star.
**Save design** in the designer writes there. A design looks like:

```json
{"name": "Patina tube", "height": 900,
 "top": {"profile": {"type": "circle", "d": 42, "wall": 2.5}, "material": "steel",
         "finish": "RAL 6000 Patina green"},
 "infill": {"type": "balusters", "profile": {"type": "circle", "d": 12}, "max_gap": 100, ...},
 "posts": {"on": true, "mount": "side", "plate": {"type": "rect", "w": 100, "h": 160, "r": 8},
           "bolts": [[-34, -55], [34, -55], [-34, 55], [34, 55]], ...},
 "bolts": {"head": "hex", "size": 8, ...},
 "ends": {"type": "wall_return", "extension": 300, "radius": 100}}
```
Shapes: `circle` (d), `rect` (w, h, r), `pill` (w, h), `oval` (w, h),
`poly` (points, r = corner radius). Finishes and materials are listed in
`lib/handrail/design.py`.

## Not tested in Revit yet
This first version was written and checked outside Revit: the geometry,
layout, quantities and spec sheets run in tests, and the Revit build was run
against a stand-in for the Revit API that checks that curve loops close and
profiles are square to their path. Things to check on the first real run:
- **Stairs**: the height of the path read from the temporary railing's top
  rail (taken as the top of the rail). If it is off, correct it with
  Position > Raise.
- **Side detection** (where plates and brackets go) uses the stair's centre;
  Flip Side fixes any that come out wrong.
- Revit railing types with their own extensions: set the design's extension
  to 0 to avoid doubling them.
- Written for Revit 2024 and later on pyRevit's IronPython engine.

## Known limits
- Posts on a side fixing go `drop` mm below the nosing line; base plates sit
  on the nosing line minus `top_offset` (the real tread is lower between
  nosings).
- Balusters are vertical extrusions; on a winder they follow the path in plan.
- No glass infill, cable infill or mesh panels yet.
- Bolt shanks and anchors aren't modelled (they're listed in the parts list).
- Pieces are DirectShapes: no grips. Change them with Edit Railing.

## Development
Pure-Python modules (`shapes`, `design`, `path`, `spec`) run in CPython for
testing. `tools/make_welcome.py` regenerates the how-it-works drawing
(XAML + SVG), `tools/make_preview.py` rebuilds `preview.html` from the library.
