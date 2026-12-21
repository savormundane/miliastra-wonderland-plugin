# Scene Dressing Review

Use this guide when dressing matters to the appearance or readability of a scene. Review the stops the player will actually use, such as the main approach, an important turn, a viewing spot, or the arrival. For a small edit, review the affected stops and the neighboring view.

## Review each key view

1. **Save the intended camera and decide what it should show.** Use `b.add_vista(...)` or the [saved camera file](./geometry-and-visual-qa.md#3-visual-verification-protocol). Start with an overview for overall grouping, then review the eye-level or fixed photo view. Keep the position, focal length, aim, and lighting consistent for the fitted and dressed comparison.
2. **Record one line for each consequential view.** Identify the primary subject or next destination and the opening, route, or negative space that should stay readable. If activity groups are present, note their purpose and how they meet the ground or building. Use the row to decide where detail would help.
3. **Test the crowded spots at the same camera.** Temporarily hide a competing group or reduce its height, brightness, or footprint. Compare the effect on the subject, opening, and route. Inspect the actual approach and return view before keeping a placement. Recheck the affected view after each significant change.

| Key view | First read | Activity and transition | Keep clear | Evidence or change |
|---|---|---|---|---|
| Market corner from the player route | Shop entrance and the next turn | Counter, sign and light grouped at the shop wall. Curb and paving show the direction. | Inside of the turn, walking strip, and entrance opening | Compare the same camera after moving a crate group outward. |

## Reuse activity groups and vary their setting

For furnished rooms, use the [interior examples](./interior-art-direction.md#examples-for-five-interiors) to choose a representative group before repeating it.

Choose a small set of pieces that makes an action readable. For a teahouse, a tray, pot and cups can identify service at a counter, communal seating at a long table, and quiet seating at a low table. Vary what supports the group, its spacing, and how players reach it. Let repeated structural parts or route lights establish rhythm between these smaller groups.

Check the actual support where feet, bottles, planters, lamps, or hanging ornaments make contact. A slatted shelf or planter rim can have the same outer bounds as a solid table. Place objects on supported areas of the evaluated surface. Inspect attachments and overhangs from the side or below where players can see them. Use the [measured prefab workflow](./prefab-cheatsheet.md#measure-prefab-bounds-and-silhouettes) where the contact is tight.

## Choose props by use and mounting position

In prefab-based scenes, look up different names for props that serve the same purpose and appear repeatedly along the player’s route. Compare the candidates’ actual silhouettes, dimensions, and attachment points side by side. For example, `python -B scripts/search_prefabs.py --role light --limit 80` searches for lighting. To combine matches for any of several terms, repeat `-q` using the local catalog’s terms for lanterns, hanging lights, streetlights, and hanging ornaments. Check the total hit count and the number displayed, then narrow by use if needed. Test one stretch from the street entrance to the shop door before deciding where to repeat a design and where to vary its shape.

- For common props or those seen up close, use `search_prefabs.py` to cross-check uses, component names, and related categories. Merge results with the same ID. For repeated comparisons, keep thumbnails in the working directory by local library version. Label each with its ID, [measured dimensions](./prefab-cheatsheet.md#measure-prefab-bounds-and-silhouettes), front view, support or attachment point, suitable areas, and companion pieces. Filter by silhouette and reference first, then test the fit on actual beams, columns, counters, or walls. If only the index is available, mark the shape as unverified.
- Use the same guide light along continuous road sections. Choose long or round lamps under shop eaves according to beam clearance. Support strings of lights at both ends across a street. Use multi-lamp fixtures at gatehouses and bridge approaches to mark entrances. Check upper rope attachments, post bases, the lowest point of each string, and sightlines around corners. Choose styles that suit the reference and setting. Preserve deliberate repetition.
- Choose goods by use as well, such as fish baskets for a fish market or jar racks for a tea shop. With a fixed budget, replace generic placeholders first. From the same player camera, check whether shape and placement convey the activity. Recoloring, brightening, or adding more asset IDs cannot establish an improvement on its own. Count lighting designs, instances, and supports separately so a lamppost base never counts as a new design.

## Arrange groups and run three checks

Test arrangements at a few prominent points along the player’s route. Place the main piece, accessories, and open space according to where people approach and where they pick up or put down items. Adapt the examples below to the reference.

| Activity | Arrangement | Keep clear |
|---|---|---|
| Unloading fish at the dock | Put fish baskets beside the boat, face a low table toward the street, and move empty baskets to the rear on one side. | Carrying route from boat to counter |
| Drinking tea under a covered walkway | Set the tea table back under the eaves, turn seats toward the view, and hang a lamp from the beam. | Access to seats and the sightline to the water |
| Corner cloth shop | Share a corner post between two open sides, place fabric rolls along the wall, and face the shop banner toward approaching customers. | View around the turn and shop entrance |
| Closing a stall | Fold the canopy and group crates and trunks against the wall. | Cleared counter and walkway |

When comparing groups, use the main piece as the origin. From the direction of approach, compare front and back, left and right, enclosure, and openings. Look for patterns such as a lamp on the left and a pot on the right at every stall, or the same potted flower under every type of canopy. With a limited selection, try different supports and openings with the same parts first. Omit accessories that serve no purpose. Use the [scene dressing repetition and view checks](./dressing-repetition.md) to locate possible issues, then judge them from the player camera.

1. **Remove decorations.** In a working copy, temporarily hide signs, hanging ornaments, and small props. Compare the main volumes, roofs, and entrances of neighboring buildings from the same camera. If the silhouettes are hard to distinguish, review the [building hierarchy](./macro-worldbuilding-guide.md#district-identity-and-building-layers).
2. **Test area recognition.** Restore the scene dressing and hide text. Before the intersection, while passing through, and looking back, check whether space, materials, and activity identify each destination. Keep the rhythm of continuous streetlights or symmetrical gatehouses when it helps navigation.
3. **Swap the scene dressing.** Imagine exchanging entire groups between two locations with different uses. If both arrangements still look completely natural, check whether counter orientation, pickup and delivery routes, or attachment points reflect the use of each site. Keep repetition required by the reference, standard amenities, or intentionally regular streets where appropriate. Record the reason.

Continue using the key-view records and restore temporarily hidden items. After changes, recheck support, passage, and sightlines from the original cameras.

## Finish visible transitions before adding small objects

Walk the intended route and look at paving ends, grade changes, wall toes, curbs, retaining faces, and the principal entrance. Place the structural pieces that close visible breaks and support the intended surface. Use planting or props where they explain the terrain or activity. Reserve fine trim and small accessories for the close views where their shape, depth, or material reads. In a budgeted scene, use the [placed-object count](./routes-and-capabilities.md#budget-and-export-mode) to compare the cost of visible fixes.

Keep the material character of focal surfaces where it supports the brief. Use tints, strong accents, and glow where they help the viewer find a subject or distinguish zones. Review good and weak materials in neutral light and the target look. Night preview lights, reflections, and animated effects need separate client evidence for an in-game appearance claim.

## Measuring palette coverage in a saved view

Choose the measurement that answers the question in the brief.

| Question | Evidence and denominator |
|---|---|
| Which colors were assigned? | Count distinct explicit RGB overrides in the request. Native materials may also contribute texture colors. This is an inventory. |
| How much of the entrance view is wood, plaster or fabric? | Group objects or faces by the agreed material family. Use a visible-surface ID mask, or sample the first visible surface along camera rays. Divide each group's samples by the stated image region. Include native instances and the objects that occlude them. A multi-material prefab may require face-level IDs. |
| What color areas does the finished image actually show? | Measure the final render after its view transform. For a named accent use representative swatches or a reviewed color mask. For an overall three-color summary, use a documented clustering method and report clusters by area with representative swatches. A shadow can split a material into two groups. Similar colors from different materials can merge. |

For comparisons, keep the camera, crop, resolution or sampling grid, exposure, color management and grouping method consistent. State whether the denominator includes windows, outdoor views and background. For glass or water, specify whether the measurement concerns the front surface, the material seen through it, or the finished pixel. Keep the same boundary in both versions. Object counts and box surface-area sums include hidden geometry and cannot establish on-screen coverage.

Use a numerical target when the brief supplies one. If it says “60% white walls”, establish whether that means wall area or the whole entrance image. If it also specifies a wood/plaster/fabric split, report those material families separately from any three-color pixel summary. When an exact measurement is unavailable, identify the visual estimate and its view.

## Check the intended reveal and the usable opening

- **Framing or gradual reveal.** Decide what each stop should show. An early stop may show a route cue, a later one the main body, and the destination the full outline. A portal or rail can overlap the outside of a subject at a chosen moment. Check the feature that lets the player recognize the subject when it is meant to appear.
- **Navigation and blocking.** Check the landing, door, junction, or return view from the actual player position. Keep the required opening and usable width clear. If a bell, flower group, or sign dominates the view, first compare its placement at that same stop. If the playable stop changes, record the new position and check the approach again. Camera-adjustment telemetry and numerical probes provide supporting evidence. Use the actual view for visual approval. [Player-route review](./geometry-and-visual-qa.md#follow-the-players-route)

Treat `living_detail_ratio` and related counts as inventory and triage signals. They can help choose which views to inspect. For visual acceptance, use the scene's brief and the saved views to check recognizable activity, coherent transitions, clear space, and intentional reveal.
