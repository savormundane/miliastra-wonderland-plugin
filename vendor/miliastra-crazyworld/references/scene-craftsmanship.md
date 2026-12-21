# 3D Scene Craftsmanship & Structural Standards

Apply these engineering and visual principles when building or refining 3D worlds, cities, interiors or hero props for Miliastra Wonderland.

## 1. Human-Scale Reference Benchmarks

Use configurable player-scale checks early so alleys, steps, doors, and plazas feel right on foot (not only from high aerial cameras):

- **Reference eye height**: `~1.55 m` above walkable surface (adjust if the project uses a taller/shorter character rig).
- **Reference camera FOV**: `~45°` for grounded street inspection (pair with wider overviews for layout checks).
- **Walkable step riser**: target `≤ 0.25–0.30 m` per step (flag abrupt vertical lips `> 0.35 m` along walking corridors).
- **Walkable slope**: target `≤ 35°–42°` for smooth ramps; switch to stepped stairs for steeper ascents.
- **Corridor clearance**: keep at least `1.8 m` vertical headroom and `1.5–2.0 m` unobstructed width along main paths.

> Treat these numbers as configurable design and inspection baselines; adjust them to match the target project's character rig and traversal settings.

## 2. Blockout → Fit → Verify & Macro → Meso → Micro Build Order

Use **Blockout → Fit → Verify** for spaces whose layout, connections or clearances need checking before detail work.

1. **Blockout**. Use `b.mass(...)` and `build_and_save(..., allow_blockout=True)`. Check silhouette, routes, elevation changes, and sightlines from useful angles. A `640×400` render is usually enough for this pass.
2. **Fit**. Replace the blockout masses with final primitives or fitted prefabs according to the scene style. For prefabs, measure unfamiliar or tight fits with `scripts/prefab_bounds.py` and place them with `b.fit(...)`, `b.arc_line(...)`, or `b.run_line(...)`. For example, use `anchor="top"` and `float_ok=True` for a lantern hanging from a beam. `build_and_save` rejects blockout entities in a final build.
3. **Verify**. Select audit checks and views from the [geometry and visual QA guide](./geometry-and-visual-qa.md). Keep intermediate renders in the working folder.

Within the layout itself, build **Macro → Meso → Micro**:

1. **Macro (Terrain, Water & Horizon Shell)**:
   - Seal all terrain foundations underneath walkable areas so overhead and street views never expose sky or water holes through ground seams.
   - Extend island/cliff skirts cleanly below the waterline or cliff floor so camera angles near water never reveal hollow undersides.
   - Keep boundary/foundation fill blocks tucked inside perimeter walls and cliffs so flat geometric edges do not poke out into open water or valleys.
2. **Meso (Road Network, Ramps, Stairs & Structural Supports)**:
   - **Route layout**. Connect spawn or arrival points, junctions, entrances, and destinations with a continuous road surface and coherent elevations. Set widths, turning space, and changes of level for the intended player, vehicle, or traffic. Use openings and recognizable landmarks to clarify the way at important turns.
   - **Gentle elevation changes**: use smooth pitched road slabs aligned continuously along the climb direction, avoiding staircase-like jagged steps on mild hills.
   - **Steep elevation changes**: fit verified stepped prefabs or, only for primitive builds and explicitly permitted mixed roads, build stepped assemblies from primitives. Inspect the actual walking profile of the finished steps.
   - **Bends & corners**: tuck corner transitions into adjacent road edges and match their material and color. Check for protruding corners, unsupported edges, and obvious patches.
   - **Roadside finish**. Spend detail on shoulders, verges, curbs, and the points where paths meet stairs, buildings, cliffs, or water. Use fitted retaining walls, plants, or props where they belong. Keep the usable road width and the view into each junction clear.
   - **Bridges, viaducts & piers**:
     - Merge shared joints between consecutive arches into a single centered pier (avoid placing duplicate overlapping piers at arch junctions).
     - Never leave flat-bottomed truncated arches hovering above streets or roofs.
     - Extend ground/rock piers at least `0.5 m` into solid terrain; extend water piers solidly below the water surface into the lakebed/foundation.
     - When an elevated span crosses a building or narrow street, either offset slender piers cleanly to sidewalk/alley clearances or seat structural supports cleanly onto a roof/terrace surface without slicing through building interiors or windows.
3. **Micro (Architecture Details, Roofs, Stalls, Foliage & Props)**:
   - **Layered roof overlays**: when layering decorative roof shells onto base building prefabs, seat eaves cleanly onto the base structure with zero midair gap, while checking that dormer windows, doors, and balconies remain unobstructed.
   - **Street props & stalls**: seat all legs/bases (tables, racks, crates, baskets, signs, lamp posts) firmly on the local floor surface (`gap ≤ 0.02 m`) with clean horizontal spacing between neighboring props and retaining walls.
   - **Foliage & rocks**: keep rock outcrops, tree trunks, bushes, and cliff layers clear of walkable stair treads, road centers, railways, and shop awnings.

### Reference-driven layouts

**Prefer mainland Chinese sources.** Within the user's allowed sources, choose sites based on the missing evidence. Use the official mainland China Teyvat map for shorelines, roads, landmarks and footprints. Check elevation, turns and occlusion in Bilibili walkthroughs, aerial footage and multi-angle videos. Consult Miyoushe screenshots and architectural studies for facades, and Bilibili BWIKI geography and landmark entries for key viewpoints. Start with Chinese place names, building names and view angles in site searches. Try another suitable mainland source if one fails. Consult international sources selectively when critical views or versions are still missing. Record the reason in `work/reference_checklist.md`. Stop when the evidence is sufficient.

**Limit data transfers.** Review titles, thumbnails and timestamps first. Open full-size images or key frames only where necessary. Reuse verified local material and avoid entire videos, bulk originals and duplicate downloads. For third-party reference requests with routing controls, try a direct connection first. Use an existing Clash configuration only if the direct connection fails, stalls or is clearly slow. Leave global proxy settings and routes to official OpenAI endpoints unchanged. Disclose any limits on controlling or checking routing.

Shortlist by source, caption and angle before opening images. Inspect relevant visuals in [small local batches](geometry-and-visual-qa.md#low-traffic-review) and use targeted crops for uncertain details. Reuse an existing observation for the same image and question. A caption, image hash or generated sheet alone does not establish what was seen. Keep source URLs and feature notes in the checklist.

For scenery or a photo spot, compare references that show the planned view, how the player reaches it, and how the foreground meets the ground. Use the [scenic composition guide](./scenic-composition.md) for choosing asset families and reviewing clutter after dressing.

**For an original build that takes visual inspiration**, start with the available references. Search within the allowed sources only for details that affect the design. Stop when you can explain the relevant shapes, surfaces, scale and views. Look for views and details that answer a modeling question, such as street-level entrances, roof profiles, material close-ups, or a human-scale element. When the user asks only for the style of a game, study its palette, materials and architectural motifs to design an original layout. A request to build a specific existing location follows the matching workflow below.

**For a requested match to a specific target**, complete the following steps for a user-authored design, a real-world subject or a specific depicted location, including a named game landmark. The target can be a supplied image, a named subject, or a visual shown in a linked source. Use the primary target to settle its visible features and framing.

1. **Inspect the target before blockout or edits.** Open and inspect the supplied target, or select and inspect a primary public view of the named target. Use the supplied material alone when it covers the requested views and features, including a narrow edit supported by an existing view. Seek additional views only for unresolved decisions and within the user’s source limits. Omit irrelevant angles, e.g. the back of a flat painting. Start with other angles of the same subject and version. Broaden to source-language names, front, side, rear and overhead views, detail shots, dimensions, and human-scale references as needed. For a one-off design, search related construction and details by what is visible in the supplied view. Open the images or specific video frames at enough resolution to see the relevant features. Use search results and captions to locate visuals. Count only visuals you actually inspected, with reposts and duplicate crops counted once.
2. **Record what each image supports.** In `work/reference_checklist.md`, record the target and version, search queries when used, source links or local files, angle or timestamp, and visible features or proportions learned from the inspected views. Distinguish same-subject evidence from analogous examples used to infer unseen details. If same-subject imagery is sparse, document the coverage, inspect related views separately where useful, and label inferred features. Use an accessible browser or image viewer when a dedicated image search tool or the first source is unavailable. If essential details still cannot be inspected, record the incomplete step and mark the affected match as pending verification. Continue independent preparation, such as checking input files, measuring assets, or rendering the pre-edit model. Resume the affected matching work once the evidence is accessible or the user sets a narrower scope.
3. **Compare before fitting.** For each consequential gap, record the decision, visible evidence and inferred part. For example, a frontal view can support a portal's width but leave the depth of its passage unknown. Compare the supplied image to the blockout when building from a picture alone. With an existing model, compare the target to a pre-edit render. For 3D match camera position, framing, and perspective and render `vista_ref_match.png`. Use `b.add_vista("ref_match", ...)` when building with the scene builder or `render_preview.py --cameras` with a saved camera file for an existing scene. Pass `--require-vista ref_match` for both renders, then follow the [comparison example](art-comparisons.md). For 2D use the same crop, orientation, and scale. Compare silhouette, relative proportions, layout, major openings and negative space. Use a shared visible width, height, or known feature as a scale anchor. Check other views where they establish depth or details. Log discrepancies and correct the structure before detailed fitting or decoration. [Camera setup](./geometry-and-visual-qa.md#3-visual-verification-protocol)
4. **Compare the finished result before handoff.** Rerender the same matched view and compare it side by side with the target and the supporting views relevant to the changed parts. Compare landmark spacing, outline, visible details, color and material boundaries. Save the first and final renders under separate output directories such as `work/renders/baseline/` and `work/renders/final/`. Record the comparison paths, differences, corrections, and recheck results in the checklist. Report consequential gaps that remain due to source coverage, view uncertainty, or native piece limits.

When the target image shows a road, give it a dedicated comparison in both passes. Trace its visible centerline, bends, junctions, and endpoints. Compare width against nearby doors or buildings, and use supporting views to check slopes and level changes. Then match visible paving, curbs, walls, and planting along the route. Mark parts beyond the visible route as inferred where supporting views are unavailable.

#### Landmark layout check

**Review the landmark blockout.** Check the following within the requested scope. Record evidence and results in `work/reference_checklist.md`.

- **Align the plan.** Confirm the subject, version and scope. For a district or city, start with a map or overhead view from the same version. Match orientation and calibrate scale using common landmarks such as bridgeheads and junctions. Compare a matching overhead blockout by area. Check shorelines, waterways, ridges, main and secondary roads, open plazas, and the footprints, orientation and spacing of major buildings. If no plan exists, cross-check several viewpoints and flag inferred positions.
- **Verify elevation and form.** Use street, side and elevated views to check ramps, steps, bridge approaches and landings on each level. Match each major building to the reference and check floor count, roof profile, entrance and connections to neighbors. For a single building, focus on its outline, proportions and connection to the site.
- **Correct the blockout before detailing.** Compare the original and `ref_match` blockout side by side. Use overhead or side views to assess depth. Correct significant mismatches in terrain, road alignment, major building positions or silhouettes and inspect again. Seek missing evidence within the allowed sources. Mark unresolved relationships as pending and keep the requested layout. Reduce secondary decorations first if the budget is tight. Compare the finished build to the same originals. Assess visual similarity separately from geometry, counts and file readback.

**Check the evidence locally.** Run the commands below for the 3D landmark blockout or pre-edit baseline, then for the final result. The checker uses Pillow and shares the render manifest reader with `compare_vistas.py`. If dependencies are missing, retain originals, records and corresponding manual evidence, and mark the automated check pending. These commands read local files only.

~~~powershell
python -B scripts/check_landmark.py work/landmark.json --stage blockout
python -B scripts/check_landmark.py work/landmark.json --stage final
~~~

Record sources, versions, crops and matching views, control-point choices, coverage, tolerance rationale, differences and fixes in `work/reference_checklist.md`. Save the manifest below as `work/landmark.json` with paths relative to that file. Replace sample values with measurements. The blockout check can omit all `final` fields. Preserve the blockout evidence when checking the final build. Choose landmarks, points and tolerances in advance. Never loosen tolerances or remove outliers to pass.

~~~json
{
  "target": "Building entrance and reference version",
  "scope": "building",
  "pending": [],
  "blockout": "renders/baseline",
  "final": "renders/final",
  "views": {
    "ref_match": {
      "role": "detail",
      "source": "Original source, view angle or timestamp",
      "image": "refs/front.png",
      "sha256": "Lowercase hexadecimal SHA-256 of the reference image",
      "tolerance": 0.03,
      "blockout": {"sha256": "Blockout image hash", "review": "Observed differences and corrections"},
      "final": {"sha256": "Final image hash", "review": "Review findings and remaining inferences"},
      "points": {
        "Left doorpost base": {"reference":[0.21,0.83], "blockout":[0.20,0.82], "final":[0.21,0.82]},
        "Right doorpost base": {"reference":[0.79,0.83], "blockout":[0.80,0.83], "final":[0.79,0.83]},
        "Ridge peak": {"reference":[0.50,0.12], "blockout":[0.51,0.12], "final":[0.50,0.12]}
      }
    }
  }
}
~~~

- For districts, cities and multilevel sites use `scope=site`. Keep the main `ref_match` view. Add named cameras for independent `role=plan` evidence from a plan or elevated view and `role=height` evidence from the side or street. The main view can serve one of these roles. Use `detail` for local features. Add views for each additional area. Render named views with `--require-vista` into separate baseline and final directories. A single photo cannot establish absolute elevation. Put unresolved critical relationships in `pending` and record inferred minor details separately.
- Use unaltered source views. If cropping is necessary, retain the original and a crop record. Match the render aspect ratio. Choose at least three well-spaced, non-collinear corresponding points per view, such as a bridgehead, junction and building corner. Measure rightward and downward from the upper left and normalize by each image’s width and height. Error is the Euclidean distance between normalized coordinates. Set `tolerance` for each view based on image precision and purpose. After inspection, use `(Get-FileHash -Algorithm SHA256 FILE).Hash.ToLowerInvariant()` to obtain a lowercase hash and record the observations. Keep camera poses, focal length and cutaway state identical in both passes.
- Exit code 0 means the declared evidence is complete and within tolerance. Code 1 indicates excessive point errors or unresolved `pending` items. Code 2 indicates manifest, image, hash or camera errors. Fix any nonzero result and rerun. The tool cannot identify objects in images. Review the originals, point correspondence, uncovered districts and occlusion by eye.

## 3. Preventing Visual Artifacts

- **Z-Fighting / Coplanar Flicker**: When two upward-facing slabs overlap horizontally by more than a small seam, either trim the overlap edge cleanly or separate their top surfaces by `~10 mm` (`0.01 m`) so depth-buffer fighting cannot occur.
- **Material & Color Richness**: Build deliberate material and color variety across stone, wood, roof tiles, foliage, cloth, and warm lighting accents—avoid flat monochrome spans. When cloning slabs or rocks to patch gaps or build transition wedges, clone from an adjacent visible asset with matching material and color tint—never patch dark stone roads with raw bright white blocks, or warm sandstone cliffs with flat cool-grey boxes.
- **Terrain Distribution & Low Asset Repetition**: Distribute landforms, rock clusters, vegetation, and architectural dressing organically across varied elevations and sightlines rather than flat uniform grids. Break up repetition by combining multiple official prefab families, varying yaw/pitch/scale where physically natural, and pairing hero focal pieces with secondary and micro dressing.
- **Wall and cliff junctions.** Inspect the visible base at eye level. Where a change of surface looks pasted on, seat a plinth, vary the bank or group planting where soil would collect. Keep continuous joints on designed facades, clear paths and quiet backgrounds.
- **Intentional Art Direction**: Preserve deliberate stylized elements (such as floating mystical rock strata or multi-tier eaves) when they belong to the design intent; distinguish structural bugs from intentional fantasy geometry before editing.

### Standard Naming Prefixes (For Reliable Automated Audits)

`audit_scene.py` classifies entities using prefab catalog metadata first and entity names as fallback. Use clear semantic prefixes so `clipping`, `composition`, and `cutaway` checks never silently skip unnamed props (`prop_01`, `obj_a`):

| Role | Recommended Prefix | Role | Recommended Prefix |
|---|---|---|---|
| Terrain / ground / road | `ground_`, `road_`, `stair_` | Building / wall / roof | `house_`, `wall_`, `roof_`, `ceiling_` |
| Bridges & piers | `bridge_`, `pier_` | Openings | `door_`, `window_` |
| Railings & fences | `rail_`, `fence_` | Lighting | `lantern_`, `lamp_` |
| Foliage & rocks | `tree_`, `bush_`, `rock_`, `cliff_` | Street props & signs | `stall_`, `table_`, `crate_`, `sign_`, `awning_` |

## 4. Common Modeling Anti-Patterns & Composition Guardrails

Avoid the recurring failure modes observed in automated multi-scene builds:

- **No bare rectangular "cake-cut" bases or water tanks**: Never leave a single large box exposed as natural terrain, cliff plinth, or water body—break straight silhouettes with overlapping offset discs, stepped rock skirts, or perimeter reefs.
- **No "wedding-cake" stacked towers or thick-block walls**: Avoid uniform outward-flaring ledges on every tier of a tower/cylinder; express structure through taper, vertical seams, or slender spaced rings.
- **Seal underground shafts & cliffs with a solid outer shell**: Wrap deep pits or vertical cliff faces with an exterior fill volume so orbiting never reveals a hollow thin cylinder.
- **Plan a readable hierarchy.** When there is a landmark, use silhouette, location, negative space or local contrast to distinguish it. A low shrine can stand out against a quiet hill. Preserve deliberate low contrast, ordered repetition or multiple color groups when the brief calls for them. Test [shape](shape-language.md) and [light](lighting-and-atmosphere.md) separately.
- **Review heavy use of basic primitives against the intended style.** Modern-city scenes default to 3D basic primitives. Use the [primitive assembly guide](./primitive-building-and-dressing.md) to inspect facade depth, skyline variation, and street-level dressing. For other architectural or landscape scenes where primitives are incidental and `primitive_ratio` exceeds `60%`, check whether catalog assets improve the intended appearance or fit.
- **No stepped-cube gables, mansards, or arches**: Clip gable/side walls strictly below the exact roof slope plane (`z <= roof_z(y) - margin`), and keep bridge stair treads strictly above the arch intrados.
- **Regional roof curvature and clearance.** For curved Chinese roofs, use measured tile prefabs such as `20002144` and `20002143`. On `20002144` the main slope bows **above** the straight ridge-to-eave chord by about 0.12–0.25 of the rise. Only the final 10% of the eave turns up. A rounded dome misses this profile. Measure curved roofs and gables with `scripts/prefab_shape.py`. Keep gables and bargeboards strictly below the lower roof envelope `h_low(t)` in `roof_envelope`.
- **Two-point anchorage on every beam, lintel, brace, and rail**: Never leave horizontal rails, lintels, or underside struts terminating in mid-air; snap both endpoints inside supporting posts/walls.
- **No disc-pasted water, bare-stone planting, or placeholder bar "calligraphy"**: Never stack flat cyan discs on grass for streams/ponds, never plant bamboo/trees on bare stone slabs without planters, never simulate signboard calligraphy with blank yellow rectangles, and always seat standalone statues/Paifang on a dressed plaza/courtyard base.
- **Lighting & voxel QA hygiene**: Use `render_preview.py --lighting night|dusk` for night-market/lantern scenes and `--lighting overcast` for small-voxel pixel-art builds (prevents harsh 45° diagonal shadows from mimicking triangulated creases).
