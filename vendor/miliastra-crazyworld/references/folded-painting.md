# From painting cutouts and ellipse fitting to folded paper art

For oil painting fits, upright foregrounds, folded paintings, paper sculptures, or simplified versions of existing ellipse art, keep the reference image, main viewpoint, and object budget from the request or existing project. For flat art, use the existing flat exporter from section 2 onward. Run the commands below from the skill root. Keep intermediate results and exports in the project's working directory, leaving inputs and caches in place. In these examples, `$w` is the absolute path to the working directory for this fit and `$blender` is the resolved Blender executable.

## 1. Trace outlines, save the foreground, and fill the background

1. Correct the reference image's orientation, convert it to RGB, and crop out the frame. Save a copy of the original crop. Use one coordinate system for all layers. Check the initial layer separation against the original painting. Trace a mask for each object that will stand independently or each group at the same depth. Add vertices at sharp corners, notches, changes in direction, and contact points at the base. Trace thin oars and spires on an enlarged image if needed, then scale the coordinates back. Reflections and cast shadows usually stay on the horizontal plane.
2. Use a mask the same size as the input image, with white for the foreground. Alternatively, supply polygon JSON in the form `{"size":[W,H],"polygons":[{"outer":[[x,y],...],"holes":[[[x,y],...]]}]}`. For tracing, use the center of the top-left pixel as integer (0,0). Holes can preserve the water between an oar and a rower. A single mask may contain several disconnected parts. Keep separate masks for objects that need different bases.
3. Limit color-based refinement to the outline. For example, a cypress is warmer and darker than the surrounding blue sky. Combine a distance field with local color differences to shift the boundary within a narrow band. A global warm-and-dark threshold can capture background pixels. Prefer the traced polygons for blue roofs and pale spires. Overlay the mask edges on the original, then inspect the treetop, oars, and negative space separately.
4. Save each foreground element in its **original painted colors**. Combine all masks for foregrounds to be removed and fill the background once using their union. For small boats, row filling samples water patterns on both sides of the gap in the same row and blends them. For large occlusions, fill inward from the edges. At each step, use existing overlap pixels to match intact patches at a similar height. Overlaps are feathered by default. If seams remain visible, use screened Poisson blending to integrate the donor gradients. The actual texture behind an occlusion is unknown. Look for duplicated stars and bent reflections in the water.

```powershell
python scripts/prepare_painting_cutout.py "$w/painting.png" --polygons "$w/boats-traced.json" --out-mask "$w/boats.png" --fill rows --margin 2 --out-background "$w/clean.png"
python scripts/prepare_painting_cutout.py "$w/painting.png" --polygons "$w/tree-traced.json" --refine cypress --band 4 --out-mask "$w/tree.png"
python scripts/prepare_painting_cutout.py "$w/painting.png" --mask "$w/foreground-union.png" --out-mask "$w/union-checked.png" --fill patches --seams poisson --out-background "$w/clean-sky.png"
```

The script respects EXIF orientation in both reference images and bitmap masks. Use the displayed image orientation for polygon coordinates.

## 2. Allocate parts by layer and fit ellipses along the brushstrokes

Split the background at the fold and fit each side separately. For a foreground object, use **the same rectangular crop from the original painting and its mask**. Record the top-left offset and original dimensions of the crop. This lets a small oar use the full local working resolution. In the 250-part example with a foreground boat below, first crop the sky and water from `clean.png` generated in section 1. Then crop the same region from the original image and the individual boat mask. To place several boats independently, repeat the last two lines for each boat, keeping separate filenames and offsets.

```python
from pathlib import Path
from PIL import Image

w = Path("work/painting")  # Replace with this fit's working directory.
boat_box = (278, 334, 359, 395)
clean = Image.open(w / "clean.png")
clean.crop((0, 0, 670, 233)).save(w / "sky.png")
clean.crop((0, 233, 670, 520)).save(w / "water.png")
Image.open(w / "painting.png").crop(boat_box).save(w / "boat-rgb.png")
Image.open(w / "boats.png").crop(boat_box).save(w / "boat-local.png")
```

Fitting requires Pillow and NumPy. Cutouts and background filling also require SciPy. If needed, run `python -m pip install pillow numpy scipy` in a regular Python environment. On first use, the fitter compiles its C++17 core with `g++` or `clang++` on `PATH`. Subsequent runs reuse the local cache.

```powershell
python scripts/fit_painting_ellipses.py "$w/sky.png" --output "$w/sky.json" --budget 120 --max-side 335
python scripts/fit_painting_ellipses.py "$w/water.png" --output "$w/water.json" --budget 90 --max-side 335
python scripts/fit_painting_ellipses.py "$w/boat-rgb.png" --mask "$w/boat-local.png" --output "$w/boat.json" --budget 40 --preview "$w/boat-fit.png" --report "$w/boat-fit-report.json"
```

- **Orientation field.** Compute the luminance gradient and locally accumulate its second-order products into a structure tensor. Align the major axes of most ellipses with the edge tangents. Keep some random orientations for the search. This lets the brushstrokes follow the swirls in *The Starry Night* and the horizontal ripples extend naturally across water.
- **Select ellipses.** Sample candidate centers in high-residual areas and try different major axes, minor axes, and angles. For each candidate, find the optimal mean RGB over its footprint and score the reduction in squared RGB error after replacement. Assign an initial cost to uncovered pixels to favor broad forms early and fine detail later. Limit computation with local scans, incremental error updates, and a fixed random seed. Fine-tune the position, scale, and rotation of the best candidates. Include the mask boundary in scoring and constraints, and keep the final geometry within the canvas.
- **Occlusion and metrics.** Redraw in output order and record which ellipse ultimately owns each pixel. Remove fully occluded ellipses and recompute colors from the remaining visible pixels. Inspect `mask_coverage`, `outside_mask_pixels`, `min_visible_pixels`, `covered_rgb_rmse`, and the transparent-background preview. Coverage is measured on the working raster. RMSE applies only to covered regions. A thin oar may occupy just a few pixels and disappear even at high overall coverage.
- **Fine tips on a tight budget.** With a mask, compare `mask_topology_8.components` and `covered_mask_topology_8.components` in the report using 8-connectivity at the same working resolution. Boats that started separate should stay separate. In a 25-ellipse cypress test, coverage reached 86.7%, but one connected component in the original mask became two as the treetop broke away. Isolate the tip or oar and fit ellipses along the outline that overlap the main body, or reallocate parts from a low-contrast background. Recheck the component count and the local projection.
- **Optional refinement.** Once outlines and layers pass review, add `--refine-passes 1`. Try 2–4 passes if further refinement is needed. Update the visible area to account for occlusion by upper layers. Try changes to position, angle, and semiaxes only where they can improve the local fit. In a local 700-ellipse fit of *The Starry Night*, four passes reduced visible RGB RMSE from 28.23 to 26.28. After four passes on the 25-ellipse cypress, coverage rose to about 92.9% but the tip stayed detached. Check connectivity separately.
- **Part count and speed.** `--budget` caps a single fit. Read the actual count from `shape_count`. For a strict total budget, reserve parts for trees, boats, spires, and key celestial objects before allocating broad background colors. If the fit uses fewer parts than planned, raise the local resolution or assign the balance to layers with measurable residuals. When reducing the count, refit with the new budget and preserve the colors and outlines on both sides of occlusions. Start by checking features only a few pixels across their narrow dimension. Try a tighter crop or a larger `--max-side` first. Increase `--candidates` if the proposed orientations or scales are poor. To refine a particular swirl, give that region its own mask and budget, then check the overlap order in the composite.
- **Two example allocations.** In a 5000-ellipse fit of *Impression, Sunrise*, the three boats and their occupants used 900 ellipses and the harbor used 480, preserving the gaps beside the oars and the reflections below the hulls. Refitting *The Starry Night* from 8000 to 2000 ellipses allocated 1080 to the sky, 265 to the ground, 75 to the ridge, 320 to the cypress, and 260 to the village. These allocations are specific to those compositions. In whole-image tests of *The Starry Night* with the built-in fast fitter, a 384-pixel long side, and 96 candidates, both 700 and 50 ellipses covered over 99%. Visible-pixel RGB RMSE was about 28 and 39 respectively. Fewer parts mainly cost fine brushstrokes. With a warm local cache, the 700-ellipse full painting took about 1 second and a 120-ellipse cypress mask about 0.2 seconds, counting only processing inside the fitting command. Working resolution, candidate count, CPU, and compiler all affect runtime.

## 3. Fold the 2D ellipses into a 3D scene

Use an orthographic main view looking from −Y toward +Y at a downward angle θ. Let s be the width of one original image pixel in meters, W the image width in pixels, f the fold row, and b the base row of an upright object. Use continuous pixel-edge coordinates x and y in the same original image, with y increasing downward. The fitter's JSON already places the first pixel center at (0.5,0.5). Scale the fitted crop coordinates to the source crop dimensions, then add the crop offset. Apply the half-pixel conversion only once.

| Part | Blender center (X,Y,Z) before adding layer thickness |
|---|---|
| Water or ground | ((x−W/2)s, (f−y)s/sinθ, 0) |
| Sky backdrop | ((x−W/2)s, 0, (f−y)s/cosθ) |
| Upright object | ((x−W/2)s, (f−b)s/sinθ, (b−y)s/cosθ) |

At θ=30°, horizontal depth doubles (2×) and vertical height scales by about 1.155×. Apply the same linear transform to the center and **both semiaxis vectors**. After nonuniform scaling of a tilted ellipse, the two vectors may no longer be perpendicular. Use the SVD of the 3×2 matrix to recover the principal axes and radii. Set the two diameters and a small thickness on the native tintable cylinder `10009008`. Offset successive layers slightly toward the camera to preserve the front projection. Recheck the accumulated depth from an oblique angle.

Adapt the dimensions in the manifest below. The example painting is 670×520 with the fold at the row 233 boundary. The sky crop spans (0,0)–(670,233), the water (0,233)–(670,520), and the foreground boat (278,334)–(359,395). Take `fit_size` from the `width` and `height` in each output JSON. Use the original crop dimensions for `source_size` and the actual hull-water contact point for `baseline_y`. File paths are relative to the manifest.

```json
{
  "image_width":670, "image_height":520, "fold_y":233,
  "canvas_width":26.8, "elevation_deg":30, "expected_count":250,
  "layers":[
    {"name":"Sky","plane":"backdrop","shapes":"sky.json","fit_size":[335,117],"source_size":[670,233],"count":120},
    {"name":"Water","plane":"ground","shapes":"water.json","offset_px":[0,233],"fit_size":[335,144],"source_size":[670,287],"count":90},
    {"name":"Boat","plane":"upright","shapes":"boat.json","baseline_y":383,"offset_px":[278,334],"fit_size":[81,61],"source_size":[81,61],"count":40}
  ]
}
```

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/build_folded_painting.py -- --manifest "$w/painting.json" --out-dir "$w/out" --name painting
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/export_webgl_preview.py -- --blend "$w/out/painting.blend" --request "$w/out/painting.request" --out "$w/out/preview.html"
```

## 4. Trace problems through intermediate results

| Symptom | First checks |
|---|---|
| An oar, treetop, or gap between buildings is already missing in the black-and-white mask | Correct the tracing, preserve holes, and narrow the edge refinement band. |
| The mask is correct but a tip disappears in the fit preview | Tighten the crop, raise that layer's working resolution, or adjust the budget. Locate uncovered pixels. |
| After a foreground object stands up, another boat or tree appears behind it | Inspect the cleaned background alone. Check the foreground mask union and the reflections that should remain. |
| The moon looks narrow from the front or tilted slivers protrude | Check the main view in the JSON first, then the semiaxis SVD, rotation conventions, and actual mesh vertices in a normal Blender session. |
| The front aligns but the side shows gaps, penetration through the ground, or incorrect layer order | Measure the distance from the actual ellipse edge to **the top surface of the ground at that location**. Adjust the base, layer order, or contact depth. If necessary, move along the main camera's sightline and measure again. |

The export report's `layer_support` records how many actual ellipses extend past the nominal fold or base and by how many pixels. For an `upright` layer, a negative `bottom_minus_baseline_px` means the lowest outline still lies above the nominal baseline. This value excludes the local ground's top surface elevation. Check the actual contact separately if both layers are thick or the ground has holes.

Finally, align the orthographic view saved in the `.blend` with the original painting. Use the WebGL perspective preview to inspect oblique close-ups and contact between thin pieces. Read back the GIA to check the actual part count, colors, and spatial transforms. The player reviews the in-game appearance.
