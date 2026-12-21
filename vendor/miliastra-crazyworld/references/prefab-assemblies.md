# Reusable prefab assemblies

Add these assemblies directly to an existing `MiliastraSceneBuilder`. Measurements are in meters in Blender local XYZ coordinates, with Z up. The builder’s `yaw` convention is positive clockwise when viewed from above. Connection points lie on the walking surface or at ground level at the wall ends. Translate or rotate the assembly as a unit. Each instance counts separately toward the entity budget.

| Assembly | Native instances / distinct IDs | Local footprint X × Y | Origin |
|---|---:|---:|---|
| `terrace` Terrace table and benches | 4 / 3 | 5.00 × 5.00 | Center of the paving’s top surface |
| `wall_corner` Low wall corner with posts | 5 / 2 | 3.50 × 3.50 | Center of the corner post’s base |
| `stair_gallery` Exterior stairs to a raised walkway | 10 / 4 | 4.20 × 7.65 | Center of the foot of the stairs |

For more measured assemblies and comparisons from player views, see [a straight road joining a bend and shoulder](./road-bend-example.md) and [doorways and floor slabs between stories](./room-entry-example.md).

## Terrace table and benches

![A round table and two bamboo benches on a square stone platform with room to pass on both sides](../assets/kits/terrace.png)

`20001682 Round Wooden Table 2` × 1, `20001510 Bamboo Bench` × 2, and `20001307 Square Stone Platform 2` × 1. The benches run along X with centers at Y = ±1.50. The tabletop is 2.343 m in diameter and 0.770 m high. The benches are 0.528 m high. In plan view, the closest gap between the table and bench edges is about 0.16 m. There is 1.33 m from the table edge to each of the east and west platform edges, enough to connect walkways on both sides.

The connection points are `west = (−2.5, 0, 0)` and `east = (2.5, 0, 0)`. The platform bottom is at Z = −0.40. For standalone placement on level ground, raise the assembly origin by 0.40 m. When embedding it in paving, align the top elevations.

## Low wall corner with posts

![Two low walls meet adjacent faces of a shared corner post, with a slightly taller post at each free end](../assets/kits/wall_corner.png)

`20001313 Stone Railing` × 2 and `20001317 Stone Pillar 2` × 3. Each wall is 2.50 m long, 0.50 m thick, and 1.00 m high. Scale the original 2.50 m pillars along Z only to reach 1.20 m. The wall ends sit flush against the post faces. Both arms share the corner post.

The connection points `west = (−3.25, 0, 0)` and `north = (0, 3.25, 0)` lie on the outer post faces. To extend the same wall north, place the next section’s center at `(0, 4.50, 0.50)` with `yaw=90`. Use the existing end post as its starting post.

## Exterior stairs to a raised walkway

![Six wide stone steps lead to a walkway with railings on both sides and stone pillars beneath](../assets/kits/stair_gallery.png)

`20002151 Stone Stairs` × 1, `20001307 Square Stone Platform 2` × 1, `20001313 Stone Railing` × 4, and `20001317 Stone Pillar 2` × 4. The flight rises along local −Y. It is 4.20 m wide and 2.65 m deep, with the top tread at 1.30 m. The walkway is 4.20 m wide and 5.00 m long. Its underside sits at 0.90 m on four 0.90 m stone pillars. Pillar centers are at X = ±1.85 m and Y = −2.90 m or −7.40 m. The bases are flush with the lower ground. Clear width between the railings is 3.20 m.

The geometry audit can detect contact at the pillar tops. Since the center of the deck spans open space, the audit may flag a local overhang. Check from the side that all four pillar tops meet the deck.

| Connection point | Local position | How to connect |
|---|---|---|
| `foot` | (0, 0, 0) | Align the lower paving edge with the stair foot. |
| `landing` | (0, −2.65, 1.30) | The top tread is level with the walkway. The native edge bevel is about 9 mm. |
| `exit` | (0, −7.65, 1.30) | Continue along −Y to a corridor or terrace entrance at the same elevation. |

## Reuse in an existing scene

After obtaining `skill_dir` and `builder` from the [minimal build example](./getting-started.md#build-a-small-scene), insert this snippet before saving. The terrace’s local connection point `west` lies on its world east side after a 180° rotation. The example joins this point to the exit of the stair and walkway assembly. It assumes a raised platform already supports the terrace at an elevation of 0.90 m.

```python
import sys
sys.path.insert(0, str(skill_dir / "examples" / "kits"))
from assemblies import add_kit

gallery = add_kit(builder, "stair_gallery", origin=(10, 6, 0), yaw=90, prefix="east-wing")
x, y, z = gallery["ports"]["exit"]  # (2.35, 6.0, 1.3), exit points west
terrace = add_kit(builder, "terrace", origin=(x - 2.5, y, z), yaw=180, prefix="upper-patio")
assert all(abs(a - b) < 1e-6 for a, b in zip(terrace["ports"]["west"], (x, y, z)))
```

## Measurements and verification

All 19 instances shown use native display meshes from the local asset library, with 0 bounding-box proxies. The three assemblies share 6 distinct IDs. Footprints come from evaluated vertices in Blender 5.3. The studio floor in the images serves only to show contact shadows. Passage dimensions are geometric clearances between display meshes. The player checks character movement and collision in the game.

[Assembly code](../examples/kits/assemblies.py) · [Local bounds of the six native meshes](../examples/kits/bounds.json) · [Render script](../examples/kits/render_kits.py)

Run from the skill root. First set `$blender` using the [setup instructions](./getting-started.md#resolve-the-blender-executable). Write the outputs to your own working directory.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/prefab_bounds.py -- --refresh --ids 20001307,20001313,20001317,20001510,20001682,20002151 --out work/kit-bounds.json
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python examples/kits/render_kits.py -- work/kit-previews
```
