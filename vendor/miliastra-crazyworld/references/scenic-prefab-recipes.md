# Scenic Prefab Recipes

Search by role and theme with `scripts/search_prefabs.py`. These are examples for a shortlist. The English labels describe catalog entries. Search by the numeric IDs. The dimensions and pivots below were checked on native display meshes. Use your installed library and [measure the actual meshes](./prefab-cheatsheet.md#measure-prefab-bounds-and-silhouettes) for final cuts, supports and clearances.

| Role | Catalog examples | Fit and composition |
|---|---|---|
| Distant ridge | Rock `20003310`, Rock `20003303` | The former is wide and low (42.45 × 24.90 × 20.47 m). The latter is narrow and tall (13.06 × 8.53 × 32.64 m) with an offset pivot. Use the wide piece to establish the landform and the tall piece for a specific silhouette break. Check the seams from side views. |
| Skyline landmark | Wooden pavilion 3 `20002190`, Windmill tower 2 `20002114` + Windmill blades `20002115` | Set one landmark where it can read above the surrounding masses. The pavilion is about 11 m across, so reserve a stable terrace. The windmill blades have a centered pivot. Check their hub fit for a static composition and verify motion separately if used. |
| Foreground frame | Wooden torii `20001137`, Bamboo 2 `20002184`, Tree 3 `20001198`, Vines `20001191` | Use an opening, trunk, or branch to hold one edge and leave a readable view inside it. The vine extends about 4.16 m below its mesh origin. Check it from the actual approach so it clears the camera and player. |
| Shore transition | Rock pile `20002659`, Rock `20002634`, Lotus `20001197`, Stone pool `20002721` | Use the stone pile at a wider bank turn and smaller rocks to seat the edge into terrain. Group lotus leaves in sheltered areas. A stone pool can define a visible receiver for a small fall. |
| Crossing and midground rhythm | Wooden suspension bridge `20001522`, Wooden boardwalk section `20002452` | The suspension bridge is about 17.17 m along local Y and has an offset pivot. The deck section is about 12.85 × 5.98 m. Check both ends at the finished walking height and leave breaks in railing where the route joins. |
| Viewing stop | Square stone platform 2 `20001307`, Wooden railing 3 `20002128`, Bamboo bench `20001510` | The platform is 5 × 5 m and its mesh top is 0.20 m above its origin. Set the top with `fit(..., anchor="top")` and then place the 5 m rail and the bench. Check the view at actual eye height and keep a clear standing strip. |
| Temperate or spring planting | Tree 18 `20002182`, Tree 15 `20002179`, Shrub 3 `20001187` | Start with a contrasting canopy at the main viewing stop. `20002179` has a cherry material in the native mesh. Use lower shrubs to collect the tree group at the edge and keep visible gaps between groups. |
| Cold, arid, or coastal planting | Tree `20002337`, Tree `20002388`, Tree `20002948` | Native material names identify fir, baobab, and coconut respectively. Select the family appropriate to the site and repeat it along related landforms. Leave rocky or sandy stretches visible. |
| Warm accents and seasonal detail | Stone streetlight `20001014`, Lantern `20001172`, Snowman `20002561` | Place the stone lamps at viewing entrances or steps, top-pivot lanterns beneath a structural beam, and snow detail at a place to stop. Keep their strongest silhouette or glow out of the main view unless they carry it. |
| Water and runtime pieces | Box-shaped water volume `10005106`, Waterfall 2 `20002118`, Wooden boardwalk `20001850` | Fit water to the bank and inspect the edges. The native fall has top, middle, and bottom mesh pieces. The narrow boardwalk comes from a gameplay category. The player reviews in-game rendering, flow, collision and runtime behavior. |

For trees and shrubs, select a [verified grass or soil patch](planting.md) before placing the roots. Check the exposed surface under the plant even when the asset has a grassy top.

## Combine the pieces in a view

- **Hill overlook.** Place a platform where players can look across a lower middle ground. Use the tall rock or the pavilion as the skyline focus, with low foliage and a bench outside the view opening. Stand at both ends of the guardrail and check the full outline.
- **Creek and pond.** Fit the ford, bridge or deck before the rock transition. Use the tree group to hold an approach, low planting to soften the far bank, and uninterrupted water next to the focal reflection. Test the shoreline and water contact from the height of the path.
- **Lantern court.** Fit beams, walls, and openings before hanging lights. Make brightness at the gate or the destination do the navigation work, and limit other pools of light to places with a purpose. Compare the same camera in neutral and target lighting.

The local render presets simulate point lighting for some fixture geometry. The player reviews actual glow, water appearance, weather and interactive or animated effects in Miliastra. Use the [scenic composition workflow](./scenic-composition.md#review-the-dressed-view-for-clutter) to decide which clusters and accents improve each player view.
