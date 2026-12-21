# Lighting, atmosphere and signs of use

Lighting conveys volume, time of day and direction. Decide what the player needs to recognize at each step before arranging the lit surfaces. These presets are for comparisons in Blender. Verify actual in-game lighting, fog, water surfaces and dynamic effects separately.

## Plan which surfaces receive light first

At a night market, for example, the player needs to find a hot food stall from the intersection and recognize the pickup counter on approach. Let the bright underside of the canopy set off the dark edge of the sign, then make the worktop brighter than the empty table beside it. Leave a short stretch of dark wall between stalls. If the lanterns shine brightly but miss the worktop, first check how far forward or back they sit relative to the canopy edge and counter. Brightening every lamppost makes the distant exit harder to locate.

1. Lock the player camera and exposure. Start in ordinary light and check openings, countertop thickness, curbs and supports. If these cues are missing, fix the structure first. For a color-only brief, record the limitation.
2. Switch to the target time of day. Identify the light source, the surface it actually illuminates and a nearby surface left dark. Check what you recognize first in a thumbnail and inspect the main boundaries in a grayscale copy of the same image. Keep gradual reveals and deliberately low-contrast moods.
3. Determine whether the issue comes from lighting or materials. Lock lighting when adjusting color. Lock materials and geometry when adjusting light. Use `--lighting-study` from the [fixed-camera comparison guide](art-comparisons.md) for lighting tests and keep the original renders from before and after each change. Important routes should also have openings, steps or signs to guide players in ordinary light.

| Intent | Starting preset | Adjust first | When to stop |
|---|---|---|---|
| Sunny street | `day` | Use eave shadows to show slab thickness. Keep a bright edge on a side wall or door frame when the entrance is backlit. | The doorway is recognizable from the intersection and the first step is visible on approach. |
| Overcast or after rain | `overcast` | Distinguish outside from inside with continuous wet stone and dry areas under the eaves. Connect the shadows under trees. | The shoreline, steps and paths remain clear with reflections removed. |
| Harbor at dusk | `dusk` | Give shelters and masts clear silhouettes. Keep one warm accent at the end of the pier. | Nearby window bands leave the distant view intact and the shore is distinct from the water. |
| Night market or moonlit night | `night` | Group market lighting by stall. In moonlight, reserve highlights for outer step edges and open water. | The next cue is visible in the direction of travel and shadows retain depth. |
| Cave or interior | `interior` | Look for lit surfaces at a doorway, light well or service desk. Preserve distinct light and dark values in the foreground and background. | With the roof intact, the focal point and way back are clear. Use a cutaway only to inspect structure. |
| Snow or fog | `overcast` | Reduce detail on distant mountains, separate snowy surfaces through temperature and changes of plane, and keep a nearby scale reference. | The ground and distant slopes remain distinct when the whole image is reduced, avoiding a field of pure white. |
| Fantasy courtyard | Choose the preset closest to the time of day | Let one unusual feature shape its surroundings. For example, arrange seats facing the heart of a glowing tree and leave a circular opening under it. | The tree's center and the approach remain clear when you temporarily reduce the glow. |

`dusk`, `night` and `interior` can add preview point lights near fixtures. Adding fixtures also changes the lighting conditions. Check the [native appearance fields](backend-compatibility.md) and WebGL. Clearly flag effects that work only under presentation lighting.

## Build a group of environmental details around one action

Ask “Who just did what here, and where will they go next?” Trace the action from the source of supplies to the work surface and then to the destination. A single object can serve all three roles. Add only what the scene needs.

| Place | Relationships between objects | Space to keep open |
|---|---|---|
| Boat repair platform in a fishing village | Long stock lies along the shoreside supports, offcuts collect at the cutting end and a short cart faces the way out of storage. | The carrying route between hull and shore |
| Tea pavilion after rain | The wet color stops at the drip line. Stool legs stand in the dry area and cups and plates sit near the edge within reach of seated guests. | Sightlines to the water and room to get in and out of seats |
| Old mountain path | Rock strata run in a common direction. Outer bends show erosion, aquatic plants gather in damp hollows and exposed stone shows through the middle of the steps. | The well-traveled path and footholds at turns |
| New exhibition hall | Group ticketing, waiting and exhibits separately. Place metal trim only where surfaces bear loads or receive frequent contact. | An uninterrupted backdrop around the exhibits and room for the queue to turn |

**Start with a cause in natural settings.** Look for crowns leaning in the wind at exposed passes, water and rubble collecting at the foot of slopes, and a contrast between eroded banks in fast currents and sheltered shallow coves. Model one close-up contact detail that explains the cause. Repeat the relationships in groups in the middle distance and keep only the broad terrain contours far away. Preserve the intended regularity and cleanliness of engineered embankments, formal rows of trees and new construction. Use the [decoration review](decoration-review.md) to verify that these arrangements leave routes clear.
