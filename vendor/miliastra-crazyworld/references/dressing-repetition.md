# Scene dressing repetition and view checks

Even when stall carts differ, the lights, potted plants, and crates may always occupy the same positions. Before batch placement, test one section using the [guide to use and mounting position](./decoration-review.md#choose-props-by-use-and-mounting-position). After placing the rest, compare groups of the same kind on approach, at turns, and looking back. Start with different instances players encounter in succession, then inspect distant views. Preserve repetition required by the reference and regular patterns that guide players.

## Record the objects to compare

Save one row per group in the loop that generates the scene dressing. Use a consistent direction of approach. Choose a cart, counter, or bench as the main piece and name accessories by role. Store the inventory in the working directory, independent of building IDs, export hierarchy, and GIA. If group membership is unclear in an existing project, review the views manually. Grouping by nearest distance alone can pull in objects from neighboring stalls.

After saving the project, write the inventory from the groups generated in that build, within the same build script. The following example assumes the skill’s `scripts` directory is on the Python search path and both files from this build are in the working directory. Replace the example object names with exact names from the project.

```python
import json
from pathlib import Path
from check_dressing import bind_groups

groups = [
    {"id":"EastMarket01","kind":"stall","zone":"EastMarket","anchor":"EastMarket01Cart","members":{"light":"EastMarket01EaveLamp","goods":"EastMarket01FishBasket"}},
    {"id":"WestWharf02","kind":"stall","zone":"WestWharf","anchor":"WestWharf02WoodTable","members":{"light":"WestWharf02HangingLamp","goods":"WestWharf02WineJar"}},
]
plan = bind_groups(groups, "work/scene.blend", "work/scene.request")
Path("work/groups.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
```

- `bind_groups` records SHA-256 hashes for the project and request files. Omit the third argument only when using `--cameras` alone. The checker rejects an inventory if a required hash is missing or mismatched. With `--request` it also checks each member’s entity ID, original name, and prefab ID. After resaving the project, verify group membership against the current build records before regenerating the inventory. Old IDs may now refer to other objects. Never patch new hashes into an old inventory.
- Each group needs a unique `id`, a category `kind`, a main piece `anchor`, and at least one entry in `members`. Optional fields include area `zone` and the reason for deliberate repetition `intent`. The report retains this reason. You still need to inspect the images.
- Reference objects by their unique original project entity names, corresponding to `name` in the manifest. For duplicate names, use the final integer `entity_id`. Neither the build-time `local_id` nor the asset’s `prefab_id` identifies the final instance. Use each instance only once in a single group per inventory. Create separate inventories to compare different levels independently.
- Select anchors and key accessories consistently. Standardize role keys by function, such as `light` and `goods`. For several items with the same role, distinguish their uses, such as `for_sale` and `restock`. The tool compares only groups of the same kind with identical role keys. If a few extra decorations vary, compare the shared core roles first and inspect the additions or omissions in the images.
- Check the group count in each area against the plan. The tool cannot discover unregistered groups. Run it separately from [whole-building repetition checks](./macro-worldbuilding-guide.md#assembled-building-review) and the support and collision audits.

## Review the saved project

Run from the skill directory. Substitute project paths and camera names. Match the aspect ratio of the actual render. Repeat `--vista` in travel order or omit it to follow the camera file order. Use `--cameras cameras.json` in place of `--request` to specify a camera file directly. The request option locates the matching `.vistas.json` by base name.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/check_dressing.py -- --blend work/scene.blend --request work/scene.request --groups work/groups.json --out work/dressing.json --vista entry --vista corner --width 1152 --height 648 --samples 320
```

1. Check `summary` for the numbers of groups, prefab combinations, and layouts. The script compares the relative positions of accessories in the horizontal local frame of the anchor, using bottom centers of actual mesh bounding boxes. Moving or rotating a whole group in yaw or changing a model does not by itself create a new layout. Left-right reflections are marked `mirror_x`. Within each kind, groups are sorted by ID and compared against existing examples in turn. The per-role 3D distance tolerance `--tolerance` defaults to 0.25 m. Adjust it to the scale of the props. Inspect materials, individual accessory orientation, actual attachment points, and enclosure in the scene.
2. In `candidates`, check the views where groups appear `together` and where each group is `first_seen`. The tool compares visible groups pairwise. All groups in a candidate match one another. Candidates can share members, so deduplicate pairs by group ID when counting repeats. Prioritize shared views by `second_hits`, the ray hit count of the second most prominent group in the view. For groups never seen together, compare their first appearances along the route. Groups with no hits contribute only to global statistics.
3. Use `views[].object_hits` to identify visible members. Divide the hit count by the product of the two `grid` dimensions to estimate screen coverage. The tool treats visible meshes as opaque and samples the first hit. Small items, masks, glass, and render-only objects may distort results. Check `render_only_candidates` and increase sampling or add close views as needed. Hit counts alone cannot establish that shapes are alike.
4. Return to the [three checks](./decoration-review.md#arrange-groups-and-run-three-checks). Record camera names, group IDs, repeated spatial relationships, and the reasons for keeping them or the results of changes. Try changing the service side, supports, or openings before replacing assets. Review the original views again after changes and recheck passage and connections. The report flags candidates without scoring the scene.

## Design references

[Valve on regional forms and materials, pp. 25–29](https://cdn.fastly.steamstatic.com/apps/valve/2008/GameFest08_ArtInSource.pdf#page=25) · [Epic on layered building rules](https://dev.epicgames.com/documentation/zh-cn/unreal-engine/city-sample-project-unreal-engine-demonstration) · [Embark on building variation and wayfinding patterns](https://www.sidefx.com/community/making-the-procedural-buildings-of-the-finals-using-houdini/) · [Red Blob Games on tree spacing](https://www.redblobgames.com/maps/terrain-from-noise/#trees)
