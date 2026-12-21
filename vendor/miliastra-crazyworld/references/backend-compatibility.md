# Backend Compatibility, Coordinates & Plugin Adapters

Verify backend contracts empirically rather than assuming compatibility from version numbers or field names.

## 1. Coordinate Systems, Hierarchy & Matrices

Independent-static rebuilds contain separate root entities and no host hierarchy. Existing parented data must not be flattened without preserving world transforms and checking semantics; select a compatible preserving/grouped route when hierarchy matters.

Never treat `Y-up ↔ Z-up` as a blind axis swap without confirming handedness, rotation order, unit scale, and parent-child semantics against the active backend.

### Parent-Child Matrix Relation (Column-Vector Convention)

```text
child_world = parent_world @ child_local
child_local = parent_world.inverted() @ target_world
```

1. **Parent Offset (`gia_parent_id` or equivalent)**:
   - Serialized transforms in scene requests are typically **local to the parent host**, whereas Blender raycasts and BVH checks operate in **world space** (`obj.matrix_world`).
   - Always transform through `parent_world.inverted() @ target_world` when placing a parented object to a world target, then read back evaluated world bounds after saving and reopening (`err < 0.01 m`).
2. **Non-Uniform Scale + Rotation (Shear Limit)**:
   - Combining non-uniform scale with rotation across a parent-child chain can create matrix shear that pure TRS (`position`, `rotation`, `scale`) formats cannot represent losslessly. Keep parent hosts at identity rotation and uniform `1.0` scale whenever possible, and check matrix orthogonality before export.
3. **Rotation Verification**:
   - Compare rotations with quaternions (`abs(q1.dot(q2))` near `1.0`) or transformed basis vectors, never raw Euler component subtraction.

### Observed Axis Mapping (Verify With `smoke_test.py` On Your Backend)

In tested `miliastra_ugc` / Unity-style Y-up exports:

- Position & Scale: Blender `(X, Y, Z_up)` ↔ Backend `(x=X, y=Z_up, z=Y)`.
- Rotation: Use the backend's own converter (e.g., `miliastra_ugc.rotation.blender_rotation_to_gil`) rather than hand-written Euler formulas.

### Yaw Is Clockwise: Orientation Formulas For Rings, Lines & Discs

GIL `rotation.y` (yaw) turns **clockwise** viewed from `+Z` above, whereas Blender heading `θ` and polar angle `φ` are **counter-clockwise** from `+X`. Writing `yaw = φ + 90` rotates a tangent wall panel ~90° off, turning a ring wall into a row of detached pillars (observed in `01-wind-ruins`). For any local axis whose Blender heading at `yaw=0` is `α`:

```text
yaw = α - θ   (never θ + k)    # scene_builder.heading_to_yaw(θ, α)
```

| Desired Orientation | Local Axis `α` | Setup | Formula | `scene_builder` Helper |
|---|---|---|---|---|
| Long axis (box, wall panel, roof, rail) along circle tangent at `φ` | `0°` (`LOCAL_X`) | `rx=0` | `yaw = -(φ + 90)` | `tangent_yaw(φ)` |
| Long axis radially outward at `φ` (spokes, gangways) | `0°` (`LOCAL_X`) | `rx=0` | `yaw = -φ` | `radial_yaw(φ)` |
| Disc/plate normal radially outward at `φ` (gear, porthole, shield) | `90°` (`RX90_DISC`) | `rx=90` | `yaw = 90 - φ` | `radial_yaw(φ, RX90_DISC)` |
| Long axis along a straight segment with heading `θ` | `0°` (`LOCAL_X`) | `rx=0` | `yaw = -θ` | `heading_to_yaw(θ)` |

For unfamiliar prefabs, [resolve the Blender executable](./getting-started.md#resolve-the-blender-executable) and run the probe.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/probe_rotation.py  # Self-test of the formulas above
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/probe_rotation.py -- --prefab 20001254 --scale 1,1,1
```

## 2. Prefab Identity & Appearance Preservation

- Preserve `prefab_id`, `variant`, `shell_id`, `gia_parent_id`, and `appearance` fields (`custom_color_enabled`, `color_rgb`, `color_argb`, `opacity`, `blend_mode`, `fill_material`, override flags). Keep `color_argb`, `color_rgb`, and `opacity` independent: Yuanxing static-decoration preview uses the 4th channel of `color_argb` as color-blend strength (not transparency), whereas offline Blender preview (`render_preview.py` / `scene_builder._apply_preview_material`) approximates `opacity` via Principled BSDF `Alpha`—never claim preview parity between them or recompute `color_argb` from `opacity`.
- Do not infer export color solely from Blender viewport appearance. Native Blender preview blends the independent ARGB color over original textures and approximates the ice/petrified fills; unsupported appearance values generate warnings. Inspect `.request`/`.gia` fields; Blender material edits do not automatically update the embedded export snapshot. WebGL may omit native color and procedural effects.
- Preserve unknown or extension fields verbatim on untouched entities only when using a verified preserving baseline update. A newly encoded independent-static or grouped file does not promise arbitrary unknown fields: validate supported semantics and report or reject unsupported data explicitly.

## 3. Version-Adaptive Plugin Access

1. **Probe dynamically** (`importlib`, `hasattr`, `inspect.signature`) instead of assuming internal symbols exist across plugin updates.
2. **Prefer public entry points** whenever exposed by the plugin.
3. **Isolate internal hooks**: Version-specific handlers (such as `save_pre` sync callbacks) must be guarded with `hasattr` checks inside version-tested adapter code and verified via **save → close → reopen → export payload readback**.
4. **Never claim untested stacks are supported**: Passing `smoke_test.py` proves only the specific tiers printed in its output (`T1–T3`).
5. **Official Appearance & Display-Material Fingerprint**. `scene_builder` fingerprints the loaded display collection with `miliastra_ugc.display_integrity.material_fingerprint` before applying authored color, opacity (`0–100%`), blend mode, and fill material. A `"base display material changed"` warning means the add-on skipped save-time sync from Blender properties to scene data. Check the builder's appearance comparison and the saved `.request` fields.
6. **One `build_and_save` Per Blender Process**: Calling `build_and_save` twice in the same Blender process triggers `miliastra_ugc` `"Project entities have not been restored"` errors (`scene_builder` guards against this explicitly). Run each build, render, and audit in its own headless Blender process; parallel processes are safe when each scene uses an isolated `bounds_measured.json`.
7. **Blender 5.3 Render Engine Alias**: `scene.render.engine = "BLENDER_EEVEE"` remains accepted on Blender 5.3 (alias for `BLENDER_EEVEE_NEXT`) and is used by `render_preview.py` and `contact_sheet.py`.

## 4. Empirically Tested Scope

Only list combinations actually run and verified:

| Tested Environment | Actually Executed & Verified | Explicitly Unverified |
|---|---|---|
| Windows 11 + Python 3.14 + Blender 5.3.0 + local GIA backend (`scripts/offline_gia/`) + optional `miliastra_ugc` (v1.2.7 host/library) | Tool discovery with `doctor.py`, catalog search, independent static and grouped GIA export and readback with `smoke_test.py`, Blender SE(3) parent matrices, save and reopen, plugin-free snapshot extraction, cross-scene validation with the [legacy exporter](../scripts/offline_gia/%E7%A6%BB%E7%BA%BF%E5%AF%BC%E5%87%BA.py) and `grouped_export.py`, and round-trip and BVH checks with `audit_scene.py` | Independent-static flattening of parented scenes, dynamic/hidden entities, non-default range display and non-entity environment/lights/terrains |
| Untested OS / Blender 4.x / other plugin versions | *Unverified* — run `doctor.py` and `smoke_test.py` on the target machine first | All capabilities until locally tested |
