# Plant placement and asset IDs

Apply this guide to 3D scenes. Use native vegetation from the asset library by default. When the user explicitly requests voxel vegetation, apply the same checks within the specified scope. Skip these checks for plants in 2D artwork.

## Reserve planting areas before placing roots

1. Mark clear road widths, stairs, bridge decks, building bases, bare rock, and planting areas in the blockout. When matching a reference, preserve the locations and boundaries of green spaces and tree pits, along with the plant species. Use the table below to find assets that serve the same purpose. Check the local version, actual meshes, and textures. Build and inspect one path edge with its planting area and plants before placing more in bulk.
2. Prefer continuous grass surfaces. In the mountains, plant within the grassy tops of rock platforms. In town, fit green spaces into openings reserved in the paving, or place complete planters with soil outside the travel lane. End paving at tree pits so it does not run through roots. If space is tight, move plants, reduce their number, or use ready-made potted plants. Never hide intersections by tinting paving green, covering seams with shrubs, hiding grass platforms underground, or sinking whole plants.
3. Generate root positions within the usable area of each patch. Allow for the root footprint and exclude space occupied by roads, retaining walls, and stone borders before filtering candidates. Check the actual exposed surface vertically at each location. Both the center and edges of the root footprint must lie in the planting area. Move the plant if paving, rocks, or steps cover the spot. Canopies may overhang, but trunks and low branches must leave players enough clearance. Disable vegetation collision and retain support from roads and terrain.
4. Set elevation from the measured root collar. Sample heights at each point on slopes. Never apply a fixed burial depth to a batch of trees. Check from the side that the root collar meets the ground and roots do not poke through cliff faces or planter bottoms. Look down to check for encroachment on curbs. Check attachment surfaces for vines, water levels for aquatic plants, and pot bases for ready-made potted plants. For exceptions such as plants growing in rock cracks in the reference, record the exact reference location and close-up evidence.

## Natural woodland and urban tree pits

- Look from town toward the hillside first. Mark where canopies should form continuous masses, where rock should show, and which ridge silhouettes to preserve. On large grassy tops, group roots on the same plantable surface. Keep the center denser and leave gaps at the edges. If grass is scarce, first adjust the choice and orientation of the main rock platform. Avoid a separate grass platform for each plant or small cluster unless the reference shows isolated beds or islands.
- Establish woodland belts and gaps first. Choose dominant species based on the reference, elevation, slope aspect, and distance from water, then mix in companion species locally. Check the combined canopy outline from afar, transitions from forest edge to exposed rock at middle distance, and layers of trunks, shrubs, and ground cover up close. Keep single-species stands and regular rows of street trees where supported by evidence.
- For batch scattering, space candidates by canopy spread and local density. Allow canopies to overlap in dense areas. Increase spacing gradually toward the forest edge. Exclude trails, view openings, and unsuitable surfaces first. Check spacing across adjacent rock platforms to prevent double rows along seams. After random sampling, verify the root footprint and low-branch clearance of every plant.
- Before placing in bulk, inspect the terrain and one group of trees from above, then from the side in town or along the road. If the repeated small bases are easy to count, merge the planting surfaces first. Even after root checks pass, look for canopies poking through paving above, especially near overlying roads, trestle bridges, and water surfaces. Recompute all planting positions on any platform you move. Recheck [grass tops and rock faces in the web preview](geometry-and-visual-qa.md#grassy-tops-and-rock-faces).

## Measured asset selection

These measurements use native Yuanxing preview meshes and textures at original scale, in meters and Blender local coordinates. R is a conservative trial planting radius around the asset origin. Z is the center surface height relative to the origin. R covers only a trial patch, and Z is for positioning at the center only. Recheck actual positions after scaling, tilting, or changing appearance. The names below are English descriptions. Use IDs to distinguish assets with identical names.

| Asset ID | English name | R | Center Z | Use |
|---|---|---:|---:|---|
| 20001041 | Rock Platform 7 | 3.30 | 2.506 | Large square grass top for courtyard lawns and groups of trees and shrubs. Resolve height changes along the sides. |
| 20001038 | Rock Platform 4 | 2.70 | 3.000 | Rocky bank with a grass top. Leave the exposed stone perimeter clear. |
| 20001039 | Rock Platform 5 | 1.10 | 3.000 | Narrow grass top for small trees or bamboo. Avoid gaps. |
| 20001040 | Rock Platform 6 | 3.00 | 3.169 | Tall platform with a broad grassy top for woodland edges |
| 20001204 | Rock Platform 10 | 2.50 | 1.912 | Long gentle slope. Sample each location separately. |
| 20001209 | Rock Platform 14 | 2.00 | 2.112 | Asymmetric grassy slope. Sample each location separately. |
| 20002385 | Rock | 1.80 | 1.611 | Elongated grass top. Avoid breaks and cliff edges. |
| 20002618 | Mountain Rock | 2.30 | 6.605 | Grass platform on red rock. Check slope breaks and cracks. |
| 20002822 | Stone Planter | 1.25 | 0.348 | Low round bed for small street trees and shrubs. The stone rim at about 0.40 sits above the grass. |
| 20002821 | Stone Planter | 0.55 | 2.197 | Tiered round planter. Use only the small green center of the upper tier and avoid the gold rim. |
| 20002002 | Stone Planter 3 | 0.34 | 0.824 | Rectangular soil patch for low flowers and grasses. Avoid the frame. |
| 20003382 | Stone Planter | 0.52 | 2.056 | Tall trough. Plant small flowering shrubs along it and check the inner rim at each point beyond the central circle. |

Try broad grass platforms first for Tree 3 (20001198) and Bamboo 2 (20002184). For Shrub 3 (20001187) and Flower Cluster 2 (20001185), choose a planter or lawn according to the actual root spread. Do not plant directly on Stone Road (20001052), Square Stone Platform 2 (20001307), Rock 16 (20002171), or Rock 17 (20002172). Inspect the actual interior of Bonsai (20002331) first. Calling it a planting bed does not establish that it contains soil.

### Placement example

This example uses a square grass platform and bamboo, upright and at original scale. Measure both with `prefab_bounds.py` first and have `b` load the scene’s measurements. The grass top should sit at world Z = 4 m. Connect the platform body to the surrounding terrain.

~~~python
b.add_entity("Courtyard", 20001041, "EastCourt·GrassPlatform", 0, 0, 4.0 - 2.506)
b.fit("Courtyard", "Rooted·EastCourtBamboo", 20002184, 0, 0, 4.0, anchor="bottom",
      collision=False, climbable=False)
~~~

## Automated screening and acceptance

- Run `audit_scene.py` with `integrity,grounding,clipping` and pass `--request FILE --out REPORT --expected-plants N`. Take N from the number of plants rooted in the ground in the design inventory. Use 0 if the scene contains only vines, aquatic plants, or potted plants. Verify `grounding.planting_count`. The script recognizes trees, bamboo, shrubs, grass clumps, flower clusters, and similar plants by local library names. Check unrecognized assets, proxies, and version differences individually.
- **Mark exactly one root entity for each custom plant rooted in the ground.** Prefix the ground-contact entity with `Rooted·`. Use `Foliage·` for the remaining branches and leaves and for custom plants that do not root in the ground. The equivalent legacy Chinese prefixes still work. For example, `Rooted·EastCourtTree01·Trunk` and `Foliage·EastCourtTree01·Crown` count as 1 plant. Check both parts for collision and clipping. If several parts touch the ground, inspect the other contacts manually. Use these names when library names are ambiguous as well.
- **Build voxel plants only when requested.** For a street with two voxel trees, call `merge_voxels_3d` from `scripts/voxel_art.py` separately for each tree. Add the resulting boxes to the scene with `b.box(..., collision=False, climbable=False)`, using the prefixes above. Audit with `--expected-plants 2`. The standalone voxel command assigns generic names and writes a GIA. For a Blender-only build, call `build_and_save` with `blend_path` and `request_path` and omit `gia_path`.
- **Check collision per entity.** `integrity.collision_review.plant_enabled` lists recognized ground plants, vines, aquatic plants, potted plants, and tagged parts with collision enabled. Match entity IDs to the planting inventory. Inspect attachment surfaces, water levels, and pot bases in the scene.
- **Check placement per plant.** The checker estimates the root center and four extreme points from the lowest 5 cm of the actual mesh. It excludes ground plants and parts marked `Foliage·` from support geometry and casts rays down world Z for 2 m, starting 0.85 m above each sample. Initial screening covers only the local patches in the table. For nearby planters of the four listed types, it also tests actual intersections between low triangles and raised rims. Faces with a vertex within 35 cm above the lowest point enter this check. For `rim_intersection`, inspect the inner wall and drooping branches or leaves to distinguish light contact from penetration. Root shape, tilt, low leaves, overlapping surfaces at the same elevation, or material substitutions can distort the result. Check textures and close views. The numerical ranges define the screening area and do not authorize burial.
- Orange marks planting candidates. Red takes precedence for plants also flagged as floating. `planting_pairs` summarizes combinations with no findings by plant ID/support ID. `planting_candidates` lists entities, `prefab_id`, `support_prefab_id`, issue types, and sample coordinates where available. One plant may generate several entries. Use `planting_review_count` for the number of affected plants. Inspect paving and rock surfaces for `paving` and `rock`, planter rims or grass edges for `outside_patch`, and grade or height differences for `check_slope_or_gap`. Gather more evidence for `no_surface`, `unverified_surface`, `missing_transform`, and `missing_mesh`. Unknown assets and green surfaces outside the trial radius are not automatic failures.
- Review before batch planting and before delivery. Record the plant and support asset IDs actually used in each area, placement evidence, and corrections. If a list is truncated, raise `--max-findings` and rerun. After each fix, recheck from the same overhead and eye-level cameras. Resolve roots penetrating bare rock or roads, omissions, and unexplained candidates before delivery. Neither `float_ok` nor disabled collision exempts a plant from these checks.
