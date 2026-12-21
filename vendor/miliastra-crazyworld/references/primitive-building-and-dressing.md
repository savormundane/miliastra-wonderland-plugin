# Primitive Assemblies, Variety, and Dressing

Use this workflow when native basic shapes form much of a scene, building, prop set, or landscape. For a full map, apply it to the assemblies visible together at important viewpoints. For a prop or a limited revision, focus on the requested object or area. Choose relevant examples from the [scene prompt library](./primitive-scene-prompts.md).

## Vary the whole assembly first

1. **Choose a clear role and dominant shape for each group.** For a building, sketch the footprint, height and setbacks, entrance, major openings, and roofline. For props, vary the silhouette, open and closed parts, and support profile. For rocks, vary the outline and terrain contact. In 3D scenes, use [native vegetation](./planting.md) unless the user explicitly requests voxel vegetation. This rule does not apply to plants depicted in 2D artwork.
2. **Compare neighboring groups before dressing.** Use neutral lighting or a silhouette view and inspect the front, a relevant side, and the intended player view. If two groups read as the same, change an obvious feature such as footprint, wing, void, center of mass, or entrance depth. Apply color and surface decoration after this comparison.
3. **Share parts that hold the style together.** Reuse the same frame, beam, fitting, or sill with compatible dimensions. Give placements a meaningful name prefix so an entire group can be found, hidden for comparison, or revised. Use `Assembly` and `b.place_assembly(...)` for reusable multi-piece modules. Each placed part becomes an entity.

## Give repeated parts a rhythm and a finish

- Repeat window bays, posts, flooring, railings, or steps where the pattern expresses alignment, support, scale, or direction. Set a common module width or connection height and keep it consistent through each run.
- Treat the entrance, corner, ground floor, top edge, and ends as places where the pattern can change. For a street, keep shared wall and window modules while varying whole-building form. Use different doorway positions, solid and open bays, stepbacks, or crowns where the intended views can distinguish them.
- Fit the joints in 3D. Build an opening with pieces that leave the required void. Use native pieces for formed corners and verify the actual prism or cylinder orientation. Rebuild subtractive or surface-only details from exportable transformations and native components where the detail matters. Inspect edges, seams, and collision after fitting.

## Dress in order of what the detail does

| Layer | What to add | What to inspect |
|---|---|---|
| Structural edges | Recessed panels, frames, plinths, sills, thin fascia, rails, canopy ends, and grounded support | Use a street-level oblique view to check visible depth and shadow, plus a side view for actual support and seams. |
| Use and setting | Group props at entries, stops, work areas, or seating. Place terrain dressing at rock toes, shore edges, or groves. | Each group has a location that explains it. Leave entrance clearance, a clear walk line, and a quiet stretch between busy patches. |
| Accent | Place strong color, light, or a conspicuous shape at the important turn, entry, or view | Compare the same view with a questionable group temporarily hidden. Restore or reposition it where it improves the focal view or helps the player. |

Set wide and quiet surfaces alongside detailed stretches. For a night scene, inspect the same player view in neutral and target lighting when a sign, light band, or glowing decoration affects the read.

Use the [scene dressing review](./decoration-review.md) to repeat activity kits in different settings and to verify their support, view transitions, and clear space.

## Spend objects at the relevant viewing distance

- Confirm whether a cap applies to the whole scene, the edited area, or the net additional objects. In a limited edit, account for the existing count before allocating new parts. Use the [scene budget rules](./routes-and-capabilities.md#budget-and-export-mode) for the complete-scene default, explicit ceilings, and counts.
- Count the actual parts in each reused assembly and multiply by the placements. With `Assembly`, use `len(assembly.items)` for each placement's cost. Allocate the needed route, foundations, and main forms first. Spend the rest on the visible entrances, joins, silhouette breaks, and activity groups. Consolidate compatible contiguous masses where the resulting piece preserves openings, support, and seams. Distant shapes can often use simplified bands with readable scale and outline.
- Check the final placed count in the request or audit and the applicable GIA readback count. An assembly used ten times contributes its parts ten times. Allow for generated hosts when the backend and target count them. Use the remaining allowance to resolve the most visible issues found in the final views.

## Review at the assembly and player view level

1. Save a readable overview and the intended eye-level or photo view before and after the key changes. Note assemblies visible together, their intended shared rhythm, and the main difference in form. Check both an approach and a side view where needed.
2. At the same camera, inspect enclosure and opening sizes, depth at street level, repeated whole groups, and competition from dressing. Fix important clutter, support, and clearance problems. Rerender the affected views with [visual QA](./geometry-and-visual-qa.md#3-visual-verification-protocol).
3. Use the composition audit for candidate repeated masses and prefab reuse. For multi-part buildings, use the [assembled building review](./macro-worldbuilding-guide.md#assembled-building-review) alongside the prefab ID checks. Compare all groups in the saved views. For an intentionally primitive scene use `--allow-primitives` and continue the applicable geometry and export checks.

## A modern street corner to practice on

Use a shared wall and window kit for three groups. Give the **low shop** a wide street edge and shallow canopy. Give the **office** a podium and a narrower set-back tower. Give the **corner lobby** a recessed entrance with a clear route toward it. Use the same floor datum, basic frames, and paving edge. Place one coherent group at each shop entrance, waiting area, or seating spot. Keep the skyline, ground floor openings, and next turn readable from the same street corner. The [prompt library](./primitive-scene-prompts.md) includes an illustrative 240-object budget for this exercise.

## Precedents for the decisions above

- Habitat 67 combines 365 box modules into 15 dwelling types. The stepped placement forms private roof terraces and changes the outline across the complex. [Architect's project description](https://www.safdiearchitects.com/projects/habitat-67)
- CityEngine examples vary footprints and setbacks first, then use a regular mid-floor pattern with distinct ground and top floors. [Mass modeling](https://doc.arcgis.com/en/cityengine/latest/tutorials/tutorial-8-mass-modeling.htm) · [Facade modeling](https://doc.arcgis.com/en/cityengine/latest/tutorials/tutorial-7-facade-modeling.htm)
- SideFX's demo starts from a box, then adds modular facade panels and targeted replacements for floor bands and entrances. [Building Generator demonstration](https://www.sidefx.com/tutorials/building-generator/)
- Avomance uses inset doors and glazing and relief from projecting eaves in a block-based example. Compare depth at an oblique angle before spending pieces on minor trim. [Creator example published by Minecraft](https://www.minecraft.net/en-us/article/make-your-houses-better)
- The CityEngine split examples repeat a unit while it fits the available span. Reserve corners, openings, and end pieces before filling the rest with a standard bay. [Split operation examples](https://doc.arcgis.com/en/cityengine/latest/cga/cga-split.htm)
