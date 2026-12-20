# Interior, Gameplay Level & Modular Scene Guide

Use this guide when building **enclosed interiors**, **gameplay levels** (parkour, PvP arenas, mazes, tower defense, racetracks), or **3D voxel/modular assemblies** where outdoor town rules (`flat_skyline`, `disjointed_backdrop`) do not apply.

## 1. Enclosed Interior Scenes (`--scene-scale interior`)

For a furnished room, apply [interior art direction](./interior-art-direction.md) between blockout and dressing. Use a named camera inside the intact shell for the entrance review. The automatic front view can land outside a closed room. Use the cutaway to inspect the plan, stairs and furniture spacing. For a sequence of rooms, choose the arrival or reveal point appropriate to each room.

- **Shell & Anti-Light-Leak**: Give exterior/room walls `>= 0.25–0.40 m` thickness and overlap corner joints by `0.05–0.10 m` so oblique seams never leak daylight. Use a dedicated ceiling/roof naming prefix (e.g., `ceiling_`, `roof_`).
- **Room Clearances**: Ceiling height `>= 2.8–3.5 m` (grand halls `>= 5.0 m`), doorway clearance `>= 2.2 m` tall × `>= 1.4 m` wide, furniture walkways `>= 1.2–1.5 m`.
- **Room focus.** Give each room a main feature that explains its purpose. Group furnishings around that feature and keep the entrance-to-objective sightline readable. For an escape room, show the interaction area while preserving the intended concealment of the solution.
- **Cutaway QA and audit**. [Resolve the Blender executable](./getting-started.md#resolve-the-blender-executable) before running these commands.
  ```powershell
  & $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/audit_scene.py -- --blend room.blend --request room.request --checks integrity,grounding,coplanar,clipping,composition --scene-scale interior --out audit.json
  & $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/render_preview.py -- --blend room.blend --request room.request --out-dir renders --hide-cutaway "ceiling,roof" --lighting interior
  ```
  Use an intact daylight view for visible seams, `interior` to review room legibility, and the intended lighting for atmosphere. `--hide-cutaway` matches object-name substrings. Substitute the actual substrings from the scene, including localized names. The cutaway applies to the standard overview and top views. Custom room vistas keep the room intact. Register at least one player-eye view near the entrance and aim it toward the main feature. [Doorway and upper landing example](./room-entry-example.md)

## 2. Gameplay-Driven Levels (`--scene-scale gameplay`)

For roads, tracks, and outdoor routes with elevation changes, use the [roads and terrain workflow](./roads-and-terrain.md) to map the whole route and choose critical sections before fitting a representative module.

Set explicit `collision` and `climbable` flags on `MiliastraSceneBuilder` (`add_entity`, `box`, `fit`, `place_assembly`) rather than leaving everything default:
- **Playable floors / platforms / arena walls**: `collision=True, climbable=False` (prevents wall-climbing skips in parkour/arenas).
- **Climbable ledges / ladders / vines**: `collision=True, climbable=True`.
- **Purely decorative backdrop cliffs, foliage canopies, light shafts, distant murals**: `collision=False, climbable=False` (reduces physics broadphase cost).

Use these dimensions as starting points. Adjust them for the intended camera, character, or vehicle.

| Gameplay Archetype | Spatial & Readability Benchmarks |
|---|---|
| **Parkour / Obby** | Measure horizontal jump gaps edge-to-edge along the jump direction, plus the top-surface rise and usable landing area. Start with a `2.0–4.0 m` gap (sprint `4.5–5.5 m`), `1.2–1.6 m` rise limit, and `1.6 × 1.6 m` landing pad. Test these against the target character. Consider a checkpoint deck every `8–12` jumps and distinguish safe landing edges from hazards. |
| **PvP / Arena** | Use a three-lane layout where appropriate. `mirror_x=True` reflects the layout by negating each part's local X position and adjusting its orientation. For a half-turn, keep the same pivot and add 180° to the first placement's yaw. Check cover heights (starting points `1.0–1.2 m` low and `2.4–3.2 m` high) and sightlines from both spawns. |
| **Maze / Escape Room** | Corridor width `>= 2.5–3.0 m` (camera comfort), wall height `>= 3.2 m`, `climbable=False`; distinct landmark color/lighting per wing so players never lose spatial orientation. |
| **Tower Defense / Track** | Start with a clear lane width of `4.0–6.0 m` between the finished inside edges. Use smooth curves, continuous outer guardrails (`collision=True, climbable=False`) with planned openings, and clear high-ground tower pads (`+1.5–2.5 m`). Size the lane for the intended traffic. [Road bend example](./road-bend-example.md) |

### Finish a representative section

After mapping the whole level in blockout, finish a section with a consequential join or decision. Choose a turn, bridge approach, landing, or room with a real entrance and exit. Keep the same player camera and lighting for its three views, from blockout to fitted structure to finished dressing. Review the section before repeating its modules across the map.

1. **Blockout.** Check where the player comes from, what they can see next, and how the route connects to the larger layout.
2. **Fitted structure.** Compare walkable top elevations at joins. Inspect how stairs, road edges, slabs, or overhangs meet their supports. Measure the smallest usable opening from the actual geometry.
3. **Finished dressing.** Give the region a recognizable focal feature. Group props and planting around entrances and transitions, using quieter stretches for contrast. Check the next landing from the takeoff point in parkour, the next turn from the approach on a track, the main mechanism from a room entrance, and each lane entrance from both arena spawns. Recheck clearances and cover with the dressing in place.

## 3. Modular Assemblies, Curves & 3D Voxel Art

- **Reusable modules.** Define a multi-part gazebo, arch, furniture set or arena cover in local coordinates with `Assembly`. Place it with `b.place_assembly(...)` using yaw, scale or `mirror_x`. Each part becomes a separate source entity. The [export settings](../SKILL.md#single-objects-and-scene-export) determine the saved hierarchy.
- **Curved Paths & Exclusion Scatter**. Use `b.spline_line(...)` for upright pieces along plan-view curves, such as fencing, quay edges, or gently stepped paving. It interpolates the fitted bottom elevations and orients each piece in yaw. For inclined surfaces, follow the [slope and junction workflow](./roads-and-terrain.md#fit-the-road-surface-and-its-supports). With `b.scatter_avoid(..., avoid=[(x0,y0,x1,y1), (cx,cy,r)], min_dist=2.0)`, exclusion and spacing use prefab pivot points. Set `agent_radius` to the maximum horizontal pivot-to-edge distance after scaling to keep a prefab out of the specified exclusion zones. Inspect the actual meshes where clearance matters.
- **3D voxel sculptures and structures.** `scripts/voxel_art.py` merges adjacent, same-color voxels into `10009001` cuboids. Its default `--asset-kind single` exports 1–999 merged parts as one static prefab and larger builds as independent static entities. Pass `--asset-kind scene` for independent static entities at any size. The greedy result depends on shape and axis order. If it exceeds the budget, try a different decomposition. Supply RGB or opaque RGBA colors and leave empty cells out of the voxel list.
