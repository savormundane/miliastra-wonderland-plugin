# Session-only Blender editor

Use the Yuanxing library with its local geometry and textures. The editor does not install an add-on, fetch assets or require a network connection. Use a separate Blender process. The commands below start an empty scene. Never run the thumbnail extractor in a working scene because it resets the scene between library files.

## Launch from the skill root

In a fresh PowerShell session, set the paths for the current process only. Use the library root reported by `scripts/doctor.py` and a workspace directory for the cache. Keep the cache outside the skill. Regenerate it after changing library versions.

```powershell
$blender = "PATH_TO_BLENDER_EXE"
$env:YUANXING_LIBRARY = "PATH_TO_LIBRARY"
$env:MILIASTRA_THUMBS = "PATH_TO_WORKSPACE/thumbs"
$env:BLENDER_USER_CONFIG = "PATH_TO_WORKSPACE/session-config"
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/blender_editor_thumbs.py
& $blender --factory-startup --disable-autoexec --python-expr "import bpy; bpy.ops.wm.read_factory_settings(use_empty=True)" -P scripts/blender_editor.py
```

## Edit and export

- Open the Miliastra tab in the 3D Viewport sidebar. Search by name, category or game template ID. Use the plus button to place at the 3D cursor. Replacement preserves the active object's transform and clears its custom tint.
- Choose drag placement and drag a thumbnail from the top of the viewport. Release over geometry to place the model pivot at the hit point. Shift uses the horizontal plane through the 3D cursor. Esc cancels. Check the pivot and ground contact before export.
- Use standard Blender transforms and duplication. Apply color to selected supported instances. Check blending in Material Preview. The game may display materials differently.
- Save the project as a .blend. Reopen it in another editor session to continue. Only panel instances count for export, including hidden ones unless selection filtering is enabled. Editing display vertices does not create a new game mesh.
- Use a new GIA filename. A single static prefab uses the world origin and 1–999 decorations. The other option writes independent static entities.
- For an explicit [GIL edit](gil-editing.md), select the source, inspect, choose the operation and preview. Save a new copy. Poses use game coordinates with Y up. Changes require a fresh preview. The panel never loads or edits a game save at startup.
- To place a decorated static empty-model prefab already in the library, enter its prefab ID and one or more poses. Each placement gets its own decorations.
- For deletion, pick one or more entity IDs from the search results or combine filters. Page through the preview and check the full selection. Instance decorations follow their parent. The library template remains available.
- For advanced batches, set any optional backend environment variables before launching Blender. Select a JSON plan, preview its steps and generate the detailed report in the Blender Text Editor. Review the IDs, changes and counts before saving. The panel checks the source, plan and output hashes again on save.

## Checks

Run each script under `tests/blender/` in its own background Blender process with the variables above and `--factory-startup --disable-autoexec --python-exit-code 1`. GIL tests use synthetic saves. Readback checks are offline.
