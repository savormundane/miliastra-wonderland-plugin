# Roads and Terrain

Use this workflow when a road, track, trail, or terrain crossing affects navigation or the main view. For a standalone path piece, use the local fit and joint checks. For a playable map, trace the complete route network before furnishing it.

## Block out the route and landforms together

1. Mark spawn, destinations, and the main landforms in plan view. Locate ridges, slope toes, valley floor, waterline, and existing structure levels where they affect the route. Draw the main line, branches, and their actual connections, including the return path or reset location where relevant.
2. Choose how each important stretch deals with the landform. Run along a contour for a gentle traverse, fold onto switchback landings to gain elevation, cut into a hillside with a supported shoulder, or bridge a gap between stable landings. Give a waterfront distinct space for through movement and stopping when both are part of the brief.
3. Mark finished elevations at grade changes, landings, crossings, and merges. Walk the blockout in the intended camera before adding decoration. Record where the player first sees each fork, route exit, or destination. For a multilevel or fixed-camera map, draw the route by layer and check the overlapping projection at the actual camera angle.

Use the [reference-driven workflow](./scene-craftsmanship.md#reference-driven-layouts) for builds based on visual references. In the reference comparison, trace the visible road edges, centerline, junctions, and grade breaks. Seek ground-level or side views to distinguish terrain changes from perspective.

## Paving and joining roads in prefab-based scenes

**Apply this rule throughout the road network.** When the map is built from the asset library, use native library parts for main and secondary roads, paths through plazas, steps, bridge decks and landings, thresholds, curbs, and all supports and collision surfaces beneath the paving. Even when primitives are allowed to complete building shapes, do not use voxels or primitives for roads. If a size is missing, check other library parts and adjust the alignment, segmentation, orientation, or scale. If no solution works, describe the gap. Never substitute blocks silently. Roads may still use primitives when a primitive scene uses the library only for vegetation. If the user explicitly permits mixing, stay within the specified scope.

1. **Follow the reference alignment.** On a map oriented to match the reference, mark main streets, side alleys, changes in width, and building setbacks. Use street views from matching angles to verify steps, elevation changes, paving, and intersections. Record inferences where evidence is missing. Connect doors, bridge landings, stair approaches, and platforms before adding joints, drainage, edging stones, or local wear.
2. **Keep gentle grades continuous.** Prefer native ramps for shallow slopes. Fit the grade to the endpoints and measured upper surface. Tilt suitable native paving slabs if needed. Never simulate a gentle slope with closely spaced horizontal pieces. Keep stairs where the reference clearly shows them. Inspect longitudinal profiles at the foot and crest along the centerline and both edges.
3. **Close corners with triangular pieces.** Trim back straight paving, curbs, and channels according to the inside intersection and outside tangent. Join road sections with triangular slabs from the library. Fan them out in segments on wide bends. Fit each branch of a junction separately to avoid protruding square corners, crossing curbs, buried triangles, or unsupported outer edges.
4. **Match color at both ends.** Sample the effective base color of adjacent paving in several places at both the entrance and exit of the bend. Account for texture and existing color blends. Avoid shadows, curbs, and decorations. Use export-supported colors and materials for a gradual transition across pieces, maintaining stone grain direction, joint scale, and curb values. Fix geometry before color. Compare actual overhead, oblique, and street-level renders under identical lighting. Preserve regional differences and deliberate material boundaries.
5. **Check the finished result.** Cross-check asset IDs against road function and actual footing. When exporting GIA, include hidden roadbeds and collision layers in the readback. Check passage, clearance, seams, clipping, and coplanar faces separately for the display mesh and collision-enabled geometry. Follow both edges of bends, slope toes, banks, and bridge approaches to verify continuous support in the actual meshes. Inspect low side views, rear views, and cross-sections for gaps under the edges. Exclude preview water surfaces. Centerline samples alone cannot establish ground contact.

## Fit the road surface and its supports

- **Measure the finished travel surface.** Distinguish its top elevation from the prefab pivot and the bottom Z passed to `b.fit(...)`. `b.spline_line(...)` changes position along XYZ and rotates in yaw. A rising spline can produce stepped horizontal pieces. For a continuous incline, fit native ramps or turn measured pieces to follow the intended grade. Use native triangular paving at bends in prefab-based scenes. Inspect the transformed mesh at both ends and along both edges.
- **Section the critical joints.** Inspect a longitudinal profile through slope toes, crests, and bridge approaches for gaps, abrupt height steps, and grade changes. At the narrowest bend, steep sections, and merges, take a cross-section perpendicular to travel. Measure the supported top width and the usable width between finished rails, rocks, walls, and planting. Check cross-slope, shoulder bearing, retaining geometry, and water level where applicable. For a bridge, inspect the deck meeting each landing, the approach opening, and how the span meets its supports.
- **Check the traffic the map is built for.** Set width, slope, turning space, and sight distance for the intended camera and character or vehicle. Inspect a representative fitted section before copying its construction across the map. Remeasure the dressed route and check local collision settings. The player reviews traversal and collisions in the game.

## Railing joints

1. Trace a continuous line along the outside edge. Mark deliberate gaps such as stair and boarding access. Use shared connection points at bridge ends, bank platforms, corners, and stair tops. Where sections can share a post, place just one post and one post light. Test two sloped sections and one level section, including an end post, before extending the line.
2. In side view, measure the horizontal run and rise between the endpoints of the same top edge of the handrail. For a straight sloping rail transformed only by yaw and scale, multiply the original endpoint rise by the vertical scale and the original horizontal run by the lengthwise scale. The resulting rise divided by run should match the target grade. Where sections overlap, compare both top edges at the same cross-section through the joint. Overall bounding-box height includes the railing body and cannot measure rise. For parts with bends, measure the transformed connection points directly.
3. Inspect every joint along each run. At butt joints, check for steps in the top edge, lateral offsets, and gaps. At posts, check that rails on both sides enter the same post. The handrail can still be discontinuous when the bottom beams overlap or both touch the road. During batch generation, keep adjacent part IDs and planned openings to locate missing sections. Look along the full top edge in a close grazing view. Walk back through bridge and stair approaches and verify clear passage width.

## Dress the route by ground type and decision point

- Place native rocks and vegetation in groups that follow water edges, exposed rock, terraces, or forest edges. Match rock layers and slope direction across the road cut. Seat bridgeheads, retaining walls, and rail ends into the landforms visible from the path.
- Use clear silhouettes, material changes, or a small lighting accent at bends, branch entrances, and destinations. Give quieter stretches room to establish the route edge. At the approach to a fork, check that dressing leaves both relevant openings readable. Compare neutral lighting and the intended look when contrast affects navigation.
- At a scenic stop, use the [scenic composition guide](./scenic-composition.md) to fit framing, the standing or seating area, and the view toward the subject.

## Replay the route at the play camera

| Map use | What to inspect |
|---|---|
| Exploration or scenic walk | Approach and return views, landmarks across the terrain, and space to stop outside the travel band. |
| Racing | A full lap at intended speed, crest and bend visibility, checkpoint order, and a usable merge from each shortcut. |
| Parkour | Check the [district below the route](./building-art-direction.md#open-spaces-and-planting-on-the-block) from player height. When gameplay pieces are in scope, also check takeoff, landing and reset views. |
| Tower defense | Enemy path and player access, visible lane edges at turns, and high ground that preserves the view of the contested route. |

Save the whole-route overview and close views of the relevant joints. Compare the same approach before and after each layout or dressing fix. Use the [player-route review](./geometry-and-visual-qa.md#follow-the-players-route) for recording what is visible at each stop.

**Default asset library example.** Start with the [stone slab corner](../examples/native-corner/build.py). The Yuanxing test joins two Square Stone Platform 2 pieces (20001307) with a Stone Triangular Wall 2 (20001331) laid flat by rotating it −90° about the game Z axis. All three retain their original scale and share a top elevation of 0.4 m. The two perpendicular edges are 5 m long. Sample 1 cm inside and outside both edges for a total of 196 points. Also check the inside and outside directions at the hypotenuse. Cutting the corner reduces usable width. Verify player clearance and in-game collision separately for the route. Run the script from the skill directory using a separate working directory.

~~~powershell
& $blender --factory-startup -b --disable-autoexec --python-exit-code 1 -P examples/native-corner/build.py -- work/native-corner
~~~

**When the examples apply.** The [bend](./road-bend-example.md) demonstrates clear-width measurement. The [creek valley loop](./valley-loop-example.md) demonstrates grade and bank connection measurements. Use their paving techniques only when the user explicitly allows the corresponding exception. The bend overlaps rectangular slabs. The loop uses primitives for the road surface and supports. For standard library builds, reuse only the measurement methods. Start by measuring Stone Ramp `20001028` and `20001029`. Then try laying Stone Triangular Wall `20001330` and `20001331` flat as triangular inserts. Verify orientation, triangular faces, joints, material, and actual collision before committing. Names and bounding boxes alone cannot establish suitability.

## Layout precedents

- The waterfront tour of *The Shimmering Bund* shows a street bounded by the building frontage and a waterfront tree line. A separate bank-side path is visible at 00:18. Use the two levels to evaluate street movement and time spent near the water. [Miliastra tour](https://www.bilibili.com/video/BV1ScsP6xEoq/?t=18)
- The Sunveil Forest blockout reserves a flatter footway within the raised land on either side. Establish the roadbed and banks before committing to the location of each rock or tree. [Environment artist breakdown](https://80.lv/articles/designing-tranquil-forest-environment-inspired-by-the-last-of-us)
- In Nordic Solitude, the hillside, cliffs, fences, and roofs lead the eye down a bending street towards the water. Check that scenery reinforces the route when viewed from its approach. [Environment artist breakdown](https://80.lv/articles/building-a-game-ready-nordic-village-scene-with-day-night-lighting-setups)
- The Speedway Race prototype adds an optional jump shortcut to a figure-eight and uses checkpoints and a visible waterfall to organize progression. Map both exit trajectories and check rejoining from the driver's view. [Epic level design notes](https://dev.epicgames.com/documentation/fortnite/speedway-race-with-verse-persistence-template)
