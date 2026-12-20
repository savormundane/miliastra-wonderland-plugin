# Stone doorway and split-level floors

Enter this original puzzle room by climbing the low stone steps to the porch and passing through the stone doorway. Continue straight to the Hydro Monument on the upper level or turn right to descend into the side chamber. Lay out walls, beams and slabs using the walking surface heights and clear doorway dimensions. Then check how easy the monument is to find from the player's viewpoint.

![Cutaway, exterior approach and interior views of the same puzzle room. The cutaway shows the exterior stone steps, upper platform and descending stairs on the right.](../assets/room-entry/room-entry.jpg)

The cutaway temporarily hides the ceiling slabs, ceiling beams, east wall and wall section to the right of the entrance. The two views on the right use the complete enclosure. The cameras sit 1.55 m above the exterior ground and the upper interior walking surface, respectively.

## Assembly order

| Area | Placement and checks |
|---|---|
| Steps and floor slabs | The high end of stone stair `20002151` points along local `−Y`. Rotate the entrance stair 180° so it rises from ground level at 0 m along `+Y`. Align stone platform `20001307` with the high end using the measured mesh. Set the finished surfaces of the porch, interior landing and upper platform to 1.30 m. The side chamber stair descends from the same landing to 0 m. |
| Door frame and walls | Place stone door frame `20003086` on the porch at 1.30 m. The outer profile in this example is 4.80 m wide and 4.60 m high. Inner stone edges and polygonal arch shoulders narrow the opening. Join both sides to stone walls `20001337`. Embed each end of the lintel 0.25 m into its adjoining wall. |
| Supports and protection | Short piers and a wall under the threshold support the porch. Two walls and a short central pier carry the upper platform. Line the edge facing the side chamber with guardrail `20001313`. The walls and ceiling beams carry the four ceiling slabs. |
| Interior sightlines | Place Hydro Monument `10005024` at the far end of the upper level. Give it a clear silhouette above the dark round base and between the two lanterns. Check `route_01_approach`, `route_02_threshold` and `route_03_relay` in order. From outside, the stone steps and entrance should register first. After entering, the player should see the monument and the platform edge on the right. |

## Rebuild and verify

Run these commands from the skill root. You need Blender and the official native display meshes installed. The image plate script also requires Python and Pillow. See the [setup guide](./getting-started.md#resolve-the-blender-executable).

```powershell
$blender = (python -B scripts/doctor.py --skip-blender-probe --json | ConvertFrom-Json).blender.path
$out = 'work/room-entry'
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/prefab_bounds.py -- --ids "10005024,20001172,20001307,20001313,20001317,20001337,20001338,20001340,20002151,20003086" --refresh --out "$out/bounds.json"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python examples/room-entry/build.py -- --bounds "$out/bounds.json" --out $out
python -B scripts/export_gia.py --backend static --verify "$out/room.gia" --compare "$out/room.request"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/audit_scene.py -- --blend "$out/room.blend" --request "$out/room.request" --checks integrity,grounding,coplanar,clipping,composition --scene-scale interior --ground-z -0.4 --out "$out/audit.json"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/render_preview.py -- --blend "$out/room.blend" --request "$out/room.request" --out-dir "$out/renders" --width 882 --height 650 --hide-cutaway 'ceiling_,east_cutaway,wall_front_east' --lighting interior --no-sightline-adjust
python -B examples/room-entry/plate.py "$out/renders" "$out/room-entry.jpg"
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/export_webgl_preview.py -- --blend "$out/room.blend" --request "$out/room.request" --out "$out/preview.html"
```

The [build script](../examples/room-entry/build.py) casts rays along the direction of travel at 1 cm intervals against the assembled triangle meshes. With 2.20 m of headroom, the example measured a centered clear width of about **1.96 m**. Across a centered clear width of 1.60 m, it measured about **2.42 m** of headroom. `clearance.json` also records walking surface heights at six points across four upper-level joints, all at 1.30 m, plus support measurements at wall and beam connections, floor slabs and ceiling slabs. A downward grounding audit may flag the two crossbeam sections embedded sideways in the walls. Measurements confirm that the beams intersect the walls at both ends and that the ceiling slabs touch the beam tops.

The example uses 56 independent static entities, 40 with native display meshes. The monument serves as the room's visual focal point. Verification covers Blender display meshes and local GIA readback. Players check character movement, camera collision and interaction with the monument in the game.
