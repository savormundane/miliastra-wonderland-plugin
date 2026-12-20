# 2D Pixel Art & Geometric Mosaic from Native Primitives

Use for flat pictures, sprites, signs, murals, or layered illustrations assembled from Miliastra pieces. Choose the style, target dimensions/orientation, reference image and real component budget from the request. This is physical 2.5D geometry with thickness, not a native 2D sprite or a texture import.

For a requested visual match, follow the [reference match workflow](./scene-craftsmanship.md#reference-driven-layouts) before fitting the image. Compare the initial layout and the finished piece with the original target at the same crop and scale, alongside any quantized-grid accuracy check.

## Sticker references

Follow the requested expression, subject and style. For example, if the user names the “Paimon’s Paintings” series, inspect a relevant reference from that collection and adapt its composition to the chosen grid. For an original sticker, make the expression readable at the target size. Cite any reference actually used.

## Choose a construction

- **Pixel mosaic**: sample or hand-design a small grid and a limited palette. Use thin `10009001` cuboids; one cell is the straightforward baseline. Merge adjacent cells of identical color into non-overlapping axis-aligned rectangles before placing them; verify the reconstructed grid is identical. Palette reduction and dithering are optional: dithering can increase visual noise and piece count. Preserve intentional transparency as empty cells, not transparent geometry.
- **Geometric mosaic**: compose the image from colored rectangles, circles/ellipses and triangles, or use a geometric-approximation tool as an intermediate design. Build broad background regions first, then visible details, prioritizing silhouette and focal features under the budget. Overlapping shapes need an intentional depth order; review edge intersections and the result from the intended viewing angle. Fitting software output is only a plan: it is not already a `.gia`.
- **Hybrid**: pixel grid for small details and larger geometric regions for backgrounds where their styles fit. Distinguish visual quality from exact pixel reconstruction.

For the bundled direction-guided ellipse fitter, foreground masks, reconstructed backgrounds, lower-budget refits, and fold-out placement, use [Painting masks, fitting and folded projection](./folded-painting.md).

## Reproducible bounded geometric fitting

For a painting, inspect a real reference and crop away surrounding photograph/museum frame as requested. Fit the actual reference pixels at an appropriate available resolution; do not first reduce it to a coarse pixel grid unless that aesthetic is requested. Preserve the original aspect ratio and identify the source and any crop. Original-resolution fitting is an approximation, not a claim of exact painting or in-game fidelity.

[Geometrize](https://github.com/Tw1ddle/geometrize-lib-example) can fit 2D ellipses and export their parameters as JSON. Its normal shapes may extend beyond the input canvas. If the picture must contain only the painting and no outer mask, use the supplied `scripts/geometrize-bounded.patch`: in the default shape creator it constrains each rotated ellipse's center and rotated AABB after both initial creation and each mutation, so the candidate's entire shape stays within the canvas before scoring. Custom shape creators and other shape types are not covered by this patch. This is different from trimming a finished fitting after optimization, which can change the image. Check the final JSON again before modeling.

**Reproduce the implementation used in this workflow:** Geometrize's [C++ library](https://github.com/Tw1ddle/geometrize-lib) and [CLI example](https://github.com/Tw1ddle/geometrize-lib-example) are MIT-licensed; retain their LICENSE files and attribution when distributing them. The patches were tested against library commit `d0f652d299e58a9c68e8377c9202b89d474cf580` and example commit `d6231fc14304eb84248d6362443a2ee9d681a71e`. Obtain the example and its submodules according to upstream instructions, check out the tested commits, and apply `geometrize-bounded.patch` in the library root and `geometrize-example-alpha.patch` in the example root with `git apply --check` followed by `git apply`. Build using the example's upstream Qt/qmake setup with C++17 enabled or an equivalent C++17 compiler; keep upstream source/license and patches available for review. If upstream changes and a patch does not apply, inspect and adapt it rather than claiming the bound is active.

For example, from an isolated work directory with Git and Qt's `qmake` / C++17 build tools installed (set `SKILL_DIR` to this Skill's absolute path):

```bash
git clone https://github.com/Tw1ddle/geometrize-lib-example.git
cd geometrize-lib-example
git checkout d6231fc14304eb84248d6362443a2ee9d681a71e
git submodule update --init --recursive
git -C lib/geometrize checkout d0f652d299e58a9c68e8377c9202b89d474cf580
git -C lib/geometrize apply --check "$SKILL_DIR/scripts/geometrize-bounded.patch"
git -C lib/geometrize apply "$SKILL_DIR/scripts/geometrize-bounded.patch"
git apply --check "$SKILL_DIR/scripts/geometrize-example-alpha.patch"
git apply "$SKILL_DIR/scripts/geometrize-example-alpha.patch"
qmake geometrize-lib-example.pro -after "CONFIG-=c++11" "CONFIG+=c++17"
make  # use the make tool matching the selected Qt compiler, e.g. mingw32-make on Windows
```

Follow the user's network-routing preference for cloning and submodules. `qmake` is a build tool here; the CLI example itself declares `CONFIG -= qt` and does not require a graphical Qt application.

The example's `uint8_t` alpha CLI parameter may parse numeric `255` as a character; the example patch changes only that argument to an integer type. After rebuilding, an example fit is `geometrize_lib_example -i image.png -o shapes.json -t rotated_ellipse -s 2000 -c 100 -m 40 -a 255`. The count excludes the example's added background rectangle; independent-static export adds no hosts. Check every output alpha is `255`. Tune the shape count and search effort to the request and compare the result to the source; do not claim a fixed shape count is optimal. PNG, SVG, JSON, and arbitrary mesh data are intermediate designs, not directly importable native game geometry.

[Resolve the Blender executable](./getting-started.md#resolve-the-blender-executable), then use the bundled adapter to convert bounded, opaque Geometrize JSON to a vertical native painting.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/geometric_art.py -- --input shapes.json --image-width W --image-height H --canvas-width 3.84 --thickness 0.02 --layer-spacing 0.0002 --budget 4000 --out-dir deliverables --name painting
```

Use the true image dimensions `W`, `H` and user-specified size/budget; the numbers above are an example, not universal defaults. The adapter accepts Geometrize rectangles (type 1), ellipses (8), rotated ellipses (16), and circles (32); it rejects other types, alpha below 255, invalid dimensions, and shapes outside the canvas rather than silently dropping or approximating them. `--budget 0` means no user-specified cap. Extremely small shapes that round to zero at the builder's four-decimal scale precision cannot be exported: refit, increase the artwork size, or opt into `--drop-subprecision` directly (instead of ad-hoc pre-filtering) so the dropped count is recorded in `*.geometry.json`. The adapter normalizes ellipse `rx` rotations into `[-180, 180)` and writes the model, request, GIA, expected-floating sidecar, and a geometry summary; it does not itself perform image fitting or render-quality assessment.

## Placement and depth-order correctness

For a vertical painting, place the image in Blender X/Z, facing negative Y, with component centers ordered in Y. Keep each cuboid/cylinder's physical thickness consistent; overlapping layers necessarily make the overall depth slightly larger. The adapter maps image-down coordinates and rotated ellipse axes to the backend's Y-X-Z rotations. Use actual evaluated mesh vertices to check the canvas bounds, orientation, and each component's thickness; rotated object AABB corners can overestimate the visible extent.

The adapter gives each image-space AABB that overlaps or touches an earlier one a strictly later layer, and adds a small AABB margin to account for builder rounding. Since AABBs conservatively cover each primitive, distinct intersecting shapes have distinct stored depths; unrelated shapes can reuse a layer. Geometry can intentionally intersect behind the visible surfaces. Report the chosen spacing, number of layers, and total physical depth. Builder positions are rounded to four decimal places; spacing smaller than `0.0001 m` is rejected.

**Depth ordering does not guarantee no flicker.** The demonstrated `0.0002 m` layer separation survives the local request/GIA readback and rendered preview; increase spacing when needed and disclose the increased overall depth, or use non-overlapping surface decomposition.

## Map to actual assets

1. Use the verified colorable prefab IDs and measured dimensions in [Prefab Cheatsheet](./prefab-cheatsheet.md). Flatten cuboid `10009001` into rectangles. A flattened cylinder `10009008` can provide a disc/ellipse after checking its orientation. Triangular prism `10009004` is a particular triangle, not a generic three-vertex polygon; measure and test orientation, and approximate or split shapes that it cannot represent. Avoid assuming every SVG path, arbitrary triangle, curve, mask, gradient or transformed ellipse has a one-piece equivalent.
2. For a horizontal mosaic in Blender's XY plane, a cell at column `c`, row `r` in a `W × H` image, with size `p`, has center `(x0 + (c + 0.5)*p, y0 + (H - r - 0.5)*p)` and thickness along Z. This flips the image's downward row axis. A vertical artwork uses X/Z in Blender with Y as depth. Set a nonzero thickness and suitable overall size; use measured bounds when fitting other primitives. Verify rotations and exported coordinates with the established backend workflow.
3. Place rectangles with `MiliastraSceneBuilder.box(cat, name, x0, x1, y0, y1, z0, z1, color)` for a horizontal surface; for vertical walls use the same method with Z as image height and Y as thickness. Use `add_entity` / `fit` for other supported IDs. Supply actual color values; do not treat the ARGB blend-strength byte as transparency. A face-on Blender render is only a local preview of game appearance.
4. Count actual pieces after merging. Single artworks through 999 parts use one static prefab with a `10005018` host. Larger works use independent static entities. Follow user/backend limits and report a mode fallback if any. Flat pixel art can legitimately use mostly primitives; architecture-specific primitive-ratio guidance does not apply. Do not add pieces merely to fill a cap. If the image exceeds budget, iterate on grid resolution, palette, region merging or selective detail, explaining the fidelity tradeoff.
5. If compositing overlapping layers, use a small deliberate depth offset to avoid coplanar flicker, and verify it at normal scale and oblique angles. Alpha-blended SVG artwork may not reproduce in-game: opacity, color blending and the offline preview have different semantics; prefer opaque shapes where practical and mark unverified effects. Mark intentional mounted or suspended pieces appropriately for grounding checks; inspect actual support and clipping rather than treating every visual overlap as an error.

## Verification and export

- Save or describe the source, grid/shape count, palette, dimensions, orientation, merge method, component count and export mode. For a grid, compare a reconstructed image against the intended quantized grid; inspect the face-on image and an oblique view for mirror, rotation, gaps, unwanted overlap and z-fighting. Use even/overcast lighting if small pieces cast misleading shadows.
- **Framing wide/landscape vertical paintings in QA renders**: Default eye-level cameras (`Z=1.55 m` with `--focus bbox`) can crop the bottom edge or corners of short, wide vertical paintings (e.g., `4.0 × 1.92 m`). Pass `--focus-z <canvas_height / 2>` (and aspect-appropriate `--width`/`--height`, or an orthographic face-on render) so all QA views keep the full canvas in frame.
- Use the existing `scene_builder.py` and `export_gia.py` routes for native entities and their usual readback. A plain SVG, PNG, or arbitrary Blender mesh is **not** an importable native prefab; use `scripts/geometric_art.py` for the bounded, opaque Geometrize JSON types documented above, or implement and verify an appropriate adapter for other formats.
- Report T1 source validation, T2 export and T3 wire readback plus the visual checks relevant to the delivery. See [verification tiers](./geometry-and-visual-qa.md#1-the-three-verification-tiers-t1t3).

## Method references

- [Primitive Pictures](https://github.com/fogleman/primitive): iterative shape fitting, with triangle, rectangle and ellipse modes and SVG output; alpha/layering and supported shapes require adaptation to native pieces.
- [Geometrize C++ library](https://github.com/Tw1ddle/geometrize-lib) and [CLI example](https://github.com/Tw1ddle/geometrize-lib-example): iterative shape fitting and JSON shape output; the local bounded and alpha patches are adaptations of these MIT-licensed projects.
- [Pixel SVG Engine](https://github.com/GareBear99/image-to-pixel-svg-converter): sampling, optional palette reduction/dithering and run-length merging into rectangles; its SVG is an intermediate, not a `.gia`.
- [Aseprite CLI documentation](https://github.com/aseprite/docs/blob/main/cli.md): optional pixel-art preparation, palette and dithering controls. Its sprite files likewise need conversion into supported native pieces.
