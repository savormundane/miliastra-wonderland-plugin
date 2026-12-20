# Creek Loop and Overlook · A valley circuit with an uphill branch

**Use this mixed-asset exercise only when the user explicitly allows primitives for roads and supports.** The loop and uphill branch use `10009001` for walkways and shoulders. For standard prefab scenes, use native road parts under the [road rules](roads-and-terrain.md#paving-and-joining-roads-in-prefab-based-scenes) and reuse only the profile, grade, and connection checks from this example. The revision groups trees and low vegetation on 18 grass-topped `20001038` platforms. Collision is disabled on all 54 plants. Clearance checks still use the visible meshes. The older comparison image illustrates only the route and camera positions. Use the rebuilt scene for the woodland layout.

This original walking map uses a low loop through a creek, its banks, and the forest edge. A separate route leaves the loop, climbs to an overlook, and reaches the loop again. The walk stays readable at the crossings and merges while the landscape changes from open water to close woodland.

![Blender plan-oblique view of the creek loop and the rising overlook branch, alongside a player-height view approaching the timber bridge.](../assets/valley-loop/route-overview.jpg)

## Construction to reuse

1. **Set the water and walking levels.** Fix the water surface, the deck tops, and the two bank approaches. Use exposed bank faces to explain the cut and supports beneath each span. Continue the same supported walking band onto both banks.
2. **Grade the branch as an actual surface.** Keep the finished surface elevations at the two joins and the overlook in one route specification. Fit the intervening ramps to the grade. Take a profile through the climbing segment and a section across the turn or at a landing, where the roadbed and dressing can compete for space.
3. **Leave a visual opening at each decision.** Frame the bridge and water at the approach. Keep the forest edge outside the walking band and leave the overlook and merge visible from the branch. Inspect visibility from near the surface and from the oblique overview.

The [build script](../examples/valley-loop/build.py) saves the scene, export request, and route specification. The [check script](../examples/valley-loop/check.py) samples the evaluated mesh at stations on the closed loop and the branch. It checks support across each designed band, clearance from the listed obstacles, rise across and along the road, and the branch's connections back to the loop. For layout changes, edit and rerun the builder so the route and object lists stay current. The player tests the intended character, collision, and camera in Miliastra. The example uses a pedestrian brief, so establish separate slope and turn acceptance criteria for vehicles.

## Measured route

| Mesh sample | Main loop | Overlook branch |
|---|---:|---:|
| Route length | 109.78 m | 83.76 m |
| Clear design band checked | 3.60 m | 3.20 m |
| Highest sampled longitudinal grade over at least 0.50 m | 9.95% | 21.71% |
| Highest sampled cross-slope | 8.04% | 8.47% |
| Largest height change between adjacent samples | 28 mm | 36 mm |

Both timber bridgeheads carry the 3.60 m band with level cross-sections and 9 mm of adjacent sampled height change. The two branch connections meet the sampled loop at the same position and elevation. The final branch climbs from about 0.55 m to 4.47 m above the scene datum. For following the route in the renders, start at `vista_bridge_approach.png`, continue to `vista_bridge.png` and `vista_shore.png`, and review the upper leg in `vista_switchback.png` and `vista_overlook.png`. The oblique overview shows how the creek crossings and the branch fit into the larger layout.

## Rebuild and inspect

Run from the skill directory with Blender and the [official display meshes](./getting-started.md). The commands write the scene, its interactive preview, and the QA evidence in `work/valley-loop`.

The checks below cover only data, collision settings, and support. Review planting locations separately from possible floating objects and overhangs. Some supports in this exercise still need review, so these checks cannot establish that the entire map passes acceptance.

```powershell
$blender = (python -B scripts/doctor.py --skip-blender-probe --json | ConvertFrom-Json).blender.path
$out = 'work/valley-loop'
$ids = '10005106,20001002,20001010,20001014,20001035,20001036,20001038,20001039,20001040,20001042,20001184,20001187,20001190,20001198,20001199,20001307,20001344,20001355,20001473,20002128,20002634,20002645'
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/prefab_bounds.py -- --ids $ids --out "$out/bounds.json" --refresh
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python examples/valley-loop/build.py -- --bounds "$out/bounds.json" --out $out
& $blender --factory-startup --background --disable-autoexec "$out/valley_loop.blend" --python-exit-code 1 --python examples/valley-loop/check.py -- --out "$out/route-review.json"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/audit_scene.py -- --blend "$out/valley_loop.blend" --request "$out/valley_loop.request" --checks integrity,grounding --expected-plants 54 --max-findings 500 --out "$out/grounding.json"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/render_preview.py -- --blend "$out/valley_loop.blend" --request "$out/valley_loop.request" --width 640 --height 400 --lighting day --out-dir "$out/renders"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/export_webgl_preview.py -- --blend "$out/valley_loop.blend" --request "$out/valley_loop.request" --out "$out/preview.html"
python -B scripts/export_gia.py --backend static --verify "$out/valley_loop.gia" --compare "$out/valley_loop.request"
```
