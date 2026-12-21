# Offline GIL plans with Miliastra MCP

Use this optional workflow when the user asks to inspect or edit an existing level. For ordinary model exports, use the [GIA workflow](../SKILL.md). For placement, movement and other built-in operations, see [GIL editing](gil-editing.md).

## Set up one shell session

Use Node.js 22.12 or newer and a trusted checkout of [8itlab/genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp/tree/70470757d6fcb319c5afec13b178c87f2d8d54b3). If its dependencies are missing, install them with `npm ci --ignore-scripts --no-audit --no-fund` inside the checkout. The bridge imports the local registry directly. It requires no running MCP server, game, capture utilities or persistent configuration.

Run the following from the skill root in PowerShell. Replace the checkout location with its actual path.

```powershell
$env:MILIASTRA_MCP = (Resolve-Path 'D:\tools\genshin-miliastra-mcp').Path
python -B scripts/gil_tools.py --describe
python -B scripts/gil_tools.py --describe scene_set_player_count
```

Use `--describe` to discover the current offline tool names, then inspect the input schema for each planned step. The bridge accepts the registered save operations named `scene_get_*`, `scene_list_*`, `scene_add_*`, `scene_set_*` and `scene_update_prefab`, except `scene_set_client_script`. The bridge controls file paths. Omit `mapPath` and `outputName` from every tool call.

## Inspect the specified save

Keep the source file unchanged. Save this UTF-8 JSON as `inspect.json` in the working directory. Choose the queries relevant to the user's request.

```json
{
  "steps": [
    {"tool": "scene_list_entities"},
    {"tool": "scene_list_respawn_points"},
    {"tool": "scene_list_preset_points"},
    {"tool": "scene_list_cameras"},
    {"tool": "scene_get_terrain"}
  ]
}
```

```powershell
python -B scripts/gil_tools.py --source level.gil --plan inspect.json --dry-run
```

Read `results` in the same order as `operations`. Each step receives the preceding step's candidate. A read-only query can follow a mutation to check its effect. For an inspection request, stop with the report.

## Change player limits and add a checkpoint

The following `checkpoint.json` example allows two to four players, sets automatic revival after four seconds and adds a respawn point. The position uses game coordinates in metres with Y up. Check the terrain height before selecting the position.

```json
{
  "steps": [
    {"tool": "scene_set_player_count", "args": {"min": 2, "max": 4}},
    {"tool": "scene_set_revive", "args": {"seconds": 4, "auto": true}},
    {"tool": "scene_add_respawn_point", "args": {"name": "Checkpoint", "position": [2, 0, 3]}},
    {"tool": "scene_list_respawn_points"}
  ]
}
```

Run each command separately. Review `results` and the reported source, plan and output hashes before writing. Use a fresh output path. For verification, replay the same plan from the same original.

```powershell
python -B scripts/gil_tools.py --source level.gil --plan checkpoint.json --dry-run
python -B scripts/gil_tools.py --source level.gil --plan checkpoint.json --out checkpoint.gil
python -B scripts/gil_tools.py --source level.gil --plan checkpoint.json --verify checkpoint.gil
python -B scripts/gil_tools.py --source checkpoint.gil --plan inspect.json --dry-run
```

Check the final `players`, `revive` and `respawnPoints` values in the reopened copy. A failed step identifies its one-based index and stops the plan before publication. A successful verification confirms byte equality with the replay. Game acceptance and playability still require separate testing.

## Other examples

Use these as independent plans and adapt the names to the inspected level. A template name referenced by a later step must resolve uniquely. If a tool needs an allocated numeric ID, first produce and verify a copy, then use its reported ID in a second plan with that copy as the source.

### Raise a terrain cell and add an evening light

Check `scene_get_terrain` for the cell index range. Cell indices differ from world coordinates. The light belongs to the newly created environment. Inspect the environment list to see which environment applies at startup.

```json
{
  "steps": [
    {"tool": "scene_set_terrain", "args": {"cells": [{"cell": [108, 109], "layers": 2}]}},
    {"tool": "scene_get_terrain"},
    {"tool": "scene_add_environment", "args": {"name": "Dusk", "hour": 19, "stars": true}},
    {"tool": "scene_add_light", "args": {"name": "Lamp", "environment": "Dusk", "position": [1, 2, 3]}},
    {"tool": "scene_list_environments"}
  ]
}
```

### Create and resize a reusable prefab

This example adds a template to the library. Existing placed instances retain their own transforms. Use the native static prefab workflow for assembled buildings and props with up to 999 decorations. The upstream `scene_add_shape_prefab` operation has its own limit of 300 parts.

```json
{
  "steps": [
    {"tool": "scene_add_prefab", "args": {"asset": 10005009, "name": "Coin", "scale": 0.5}},
    {"tool": "scene_update_prefab", "args": {"prefab": "Coin", "scale": 0.75}},
    {"tool": "scene_list_prefabs"}
  ]
}
```

### Add a timer and a display

```json
{
  "steps": [
    {"tool": "scene_add_global_timer", "args": {"name": "Clock", "seconds": 60}},
    {"tool": "scene_add_timer_display", "args": {"name": "Countdown", "timer": "Clock"}},
    {"tool": "scene_list_global_timers"},
    {"tool": "scene_list_interface"}
  ]
}
```

The display needs gameplay logic to start the clock. Client controls such as `scene_add_client_ui` require a compatible save from version 7.1 or newer. The registry describes available operations, while the save determines whether a specific operation can succeed.

## Run the optional integration tests

Use the public [openGil test1.gil fixture](https://github.com/yang999876/opengil/blob/main/tests/fixtures/test1.gil). The tests also use fixtures in the MCP checkout when present. Keep personal saves out of this test suite.

```powershell
$env:MILIASTRA_TEST_GIL = (Resolve-Path 'D:\tools\opengil\tests\fixtures\test1.gil').Path
python -B tests/regression/test_gil_mcp.py -v
```
