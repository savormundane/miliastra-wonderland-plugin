# Miliastra Wonderland prompts for building and detailing within an object budget

Combine **the general prompt, one scene type, any relevant modern style, and the refinement prompts you need**. For a hard limit, supply the actual number N and specify whether it caps the entire scene, the area being edited, or the net increase in objects. For a scene of the default size, state its extent and how it will be viewed. Include fixed camera views and reference images to help determine which details will be visible.

## General prompt

> In Miliastra Wonderland, [build the scene or edit only the specified area]. The main view is [along the player’s route, from a fixed photo spot, or from an oblique overhead angle]. The object limit is [N and what it covers, if applicable]. For local edits, first check the current count, the area open to changes, and the features to preserve.
>
> Allocate objects by area first. Multiply each module’s actual part count by the number of times it appears. Prioritize passage, terrain connections, and the main silhouette. Then refine entrances, corners, foreground elements, and stopping points visible from the specified cameras. Build the large forms, walls, and openings before adding sills, frames, canopies, and joints. Distinguish adjacent buildings through projections and setbacks, height and width, openings, and silhouette. Keep a consistent construction rhythm in window grids, curbs, column spacing, and railings.
>
> Group decorations by terrain or use, giving each group a clear location and support. For every key view, describe the focal point, how the ground or facade connects to its surroundings, and which paths and open spaces to keep clear. State the purpose of each group that suggests an activity. Preserve real thickness and ground contact in the foreground, useful repetition in the middle distance, and large shapes and color blocks in the background. Merge contiguous parts when they share an orientation and material. Recheck seams, openings, supports, and passage after merging.
>
> Compare the blockout or pre-edit view with the finished scene from the same player camera. In the last pass, spend the remaining budget on the most visible gaps, distracting repetition, broken edges, conspicuous seams, or blocked views. Record actual object counts by area and export verification results in the working directory. For advice based on screenshots alone, list visible issues, recommended changes, and estimates.
>
> When matching a specific subject, review the existing material first. Search sources the user permits only when key views or details are missing. Open the images and record the structures and proportions each view confirms, along with uncertainties. Compare the blockout or pre-edit view and the finished deliverable separately against the target image, side by side. Save both comparisons. See the [reference image workflow](scene-craftsmanship.md#reference-driven-layouts).

[Decoration review](./decoration-review.md) · [Finding and comparing reference images](./scene-craftsmanship.md#reference-driven-layouts)

For a complete new scene, start with an estimate of **500 objects**, adjust to what the views require, and preserve intentional open space. Follow the project requirements for a hard cap or smaller scope. In modern cities, build structures, roads, and amenities with native **3D primitives** by default. For individual decorative details, choose suitable Miliastra Wonderland assets based on the intended appearance.

### Allocating 240 objects to a street corner

This sample allocation can change to suit the map. Use the last comparison from the same camera to decide where to spend the reserve.

| Area | Sample allocation | Detail priorities |
|---|---:|---|
| Foundations, paving, and curbs | 40 | Main route, corner curbs, and entrance steps. Merge continuous straight runs. |
| Main building and entrance | 72 | Silhouette, doorway, recessed windows, canopy, and facade corners |
| Secondary buildings and color blocks | 52 | Vary floor counts or depths, reuse typical floors, and retain distant window bands. |
| Three prop groups | 40 | Shop entrance, transit stop, and rest area, each with space to pass and pause |
| Background | 16 | A few distinct silhouettes of varying heights, roof shapes, and light and dark values |
| Reserve | 20 | Prioritize occlusion, seams, proportions, and plain surfaces seen up close. |
| Total cap | **240** | Check the .request file and actual GIA export using the project’s counting rules. |

In Blender, `build_and_save(..., budget=N)` limits source entities across the entire scene. With the `integrity` check enabled, `audit_scene.py --request FILE --budget N` includes environment, light, and terrain entries by default. Add `--budget-scope entities` to limit only source entities. For local caps, count the selected area. For a cap on net additions, compare against the pre-edit baseline. For grouped exports, check actual GIA counts and verify them using the project’s counting rules. See [budget and export mode](./routes-and-capabilities.md#budget-and-export-mode).

## Modern architecture prompts by use

### 1. Modern commercial street corner

> Create three distinct forms with low storefronts, a stepped office building, and a corner lobby. Align floor levels along the street wall. Distinguish ground-floor uses with recessed doors, thin canopies, glass bands, and varied shopfront signs. Group small, low props separately at the shop entrance, transit stop, and rest area. Check that neighboring silhouettes are distinct from the street entrance before dressing back streets and distant side roads.

### 2. CBD office towers

> Build a tall, narrow tower, a broad podium, and a secondary tower with setbacks. Vary skyline heights and gaps. Up close, focus on the entrance colonnade, lobby depth, and vertical curtain wall joints. Use continuous color bands for distant floors and preserve distinct crowns and silhouettes. Set a camera at the street entrance looking up to check both towers.

### 3. Apartments and residential complexes

> Keep consistent floor and balcony modules. Distinguish towers, slab blocks, and low service buildings by footprint, end elevation, and height. Repeat balconies on typical floors of the same building, with variations at entrances, facade corners, and the top floor. Give most of the foreground budget to building entrances, ramps, low walls, laundry areas, or planters. Keep walkways continuous.

### 4. Detached houses and townhouses

> Share door and window frames and wall materials. Vary porch position, ground-floor depth, L-shaped boundary walls, and upper-floor setbacks. Show how front yards are used with low walls, flower beds, or driveway entrances. Check side views for repeated outlines across houses. Preserve roof height differences and lot boundaries in the distance.

### 5. Malls and mixed-use complexes

> Make the podium, entrance plaza, atrium opening, and tower positions clear. Alternate display windows, transparent entrances, and solid wall sections along the ground-floor route. Add signs above doors, column bases, escalators, or connecting walkways up close. Concentrate advertising at entrances and turns. Finish the surfaces visible from the plaza to the destination first.

### 6. Subway entrances, stations, and transfer plazas

> Use shelters, station buildings, columns, and platforms to make the arrival sequence clear. Fully detail one area with an entrance canopy, stair sidewalls, a stop signboard, and waiting seats. Repeat standard canopy bays and curbs. Handle ends, ramps, and turns between connections individually. Check views on approach, from the platform, and looking back from the exit.

### 7. Elevated roads, interchanges, and parking garages

> Sketch vehicle and pedestrian routes and connections between levels first. Align ramps, bridge approaches, crossbeams, and piers. Reuse curbs and pier spans along straight runs. Refine guardrails, markings, or lights at merges and turns. Leave continuous openings in garages to show how levels relate. Prioritize bridge undersides, column bases at ground level, and ramp seams visible to approaching players.

### 8. Warehouses, factories, and logistics parks

> Divide the site using three main forms, a long narrow factory, a lower annex, and a loading dock. Keep the rhythm of column rows, roof trusses, and rolling doors. Vary corners, end walls, heights, and widths. Cluster work props at loading, maintenance, and entrance areas. Retain nearby supports, lane edges, and door tracks. Merge repeated wall bands in the distance.

### 9. Reused industrial sites

> Retain the old factory’s column spacing, openings, and trusses. Give new stairs, walkways, or galleries distinct forms. Detail the junctions between old and new at close range. Use a surviving wall, steel column, or piece of equipment to suggest the former use. Concentrate plants in cracks or beside old tracks. Preserve a continuous outline of the site and a walkable route through it.

### 10. Art galleries, museums, and exhibition halls

> Guide visitors through an open forecourt and recessed entrance toward several exhibition volumes of different heights. Prioritize lobby depth and realistic thickness at skylight edges, door frames, display stands, and seats. Leave clear standing space around exhibits. Indicate distant halls with passages and openings between spaces.

### 11. Libraries, community centers, and civic plazas

> Orient the plaza toward the lobby or portico. Distinguish spaces for public activity, quiet reading, and services through their massing. Arrange continuous glass and solid wall sections according to room use. Use one or two repeatable designs for seats and tree pits in the plaza. Vary paving to mark entrances and stopping points, keeping the center open to movement and views.

### 12. Campuses, hospitals, and large public buildings

> Establish entrances, connecting walkways, suitable ramps, and circulation first. Use the scale of teaching, service, rest, or arrival areas to distinguish the main volumes. Reuse window grids by floor. Vary color and size at entrances, walkway junctions, and pedestrian-scale porches. Use signs, benches, and landscaping to indicate each area’s use.

### 13. Arenas and sports grounds

> Make the entrance, curved or angular roof, and stands recognizable from a distance. Repeat seating sections, railings, light poles, and ground markings. Refine the nearest steps, gates, ends of stands, and corners first. Group entrance plaza amenities around security checks, sales, and rest areas. Keep the approach clear and continuous.

### 14. Hotels, lobbies, and dining areas

> Plan sightlines from drop-off through the entrance to reception. Contrast a deep portico and double-height lobby with low seating groups. Vary thickness sparingly at door frames, column bases, countertop edges, and light strips. Group furniture, hanging decorations, and vases at stopping points. Keep the floor and doorway fully visible in the main near view.

### 15. Modern waterfront promenades and city parks

> Lay out roads, waterside paths for walking and cycling, bridge approaches, and viewpoints over the water first. Guide the eye with continuous curbs, low platforms, and patches of greenery. Concentrate seats at a few stopping points and finish railing ends at openings. Preserve a modern skyline and continuous water surface in the distance. Refine paving, the shoreline, and transition joints up close.

### 16. Rooftop terraces, skywalks, and elevated viewpoints

> Keep long views continuous with low rails, benches, and selective framing. Group rooftop equipment to one side and screen it with appropriately sized structures. Make the elevated walkways, bridge approaches, and supports legible both from below and from the roof. Leave room for viewers to turn around. Concentrate decorations along edges that serve a purpose.

## Modern style additions

### 17. Glass curtain walls

> From a distance, organize the curtain wall into continuous window bands and solid layers. Model recesses, mullions, and variations in reflected color only on the few floors closest to the main street. Change scale or bay size at the roofline, ground floor, and corners. Merge contiguous parts of the same color in the distance where possible.

### 18. Exposed concrete and Brutalism

> Convey weight with heavy masses, deep recesses, exposed edge beams, and clear supports. Concentrate windows and entrances in a few voids. Align facade joints with the structure. Prioritize nearby shadow edges and ground contact. Preserve broad, uninterrupted planes to emphasize deep openings.

### 19. Minimalist white boxes and contemporary galleries

> Within a single color family, create variation through distinct setbacks and projections, shadow lines, and overlapping volumes. Use deep door and window frames and thin trim along principal sightlines. Give each decoration group a role at an entrance, display, or seating area. Keep large surfaces clean with continuous outlines.

### 20. Art Deco and classic modern hotels

> Use narrow vertical ribs, thick ground-floor frames, a stepped tapering crown, and a few metallic accents. Repeat column lines and window grids. Concentrate illuminated signs and corner trim at entrances and roof terminations. Organize shallow reliefs or moldings into a few continuous bands. Build forms recognizable from the street entrance first.

### 21. Lightweight steel and high-tech architecture

> Show how exposed column grids, tie rods, pipes, and glass boxes fit together. Give each prominent part clear endpoints and supports. Limit the number of directions on any one face. Show connections in detail at entrances and bridge edges, then repeat a simple pattern on other floors.

### 22. Neon, high-tech shopping streets, and night scenes

> Fix the differences in floor height and the street boundaries. Group signs, light boxes, and small projecting details by shop or corner. Alternate light and dark intervals along the main street. Give the brightest spots a clear function. Compare neutral light with the night view and recheck visibility of the ground, entrances, silhouettes, and next intersection.

## Traditional architecture, scenery, and gameplay prompts

### 23. Jiangnan water towns and historic waterfront towns

> Build bridge approaches, raised foundations, passages under eaves, and steps down to the water first. Distinguish neighboring buildings by gable profile, porch depth, and eave height. Keep tile colors and window rhythms consistent. Group market props beside shop doors. Concentrate boats, pilings, and small lights at the docks. Recheck sightlines from the bridge, the alley entrance, and the water’s edge.

### 24. Traditional mountain villages

> Follow contour lines with terraces. Fit house foundations, retaining walls, steps, and railings tightly together. Share a base wall color while varying building depth, roof orientation, and entrance levels. Finish lower stone wall edges, thresholds, and road-to-building transitions along the main route and at one point looking back. Preserve roof height differences and staggered terraces for distant houses.

### 25. Stone forts, ancient ruins, and old city gates

> Establish scale with the main gate, corner towers, and lower structures. Repeat patterns of masonry, steps, and battlements. Vary gateway shapes, setbacks at tower bases, roof edges, and broken silhouettes. Group rubble where fractures meet the ground. Keep a walking line through the gate and a clear view of the main tower.

### 26. Mediterranean harbor towns and cliffside buildings

> Arrange terraces from the shore up the slope. Vary wall widths, pergolas, and roof heights, with one especially distinctive roof shape. Detail nearby seawalls, stair ends, door frames, and a group of pots or seats resting on the ground. Prioritize silhouettes and large areas of wall color on distant slopes.

### 27. Gardens, shrines, and courtyards

> First preserve views framed by windows, corridor entrances, gates, or rock groups. Use a consistent rhythm of eaves, columns, and stone paths to guide movement. Make small changes in direction or deepen shadows at corners, thresholds, and stopping points. Leave one continuous area of pond, sand, or grass. Group lanterns and plantings by sightline.

### 28. Ridges, snowy peaks, and summit viewpoints

> Establish the shapes of the main and secondary peaks, leaving gaps of sky. Use broad surfaces for snow or exposed rock. Cluster small stones at cliff bases, bends, and cracks in slopes. Fully model nearby platform supports, railing ends, and seams at the foot of slopes. Check height differences and occlusion when the peak first comes into view on the trail, on arrival, and looking back.

### 29. Stream valleys, lakeshores, wetlands, and waterfalls

> Fix the water source, landing point, surface level, and bank slope. Connect dry land, the bank, and shallows with rocks and low vegetation. Prioritize bridge approaches, the near bank, the base of the waterfall, and stopping points. Leave a continuous stretch of water for reflections. Check seams, occlusion, and exposed lower edges from the bridge deck and a low viewpoint.

### 30. Bays, rocky shores, and sea cliffs

> Keep the outlines of open water and sky intact. Vary the heights and depths of rocky headlands and distant islands. Cluster rocks where waves strike the shore or at the foot of slopes. Detail foreground steps, railings, and pier supports. Retain the distant shoreline, cliff silhouette, and essential landmarks. Make the sailing direction and route ahead clear from both viewpoints along the boardwalk to the sea.

### 31. Woodlands, bamboo paths, and seasonal flower fields

> Place the main trees, rock groups, entrance framing, and stopping points by hand first. Then distribute shorter trees, grasses, and flowers along woodland edges. Leave openings between groups. Vary canopy heights and the directions they extend. Let masses of flower color follow slopes or bends in the path. Refine ground contact up close and preserve bands of flowers and the tree line in the distance.

### 32. Deserts, bare rock canyons, and wind-eroded terrain

> Align sand ripples or rock strata so the large forms create a continuous profile. Place low plants in hollows, at rock bases, and in sheltered spots. Use broad stretches of bare ground to convey scale. Show weathering with patches of loose stone or displaced strata up close. Preserve distant ridges and the depth of gullies. Check how the main view opens up when moving from a narrow passage into open space.

### 33. Caves, mines, and underground ruins

> Show depth with dark ceilings, openings, rock walls, and points of light. Refine the first chamber where players can stop, structural supports, edges underfoot, and exits first. Group crystals, wet highlights, or lamps at intervals along the route. Keep dark surfaces broad. Check the descent and the turn separately to confirm that cave openings and the actual walkable boundaries are distinct.

### 34. Floating islands, sky cities, and fantasy vistas

> Establish a hierarchy of forms with the main island, secondary islands, and connecting structures. Preserve edges underfoot and supports in the foreground. Make the relationship between suspended bridges, landing points, and visible landmarks clear in the middle distance. Leave generous sky gaps between distant floating forms. Compare silhouettes looking up from the ground, straight across at the same level, and down on arrival.

### 35. Roads, racetracks, and outdoor gameplay maps

> Fix the main route, crests, bridge approaches, splits, and rejoins first. Check passage with the actual player camera and vehicle dimensions. Prioritize sloped junctions, shoulders, markers, and places where the next section comes into view. Place decorations at turns, stopping points, and overlooks. Remeasure clear width and recheck near and far sight distances when finished.

### 36. Standalone props, furniture, and small sculptures

> Use a limited set of primitives to establish recognizable front and side profiles and openings first. For a group of props or several variants, vary heights, open and closed states, legs, or supports. Reuse a common set of connectors and color relationships. Prioritize details within reach, at moving doors, or where players look closely. Verify the actual part count against any specified cap.

## Four optional refinement prompts

- **Buildings look too similar.** “Keep the street width and common window grid. Compare footprints, floor heights, setbacks, openings, and entrances side by side for buildings visible together. Start with the two most similar groups. Change their forms in ways visible from both the street corner and the side. Retain useful column spacing and window rhythms.”
- **Decorations look cluttered.** “Give each group a purpose. Group decorations by storefront, transit stop, rest area, or landform. Clear entrances, walking space, and the open area around the focal point. Temporarily hide the most conspicuous group from the same camera. Use the visual difference to decide whether to move it, lower it, or keep it.”
- **The budget is nearly exhausted.** “List the groups that use the most objects and the views where they are clearly visible. Keep essential structures, seams visible up close, and important openings. Merge continuous planes and simplify distant subdivisions. Spend the savings on the main entrance, bridge approach, or most conspicuous gap.”
- **Budget remains.** “Follow the player’s route to the focal point and look back. Spend remaining objects where they add a distinct form, finish an edge, improve ground contact, or clarify how the space is used. Check the cap against the final export and save before-and-after views from the same camera.”

See [building and scene dressing with primitives](./primitive-building-and-dressing.md) for examples of the construction, decoration, and budget choices behind these prompts.
