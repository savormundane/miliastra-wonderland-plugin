# Optional openGil adapter

Use this adapter only for an explicitly requested offline save edit. Start with the [GIL guide](gil-editing.md) and inspect the source. Use native `gil-delete` to remove placed static objects. Use `delete-prefab` only to remove an unused library template.

## Setup and inspection

The optional dependency is a local [openGil CLI](https://github.com/yang999876/opengil/tree/0160122a290a91c3ce9602171d9024828932335a). The adapter was tested with that revision. The executable is not included. Use a trusted local build with UTF-8 argument handling for non-ASCII names. Some Windows builds use the legacy code page. Check the name on readback.

Set the path for this process only. List IDs from the actual save before planning edits.

```powershell
$env:MILIASTRA_OPENGIL = 'D:\tools\opengil.exe'
& $env:MILIASTRA_OPENGIL list-prefabs --input source.gil
& $env:MILIASTRA_OPENGIL list-scene-objects --input source.gil
& $env:MILIASTRA_OPENGIL list-preview-objects --input source.gil
& $env:MILIASTRA_OPENGIL list-tabs --input source.gil
& $env:MILIASTRA_OPENGIL custom-vars list --input source.gil
& $env:MILIASTRA_OPENGIL ui list --input source.gil
```

## Plan and verify

Save a UTF-8 JSON plan. This example assumes an existing template with ID `1077938002` and model asset `20001220`. Replace both from the inventory. Multi-word commands use one string. Each argument is a separate string, including numbers.

```json
{
  "steps": [
    {"tool":"opengil","command":"rename-prefab","args":["--prefab-id","1077938002","--name","Bench"]},
    {"tool":"opengil","command":"create-scene-prefab-instance","args":["--prefab-id","1077938002","--asset-id","20001220","--pos-x","3"]}
  ]
}
```

```powershell
python -B scripts/gil_tools.py --source source.gil --plan plan.json --dry-run
python -B scripts/gil_tools.py --source source.gil --plan plan.json --out edited.gil
python -B scripts/gil_tools.py --source source.gil --plan plan.json --verify edited.gil
```

Review the dry run before writing. The runner uses temporary copies and supplies all file paths. The adapter rejects file switches, in-place mode, unrelated arguments and duplicate options. Every step runs openGil structural validation and compares output hashes. Verification replays the plan. Inspect affected entries again and report client testing separately. Structural checks cannot establish gameplay behavior or resolve all references in scripts and unknown fields.

## Operations

See [the adapter](../scripts/gil_opengil.py) for the complete switch list and [upstream syntax](https://github.com/yang999876/opengil/blob/0160122a290a91c3ce9602171d9024828932335a/docs/cli_api.md) for field meanings. Use only the adapter options.

| Goal | Commands and parameters |
| --- | --- |
| Library | `create-prefab` takes `--asset-id`. Use `rename-prefab`, `set-model`, `set-empty-model` or `delete-prefab` with `--prefab-id`. Deletion protects the two known default templates and rejects references from scene and preview objects. Check other dependencies manually. |
| Tabs and copies | `prefab-tab create` takes `--name`. Use `prefab-tab move-prefab` with `--prefab-id` and either `--name` or `--tab-id`. Use `clone-prefab` or `copy-prefab-to-tab` with `--source-prefab-id` and one of `--tab` or `--tab-id`. Cloning requires `--new-name`. Copying accepts `--name`. |
| Placement | `create-scene-object` takes `--asset-id`. For decorated empty-model templates, use native `gil-reuse` to allocate distinct instance children. Reuse an undecorated template with `create-scene-prefab-instance` and its matching model ID. Use `create-prefab-preview` for a preview object. |
| Transform and color | `set-scene-transform` and `set-preview-transform` take `--object-id` and one or more axes, such as `--pos-x`, `--rot-y`, `--scale-z`. The adapter fills omitted components from openGil's inventory. Check rounding on high-precision values. Use `set-scene-object-color` with `--object-id` and decimal `--color`, for example `-65536` for opaque red. |
| Decorations | `decoration add` takes `--prefab-id`, `--asset-id` and `--name`. It can also update existing instances. Review the affected counts. Use `decoration set-asset` or `decoration set-color` with `--decoration-id`. |
| Attachments | `attachment add` takes `--prefab-id`, `--name` and `--display-name`, with optional X/Y position and rotation. In this revision `attachment from-decoration` derives left-hand and head points from decorations named `LElbow` and `Head`. Both accept `--object-id` and require compatible attachment containers on the template and its preview. |
| Variables and graphs | `custom-vars add` takes `--prefab-id`, `--name` and `--type` such as `str`. Use `custom-vars remove`, `custom-vars copy-all` or `custom-vars sync-tab` for removal and bulk changes. Review every affected template. `attach-nodegraph` links an existing `--nodegraph-id` to a prefab. |
| UI primitives | Use `ui set-type`, `ui set-color`, `ui set-name`, `ui set-layer` or `ui set-transform` with `--controller-entry-id` and `--primitive-index`. For `ui delete`, supply the controller and `--primitive-indexes` such as `0,2`. Inspect indices again after deletion. |

For integration tests, set `MILIASTRA_OPENGIL_FIXTURE` to the upstream `tests/fixtures/test1.gil` and run `python -B -m unittest discover -s tests/regression -p test_gil_opengil.py`. Tests edit temporary copies only.
