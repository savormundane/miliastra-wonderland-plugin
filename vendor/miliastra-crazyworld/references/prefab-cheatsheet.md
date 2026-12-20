# Verified prefab guide

The tested Yuanxing catalog contained 2,950 prefab IDs. It uses generic Chinese asset names. Searching for Liyue by its Chinese name returned 0 matches, even though the catalog contained suitable roofs, doors, lanterns, bamboo and pines. The English labels below describe the pieces. Look them up by numeric ID with `python -B scripts/search_prefabs.py --id 20002144`. Measure unfamiliar pieces before relying on their dimensions.

> The measured bounds in Sections 1–3 use evaluated Blender world-space meshes at scale `(1,1,1)` and rotation `(0,0,0)`, in `(X, Y, Z_up)` coordinates. Sections 4–8 list catalog dimensions.
>
> **Pivot semantics (`pivot_kind`)**: Every prefab falls into one of four Z-origin classes: `bottom` (`|lo.z| ≤ 0.06`), `top` (`|hi.z| ≤ 0.06`, hanging props like `20001172`), `center` (`|lo.z + hi.z| ≤ max(0.1, 0.1·h)`, slabs/rails/primitives), or `offset` (buried roots/foundations). Use `scene_builder.fit(..., anchor="bottom"|"center"|"top")` to place a measured prefab.
>
> **Tinting (`custom_color_enabled`)**: In Blender's native prefab preview, replace (`6700`) at full ARGB blend strength gives affected base colors the same tint. Multiply (`6701`) or a lower blend strength retains more of the original color variation. Inspect detailed foliage and buildings after tinting. See [appearance fields](./backend-compatibility.md#2-prefab-identity--appearance-preservation) for game and preview differences.
>
> **Check the silhouette.** Catalog names and axis-aligned bounds can hide the true profile. The three stone gable pieces (base `20001330`, variant 2 `20001331`, variant 3 `20001332`) and wooden variant 2 (`20001368`) all have **right-triangle profiles** (`extruded_right_triangle`). The vertical leg faces local `+Y` and the hypotenuse descends to `-Y`. For a symmetric gable, use two mirrored pieces with the vertical legs meeting at the ridge centerline (`±half_w/2`, yaw `0°` and `180°`). Inspect silhouettes and curved roof envelopes with `scripts/prefab_shape.py` before fitting the gable beneath the tiles.

## Shortlist by visual role

From the skill root, run `python -B scripts/search_prefabs.py --art-role frame --json`. This index covers 32 prefabs from the [scenic recipes](scenic-prefab-recipes.md) and [puzzle room](room-entry-example.md). It returns only items found in the installed catalog. Use `--role` for a general category. Omit `--art-role` to search beyond this shortlist.

| Goal | `--art-role` | What to check |
|---|---|---|
| Separate distant forms and identify landmarks | `ridge`, `landmark` | Compare height, width and pivot. The windmill blades and tower are separate parts. |
| Frame a view or mark an entrance | `frame`, `threshold` | Check the actual gap under the canopy or through the doorway, and which end of the stairs is higher. |
| Meet a bank, cross water or create a stopping point | `shore`, `crossing`, `overlook` | Check support at both ends, depth into the bank and visibility over the railing. |
| Arrange vegetation, color accents and water | `canopy`, `accent`, `water` | Check foreground occlusion, light attachment points and which effects can be verified locally. |

After measuring, pass `--bounds work/bounds.json` to read `measurement.size`, `pivot` and `measurement_backend`. Missing measurements appear as `null`. The `size_xyz` value and dimension filters still use catalog metadata. The suggested roles come from examples. Inspect the mesh for orientation, openings and physical contact.

## Measure prefab bounds and silhouettes

Use `$skill` and `$blender` from the [small scene example](./getting-started.md#build-a-small-scene). Run measurement and build commands from the same scene working directory. If the catalog is in a custom location, set `MILIASTRA_ASSET_LIBRARY_ROOT` to its library directory before running both commands, so placement and preview resolve the same library. Quote comma-separated `--ids` in PowerShell so commas are not parsed as an array:

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python "$skill/scripts/prefab_bounds.py" -- --ids "20001008,20002144" --refresh --out work/bounds_measured.json
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python "$skill/scripts/prefab_shape.py" -- --ids "20001332,20002144" --out work/shape.json
```

`prefab_shape.py` classifies evaluated silhouettes (`box`, `extruded_right_triangle`, `extruded_isoceles`, `extruded_curve`, `freeform`) and emits `roof_envelope` (`t=0` ridge to `t=1` eave, normalized `[h_low, h_high]`) for curved roofs such as `20002144`. Keep gable walls, bargeboards, and soffits strictly below `h_low(t)` rather than a straight ridge-to-eave chord.

The command records bounds, pivot and `measurement_backend` in the project file. Pass `--refresh` for a critical fit or when the library changes. Without it, IDs in the project file or bundled seed are reused. Missing display meshes are listed under `no_mesh` with a reason and a nonzero exit status. For add-on calibration, pass `--backend plugin --refresh` and use a separate output file when comparing both measurements.

Load the saved file when you create the builder. Use one measurements file per scene.

```python
builder = MiliastraSceneBuilder("Example scene", bounds_path="work/bounds_measured.json")
builder.fit("prop", "Fitted prefab", 20001008, 0.0, 0.0, z_ref=0.0, anchor="bottom")
```

Setting `MILIASTRA_BOUNDS` to the measurement file path before launching Blender also works. An explicit `bounds_path` takes precedence. `fit()` uses the measured bounds at zero rotation. `w`, `d` and `h` set local dimensions before yaw, while `x` and `y` place the prefab pivot. `anchor` aligns the measured bottom, center or top to world Z. For tilted prefabs or a tight horizontal fit, check the transformed native mesh.

## 1. Colorable native primitives

All support official `appearance.custom_color_enabled` + `color_rgb` via `scripts/scene_builder.py` (`MiliastraSceneBuilder`):

| `prefab_id` | Name | Evaluated Size (`X×Y×Z m`) | Local Bounds | Typical Use |
|---|---|---|---|---|
| `10009001` | Cuboid | `1.00 × 1.00 × 1.00` | `[-0.5, +0.5]` all axes | Walls, beams, trim, plinth aprons, flagstones, coping, plaques |
| `10009008` | Cylinder | `1.00 × 1.00 × 1.00` | `[-0.5, +0.5]` all axes | Round pillars, stone column bases, posts |
| `10009002` | Sphere | `1.00 × 1.00 × 1.00` | `[-0.5, +0.5]` all axes | Roof ridge pearls, gate pier finials |
| `10009004` | Triangular prism | `0.87 × 0.75 × 1.00` | centered | Gable triangles, eave wedges |
| `10009009` | Cone | `1.00 × 1.00 × 1.00` | `[-0.5, +0.5]` all axes | Spire caps, lantern roofs |

## 2. Liyue and East Asian architecture

| `prefab_id` | Name | Evaluated Size (`X×Y×Z m`) | Pivot & Orientation Notes (Verified in Blender) |
|---|---|---|---|
| `20002144` | Tiled roof 3 | `5.00 × 2.30 × 3.20` | Stepped curved dark-slate tile slope (`extruded_curve`). `Z=[0, 3.2]`, **HIGH ridge at `Y=-1.12`**, LOW eave at `Y=+1.18`. Main tile slope bows **above** the straight chord by `+0.12–0.25` rise, with upturned eave tip in the final 10%—use `prefab_shape.py` `roof_envelope` when fitting gables underneath. Use `yaw=0` for Back (`+Y`) slope, `yaw=180` for Front (`-Y`) slope. |
| `20002143` | Tiled roof 2 | `2.30 × 2.30 × 3.20` | Matching curved hip corner. **HIGH apex at `(0, 0, 3.2)`**, LOW eave in `(-X, +Y)` at `yaw=0`. GIL yaw rotates clockwise from top: `0°=(-X,+Y)`, `90°=(+X,+Y)`, `180°=(+X,-Y)`, `270°=(-X,-Y)`. Swap `sx`/`sy` on `90°`/`270°` when non-uniformly scaled! |
| `20001832` | Wooden door 2 | `2.80 × 0.50 × 3.20` | Authentic Liyue carved double lattice door with gold hardware. `Z=[0, 3.2]` (base flush). |
| `20001833` | Wooden door 3 | `1.20 × 0.23 × 2.90` | Single carved lattice door. `Z=[0, 2.9]` (base flush). |
| `20002135` | Wooden window 3 | `1.00 × 0.10 × 1.80` | Dark-wood arched lattice window. `Z=[0, 1.8]`. Rotate `yaw=90` for side walls. |
| `20001307` | Square stone platform 2 | `5.00 × 5.00 × 0.40` | Crisp cut bluestone slab. `Z=[-0.2, +0.2]` (origin at vertical center). Tile edge-to-edge to avoid coplanar overlap. |
| `20002151` | Stone stairs | `4.20 × 2.65 × 1.30` | Stepped stone stair flight. `Z=[0, 1.3]`, **HIGH top step at `-Y`**. Use `yaw=180` to climb toward `+Y`. |
| `20001313` | Stone guardrail | `2.50 × 0.50 × 1.00` | Clean bluestone low wall. `Z=[-0.5, +0.5]` → place at `Z=0.50` for flush `Z=[0, 1.0]`. |
| `20001172` | Lantern | `0.36 × 0.42 × 1.40` | Authentic Liyue red silk tassel lantern. **Origin at TOP** (`Z=[-1.38, +0.03]`): hangs downward from eave beam! |
| `20001015` | Stone streetlight 2 | `0.76 × 0.76 × 2.84` | Tall carved stone pillar lantern. `Z=[0, 2.84]` (base flush). |
| `20001014` | Stone streetlight | `1.10 × 1.02 × 1.30` | Low garden stone lantern. `Z=[-0.09, +1.22]`. |

## 3. Courtyard landscapes and props

| `prefab_id` | Name | Evaluated Size (`X×Y×Z m`) | Pivot & Grounding Notes |
|---|---|---|---|
| `20002184` | Bamboo 2 | `3.31 × 3.30 × 10.16` | Liyue bamboo clump. Clean base at `Z=[0, 10.16]` (prefer over `20001003`, whose root goes to `Z=-2.52`). |
| `20001198` | Tree 3 | `4.42 × 3.13 × 4.71` | Authentic Liyue gnarled pine tree. `Z=[-0.12, 4.59]`. Also scales nicely (`0.32`) for potted bonsai! |
| `20001199` | Tree 4 | `4.49 × 4.70 × 4.14` | Delicate jade-leafed courtyard tree. `Z=[-0.02, 4.13]`. |
| `20002634` | Rock | `2.00 × 2.45 × 1.19` | Warm Liyue terracotta/ochre garden rock. `Z=[-0.07, 1.12]`. |
| `20001187` | Shrub 3 | `2.29 × 2.22 × 1.58` | Compact garden shrub. `Z=[-0.11, 1.47]`. |
| `20002331` | Potted landscape | `2.70 × 2.33 × 1.04` | Hexagonal carved stone planter. `Z=[+0.02, 1.06]` → place at `Z=-0.02` to seat flush. |
| `20002242` | Stone planter | `1.07 × 1.09 × 1.53` | Carved stone pedestal flower pot. `Z=[0, 1.53]` (base flush). |
| `20001510` | Bamboo bench | `1.39 × 0.34 × 0.53` | Liyue bamboo bench. `Z=[-0.02, 0.51]`. |

## 4. Mondstadt tavern architecture

> Note: Bounds in Sections 4–8 come from **catalog display metadata**; run `scripts/prefab_bounds.py` before tight fits or anchor placement.

| `prefab_id` | Name | Catalog Size (`X×Y×Z m`) | Typical Use |
|---|---|---|---|
| `20001844` | Pitched roof | `5.00 × 4.43 × 2.67` | Pitched Mondstadt slate/blue-tile roof section |
| `20002223` | Timber house roof | `3.02 × 4.86 × 2.23` | Dormer / half-timbered gable roof cap |
| `20002070` | Stone chimney | `0.97 × 0.94 × 2.93` | Carved stone chimney cap |
| `20002197` | Glass window 2 | `1.00 × 0.11 × 1.30` | Framed glass window |
| `20001016` | Wooden streetlight | `0.97 × 0.52 × 3.59` | Street timber post lamp |
| `20001078` | Wooden wall lamp | `0.72 × 0.91 × 1.39` | Wall-mounted lantern sconce |
| `20001019` | Wooden barrel | `0.95 × 0.95 × 1.11` | Standing tavern barrel |
| `20001430` | Wooden barrel 2 | `0.88 × 1.11 × 0.85` | Horizontal / tap barrel |
| `20001128` | Wooden barrel rack | `1.82 × 0.89 × 2.32` | Stacked barrel rack |
| `20001169` | Wooden sign 3 | `1.00 × 0.48 × 1.63` | Hanging tavern signboard |
| `20001094` | Wooden flower box | `1.65 × 0.97 × 1.02` | Window / patio flower planter |
| `20001682` | Round wooden table 2 | `2.34 × 2.34 × 0.77` | Round wooden tavern table |
| `20001508` | Wooden seat | `0.55 × 0.65 × 1.00` | Wooden tavern chair |

## 5. Fontaine cafés

| `prefab_id` | Name | Catalog Size (`X×Y×Z m`) | Typical Use |
|---|---|---|---|
| `20002154` | Glass window | `2.50 × 0.50 × 4.10` | Tall arched Fontaine stained-glass window |
| `20001062` | Stone balustrade | `5.00 × 0.67 × 1.00` | Ornate carved stone street balustrade |
| `20001119` | Metal streetlight | `0.88 × 0.76 × 5.22` | Tall ornate Fontaine streetlamp |
| `20002970` | Parasol | `4.28 × 4.50 × 4.04` | Café patio sun parasol |
| `20002308` | Round wooden table | `1.46 × 1.46 × 0.76` | Bistro round table |
| `20002986` | Wooden chair | `0.52 × 0.65 × 1.15` | Café bistro chair |
| `20003286` | Metal bench | `2.38 × 0.79 × 0.93` | Wrought-iron park/street bench |
| `20001987` | Metal notice board | `1.13 × 0.51 × 1.45` | Menu stand / street notice board |
| `20001991` | Metal coffee pot | `0.25 × 0.22 × 0.58` | Tabletop coffee pot |
| `20001992` | Metal coffee cup | `0.31 × 0.30 × 0.23` | Tabletop coffee cup |
| `20002258` | Fountain component | `0.79 × 0.79 × 2.03` | Fountain finial / centerpiece |

## 6. Inazuma shrines

| `prefab_id` | Name | Catalog Size (`X×Y×Z m`) | Typical Use |
|---|---|---|---|
| `20001137` | Wooden torii | `7.77 × 0.91 × 6.08` | Vermilion shrine Torii gate |
| `20001138` | Wooden torii 2 | `9.03 × 1.75 × 8.17` | Grand Inazuma Torii gate |
| `20001180` | Wooden shrine 2 | `1.15 × 1.04 × 1.58` | Roadside wooden hokora shrine |
| `20001170` | Wooden streetlight 3 | `1.70 × 1.56 × 2.82` | Tall Inazuma wooden lantern post |
| `20001171` | Wooden streetlight 4 | `1.13 × 0.83 × 2.21` | Medium wooden shrine lantern |

## 7. Sumeru forests

| `prefab_id` | Name | Catalog Size (`X×Y×Z m`) | Typical Use |
|---|---|---|---|
| `20001551` | Leaf-roofed shelter 2 | `4.46 × 3.00 × 2.68` | Leaf-canopy forest shelter |
| `20001625` | Wooden leaf-shaped table | `4.11 × 2.18 × 0.84` | Leaf-shaped wooden table |
| `20001616` | Leaf signpost | `3.21 × 1.08 × 3.73` | Botanical leaf-banner signpost |
| `20001191` | Vines | `1.03 × 4.04 × 6.54` | Hanging/climbing vine cluster |
| `20002432` | Vines | `4.66 × 2.49 × 3.81` | Spreading vine drape |
| `20002182` | Tree 18 | `14.77 × 17.72 × 16.35` | Giant Sumeru canopy tree |
| `20002702` | Wooden stairs | `3.71 × 3.94 × 2.43` | Timber stair flight for elevated decks |

## 8. Market, kitchen and smithy props

| `prefab_id` | Name | Catalog Size (`X×Y×Z m`) | Typical Use |
|---|---|---|---|
| `20001501` | Stone stove | `2.38 × 1.41 × 1.74` | Masonry cooking stove / hearth |
| `20001499` | Wooden vegetable stand | `2.75 × 1.59 × 1.29` | Market produce stall display |
| `20002010` | Tea stove | `0.53 × 0.48 × 0.84` | Tea brazier stove |
| `20002557` | Fabric door curtain | `2.28 × 0.00 × 3.12` | Hanging cloth shop curtain |
| `20002409` | Wooden sign | `1.27 × 0.07 × 1.38` | Hanging shop sign (variant 1) |
| `20002410` | Wooden sign | `1.45 × 0.07 × 1.24` | Hanging shop sign (variant 2) |
| `20001482` | Bamboo basket | `0.61 × 0.64 × 0.67` | Woven bamboo basket |
| `20001483` | Bamboo crate | `0.76 × 0.76 × 0.83` | Wide bamboo crate |
| `20002418` | Anvil | `0.36 × 0.73 × 0.23` | Blacksmith anvil |
| `20001146` | Wooden sword rack | `1.44 × 0.31 × 1.11` | Weapon display rack |
| `20001144` | Wooden ore crate | `1.88 × 1.16 × 1.24` | Wooden ore crate |
| `20001530` | Wood-handled sledgehammer | `0.21 × 1.71 × 0.43` | Long-handled smithing sledgehammer |

## 9. Reference Liyue Palette (sRGB `0..1`)

- **Vermilion lacquer on posts and rails** `[0.56, 0.14, 0.10, 1.0]`
- **Dark walnut beams and columns** `[0.20, 0.12, 0.08, 1.0]`
- **Warm white lime plaster** `[0.89, 0.85, 0.77, 1.0]`
- **Charcoal roof tiles and ridges** `[0.16, 0.19, 0.23, 1.0]`
- **Bluestone and dark wall bases** `[0.40, 0.44, 0.49, 1.0]` and `[0.28, 0.31, 0.36, 1.0]`
- **Antique gold on plaques and finials** `[0.82, 0.63, 0.22, 1.0]`
- **Courtyard moss and gravel** `[0.27, 0.34, 0.22, 1.0]` and `[0.46, 0.43, 0.37, 1.0]`
