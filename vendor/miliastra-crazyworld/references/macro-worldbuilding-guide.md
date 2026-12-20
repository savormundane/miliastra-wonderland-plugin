# Macro Worldbuilding & Composition Guide

Use the three passes at the end of this guide for multi-building scenes. The worked example below is a terraced harbor with a mountain backdrop and a prominent landmark. Apply its numerical targets, coastal features and palette only where they match the brief or reference. For a plains village, lay out paths, fields, buildings and the open horizon.

## Worked example: terraced harbor

## Why Drafts Look Like "Plastic Clone Grids"

For this harbor brief, inspect these five issues in overview and eye-level views:

1. **Rectangular World Slab + Rectangular Sea Plane**: Placing a giant flat grey rectangle next to a giant flat teal rectangle breaks immersion at the horizon and leaves a barren shoreline seam.
2. **Clone-Army Building Loops**: Writing `for row in rows: for col in cols: place_identical_box(...)` produces 30–50 indistinguishable houses facing the same angle.
3. **Flat Skyline (`skyline_ratio < 1.8`)**: Every roof sits at nearly the same elevation, with no hero pagoda, palace hall, clocktower, or gate commanding the composition.
4. **Cardboard Backdrop**: Dropping 4–5 isolated rock lumps behind the town with empty gaps between them reads like stage flats instead of a mountain range.
5. **Evenly Diluted Detail Budget**: Spreading a 300-entity cap thin across 40 empty blocks leaves zero life on streets, piers, roofs, and courtyards.

---

## Terraced harbor example — layout and budget

The following four-part blueprint describes the harbor example:

1. **Shoreline / Terrain Footprint Curve**: Define a curve—never a naked axis-aligned box.
   - Example (C-shaped harbor): seawall traces `x(t) = t`, `y(t) = 6.0 * math.sin(t * 0.08)` with a projecting wharf peninsula and recessed cove bay.
2. **At Least 2–3 Distinct Ground Elevation Tiers (`>= 1.5 m` separation)**:
   - `Tier 0` (`Z = 0.0 – 0.4 m`): Water surface + staggered timber piers + moored boats.
   - `Tier 1` (`Z = 0.8 – 2.2 m`): Waterfront quay promenade, arched entrance Paifang, busy market stalls.
   - `Tier 2` (`Z = 4.2 – 7.5 m`): Terraced upper street, teahouse deck, or stone stairway landing.
   - Connect every tier transition with walkable stone steps (`riser <= 0.35 m`, tread `>= 0.35 m`) or gentle ramps (`<= 25°`).
3. **Hero Sightline, `vista_spawn` & 3-Layer Depth**:
   - Place **1 Hero Landmark** rising **`>= 1.8x–2.5x` above median building eaves** along the primary visual axis (e.g., Harbor Paifang → Main Stepped Avenue → Multi-Tier Teahouse / Temple Roof).
   - Register `b.add_vista("spawn", ...)` at the player's actual entry/spawn viewpoint (plus hero vistas like `hero_avenue`) and verify **foreground–midground–background framing**: foreground framing (archway, eaves, or tree branch), midground leading route, and background landmark silhouette (`≥ 1.4×` surrounding roofs) rather than facing a blank wall or flat roof sea.
4. **80/20 Entity Budget Plan**:
   - Allocate **50–60%** of budget to Hero Landmark + 2 Secondary Hero Pockets (harbor gate plaza + stepped market junction).
   - Allocate **20–25%** to mid-ground diverse houses (background massing only needs eaves, walls, windows, chimneys—skip interior furniture).
   - Allocate **15–20%** to continuous overlapping mountain/cliff backdrop, framing trees, boats, awnings, and warm lanterns.

---

## Harbor example — varying building types

**BAD (Produces Clone-Army Grid)**:
```python
# DO NOT DO THIS: 24 identical orthogonal boxes on a uniform grid
for r in range(3):
    for c in range(8):
        build_house(b, x=c * 8.0, y=r * 10.0, w=6.0, d=5.0, h=4.0, yaw=0.0)
```

**Example of matching buildings to street frontage**
Here the bend, courtyard and shore suggest different footprints, entries and roof forms.

```python
ARCHETYPES = {
    "narrow_shop":    {"w": 4.4, "d": 6.2, "h": 4.2, "floors": 2, "wing": None,    "awning": True,  "roof_tiers": 1},
    "courtyard_hall": {"w": 8.6, "d": 6.4, "h": 5.4, "floors": 2, "wing": "side",  "awning": False, "roof_tiers": 2},
    "stilt_teahouse": {"w": 6.8, "d": 6.8, "h": 7.6, "floors": 3, "wing": "deck",  "awning": True,  "roof_tiers": 2},
    "corner_inn":     {"w": 6.0, "d": 5.2, "h": 6.2, "floors": 2, "wing": "porch", "awning": True,  "roof_tiers": 2},
    "storage_shed":   {"w": 3.8, "d": 4.2, "h": 2.9, "floors": 1, "wing": None,    "awning": False, "roof_tiers": 1},
}

# Fit the frontage to the street tangent and the entrance to the approach.
street_slots = [
    (-24.0, 2.0,  -8.0, "narrow_shop"),
    (-17.5, 3.4,  -4.0, "corner_inn"),
    (-9.0,  4.1,   2.0, "courtyard_hall"),
    (1.5,   3.6,  11.0, "stilt_teahouse"),
    (11.0,  1.8,   6.0, "narrow_shop"),
    (17.5,  0.4,  -9.0, "storage_shed"),
]
```

**Rules for Building Silhouettes**:
- Where a long flat wall loses scale, try a recessed opening, pilaster, awning or projecting eave. Keep deliberate unbroken surfaces, especially behind focal objects.
- Align buildings to the route or terrain. Preserve regular angles along planned streets. Check corners and stairs after rotating.
- Where a boxy silhouette hides the building's use, try a porch, side wing, stair landing or balcony.

---

## Reduce Asset Repetition

### District identity and building layers

In the blockout, give each major district a one-sentence description of who arrives, what they do and which spaces must stay open. Check ridges, roofs and open ground at a distance, setbacks, galleries and junctions at midrange, and entrances and signs of use up close. Tie districts together with related paving, beams, columns and eaves. Let adjacent districts share some features along their boundary. For reference matches, infer from function only where the original leaves gaps.

- **Start at the base and ground floor.** Step plinths with the slope. Choose a recessed entry, side access, corner opening or raised floor according to the approach. A waterfront warehouse might open directly onto a loading pier. A corner teahouse could tuck its seating under the eaves. Map delivery paths, seating clearance and a continuous walkway. Keep entrance patterns that help with navigation.
- **Develop upper floors and roofs.** Check supports below and nearby silhouettes. Choose setbacks, balconies, wings or exterior stairs before setting ridge direction and eave height. Reuse upper-floor construction where appropriate while adapting ground floors to individual lots. Compare neighbors side by side for vertical support, entrance clearance and roof conflicts. A new entrance light or an extra floor alone does not distinguish a building.
- **Allocate detail along the route.** Prioritize entrances, corners and stopping points that players can see as they approach. Leave clear areas in plazas and paths. Group distant roofs and woodland. Under a fixed cap, reclaim parts from details too small to see while preserving supports and navigation cues.

### Buildings: the strictest budget
- **Shortlist before placing.** Search by use and shape with `search_prefabs.py`. A varied town might use 4–6 archetypes, a small cluster 2–3. In a planned row, vary the crossing or entrance rather than every bay. Measure unfamiliar or tight fits with `prefab_bounds.py`.
- **Default for whole buildings.** Try at most two uses of an ID, apart in the player's view. For planned terraces, barracks or deliberate repetitions, preserve the rhythm and record why it serves the brief. Judge built variants by their visible silhouette, entry and material areas.
- **When the catalog runs short, make variants instead of copies.** Give each reuse a different combination of:
  - an attached annex, side wing, porch, external stair or balcony;
  - a different roof, rooftop element (chimney, banner, water tank, lantern) or eave treatment;
  - a facade change: awning, signboard, shutters, vines or a ground-floor stall;
  - a different base: stepped plinth, raised platform or retaining wall that changes its elevation;
  - a different entrance location, recess, street-level opening pattern or connection to a neighboring courtyard.
  Moving, rotating, recoloring or rescaling the same building does not establish a new design.
- **Check sightlines.** Review neighboring facades and the skyline from the intended approaches. Correct unwanted copies at their source. Do not hide them behind foliage or relocate a landmark to disguise repetition.

### Assembled building review

**Start at blockout.** Record each building's ID, purpose, reference or prototype location, silhouette, roof and street entrance. Compare representative neighbors from the same street or view in neutral light with signs, lanterns and plants hidden. Beams, columns and tiles may repeat. If the row still looks cloned, change footprint, depth, wings, setbacks or eaves to reflect function and references. Then refine entrances, bays and external stairs. In original districts, use each whole-building design at most twice by default. Recheck close neighbors and buildings visible together. For a match, map buildings individually to the original and keep documented rows of houses or symmetrical gate towers.

**Use a unique building ID.** Name parts `buildingID·role`, for example `SouthStreet03·body`, `SouthStreet03·roof·east`, `SouthStreet03·entrance` and `SouthStreet03·window02`. Keep the same ID across floors. With `b.place_assembly(...)`, use `prefix="SouthStreet03·"` and name each part by role. Tag the body and roof, plus any doors, windows, wings, exterior stairs and balconies. A district name alone would merge multiple buildings. Check whole-building prefab IDs separately without splitting them into assemblies.

**Audit after fitting and before handoff.** Add `--request FILE` and `--expected-assemblies N` to the `audit_scene.py` command and include `composition`. Take N from the independent list of buildings assembled from parts at this stage. Reconcile `assembly_names`, `assembly_count` and `assemblies_with_openings` against that list. Compare open pavilions without doors or windows by overall form. Correct omitted, incomplete or merged labels. For read-only legacy projects, inspect uncovered buildings individually against the list and actual views, then document automated coverage.

**Review each group.** Read the IDs in `assembly_repetition_candidates`. One building can appear in both categories. A `shape` group contains at least two buildings with similar relative positions and sizes of main parts. The script combines occupancy by role on a local 10×10×10 grid and compares body and roof volumes and opening layouts. It can recognize walls split across pieces. Compare small reliefs, height differences and irregular forms from the same camera. An `opening_roof` group contains at least three buildings with similar low-level openings and upper roof patterns, including buildings of different heights. Both checks identify candidates. Inspect silhouettes, occlusion and reference intent visually. Even without flags, check nearby streets and overhead views for variants that only add floors or use different parts to make the same outline.

For each group, record the building IDs, matched views, reasoning and outcome. Identify actual differences for false positives and cite the reference location or design reason for deliberate repeats. Revise unsupported copies structurally, rerun the audit and revisit the same cameras. Missing coverage, truncated lists and unreviewed groups block acceptance.

### Props, foliage and rocks

Use arc_line over 0–360° or 360–0° for a full ring of evenly spaced instances. Partial arcs include both endpoints. Do not add a closing copy at the start of a full ring.
- Modular structure (fence runs, wall panels, stair treads, roof tiles, lantern strings) may repeat; that is how it is designed to read.
- Place and orient props around their service side, attachment points and approach. [Compare complete group layouts](./decoration-review.md#arrange-groups-and-run-three-checks) before bulk placement. [Locate repeated dressing](./dressing-repetition.md) within the same frame and along a route. Avoid cycling through numbered kits. Rotating a group preserves its recognizable left-right relationships.
- Connect rocks along strata and slope directions. Vary density according to [woodland and plantable surfaces](./planting.md#natural-woodland-and-urban-tree-pits). Keep random variation within the limits of orientation, support and scale.

### Repetition at a route decision

Repeat a module when its rhythm conveys structure or direction. Test the last interval where a player must make a choice. In a shrine approach, paired posts can mark the sides of a path; if the path turns, an opening in the side fence can signal the turn before the destination comes into view. In a guesthouse, repeated porch bays establish the scale of the facade. Set back the entrance and open the rail at its landing so a player approaching the porch can identify the door.

![Two eye-level drawings of the same guesthouse porch. In the left view a continuous rail crosses the door. The right view leaves the door bay open for entry.](../assets/route-review/porch-opening.svg)

The two drawings share the camera, door, posts and path. Compare where the rail meets the path in each. A change at one bay gives the repeated railing a clear endpoint. Use this principle for structural parts within a building; the whole-building prefab budget above remains a starting point. Review the result from the previous stop as well as directly in front of the opening. [Player-route review](./geometry-and-visual-qa.md#follow-the-players-route)

### Verify
- Run `audit_scene.py --checks composition`. Review `repeated_building_prefab` against the building prefab budget above. The report lists `building_prefab_variety` (distinct building prefabs ÷ building instances) and the flagged IDs in `repeated_building_prefabs`. Use `clone_army_grid` to locate repeated individual masses, such as podiums that may support different buildings.
- Inspect the overview and every vista for copies a viewer would notice. Fix visible duplicate buildings and unintended repetition. Preserve repeated modules that provide intentional rhythm. Compare the full silhouettes, entrances, and openings of kitbashed or primitive-built houses using the [assembled repetition review](./primitive-building-and-dressing.md#review-at-the-assembly-and-player-view-level).
- Record the counts of distinct building prefabs and variants in the working directory. Record the visible repetition you corrected and explain any flagged groups kept for a deliberate pattern.

---

## Coastline, Terraces & Continuous Mountain Backdrop Recipes

### 1. Curved Cove / Harbor Quay & Solid Water-Volume Shell (Instead of Flat Box Slab)
- Carve a **C-shaped cove** or **stepped embankment** using `6–12` rotated sandstone/stone retaining blocks (`overlap >= 1.0 m` at every joint so no seams leak).
- **Never use thin floating water sheets with hollow air underneath**: any elevated river, upper basin, or harbor water plane must sit on a solid opaque riverbed/cliff-face skirt extending cleanly down into the lower terrain or water level so low-angle and eye-level views never see light/void under the water edge. Waterfalls must connect continuously from the upper basin lip down into a grounded splash pool/mist bed.
- Vary wooden piers: project piers at `2–3` different lengths (`6 m`, `9 m`, `13 m`), add mooring bollards (`P_CYL`), rope planks, crates/barrels on the deck, and angle docked boats slightly (`±6°–18°` off pier axis).
- Water plane sits cleanly inside the seawall pocket (`Z = 0.0`), extending **past camera view limits** on the open-water side (or tucked behind distant misty rocky headlands) so no sharp "floating rug" square edge shows in hero views.

### 2. Continuous Overlapping Mountain / Cliff Backdrop (No Rectangular Box Backs)
**Never drop `4–5` isolated rock blocks along the back edge or extrude a flat straight grey box as a cliff wall.** Build a layered 3-ring geological ridge using official rock/cliff prefabs (`20001035`, `20001036`, `20002634`, `20003307`, etc.) rather than flat colored cubes:
1. **Ring 1 — Distant Towering Peaks** (`Z = 18–38 m`, cool desaturated slate/sandstone tints): overlap horizontally by `>= 30%`, staggered slightly deeper in `Y`.
2. **Ring 2 — Mid-Ground Foothills & Retaining Cliffs** (`Z = 6–16 m`): bridge every gap between Ring 1 peaks (`nearest_gap <= 2.5 m`) so silhouettes flow continuously left-to-right into curved side headlands.
3. **Ring 3 — Foreground Rock Outcrops & Slope Pines** (`Z = 1.5–6 m`): tilt slightly (`rx/ry/rz ±8°–18°`), embed trees/bamboo directly on stone ledges behind roofs.

### 3. Human-Scale Anchors & Street Life
Keep proportions grounded to a `1.65 m` character:
- Doors: `2.2–2.6 m` tall × `1.1–1.5 m` wide (double doors `2.0 m`).
- Alleyway / street width: `3.2–5.5 m` (`2–3` carts wide—never a barren `20 m` concrete desert).
- Market canopies / awnings: `Z_bottom = 2.2–2.6 m`, projecting `1.2–1.8 m` into streets.
- **Activity groups.** Group details that show a shared use, such as a moored boat, a cargo stack, and a cart at a dock. Reuse a recognizable kit across related areas and vary its arrangement with the activity, furniture, or support surface. Keep the group concentrated around the activity.
- **Open space.** Keep the main walking line, entrance landings, and the intended view of the landmark open. Let market stalls fill the edges where transactions happen and give quieter areas more room. Use the size of openings and the placement of props to distinguish one zone from the next.
- **Lighting Rhythm (`--lighting dusk|night`)**: Never line streets with uniformly spaced, identical-brightness lanterns. Concentrate warm pools at entrances, intersections, shopfronts, and landmarks while keeping back alleys and distant ridges cooler and darker to guide player wayfinding.

---

## Mandatory 3-Pass Progressive Gate (Multi-Building Scenes)

For a macro scene, verify the layout, fitted architecture and detail in three passes.

### Pass 1 — Layout and sightlines
- Block out the terrain, circulation and key buildings shown in the brief. Inspect the overview and eye-level approaches. For a reference match, including a named game location, register `b.add_vista("ref_match", ...)` and compare its framing and proportions to the original. Complete the [landmark layout check](scene-craftsmanship.md#landmark-layout-check) before Pass 2 for an existing site.
- In a stepped harbor, check quay and terrace connections. In a plains village, check level routes, spacing between dwellings and the open horizon. Carry forward the terrain features that fit the scene.

### Pass 2 — Architecture and fit
- Fit the selected prefabs and check pivots, junctions and traversable routes. Complete the [assembled building review](#assembled-building-review) before dressing. Apply the [repetition budget](#reduce-asset-repetition). Use each building prefab at most twice unless the brief or reference calls for uniform rows.
- Run `audit_scene.py --checks integrity,grounding,coplanar,composition`. Pass `--composition-goal landmark`, `--composition-goal terraces` or `--composition-goal ridge` for each intended feature. Review the measurements alongside the renders.

### Pass 3 — Detail and lighting
- Spend the dressing budget first on visible ground changes, boundaries, and main entrances. Fit the join at the wall foot or shoreline and review the underside of awnings, eaves, and overhead props from the player's approach.
- Compare the fitted and dressed scenes from the same key views. Confirm the first thing the player sees, the use each prop group communicates, how the areas join, and where the route and sightline stay open. Use `living_detail_ratio` to guide inspection and report the final entity count against the user's cap. [Decoration review](./decoration-review.md#review-each-key-view)
- Run final full check:
  - `audit_scene.py --checks integrity,grounding,coplanar,clipping,composition` (resolve unexpected grounding and review composition warnings against the brief).
  - Run `render_preview.py --lighting dusk` or the scene-appropriate mood. Cover the standard and named views in [small review batches](geometry-and-visual-qa.md#low-traffic-review), reusing observations for unchanged images. Run `export_webgl_preview.py`.
