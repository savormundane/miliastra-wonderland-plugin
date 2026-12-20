# Getting Started From Scratch

Run commands from the skill root or supply absolute paths to the scripts. Save results in the working directory of the user's project.

## First run

### Start without modeling software

If you can read the skill text, you can provide a plan the user can build by hand. Describe the main silhouette, part count, dimensions of each group, relative placement, and anything still to verify. For a primitive manifest, follow the [three-part bench](../examples/no-install/bench.json) format. Use center positions with Y up. In the example, the two supports extend from 0 to 0.38 m. The bottom of the seat is at 0.38 m and the top at 0.46 m. Recheck contact after resizing. If you cannot run tools, provide the complete JSON in the conversation and state that export and verification are pending.

| Goal | Minimum requirements | What you can do if something is missing |
|---|---|---|
| Concept, native primitive draft, or manual build steps | An assistant that can read and write text | Give the plan in chat. Judging a reference image also requires image viewing. |
| Export and verify a GIA from a primitive manifest or an existing request | Complete skill directory and Python 3.10+ with the standard library | Keep the component manifest. Existing components need no further catalog search. |
| Edit and render basic primitives or generate an interactive WebGL preview | Blender 4.x / 5.x, optionally using its bundled Python | Export a usable GIA first or keep the draft. Neither Node nor a plugin is required. |
| Search local prefabs | Python 3.10+ and [an index from either library](#asset-libraries) | Suggest candidates only from the [example index](scenic-prefab-recipes.md) and mark them as unverified. |
| Measure native prefabs and preview their actual geometry | Blender 4.x / 5.x, an index, and the corresponding Yuanxing meshes or XingGou GLBs | Look up IDs if the catalog is available. Use proxies only for layout. |
| Generate review sheets, fit paintings, or use the plugin | Install only the applicable optional tools listed below | Continue any steps that do not depend on the missing tool. |

### How the agent should present choices

First determine whether the issue affects the task. For a primitive-only export, continue past a missing-library warning. If the task requires or defaults to a library and no usable one is detected, follow the [library selection guidance](#asset-libraries) to ask the user and recommend Yuanxing. If the user has already chosen a library, follow its instructions directly.

When the only goal is GIA export from a primitive manifest or existing request, look for an installed interpreter first. Suggest installing Python alone only if none is available. When the user also needs a `.blend` or renders, look for Blender first and try the export test below with its bundled Python. If it passes, skip a separate Python installation.

> Blender's bundled Python can handle both your project and GIA export. I can download the portable version from Blender's official site into `work/tools/` in the project, verify it, and continue the build. Would you prefer that, provide the path to an existing Blender installation, or get a primitive manifest first without installing anything?

Adapt the example to the current operating system. Before installation, download, or sign-in, explain what the task requires, where it comes from, and where you will install it. Stay within the user's authorization. If the user has already chosen or authorized an option, proceed within that scope. If the terminal is unavailable, provide the corresponding manual steps. An error alone does not justify reinstalling the entire toolchain.

### Check and install in order

1. On Windows, list candidates with `Get-Command py,python,python3,blender -ErrorAction SilentlyContinue`, then try `py -3 --version` or `python --version`. A Microsoft Store placeholder does not count as a verified installation. On macOS and Linux, run `python3 --version`. If Blender is installed, check `python/bin` under its version directory and invoke the interpreter directly to verify the version. In later examples, replace `python` with the working command.
2. If only Python is missing, get authorization and install a supported 3.10+ release from [Python's official downloads](https://www.python.org/downloads/) or the system package manager. On Windows, check the source with `winget show --id Python.Python.3.13 -e` before running `winget install --id Python.Python.3.13 -e`. Locate the interpreter again and run the primitive test below. Skip pip for ordinary exports.
3. For a project or renders, select a compatible version from [Blender's official downloads](https://www.blender.org/download/). If a portable build is already available, set `BLENDER_BIN` directly. Run the `blender-basic` test below. Basic primitives require no Yuanxing Toolbox installation.
4. Install extras only as needed. Review sheets use Pillow. For folded paintings, follow the [painting guide](folded-painting.md) to choose Pillow, NumPy, SciPy, and a C++17 compiler. Prefer a project virtual environment. For example, run `python -m venv work/.venv`, then use that environment's interpreter with `-m pip install Pillow`. Plugin mode also requires a version of `miliastra_ugc` that matches the assets. Do not install `bpy` or `mathutils` via pip to resolve a missing asset library.
5. Once verified, resume the user's original task. Command-line settings and environment variables set here affect only the current process and its children. Set them again in a new terminal. Once the actual deliverables pass their applicable checks, skip any remaining optional installations.

## Asset libraries

### Explain the differences before selecting a library

Give priority to the library or path the user specified. Otherwise, detect existing libraries first, preferring Yuanxing with XingGou as a fallback. If the task requires or defaults to a library and the search finds no match, the index is unusable, or required meshes are missing, recheck known paths. If no usable library remains, ask the user and wait for their choice. List Yuanxing first and mark it as recommended. If the user has already selected a library, ask directly for its path or how to repair it. Obtain consent before downloading, switching libraries, or changing to a primitive-only build.

> I couldn't find a usable asset library in the paths checked. I recommend Yuanxing Toolbox for its wider game ID coverage. It requires sign-in and confirmation of access to Miliastra Wonderland UGC Tools. The full XingGou package is about 1.51 GB and requires no Yuanxing account. Would you like to set up Yuanxing (recommended), provide an existing library path, or use the full XingGou package?

| Comparison | [Yuanxing Toolbox](https://ugc.seadp.cn/download) | [Full XingGou package](https://github.com/Crazyfourrrrrrrrrrr/XingGou/releases/tag/v0.4.0) |
|---|---|---|
| Best fit | First choice, especially for specific prefabs or plugin use | When the package is already available or the user prefers to work without a Yuanxing account |
| Setup | The toolbox manages the assets. Check the client for download size and account access. | The full v0.4.0 ZIP is about 1.51 GB. The source distribution omits assets. |
| Search coverage | The tested 1.2.7 index contained 2,950 IDs, including the empty model. | Testing found 2,996 distinct GLBs. XingGou's default bindings cover 2,367 models. The other 629 lack default bindings and cannot be exported directly as game prefabs. |
| Preview and measurement | Blender plus the geometry library and textures. The plugin can stay disabled by default. | Blender with its built-in glTF 2.0 importer. Set `use_plugin=False`. Yuanxing plugin mode is unsupported. |

Both libraries are third-party collections. Counts vary by version. Even when IDs match, recheck dimensions, orientation, materials, and pivots. **For a requested ID, check its availability first.** Report missing items and ask the user to choose an alternative. Never guess IDs or automatically download a second library. Use only assets you have permission to use and keep them on the local machine.

### Yuanxing

**Set up the Yuanxing asset library on Windows**

1. If the Yuanxing asset library is already available, [locate and verify it](#verify-library). Otherwise, get the installer from the [Yuanxing Toolbox download page](https://ugc.seadp.cn/download), explain the installation location, and install with authorization. Follow the sign-in prompts and locate Miliastra Wonderland UGC Tools (Blender Tools, module `blender`).
2. Confirm that the account has access to this module. Check the toolbox for current access procedures, fees, and available versions. Leave sign-in, claiming access, and payment to the user. Never purchase on the user's behalf.
3. Follow the module prompts to set up the Blender creation environment and sync the asset catalog, geometry library, and required textures. Wait for the environment to show as ready before checking it. Unpacking the skill, installing Blender, or downloading a standalone JSON file alone cannot provide complete models.
4. The index is `official_prefab_blender_library.json`. The tested version stored meshes in `geometry-0.blend` through `geometry-3.blend` and basic textures in `textures-light/`. Check the files actually referenced by the installed version. If only textures or meshes are missing, use the toolbox first to restore them.

### XingGou

**Set up the XingGou asset library**

1. Reuse an existing full package if available. Otherwise, explain the roughly 1.51 GB download and where you will extract it. With authorization, select `XingGou-0.4.0-full.zip` from the [XingGou v0.4.0 release page](https://github.com/Crazyfourrrrrrrrrrr/XingGou/releases/tag/v0.4.0). Verify it against `XingGou-0.4.0-SHA256SUMS.txt` from the same page. Skip `source.zip`, the tutorial, and GitHub's source archives.
2. Extract the entire package. Preserve the relative locations of `XingGou/library/inventory.json`, `library/assets/`, and the optional dimension statistics in `library/master-verification.json`. You can leave the XingGou service stopped. Point `--library` to `XingGou`, `library`, or `inventory.json`. The skill does not automatically scan entire drives for XingGou.
3. Use Python 3.10+ for catalog searches. XingGou's bundled runtime targets Windows x64. Verify its interpreter before use or use an existing Python installation. XingGou's own web preview is separate from the Blender project generated by this skill. For measurement or preview with the skill, verify that Blender's glTF importer can load the target GLB.
4. Follow [XingGou's catalog rules](https://github.com/Crazyfourrrrrrrrrrr/XingGou/blob/v0.4.0/core/catalog.py) to merge aliases for the same model and take the first integer template ID. Search only these bound records. Leave personal `bindings.json` files unread and never use local string IDs as game IDs. Dimension statistics cannot establish the pivot. Only Yuanxing supports plugin mode.

### Verify library

**Locate and verify existing assets**

1. Run `python -B scripts/doctor.py --skip-blender-probe`. By default, discovery checks known YuanxingTools layouts in the user directory, on Windows local fixed drives, and in common application directories. It skips recursive full-drive scans. A failed search establishes only that the checked paths had no match. If you know the custom installation location, pass the tool installation directory, the folder containing the JSON, or the full JSON path to `--library`.
2. If the user knows only the general location, search by filename within the specified installation directory. In PowerShell, for example, run `Get-ChildItem -LiteralPath 'D:\Tools\Yuanxing' -Filter official_prefab_blender_library.json -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 5 -ExpandProperty FullName`. Replace the example path with the actual directory. A common relative path is `blender/versions/<version>/<build>/libraries/<id>/library/`.
3. Path priority is `--library`, then `MILIASTRA_ASSET_LIBRARY_ROOT`, then automatic discovery. Correct an invalid path before retrying, or clear a stale value in the current PowerShell session with `Remove-Item Env:MILIASTRA_ASSET_LIBRARY_ROOT -ErrorAction SilentlyContinue`. For the most reliable behavior across tools, specify the directory directly containing the JSON.

```powershell
$lib = 'D:\Tools\Yuanxing'  # Use the actual path, e.g. D:\Tools\XingGou for XingGou.
$check = python -B scripts/doctor.py --library "$lib" --json | ConvertFrom-Json
$check.prefab_catalog
$check.native_meshes
if ($check.prefab_catalog.status -eq 'loadable') {
    $env:MILIASTRA_ASSET_LIBRARY_ROOT = $check.prefab_catalog.library_root
    python -B scripts/search_prefabs.py --id 20002184 --limit 1 --json
}
```

Check that `prefab_catalog.provider` matches the selected `yuanxing` or `xinggou` library. If the catalog is `missing`, check the path. If it is `found` with an error, check for an empty, corrupted, or incompatible file. A `loadable` catalog supports searches. A `verified` value for `native_meshes.status` means only that one sample mesh loaded. Still check `mesh_file_present` for the target ID and measure it directly. XingGou file statistics cover only GLBs with default bindings.

Measure and build in the same terminal using the `MILIASTRA_ASSET_LIBRARY_ROOT` set above. After switching libraries, measure again with `prefab_bounds.py --backend native --refresh` and use a separate `--out` file for each library. Pass the measurement file to `MiliastraSceneBuilder(bounds_path=...)`. The example ID `20002184` is bamboo. Replace it with the ID the user needs.

```powershell
if ($check.blender.status -eq 'verified' -and $check.prefab_catalog.status -eq 'loadable') {
    $out = "work/bounds-$($check.prefab_catalog.provider).json"
    & $check.blender.path --factory-startup --background --disable-autoexec --python-exit-code 1 --python scripts/prefab_bounds.py -- --backend native --ids 20002184 --refresh --out $out
}
```

### Verify a Python-only export

The bench example uses `asset_kind: prop` to mark a single object and automatically exports 1 static prefab with 3 decorations. Use `scene` for scenes with multiple objects. Create a writable working directory first. These commands need no asset paths.

```sh
python -B scripts/export_gia.py --components examples/no-install/bench.json --out work/bench.gia
python -B scripts/export_gia.py --backend prefab --verify work/bench.gia --compare examples/no-install/bench.json
```

## Check only the required capabilities

| Task | Check |
|---|---|
| Export or verify a GIA with a `.request` or native components | Run the [Python exporter](../scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md) on the data. For a first-time test run `python -B scripts/smoke_test.py --mode primitive-json`. |
| Search for prefabs | Use `python -B scripts/search_prefabs.py --role stair --limit 20`. For a name search, pass `--query` with a substring of the actual catalog name. Set `MILIASTRA_ASSET_LIBRARY_ROOT` or pass `--library` if discovery needs a path. |
| Edit Blender scenes, measure prefabs, or render | Resolve Blender below. Check the catalog and native display meshes as well if building with official prefabs. |
| Use the optional add-on | Check whether `miliastra_ugc` loads in the selected Blender installation. The native prefab preview and offline GIA routes work without it. |

For environment diagnosis use `python -B scripts/doctor.py --json`. Add `--skip-blender-probe` to check files without opening a scene in Blender. The report distinguishes `found` files, `loadable` modules or catalog, `verified` executable probes, and `missing` dependencies. For a prefab scene, inspect both `prefab_catalog` and `native_meshes`. A verified mesh probe loads one recorded sample, so also check `present_files` against `referenced_files` and the actual scene's native/proxy counts.

Use `BLENDER_BIN` / `--blender` for a custom Blender path, `MILIASTRA_ASSET_LIBRARY_ROOT` / `--library` for the [selected catalog](#asset-libraries), and `MILIASTRA_HOST_DIR` / `--host-dir` for the optional Yuanxing add-on. Confirm any fallback that changes the requested output.

## Resolve the Blender executable

Use the actual path from the doctor's `blender.path` field. These PowerShell examples also work when Blender is installed outside `PATH`.

```powershell
$blender = (python -B scripts/doctor.py --skip-blender-probe --json | ConvertFrom-Json).blender.path
if (-not $blender) { throw 'Set BLENDER_BIN to the path to blender.exe.' }
& $blender --version
```

Use `& $blender` in the PowerShell examples. On macOS/Linux, set `blender` to the detected path and invoke it with `"$blender"`. Place `--python-exit-code 1` before `--python` so a script exception gives the shell a failure code. Use `--factory-startup --background --disable-autoexec` for headless work on supplied files.

## Smoke-test the selected route

```powershell
# Python only: independent static entities, grouped entities and a static prefab
python -B scripts/smoke_test.py --mode primitive-json
# Plugin-free Blender editing and export
python -B scripts/smoke_test.py --mode blender-basic
# Optional add-on APIs and populated prefab catalog
python -B scripts/smoke_test.py --mode blender-ugc
```

Use `--mode auto` for broad environment checks. The Python test also checks automatic single-object selection. Blender probes cover static and grouped export, parent-child transforms and save/reopen behavior. Use `doctor.py` to check native display meshes. For the optional [GIL route](gil-editing.md), run `python -B -m unittest discover -s tests/regression -p test_edit_gil.py` on synthetic fixtures. No player save is required. The player reviews in-game behavior.

## Build a small scene

In a new working directory, save this as `build_example.py`. It uses one native primitive and needs only Python and Blender.

Both examples describe the same box in meters, 2 m wide, 1 m deep, and 3 m tall, with the center of its base at the origin.

| Interface | Axes and arguments | The same box |
|---|---|---|
| Blender's `builder.box` | Z up. Supply the minimum and maximum bounds for X, then Y, then Z. | `-1, 1, -0.5, 0.5, 0, 3` |
| Primitive JSON | Y up. Give the center and dimensions in X, height, depth order. | `{"shape":"cube","position":[0,1.5,0],"scale":[2,3,1]}` |

The builder converts coordinates automatically. GIL placement also uses Y-up game coordinates, with the prefab pivot as the placement point.

```python
import sys
from pathlib import Path

sys.dont_write_bytecode = True
skill_dir = Path(sys.argv[sys.argv.index("--") + 1])
sys.path.insert(0, str(skill_dir / "scripts"))
from scene_builder import MiliastraSceneBuilder, build_and_save

builder = MiliastraSceneBuilder("Example prop")
builder.box("prop", "Example block", -1, 1, -0.5, 0.5, 0, 3, [0.3, 0.6, 0.8, 1.0])
build_and_save(
    builder,
    blend_path="model.blend",
    request_path="model.request",
    gia_path="model.gia",
    asset_kind="prop",
    native_preview=False,
)
```

From that directory, set `$skill` to the absolute path of this skill and run the build and readback.

```powershell
$skill = 'C:\path\to\miliastra-crazyworld-3d-modeling'
$blender = (python -B "$skill/scripts/doctor.py" --skip-blender-probe --json | ConvertFrom-Json).blender.path
& $blender --factory-startup --background --disable-autoexec --python-exit-code 1 --python build_example.py -- "$skill"
python -B "$skill/scripts/export_gia.py" --backend prefab --verify model.gia --compare model.request
```

Open `model.blend` to inspect the block. The readback compares `model.gia` against `model.request`. For native library meshes, remove `native_preview=False` and [pass your measured bounds](./prefab-cheatsheet.md#measure-prefab-bounds-and-silhouettes) to the builder.

## Project layout

Keep inputs read-only. Keep the request, scripts, bounds, audit evidence and other supporting files in the working folder. Follow the [scene delivery rules](../SKILL.md#verification-and-delivery). Reuse the project's existing layout when available.
