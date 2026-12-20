---
name: miliastra-crazyworld-3d-modeling
description: >-
  Build, refine, audit, and export geometry for Genshin Impact Miliastra Wonderland
  with the CrazyWorld skill. Use for native prefab lookup and setup, Blender scenes,
  props, buildings, levels, pixel or voxel art, folded paintings, visual matching,
  geometry checks, and GIA export or readback, including reusable static prefabs.
  Inspect or edit an existing GIL level save only on explicit request. General
  Blender work, Lua, and gameplay nodes have separate workflows.
---

# CrazyWorld 3D modeling for Miliastra Wonderland

Choose the workflow by the requested result. Read only the sections relevant to the task. Resolve script paths from this skill directory. Treat original inputs as read-only and edit working copies.

## Getting started without installed software

1. **Start with the deliverable.** Concepts, assembly steps, palettes, part estimates and [primitive JSON drafts](examples/no-install/bench.json) need only text. Skip setup and environment checks for these tasks. JSON uses center coordinates in meters with Y up. Blender's `builder.box` takes six bounds with Z up. See [dimensions and export](references/getting-started.md#first-run). If file output is unavailable, provide text the user can save. State what remains unexecuted or unverified.
2. **Check only required tools.** A primitive GIA needs the full skill folder and Python 3.10+ with its standard library. For projects and renders, locate Blender first and reuse its Python when possible. Official prefab lookup requires an index. Accurate previews also need display meshes. For an unknown environment, run `scripts/doctor.py` with an available Python interpreter. Follow [first-run troubleshooting](references/getting-started.md#first-run) for missing dependencies. A missing `official_prefab_blender_library.json` does not block unrelated work.
3. **Offer relevant choices.** Explain what is missing and which output depends on it. Offer a no-install plan, installation of only the required tools, or an existing tool or asset path. Act within existing authorization and ask before installing anything else. If installation is declined, complete independent work and keep track of pending deliverables. Retest after setup or relocation and resume the task. Obtain approval before replacing a requested prefab with primitives.

### Prefab libraries

- **Interactive Blender editor.** For manual placement, coloring, GIA export or editing a GIL copy in Blender, use the [session-only Yuanxing panel](references/blender-editor.md). Its library and configuration are local to the launch. Ordinary headless builds do not need this panel.

- **Look up only what you need.** Use `python -B scripts/search_prefabs.py --role stair` for a category, `--query` for a name in the installed catalog or `--id` for an exact ID. Locate libraries with `python -B scripts/doctor.py --skip-blender-probe --json`. Pass `--library "PATH"` for a custom location. For measurement or preview, use the full diagnostic to check Blender 4.x or 5.x, `prefab_catalog` and `native_meshes`.
- **Honor the user's choice.** When both libraries satisfy the task, prefer Yuanxing. Use XingGou if it is the only suitable one. Respect a specified path or library and ask before switching.
- **If a required or default library is unavailable, ask first.** Report what was checked. When no provider is specified, offer setting up Yuanxing Tools first as the recommended option, followed by providing a local path or using the full XingGou distribution as applicable. Explain [coverage, account requirements and downloads](references/getting-started.md#asset-libraries). Until the user chooses, continue independent work only. Do not install, download, switch to primitives or deliver proxy boxes. Skip selection for offline exports from existing lists, 2D primitive artwork and primitive builds that need no native vegetation.
- **Verify the selected library.** For Yuanxing, follow sign-in prompts and prepare the Blender environment. For XingGou, choose the full ZIP, point `--library` at the extracted `XingGou` directory and use `use_plugin=False`. Local string identifiers cannot serve as game IDs. Confirm `prefab_catalog.provider` and the target IDs before measuring. An index alone supports lookup. Proxy boxes cannot establish actual silhouettes.

## Keep review data local

- Filter by file name, size, text and diagnostic summaries first. Keep full logs, catalogs, project data, Base64 and HTML with embedded models local. Return counts, key findings and necessary errors. Aggregate batches locally and wait for the same run to finish.
- During research, blockout, refinement and delivery, start each review with one bounded contact sheet and add a crop if necessary. [Skip previously reviewed images by hash](references/geometry-and-visual-qa.md#low-traffic-review). Inspect full-resolution areas for seams, text and color differences. Retain the original renders and full review coverage.
- Record cameras, image hashes, observations, open questions and the next action. For handoffs, resumption and stage changes, share concise notes and paths. Reuse reviewed images. If output loops or context repeatedly compresses, stop the repeated step and resume from the written record.

## Choose the task

| Request | Start here | Completion criteria |
|---|---|---|
| Concept or part estimate | Use [shape language](references/shape-language.md) to derive silhouettes and openings from use | Provide distinct designs, counts, reduction order and checks still needed. Stop here for text-only work. |
| Read-only project comparison | [Compare matched views](references/art-comparisons.md) and [measure occlusion](references/visibility.md) as needed | Keep inputs intact, save diagnostics separately and report differences with evidence per view. |
| Find or select assets | Search the local index as above. While waiting, consult the [prefab guide](references/prefab-cheatsheet.md). | Distinguish example candidates from local results and cite the dimensions' source. Measure meshes for precise fits. |
| Explicit request to inspect or edit a level save | [Inspect the specified GIL](references/gil-editing.md) read-only first | For inspection, stop at the report. For edits, preview the changes, save a new copy and compare its readback. Preserve the original. |
| File export or verification only | Check input and backend using the [offline GIA commands](scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md) | Compare the actual file to the source. Skip scene construction, image research and rendering. |
| Screenshot critique | Inspect supplied images and any relevant crops, then use the subject guide below | Identify the affected parts, fix order and review angle. Leave files unchanged. |
| Local refinement | Record permitted objects and attributes. Save a pre-edit view, or use the source image alone and flag inferred dimensions. | Stay within scope. For recoloring, lock geometry and lighting, list occlusion separately and recheck adjacent views and untouched objects. |
| Match a landmark, picture or specified design | Follow the reference workflow below, then the relevant subject guide | Compare the target, blockout or pre-edit view, and final result. Separate observations from inferences. |
| Original build | Choose the subject and viewing position, then the subject guide | Validate one representative group before repeating it. Deliver the requested files. |

**Named places default to reference matching.** Treat an identifiable real or in-game location, district, building or scenic site with available imagery as a match request. “Build Liyue Harbor” qualifies even without an attachment or the word “replica.” A style-only request such as “design an original harbor in the style of Liyue” calls for an original layout. For a partial redesign, preserve relationships outside the requested area. Material and part limits do not change the task type.

**Use the available evidence first.** Follow the [reference workflow](references/scene-craftsmanship.md#reference-driven-layouts). Inspect supplied images and projects. Reuse them when they cover the relevant views and details or support a narrow change. Search and inspect further sources only for missing evidence about the subject, style or target and within the user's source limits. For local-only work, identify details that remain uncertain.

For a match, record the primary image, supporting views, evidence and open questions in `work/reference_checklist.md`. Lock the `ref_match` camera for 3D or the crop for 2D. For a specific 3D landmark, prepare `work/landmark.json` using the [landmark layout check](references/scene-craftsmanship.md#landmark-layout-check). Run `scripts/check_landmark.py` at both blockout and final stages. Check original images, control-point errors, cameras and unresolved items. Claim a match only with complete evidence.

**Source selection.** When online research is needed, search in Chinese first on Miyoushe, Bilibili, the official mainland China Teyvat map and Bilibili BWIKI. Stop when coverage is sufficient. Consult other regions selectively for remaining gaps.

**Capability limits.** [Check the environment](references/getting-started.md) and smoke-test unfamiliar backends or large builds first. If commands cannot run, provide a plan or ready-to-run script. If rendering works but images cannot be inspected, retain the images and measurements and mark visual review pending. Identify bounding-box proxies when meshes are missing. Continue independent measurement and preparation when a reference is inaccessible. Explain the gap and ask only when the missing information would affect the result.

## Choose a subject guide

For mixed scenes, start with the part being changed. For example, use the interior guide for a lobby palette change in a mountain inn.

| Subject | Read first | As needed |
|---|---|---|
| Single props, vehicles, furniture and sculptures | [Survey craft silhouette and part breakdown](references/hero-props.md) | [Measured furniture and structural assemblies](references/prefab-assemblies.md) |
| Buildings, streets and modern cities | [Architecture and color](references/building-art-direction.md) | [Palette variations](references/building-art-cases.md) and [multi-building layout and repetition](references/macro-worldbuilding-guide.md) |
| Interiors, levels and accessible buildings | [Interior focal points and palettes](references/interior-art-direction.md) | [Routes, cutaways and test sections](references/gameplay-and-interior-guide.md) |
| Landscapes, photo spots and gardens | [Scenic composition](references/scenic-composition.md) | [Native prefab combinations](references/scenic-prefab-recipes.md) |
| Roads, terrain and playable paths | [Roads and terrain](references/roads-and-terrain.md) and [rail joints](references/roads-and-terrain.md#railing-joints) | [Review in travel order](references/geometry-and-visual-qa.md#follow-the-players-route) |
| Primitive builds or strict part limits | [Primitive assemblies and details](references/primitive-building-and-dressing.md) | [Scene prompts](references/primitive-scene-prompts.md) |
| Image fitting, cutouts, background repair and folded paper art | [Layer fitting and folding](references/folded-painting.md) | Check projection from the matched view and contact from the side. Preserve identifying details when reducing counts. |
| Pixel art, geometric art and voxels | [2D primitives](references/2d-primitive-art.md) or `scripts/voxel_art.py` | Verify orientation, occlusion order and count after merging. |

## Art direction and review

**MUST** covers the requested scope, budget, function, references and export constraints. **DEFAULT** applies where the user has left a choice open. A **HEURISTIC** identifies something to inspect. Adapt heights, colors, densities and counts in each **EXAMPLE** to the task.

Record the permitted changes, budget, main viewpoint, moment of reveal, two identifying cues and areas to leave open. For longer projects, record evidence paths and the next action after each pass. For example, a bridge approach might reveal a long eave above a strip of water, with the tea setting visible only inside the pavilion. Keep the route and water to the right clear.

| Stage | Work | If the result is unclear |
|---|---|---|
| Concept | Turn actions into masses, openings and rhythm with [shape language](references/shape-language.md). Consult [regional styles](references/region-style-guides.md) or [modeling precedents](references/modeling-cases.md). | If only color differs, vary the massing or spatial arrangement. |
| Blockout | Use the [minimal build](references/getting-started.md#build-a-small-scene) and [scale and structure](references/scene-craftsmanship.md) guides. Measure eye height from the standing surface. Set cameras with `b.add_vista(...)`, save and render separately. | Inspect thumbnails for occlusion, silhouette and negative space. Plan roads with terrain and reveal the next step before a turn. Pass the [landmark layout check](references/scene-craftsmanship.md#landmark-layout-check) before fitting or dressing a landmark. |
| Fit | Build one bay, entrance, furniture group or complete route segment. Check function from the front and thickness and joints from the side. | Fix this group before repeating it. Keep structural rhythm and vary openings at decision points. Use per-zone functions and meaningful prefixes in multi-zone scripts. |
| Color and dressing | Apply [lighting, atmosphere and signs of use](references/lighting-and-atmosphere.md) to specific surfaces. Check hierarchy and access using the [decoration review](references/decoration-review.md). | Hide the most conspicuous group temporarily and [compare from a locked camera](references/art-comparisons.md). Change one cause at a time and undo ineffective edits. |
| Finish | Review affected main views, adjacent angles, rear views and close-ups. Compare matched builds to the original again. | Return to the player view if a design works only in close-up or display lighting. Stop dressing once the brief is met. |

## Optional level-save editing

Use [GIL editing](references/gil-editing.md) only on an explicit request concerning an existing `.gil`. Ordinary modeling, prefab creation, map generation and GIA export leave saves untouched. Check supplied files before asking for a missing or ambiguous source. Use `scripts/edit_gil.py` for inspection, new static prefabs, reuse of decorated empty-model prefabs, placement, scenery, movement and filtered deletion of static instances. Removing an instance retains its library template. Never infer permission to delete a template from a placement edit.

For multiple steps or advanced edits, use `scripts/gil_tools.py` with a reviewed JSON plan. Choose [openGil](references/gil-opengil.md) for library operations, instance reuse, transforms, color, attachments and variables. Choose [Miliastra MCP](references/gil-mcp.md) for prefab properties, terrain, environment, lighting, cameras, spawn, components, gameplay and UI. These dependencies are optional and local. Inspect the exact matches, preview the whole plan, write a new copy and verify it by replay. Report any tool or version limits. No game launch is required.

## Single objects and scene export

For a fixed object placed as a unit, such as a decoration, piece of furniture, sculpture, painting, vehicle exterior or standalone building, pass `asset_kind="single"`, `"prop"` or `"building"` to `build_and_save`. In JSON, set the top-level `asset_kind` and `name`. For an older list, use `--asset-kind single`. The default `auto` backend uses the final part count.

- **1–999 parts inclusive** produce **one reusable static prefab** by default. Use empty model `10005018` as the host. Every part is a direct decoration and the host counts separately. Put the placement pivot at the origin, usually at the bottom center. [Verify the asset type, links in both directions and counts](scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md#static-prefab).
- **Over 999 parts**, preserve all parts as independent static entities by default. For a mandatory single prefab, reduce the count to fit and enforce `--backend prefab`. Never truncate the build or report several hosts as one prefab.
- **Multi-object scenes, districts, terrain and levels** default to independent static entities even at low counts. Respect the requested format, dynamic behavior and existing hierarchies.

## Assets and budgets

- Default to native 3D primitives for modern cities. For other styles, search the installed library first, including [fixed models in dynamic unit categories](references/routes-and-capabilities.md#use-prefabs-from-dynamic-unit-categories). Use primitives where allowed for unsuitable non-road parts. If the default library is missing, follow the selection workflow and obtain approval before switching to primitives. Respect explicit material requests.
- **Choose roads by the overall build method.** In library-built maps, use native library pieces throughout the road network, including bedding, branches, bridges, ramps, step transitions, curbs, corners and hidden seams. Avoid primitive or voxel infill, concealed supports and collision pads unless the user permits mixing in that area. A primitive scene using a library only for vegetation can retain primitive roads. See [roads and terrain](references/roads-and-terrain.md) and the [native slab corner](examples/native-corner/build.py).
- **Use native library vegetation in 3D scenes**, including trees, shrubs, flowers, grass, vines and potted plants in modern cities and primitive scenes. Follow the library selection procedure if missing. Use voxel plants only where explicitly requested. Plants depicted in 2D artwork require neither library selection nor 3D vegetation checks.
- **Plan planting surfaces before placing roots.** Use continuous grass-topped rocks in woodland and leave tree pits in paved areas. Place root footprints on exposed grass or soil, clear of bare rock, edges, roads and steps. For each custom ground plant, prefix exactly one part touching the ground with `Rooted·`. Use `Foliage·` for its other parts and for custom plants without ground roots.
- **Before bulk placement and again before delivery**, [review vegetation](references/planting.md) by zone for both native and voxel plants. Check IDs, meshes, intersections, clearance, occlusion and collision. Count only ground plants. Pass `--request FILE --expected-plants N` using the independent planting plan. Inspect `grounding.planting_candidates`, record supporting asset IDs, fix issues and recheck.
- **Dress urban scenes from the player's viewpoints.** Prioritize the main street and blocks visible from above. Simplify distant areas. Consider buildings and storefronts for unused paved areas. Place plants according to region and growing conditions, and disable their collision. See [urban gaps and planting](references/building-art-direction.md#open-spaces-and-planting-on-the-block).
- Measure unfamiliar prefabs and tight fits with `scripts/prefab_bounds.py`. Pass the scene measurements to `MiliastraSceneBuilder(bounds_path=...)`. Use `b.fit(...)` for upright or yaw-only height placement. Check tilted pieces, doorways and supports on the transformed mesh. See [backend compatibility](references/backend-compatibility.md) for rotation, materials, transparency, collision and climbing.
- **Dress groups by use.** Establish [district identity and building layers](references/macro-worldbuilding-guide.md#district-identity-and-building-layers) and [select assets by function and mounting point](references/decoration-review.md#choose-props-by-use-and-mounting-position). Track group IDs and main pieces for recurring stalls, seats and similar groups. [Check repeated layouts along the route](references/dressing-repetition.md) and [review each group](references/decoration-review.md#arrange-groups-and-run-three-checks). Keep patterns supported by the original or needed for navigation.
- **Check whole buildings for repetition.** Compare neighboring blockouts side by side before placing many buildings. Inspect massing, ridges, entrances and bay spacing. Assign a unique ID to each [assembled building](references/macro-worldbuilding-guide.md#assembled-building-review). Check coverage and candidates after fitting, before dressing and before handoff. Color, signs, rotation or floor count alone cannot establish a distinct design. Retain documented repetition in matched layouts.
- Default to at most two uses of the same whole-building prefab. Separate them in sightlines and vary the silhouettes. Preserve intentional repetition in regular districts. Start estimates for a full new scene at 500 parts and adjust for visible needs. Keep intentional empty space. [Check budgets and export mode](references/routes-and-capabilities.md#budget-and-export-mode) separately for source entities, the whole request and the actual GIA. With `--request FILE`, use `--budget N --budget-scope entities` for source entities or `--budget N` for the whole request.

## Verification and delivery

**Match checks to the requested files.** For a new or revised 3D model, always reopen the project, audit geometry and visually inspect the result. Default to the full package. For a narrower request, generate the requested outputs and necessary internal evidence only. A Blender-only request skips GIA export, GIA readback and browser testing. For read-only work, drafts and file-only exports, use the task scope above. The player checks in-game import, controls, collision feel and performance. Locally verify collision settings, paths, clearance and player views.

1. **Confirm the final version.** Retain sources in the working directory. Check the subject, scope, assets, counts, mode and special requirements. Reopen the editable `.blend` and compare dependencies, visible meshes, appearance and transforms with the source list. Default to plugin-free `unlimited` mode for new static content. Select the backend as above. For hierarchies or retained IDs, choose grouping or a matched baseline using the [offline GIA guide](scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md). For GIA, check T1 source data, T2 writing and T3 readback of the actual `.gia` against the final `.request`. Explicitly select the matching `--backend` for new static, grouped or prefab files.
2. **Audit geometry and composition.** Follow the [audit and render commands](references/geometry-and-visual-qa.md) for all five checks, `integrity,grounding,coplanar,clipping,composition`. Pass `--scene-scale interior`, `gameplay` or `prop` for those subjects. Inspect coverage, truncation, proxies and all candidates. For multiple buildings including assemblies, pass `--expected-assemblies N` from the independent assembly list. Reconcile each building and resolve omissions, unreviewed groups and unsupported cloning. Use `--require-complete` on the final audit. Inspect `acceptance.blockers` and `acceptance.review`, collision, supports, unclassified and skipped items. Verify `roundtrip.preview` for plugin-free projects. Preserve older originals without display fingerprints. Rebuild a copy from the original list and verify visible geometry against it. Reserve `--expected-float` for intentionally suspended objects.
3. **Inspect the result.** Use `render_preview.py --require-vista NAME` for key cameras. Examine overviews, player views, rear views, close-ups and special cameras in batches. [Compare locked views](references/art-comparisons.md) or [locate obstructions](references/visibility.md). Compare the finished reference match to the original from the same viewpoint. All outputs must come from the same scene revision.
4. **Test WebGL when included.** Use `scripts/export_webgl_preview.py` with default options to embed the model and runtime in one `preview.html` regardless of size. Copy the HTML alone to an empty directory and open it offline with `file://`. Test automatic loading, framing, orbit, zoom and camera presets. On multilevel or hilly sites, visually confirm a `spawn` or `--eye-vista` camera on a walkable surface. The viewer must work without file selection, a network or a server. Fix and retest loading failures or material and framing errors that materially affect the view.
5. **Require evidence for every applicable check.** `coverage.complete` only confirms that all five checks ran. Record coverage, candidate decisions, reference and final visual review, and the delivery decision separately. Missing or failed checks, truncated reports, unseen views, unexplained warnings and unresolved defects block handoff. Correct the source, regenerate affected outputs and recheck. For false positives and intentional joints, retain mesh or view evidence covering every affected object. Sampling, a zero exit status, one successful readback or blanket exemptions cannot establish overall acceptance. Continue while fixes are possible. If genuinely blocked, identify the blocker, retain working files and withhold unverified deliverables.

**Level saves.** For requested edits, provide the verified new `.gil` copy and briefly explain changes, preservation of the original and client test status. For save-only tasks, follow the save guide. Apply the relevant modeling checks to any new or modified 3D model. Include other files as requested.

**Default full package.** Adjust to the user's request. Link only verified deliverables with short labels.

- Final screenshots or renders, usually 3–5, prioritizing the overview, player view and representative details.
- A `.gia` verified by readback against the source.
- An editable `.blend` that reopens successfully.
- A self-contained `preview.html` that opens with a double-click.

Keep `.request`, separate `.glb` files, JSON, scripts, blockouts, debug images, reports and notes in the working directory unless requested. Record counts, export mode, whole-building prefab and variant statistics, findings and review evidence internally, including data requested by the subject guides.

For skill maintenance, see the [regression tests](tests/regression/README.md).
