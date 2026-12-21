# Routes & Capabilities

Choose the requested operation and artifact first, then choose the modeling approach and export backend.

## Choose an operation

| Operation | Required capabilities | Optional evidence or outputs |
|---|---|---|
| Plan a build or draft primitive components | A text assistant and [the supplied example](../examples/no-install/bench.json) | Follow [first run](getting-started.md#first-run) to choose a runtime for actual export. |
| Search the local Miliastra prefab catalog | Python and [Yuanxing or XingGou](getting-started.md#asset-libraries) | Blender plus the selected library's meshes for measured bounds or previews |
| Export or compare a `.gia` using `.request` or native components | Python and [the matching input for the selected backend](../scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md) | Blender if the source is `.blend` or the user wants previews |
| Make pixel art, a geometric mosaic, or voxels | [Native component mapping](./2d-primitive-art.md) or `scripts/voxel_art.py` | Blender for editable scenes or rendered previews. Python alone can export a prepared component list. |
| Build a prop, interior, level, or town | Blender and `scene_builder.py`. Add the official catalog and native display meshes when using prefabs. | Choose a GIA backend when the result needs export. Choose views and audit checks that answer the brief. |
| Refine a compatible `.blend` | Blender, a working copy and the companion request or embedded snapshot if applicable | Compare the affected values and untouched entities with the baseline. For `.gia` export, use the backend that supports the resulting structure. |
| Explicitly inspect or edit an existing `.gil` | [Optional GIL workflow](gil-editing.md) with Python 3.10+ and the specified base level | Export a separate verified copy only when requested. Ordinary GIA workflows never write GIL. |
| Update an existing `.gia` while preserving its structure | Matched baseline GIA, reference request, and readback report. Use Blender when extracting edits from `.blend`. | Verify the scope of supported edits in the [offline GIA guide](../scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md). |

## Build with native geometry

When a choice is needed, explain [the two libraries](getting-started.md#asset-libraries) before asking. Prefer Yuanxing for wider ID coverage and optional add-on support. XingGou uses the full ZIP's GLBs and default integer bindings only. Select it explicitly with `MILIASTRA_ASSET_LIBRARY_ROOT` before measuring and building. Use `--backend native --refresh` with a separate bounds file for each library and `use_plugin=False`.

Default to native 3D basic primitives for modern-city scenes. For other styles, start with the Miliastra asset library for props, structures, surfaces, and dressing. Use the [prefab cheatsheet](./prefab-cheatsheet.md) to find candidates and check their pivots. Inspect the important candidates in the intended view before deciding which parts need basic primitives to achieve the requested shape, appearance, or fit. Follow the brief when it specifies geometry, including pixel art or voxel builds that call for primitives. Temporary blockout masses can use primitives. Follow the [road and vegetation rules](../SKILL.md#assets-and-budgets) for final geometry. A primitive city can keep primitive roads when only the plants require a library.

In headless Blender, use `MiliastraSceneBuilder` and `build_and_save(...)` from `scripts/scene_builder.py`. The default `use_plugin=False, native_preview=True` uses the locally installed library. If discovery needs a custom path, set `MILIASTRA_ASSET_LIBRARY_ROOT` before measuring and building. The `build_and_save(library_dir=...)` override applies at build time, after the builder has placed its prefabs. Pass the [measured bounds](./prefab-cheatsheet.md#measure-prefab-bounds-and-silhouettes) to the builder for placement. Report `native_asset_entities`, `bbox_proxy_entities` and any warnings where visual fidelity matters. A proxy is a bounding box, so use evaluated native geometry for precise tight fits and grounding. The add-on is an optional alternative for measuring prefabs and making contact sheets. Keep the asset library local to the licensed installation.

For appearance, see [identity and field semantics](./backend-compatibility.md#2-prefab-identity--appearance-preservation). Native preview uses the `color_argb` high byte for blend strength with `6700` replace and `6701` multiply, and supports procedural previews for `6710` ice and `6711` petrified. Per-appearance collections share meshes while holding their own materials. WebGL and Blender can differ for custom native tint, fills and opacity. See the [geometry and visual QA guide](./geometry-and-visual-qa.md) for previews.

Keep embedded scene snapshots line-broken between entities. Very long single-line Blender text blocks slow down large scenes. The serializer keeps parsed data equivalent.

### Use prefabs from dynamic-unit categories

Search the whole catalog for buildable geometry, including gameplay devices, flow objects and miscellaneous models such as whitebox solids. The editor lists these under dynamic units. For a fixed build, use any suitable placeable prefab with a standalone static representation. For example, use the shape of a wooden windmill as part of a structure. [Official prefab library guide](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhwp5h9d4h3e)

Place the actual prefab ID with `builder.prefab(...)` or `builder.fit(...)` and use the default plugin-free static export. For a Python-only build, supply the IDs in `components.json` with `static: true`. When basing the build on a placed dynamic instance, carry over its prefab ID, world transform, and supported appearance and collision fields to the new static instance. This builds fixed visual geometry. Movement, gameplay components, and node-graph attachments depend on dynamic instances.

## Budget and export mode

Use **500 placed objects** as an initial estimate for a complete new scene. Adjust for size, viewing distance, deliberate open space and the chosen assets. Reserve enough for usable connections, backs and transitions. A smaller complete design can finish below the estimate. Do not add hidden objects or scatter filler to meet it. Explicit counts, project caps and edit scope take priority. The following figures are planning examples.

| Scene | Typical entities |
|---|---:|
| Standalone prop | 20–100 |
| Complete courtyard or cottage scene | around 500 |
| Block or small town | 500–1,200 |
| Landmark district | 1,000–2,500 |
| Large landscape, city, or island | 2,000–4,000 |

- `classic` and `unlimited` are add-on payload modes. Default to `unlimited` and treat 200 items as the `classic` planning ceiling. `build_and_save` warns about `classic` overages and records the requested mode, actual mode, and any add-on fallback. Check the actual mode against the request before delivery.
- The plugin-free builder records `export_mode` in the snapshot. Offline GIA structure follows the selected `prefab`, `static` or `grouped` backend. The export CLI accepts `--export-mode` only with `--blend --plugin-extract`. A `classic` label alone does not enforce a count or verify client compatibility.
- For a cap on source objects use `build_and_save(..., budget=N)` and run the integrity check with `--request FILE --budget N --budget-scope entities`. For a whole-request cap use `--request FILE --budget N`. For a GIA cap include generated hosts. A 999-part prefab has 999 decorations and one host, or 1,000 records in the readback. Client performance and upload requirements still apply.
- For the default scene count, verify the number of placed instances using `checks.integrity.request_counts.entities` in the audit with the final `.request`. Record the actual placed count in the internal acceptance notes. The audit reports `budget_scope` and `budget_count` when a cap is set. A request with 200 entities and one light counts as 201 under the default request scope and 200 under the entities scope.
- For a single prop, decorative asset or standalone building set `asset_kind="single"`. Auto export uses one static prefab with an empty host and 1–999 decorations. Larger builds and scenes default to independent static entities. Use groups when the target needs host and decoration hierarchy. Use a matched-baseline update for existing data that must stay structurally intact. Turn to the [offline GIA guide](../scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md) for commands and supported fields.
