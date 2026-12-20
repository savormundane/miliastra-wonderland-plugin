# From a prop silhouette to an exportable model

Establish the player's usual viewing position and distance from the prop. Choose two or three shapes that best convey its use, such as the gap between a mech's shoulder armor and arm, the opening under a spacecraft's wing or the proportions of a chair back and seat. Keep this camera through blockout and refinement. For a single target image, follow the [reference workflow](./scene-craftsmanship.md#reference-driven-layouts). Seek side, rear, underside or detail views only when the task requires missing information and the user allows additional sources. Compare each feature with the blockout and the finished model. Mark unseen forms as inferred.

## Skyfin, a twin-duct exploration craft

This is an original static display model. The design should reveal both duct openings when viewed obliquely from above. In profile, the forward cockpit and upswept tail should distinguish the nose from the rear. The sketch below records the design intent. Use the final build for dimensions.

![Original Skyfin concept. The top view labels the cockpit, open ducts and rear diagonal braces. The side view labels the nose and raised tail.](../assets/skyfin/design.svg)

### Break the design into reusable parts

![Exploded view of Skyfin showing the cockpit, fuselage, drive section, stub wings, tail, duct housings and impellers](../assets/skyfin/exploded.jpg)

| Part | Construction | Where to check |
|---|---|---|
| Central fuselage | Build the keel and shell from elongated spheres. Place a glass canopy forward and stack short cylinders at the rear to form the nozzle. | Check how far the canopy projects from the side and the separation between nozzle and tail from behind. |
| Half-wing | Build a short delta wing, rear diagonal brace and tail fin in local coordinates. Use the endpoints that connect to the duct as assembly references. | From above, check that the wing root joins the fuselage and the tip ends at the housing. From behind, check the rise of the tail. |
| Duct and impeller | Arrange short boxes around a circle to form a through-hole. Place the blades, hub and bearing supports separately inside. | Check the opening from directly above. Hide the impeller to inspect the housing and wingtip in isolation. The ring opening should remain readable at small sizes. |

The complete build has **192 parts**, with 26 in the center and 83 on each side. It uses box `10009001` × 162, sphere `10009002` × 15, cylinder `10009008` × 9 and triangular prism `10009004` × 6. The duct segments consume most of the budget. For a model usually seen from afar, compare the outer silhouette and ring openings with fewer segments before deciding how many to keep.

In the [build source](../examples/skyfin/build.py), `make_half()` returns the complete half-wing assembly. The nose points along world −Y and X = 0 is the mirror plane between the two sides. Use the same reference point for both placements when reusing the assembly.

```python
half = make_half()
builder.place_assembly("wings", "R.", half, 0, 0)
builder.place_assembly("wings", "L.", half, 0, 0, mirror_x=True)
```

`mirror_x` mirrors positions and adjusts orientation. The parts export as decorations on the same static prefab. If you substitute a prefab with a door on one side, lettering or an asymmetrical cross-section, inspect the visible faces on both sides separately. Moving mechanisms require attachment points and motion settings in the appropriate backend. The impellers in this example stay static.

### Check a real revision from a fixed camera

![Blockout, pre-revision model and final model from the same camera](../assets/skyfin/stages.jpg)

The blockout establishes the form with the fuselage, stub wings and two duct rings. Before the revision, each duct sat 0.85 m farther inward, pushing the wingtips into the blade area. This was hard to see in the main view. The final build moves the ducts outward and adjusts the connections to the stub wings and rear diagonal braces. In top projection, measured from the impeller axis, the blades reach 1.496 m and the nearest point on the wing plate is 1.609 m away, a difference of 0.113 m. The inner edge of the ring has a radius of 1.560 m, leaving 0.064 m of blade clearance. These are geometric measurements for this model.

Reduce the preview to the prop's typical size on the game screen before deciding whether to subdivide further. This example prioritizes the orange duct lips, tail tips and color block on the forward cockpit. As the camera circles to the rear, the nozzle still indicates which end is which.

### Reproduce the build locally

Run the following commands from the skill root. The [setup guide](./getting-started.md#resolve-the-blender-executable) explains how to locate Blender. `--out` specifies the finished model directory and `--renders` optionally specifies a directory for instructional views. Use fresh working directories for both.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python examples/skyfin/build.py -- --out work/skyfin --renders work/skyfin-renders
python -B scripts/export_gia.py --backend prefab --verify work/skyfin/model.gia --compare work/skyfin/model.request
& $blender --factory-startup --background --disable-autoexec work/skyfin/model.blend --python-exit-code 1 --python examples/skyfin/check_clearance.py
```

The build writes an editable `model.blend`, a static prefab `model.gia` with an empty model as the host and 192 decorations, `model.request` and an offline `preview.html`. The sample renders use the builder's built-in primitive display meshes. GIA readback checks entities, transforms and appearance fields. Players review materials, character collision and the actual camera in the game.

To maintain the illustrations on this page, run `python examples/skyfin/plates.py work/skyfin-renders assets/skyfin` in a Python environment with Pillow. This regenerates the exploded view and the fixed-camera comparison from the views above.
