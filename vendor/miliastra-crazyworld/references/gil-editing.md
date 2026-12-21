# Edit a copy of an existing GIL level save

Use this workflow only when the user explicitly asks to inspect or edit a level save. General advice, a reference file, routine modeling, and GIA delivery alone never authorize a write. For inspection only, use `--inspect` or read-only queries in a dry run. Keep the original save intact. Leave the game directory untouched and do not launch the client, upload files, or publish anything.

## Choose an operation

Run Python 3.10+ from the skill root with the complete skill directory and the standard library. With a native manifest or compatible GIA, you can work without Yuanxing, an asset library, or Blender. Use the base file specified by the user. Never substitute a demo template. If several base files or entities with the same name could match, confirm the target first.

| User goal | Mode | Result |
|---|---|---|
| Add one piece of furniture or one building to the prefab library only | `gil-prefab` | Adds one static prefab with an empty-model host and 1–999 decorations. Existing scene placements stay unchanged. |
| Create a prefab and place it one or more times | `gil-place` | Adds one prefab and places an instance for each `--at`. All instances reference the same prefab. |
| Append an entire district or independent scene dressing | `gil-scene` | Adds each item as an independent static entity at the world coordinates in the manifest. |
| Move an existing static entity | `gil-move` | Changes only the specified entity's position and Y-axis angle. Preserves rotation about the other axes, scale, and decorations. |
| Reuse a static empty-model prefab | `gil-reuse` | Adds placements with independent decoration IDs. Leaves template records unchanged. |
| Delete static placements and their instance decorations | `gil-delete` | Removes matching scene entries and tab registrations. Retains the library prefab and template decorations. |

Each call to `gil-place` creates a new prefab. For repeated placements supply multiple `--at` arguments. For a compatible decorated empty-model prefab already in the library, use `gil-reuse` with its prefab ID and one or more poses. Use the optional adapters below for other templates, transforms, colors, library management and gameplay.

## Locate the target and check coordinates

```powershell
python -B scripts/edit_gil.py --source work/base.gil --inspect
python -B scripts/edit_gil.py --source work/base.gil --inspect --find Bench
```

Replace `Bench` with a substring of the actual scene entity name. `--find` lists up to the first 100 matches. Check `match_count` and the IDs. Use the scene entity ID, keeping it distinct from the asset ID and prefab ID. Supply X Y Z in meters in the game's Y-up coordinate system, followed by the absolute angle around Y in degrees. To move an entity without changing its orientation, pass its original Y angle from inspection. To change only the orientation, pass the original coordinates. Convert Blender's Z-up coordinates before use.

## Delete static placements

Use inspection to distinguish an entity ID from its referenced model or prefab ID. Repeat `--entity-id` to select several IDs. All requested IDs must match. Other filters intersect. Names are case-sensitive. Use either an exact name or a prefix of at least two nonblank characters. Bounds include both ends and test the world pivot in game coordinates, not the visible mesh. A name or prefab filter alone can match many instances.

```powershell
python -B scripts/edit_gil.py --source work/base.gil --mode gil-delete --entity-id 1077936135 --dry-run
python -B scripts/edit_gil.py --source work/base.gil --mode gil-delete --name-prefix Temp --bounds -10 0 -10 10 8 10 --dry-run
```

Check every entry in `removed`, including its pose, `prefab_id` and `decoration_ids`. For a narrower deletion use the reviewed entity IDs. Never remove an entire library template to clean up scene placements. Deletion rejects missing filters, empty results, protected or dynamic targets and inconsistent ownership. The tool checks surviving encoded IDs outside the separately validated tabs. Unrelated values can trigger this conservative check. It cannot resolve arbitrary scripted references or rewrite node graphs. If a check fails, stop and inspect the references.

## Preview, write, and verify

Preview the changes with `--dry-run`, then use the same edit arguments with `--out` to write a new working copy. Finally, use `--verify` to recompute the result from the original base file and the same arguments, then check the file on disk. This example places two instances of the bench manifest facing different directions.

```powershell
$edit = @('scripts/edit_gil.py', '--source', 'work/base.gil', '--mode', 'gil-place',
          '--request', 'examples/no-install/bench.json',
          '--at', '2', '0', '3', '90', '--at', '6', '0', '3', '-90')
python -B @edit --dry-run
python -B @edit --out work/placed.gil
python -B @edit --verify work/placed.gil
```

Follow the same steps for other operations. Replace the filenames, IDs, and coordinates below with the actual values.

```powershell
python -B scripts/edit_gil.py --source work/base.gil --mode gil-prefab --gia work/house.gia --dry-run
python -B scripts/edit_gil.py --source work/base.gil --mode gil-scene --request work/street.request --dry-run
python -B scripts/edit_gil.py --source work/base.gil --mode gil-reuse --prefab-id 1077936129 --at 5 0 3 90 --dry-run
python -B scripts/edit_gil.py --source work/base.gil --mode gil-move --entity-id 1077936135 --at 8 0 4 45 --dry-run
```

- Prefer `--request` with a flat manifest of static parts or a `components` JSON file. For an existing compatible Blender project, reuse the verified snapshot from [GIA export](../scripts/offline_gia/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md). Prefab placement uses the origin as the pivot, with part coordinates relative to the host. Independent scene entities use world coordinates. Check each prefab against the 999-part limit. Optimize over-budget prefabs first. Never switch to separate entities without the user's agreement.
- `--gia` accepts GIA files whose asset contents the skill can reconstruct byte for byte. Use `prefab` files for prefab operations and `static` files for independent scenes. Stop if the tool cannot faithfully preserve grouped entities, mixed assets, nondefault shell or variant values, or unknown fields. Look first for the original manifest from the same version. New static prefabs retain supported transforms, colors, materials, collision, and climbing settings.
- In a dry run, `verified` indicates only that the in-memory structure matches the expected changes. A version field alone cannot guarantee client compatibility. Check `before`, `after`, `changed_sections`, the assigned IDs, and `verified`. Template counts include other templates such as the player, so check the increase. Placing an N-part prefab K times adds N template decoration records, K scene entities, and N×K instance decoration records. Confirm that `source_sha256` stays unchanged and that `output_sha256` matches between the dry run and the write. Deliver only a copy that passes readback. Withhold test files if verification fails.
- Native additions expect the default tab layout. Library writes touch sections 4, 6, and 27. Placement also touches 5. Independent entities use 5 and 6. Moves change only 5. Deletion changes 5 and 6, plus 27 for instance decorations. The native tool checks preservation of unrelated sections. It does not check the whole-map budget, intersections, gameplay, or publishing eligibility.

## Compose a plan

Use `scripts/gil_tools.py` for ordered operations on one copy. The [Blender panel](blender-editor.md) accepts the same JSON. Only install the backend needed for the request. Use trusted local tools, set paths in the current process, and keep plans separate from saves.

| Step | When to use it |
|---|---|
| `native` | All six modes above. Use underscore keys, an array of integers for `entity_id`, an array of poses for `at`, and six numbers for `bounds`. Resolve request and GIA paths relative to the plan. |
| [openGil](gil-opengil.md) | Library management, existing prefab instances, full transforms, colors, decorations, attachments, variables and UI. |
| [Miliastra MCP](gil-mcp.md) | Prefab properties, terrain, environment, cameras, lights, spawn, components, empty graph creation, skills, shops and interface settings. |

For example, to move a known placement and change the player limit, save this as `work/plan.json`. Replace the ID with one found in the supplied save. Omit the second step for a native-only plan.

```json
{"steps":[
  {"tool":"native","mode":"gil-move","entity_id":[1077936135],"at":[[8,0,4,45]]},
  {"tool":"scene_set_player_count","args":{"min":1,"max":4}}
]}
```

```powershell
$batch = @('scripts/gil_tools.py', '--source', 'work/base.gil', '--plan', 'work/plan.json')
python -B @batch --dry-run
python -B @batch --out work/result.gil
python -B @batch --verify work/result.gil
```

Each step reads the previous temporary copy. A dry run writes only temporary files. For queries use a read-only plan with `--dry-run` and stop there. Review `results`, `changed_sections`, counts and IDs. For edits compare source, plan and output hashes across all three calls. Verification replays the plan and checks exact bytes. The runner checks GIL framing and editor version after every step. Backend-specific checks vary. Add read-only queries to check game properties where available. Do not deliver a failed or mismatched result. No live editor control, publishing or script execution is part of this workflow.

For format details, see [openGil](https://github.com/yang999876/opengil/blob/main/docs/capabilities.md), [Miliastra-Tools](https://github.com/Ayn1631/Miliastra-Tools), and the [GIL section schema](https://github.com/QHY8IV/miliastra-ugc/blob/main/references/formats/schema/gil.proto). Native operations run independently of the external tools. The [scene deletion implementation](https://github.com/8itlab/genshin-miliastra-mcp/blob/70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene-save.mjs) documents the scene registration format.
