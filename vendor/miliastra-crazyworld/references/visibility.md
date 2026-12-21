# Subject visibility at a named vista

Use this optional check when a landmark is hard to read in a [preview](./geometry-and-visual-qa.md). [Resolve Blender](./getting-started.md#resolve-the-blender-executable) and use the same vista and frame dimensions as the render.

```powershell
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/check_visibility.py -- --blend scene.blend --request scene.request --vista entry --subject-prefix tower_ --out work/visibility.json
```

- `--request` locates `scene.request.vistas.json` from `builder.add_vista()`. Alternatively use `--cameras path/to/vistas.json`. Repeat `--vista` for exact names or omit it for all named vistas.
- Repeat `--subject-prefix` to measure a group as one silhouette. Check `subject_names` for the matched Blender mesh or entity names. To check whether the roof hides the sign, select only the sign.
- The defaults are `--width 1280 --height 800 --samples 160`. Blender casts a grid of 160 × 100 rays through the camera frame. The script reads the saved scene and writes only the diagnostic JSON.

Check `render_only_candidates` first. The probe samples the evaluated viewport meshes. Objects hidden in the viewport can still block the actual render. The count and sample flag object-level candidates. Collections, per-render modifiers and shader visibility can also differ. Inspect the saved image, especially for imported projects.

For each entry in `views`, `isolated_hits` counts rays reaching the subject in isolation. `visible_hits` counts those still reaching it in the full scene. `visible_fraction` divides visible hits by isolated hits. `frame_fraction` divides visible hits by all rays. For example, 200 visible hits out of 400 isolated hits on the default grid means half the in-frame silhouette is visible and covers 1.25% of the frame. `occluders` lists the nearest blockers by lost ray count.

A cropped subject can score 1.0. Inspect the render for framing, especially with `touches_frame_edge`. Zero isolated hits yield `null` and `no_subject_samples`. Check camera direction, clipping and object size. With `few_subject_samples` (under 25 hits), try `--samples 320`. Rays treat evaluated meshes as opaque, including glass, cutout foliage and box proxies. Compare the named render before changing geometry. These values carry no aesthetic pass threshold.
