# Mossbank Bend · Joining a straight to a curve

**Use this exercise only when the user explicitly allows rectangular slabs to overlap at bends.** For standard prefab road networks, follow the [triangular joint rules](roads-and-terrain.md#paving-and-joining-roads-in-prefab-based-scenes) and reuse only the clear-width measurement method from this example. The first version deliberately leaves shrubs encroaching on the road in three places and a narrow passage to illustrate failures. Do not deliver it. In the revision, all 10 plants have collision disabled and are rooted on grass-topped `20001041` platforms. The older comparison image illustrates only camera positions and clear widths. Use the rebuilt scene for plant positions and supports.

This original walking-route example joins an 11 m straight to a 65° right turn and a short exit. The brief asks for a **4.00 m clear band centered on the route** after the railings, planting, and route cue are in place. The slab kit is 5.50 m wide in both versions.

![Matched Blender views of Mossbank Bend. The revised bend has wider railing spacing, stone shoulders, and a lantern visible from the approach.](../assets/road-bend/before-after.jpg)

1. **Join the surfaces.** Sample the straight, arc, and exit at shared tangent stations. Lay short chords of `20001307` stone platform with enough overlap to carry paving across the inside and outside of each joint. Use `fit(..., anchor="top")` to set the walking surface. Here the base top is Z = 0.360 m while the unraised slab origin is Z = 0.160 m. Alternate two paving heights, Z = 0.360 m and Z = 0.374 m. The maximum sampled centerline step is **14 mm** for this walking example.
2. **Fit the railing and shoulder together.** The first pass places `20001313` railings inboard and lets planting crowd the inside of the turn. In the revision, position the rails on the edge of the paving and seat them into the lower stone shoulders. Keep rocks and shrubs beyond the railing footprint. Measure width to the inner edges of the actual railing and dressing envelopes, bounded by supported paving on each side.
3. **Replay the approach.** Keep the same approach camera, aim, lens, and lighting for both passes. The cameras sit 1.55 m above the local paving surface. In the revision, the warm lantern on the outside shoulder marks the bend before the exit comes into view. Follow the second saved camera into the turn to check the opening.

| Evaluated mesh check | First fit | Revised fit |
|---|---:|---:|
| Narrowest clear cross-section | 3.27 m at 10.6 m | 4.91 m at 14.2 m |
| Narrowest clear band centered on the route | 2.88 m | 4.78 m |
| Clear width at the straight-to-curve join | 3.50 m | 4.94 m |
| Clear width at the curve-to-exit join | 3.66 m | 4.94 m |

The [check script](../examples/road-bend/check.py) measures 298 stations, including both joins. At each, it slices the plan-view convex envelopes of the railings and dressing and casts downward rays at intervals of up to 25 mm on the unobstructed pavement. It samples the centerline top separately for seam steps.

The wider shoulder tops overlap up to two courses apart, so they cycle through four elevations. On the historical build, the general audit's coplanar pre-filter reported eight overlapping pairs of axis-aligned boxes in the revised fit. Projecting the evaluated top faces onto the ground plane and checking for a separating axis confirmed a gap of more than 80 mm in each of the seven road pairs and about 1.98 m in the shoulder pair. [Audit method](./geometry-and-visual-qa.md)

These checks and renders use the Blender display meshes. The player reviews connection, collision, and camera behavior in Miliastra. A vehicle use needs its own turning and seam check in the game.

## Rebuild the example

Run from the skill root with Blender and the official display meshes [available locally](./getting-started.md). Pillow is needed only for assembling the JPEG plate. All build outputs go in `work/road-bend`.

```powershell
$blender = (python -B scripts/doctor.py --skip-blender-probe --json | ConvertFrom-Json).blender.path
$out = 'work/road-bend'
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/prefab_bounds.py -- --ids '20001041,20001307,20001313,20001190,20002634,20001170,20001189,20001198' --out "$out/bounds.json" --refresh

foreach ($stage in @('first', 'revised')) {
    $folder = "$out/$stage"
    & $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python examples/road-bend/build.py -- --stage $stage --bounds "$out/bounds.json" --out $folder
    & $blender --factory-startup --background --disable-autoexec "$folder/bend.blend" --python-exit-code 1 --python examples/road-bend/check.py -- --stage $stage --out "$folder/measure.json"
    & $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/audit_scene.py -- --blend "$folder/bend.blend" --request "$folder/bend.request" --checks integrity,grounding --expected-plants 10 --out "$folder/grounding.json"
    & $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/render_preview.py -- --blend "$folder/bend.blend" --request "$folder/bend.request" --width 640 --height 360 --lighting day --out-dir "$folder/renders"
}

python -B examples/road-bend/plate.py $out "$out/before-after.jpg"
python -B scripts/export_gia.py --backend static --verify "$out/revised/bend.gia" --compare "$out/revised/bend.request"
```
