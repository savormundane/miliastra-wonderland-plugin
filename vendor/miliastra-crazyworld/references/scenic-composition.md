# Scenic Composition

Use this guide for scenery-led maps, overlooks, photo spots, and scenic moments in gameplay maps. Apply it to the relevant viewing areas. Keep traversal requirements from the [roads and terrain guide](./roads-and-terrain.md) where they apply.

## Choose what the player sees

1. **Name the subject of each important view.** Choose, for example, the bend of a river, a cliff-top pavilion, a busy market entrance, or the glow of an aquarium. A panorama can have several landmarks. Use distance, silhouette, or contrast to make their order readable. For a fixed shot, record the actual view. For a route, save the first hint, reveal, viewing stop, and return view where they change. Use the real player height, camera orientation and field of view, or the intended portrait framing. [Player-route review](./geometry-and-visual-qa.md#follow-the-players-route)
2. **Block the view before dressing.** Use a foreground edge such as a window, tree trunk, railing, or rock. Connect the eye to the subject through the middle ground with an avenue, a water edge, steps, or a repeated rhythm. Give the background enough silhouette variation to read far away, and leave openings around the subject and across reflections. Walk from the first hint to the reveal, then turn around at the stop.
3. **Use references to answer decisions.** Follow the [visual research workflow](./scene-craftsmanship.md#reference-driven-layouts). For scenic builds, look for complementary material such as a long view for massing, an approach for reveal, a close view for plant or rock grouping, and the target light or season. Record what each source shows and apply one clear placement decision at a time.

## Select assets by the role they play

- **Start with a small working palette.** Pick a compatible family for the main landform or architecture, supporting pieces for its edges and joins, and a recurring detail for scale or atmosphere. Compare silhouette, material finish, color, scale, and attachment before choosing variants. Use [measured Miliastra prefab examples](./scenic-prefab-recipes.md) as starting points and measure unfamiliar native meshes before placing them.
- **Build groups around a cause.** Put rocks where a ridge breaks or a bank turns, reeds in sheltered shallows, low planting at a forest edge, lanterns by steps and doorways, and props where an activity would use them. Use a dominant, a supporting, and a small scale within an irregular natural group where appropriate. Align regular rows when planting, construction, or navigation calls for a clear rhythm.
- **Place the framing and focal assets by hand before scattering detail.** Mark the allowed patches, open sightlines, and walkable strips in plan view. Confine procedural scatter to those patches and inspect the actual crown and footprint extents where they meet a path, structure, or view opening.
- **Leave quiet space between groups.** Reserve a continuous water patch for reflections, viable shoulders beside roads, or open ground in front of a building. Vary only what the eye benefits from, such as tree silhouette or spacing across a grove. Keep related structures, planting families, and material tones recognizable across views. Confine strong color, dense detail, motion, and bright fixtures to parts of the route with a reason to draw attention.
- **Fit the viewing spot itself.** Keep the standing area or photo pose clear of low branches, handrails, and foreground objects. Check the player and camera can reach it, look at the subject, and turn. Give seating, a floor change, or a sheltered edge to viewing stops that need an invitation to pause.

## Match the arrangement to the scene

| Scenic setting | Arrangement to try in the blockout |
|---|---|
| Alpine summit, snowy valley, high plateau | Establish broad ridge silhouettes and a clear break for the view. Cluster cold-climate trees in sheltered slopes. Keep a stretch of sky or snow open around the main summit. |
| Woodland, bamboo, tropical forest | Use trunks and canopy to frame a clearing or waterfall. Group canopy, understory, and floor cover by moisture or light. Leave a view corridor through the group facing the subject. |
| Meadows, flower valleys, seasonal planting | Lay low color masses that follow slopes or paths and give the eye a quiet background. Place a sparse group of higher stems where they frame the view. Preserve a strong branch or rock silhouette for an off-season view. |
| Desert, dunes, exposed gorge | Reserve a readable sand or stone face. Repeat the direction of strata and use one large break in the landform. Gather hardy plants in pockets, near shade, or around the water source. |
| Lake, wetland, seacoast | Read the shore as dry bank, shore edge, and sheltered shallow. Focus plants and rocks near turns or natural shelves, with stretches of open water. Check the horizon from path and seated height. |
| Waterfall, cave, underground ruins | Use a visible origin, fall or flow, and landing feature for water. Let a lit opening or readable rock cut guide deeper views. Outline the exit and the separation between walkable and scenic surfaces. |
| Classical garden, courtyard, sculpture garden | Use openings to isolate scenes, repeated materials to hold them together, and a pond, lawn, or gravel area to give the main motif space. Test the look from the next door or turn. |
| Village, historic street, modern skyline | Use rooflines, facade bands, or a street wall to direct the eye. Group stalls, services, and people-scale objects by activity, and keep the travel strip legible. For a rooftop view, reduce competition from foreground fixtures. |
| Festival, night market, neon street | Group light by the stall, entrance, or scene it serves. Leave lower-contrast stretches between pools of light. Verify that the dominant sign or destination reads in the final lighting. |
| Interior window, aquarium, exhibition | Compose from usable standing positions. Keep the window trim, display edge, or walls visible enough to give scale. Allow room for one exhibit or outdoor silhouette to dominate, with support objects out of its outline. |
| Floating islands, observatory, fantasy vista | Use separated silhouettes at different heights and retain readable sky between them. Give the destination a scale cue and make travel links visible where players are meant to use them. |

## Review the dressed view for clutter

For a view that carries an important reveal or destination, use the [scene dressing review](./decoration-review.md#check-the-intended-reveal-and-the-usable-opening) to check the visible subject, its outline, and the usable passage separately.

1. **Compare at the same player camera.** Register key views with `b.add_vista(...)`. Render the fitted layout and the dressed pass with the same location, aim, focal length, and light. Judge the first impression at thumbnail size, then inspect the first obscured spot in the walk-through at player height. Use the target lighting in addition to a neutral comparison where tone, weather, or emissive props change the read.
2. **Fix the source of competition.** Long or repeated lines of scattered props can converge as distracting stripes. Combine them into purposeful groups and clear the gaps. If two materials both pull toward the edge, keep contrast on the intended cue and simplify the neighbor. If dressing conceals the subject, place it to one side or lower it and check the reverse view before accepting the edit.
3. **Require a visible reason for conspicuous decoration.** Test whether each conspicuous group helps reveal a subject, establish scale and use, explain a transition, frame the view, or carry the theme. Temporarily hide a questionable group and compare the same image. Keep an intentionally dense area if the subject and passage still read there and the surrounding transition supports the density.
4. **Recheck edges and camera limits.** At the fixed view, move a short distance to each side if the player can stand there. Inspect distracting tangencies at the silhouette, posts or leaves crossing the center, foreground cropped by the camera, support at the water edge, and collisions on playable approaches. Use the [visual QA workflow](./geometry-and-visual-qa.md#follow-the-players-route) for recording the problem view and the corrected view.

For an existing sample with a timber bridge, creek, forest edge, and uphill viewpoint, see the [creek loop and overlook](./valley-loop-example.md). Its saved overview, bridge approach, shore, and overlook views show where to check the same composition at different heights. The player reviews water, lights and dynamic decoration in Miliastra. Local meshes and render presets provide evidence about placement and framing.

## Precedents for layout decisions

- Portland Japanese Garden's Flat Garden was composed for the pavilion or veranda view. Check the whole frame from the requested viewpoint before placing the stones and seasonal tree. [Garden description](https://japanesegarden.org/garden-spaces/flat-garden/)
- In Calm Lake, the artist positioned major trees and a fallen log by hand, then layered understory and bank vegetation. Set the shore openings before placing the smaller plants. [Artist breakdown](https://80.lv/articles/breakdown-calm-lake-that-looks-like-oil-painting)
- The Forest of Resonating Lamps has dense fixtures with a deliberate propagation order. Use the sequence to assess whether each cluster supports the rhythm of a night scene. [Artist description](https://www.teamlab.art/w/forest_of_resonating_lamps/)
- The developers of Tears of the Kingdom adjusted sky islands and tiny elements seen from below after noting clutter in the sky. Check a vertical scene from the ground as well as the destination. [Developer interview](https://www.nintendo.com/us/whatsnew/ask-the-developer-vol-9-the-legend-of-zelda-tears-of-the-kingdom-part-3/)
