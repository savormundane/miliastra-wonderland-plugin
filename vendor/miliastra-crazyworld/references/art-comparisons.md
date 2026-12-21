# Diagnose visual issues from the same camera

First identify **the exact part that should be visible from this camera**. Choose the closest example below, change one cause at a time, and verify from the original viewpoint. The files and commands are at the bottom of the page.

## Gallery entrance · Can color fix an occlusion?

The brief was “Make the full red disc recognizable from the main entrance. Keep the display panel, exhibits, architecture, and camera.” Each row shows the original on the left and the revision on the right. Compare the full-color views, then grayscale, then crops of the same area.

![A dark display panel at the entrance hides most of the disc. Moving the panel to the left reveals both the disc's outline and its base.](../assets/gallery/entry.webp)

- **Observation.** The red stands out on the left, but the panel's right edge cuts into the disc. In grayscale, both the foreground panel and the back wall look dark, with only a short arc visible. Brightening the disc alone would leave the outline interrupted.
- **One change.** Move the panel and its base together from X = −0.42 m to −3.28 m. Keep the overhead eaves, colonnade, main exhibit, and lighting fixed. In the right image, the disc's outline and pale base are visible from the main entrance.
- **Verification.** At 240 samples across the image, visible samples of the disc from the entrance rose from 218/982 to 972/982. The main original occluders were `panel_face` and `panel_trim`. Both side views measured 1302/1315. Keep the slight occlusion where the support meets the bottom of the disc. A clear side view alone cannot establish visibility from the front.
- **Exceptions.** If the user allows only color changes, keep the panel in place and explain the visibility constraint. If the main exhibit should appear only after entry, check the view at the intended reveal. Use the measurements to identify the cause. They provide no universal pass threshold.

**Recheck the two potential floating parts in the audit.** This model uses axis-aligned boxes. Downward sampling can miss the four slender columns beneath the overhang and the copper trim attached to the side of the eaves. In both versions, the actual meshes put the column tops and the underside of `roof_porch` at Z = 4.38 m, with all four capitals inside the eave slab's footprint. The back of `beam_lip` and the front of the slab both lie at Y = −0.65 m, with the trim within the slab's vertical extent. Keep these contacts and record the findings. Never move the structure or mark the parts as intentionally floating just to silence warnings. This bounding-box check is valid only for these unrotated solid boxes.

## Choose a comparison for a different problem

| Comparison | What changed in the view | First test | What to preserve |
|---|---|---|---|
| [Road bend](road-bend-example.md) | The narrowest centered clearance increased from 2.88 m to 4.78 m. A lantern on the outside also marks the curve. | Hide the lantern to reassess direction. Measure the clearance directly. The example changed railings, planting, and wayfinding cues together, so the lantern cannot take credit for the extra width. | The 4 m target passage and supports for the outer railing |
| [Subway entrance colors](building-art-cases.md) | The foreground strip looks more like a barrier after turning yellow. | Keep the colors fixed, try thinning the strip or recessing it into the paving, and check the first step again. These geometry changes still need testing. | Thickness and position when only color edits are allowed |
| [Stone doorway and Hydro Monument](room-entry-example.md) | Only part of the monument is visible outside. The monument and its base become clear after entry. | Confirm whether the goal is immediate visibility or a gradual reveal. For the latter, check the opening from outside and the monument after entering. | The mechanism's position and the actual walking surface elevation |
| [Continuous gallery](macro-worldbuilding-guide.md#repetition-at-a-route-decision) | A railing crosses the doorway and blocks entry. | Open only one bay at the landing and look again from the preceding turn. | The other spans, the rhythm of the columns, and protection along exposed edges |
| [Twin-duct survey craft](hero-props.md) | Cutting the part count can turn the duct openings into solid discs. | Merge secondary blades first, then compare the openings from above and the bow and stern from the side. | Actual connections at the rotor supports and wing roots |

## Compare two renders of your own

Run from the skill root. Use separate output directories for the two `render_preview.py` runs. Repeat `--require-vista entry` with each required camera name. For reference matching, use `ref_match`. If any required camera is missing, duplicated, or invalid, fix it before proceeding. After each render, keep `render_manifest.json` and the PNGs beside it.

```powershell
python -B scripts/compare_vistas.py work/baseline work/final --vista entry --out work/entry.png
```

The comparison script requires Pillow. It uses the original camera names to check the manifests, file checksums, framing, resolution, lighting, and color settings, then outputs two columns of color and grayscale thumbnails. Add `--crop X Y WIDTH HEIGHT` to extract the same region in pixels from the top-left corner of each original. For a lighting-only study, use `--lighting-study` to allow changes to lights and the background while holding the camera and exposure fixed. The script cannot prove that only one object changed. Check source data separately for local edits. Inspect the comparison image after generating it. For reference matching, also compare the user's target with each stage separately.

The manifest comparison covers only recorded settings such as light type, energy, position, shadow toggle, sun angle, and area light dimensions. Verify custom light nodes, world nodes, compositing, and external textures separately.

## Reproduce the gallery example

[Locate Blender](getting-started.md#resolve-the-blender-executable) with the environment check. This short example uses basic primitives to generate two independent sets of project files, camera views, and diagnostics in the working directory. The final command also regenerates the comparison sheet from the source renders.

```powershell
$blender = (python -B scripts/doctor.py --skip-blender-probe --json | ConvertFrom-Json).blender.path
$common = @('--factory-startup','--background','--disable-autoexec','--python-exit-code','1','--python')
foreach ($stage in @('blocked','clear')) {
    $f = "work/gallery/$stage"
    & $blender @common examples/gallery/build.py -- --stage $stage --out $f
    & $blender @common scripts/render_preview.py -- --blend "$f/court.blend" --request "$f/court.request" --require-vista entry --require-vista side --width 800 --height 450 --lighting day --out-dir "$f/views"
    & $blender @common scripts/check_visibility.py -- --blend "$f/court.blend" --request "$f/court.request" --subject-prefix sun_disc --width 800 --height 450 --samples 240 --out "$f/visibility.json"
}
python -B scripts/compare_vistas.py work/gallery/blocked/views work/gallery/clear/views --vista entry --crop 216 114 368 224 --out work/gallery/entry.webp
```

[Sampling coverage and limitations](visibility.md) · [Gallery source](../examples/gallery/build.py) · [Full audit](geometry-and-visual-qa.md)
