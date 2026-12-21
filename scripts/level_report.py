"""One look at a GIL or GIA: structure, objects and variables, scene, and client bindings in one report."""
from pathlib import Path
from typing import Any

SCHEMA = 'miliastra-inspect/v2'

# Native fields that the structure report does not already carry.
OBJECT_FIELDS = ('entities', 'instances', 'definitions', 'custom_variables', 'graph_variables',
                 'graph_variable_accesses', 'graph_library', 'structure_count', 'signal_count',
                 'signal_declarations')
SCENE_SKIP = ('schema', 'input_sha256', 'editor', 'host', 'format')


def report(path: str | Path, terrain_id: int | None = None) -> dict[str, Any]:
    from level_inventory import inspect_file
    from miliastra.native.core import inspect as native
    from scene_authoring import inspect as scene

    path = Path(path)
    result = inspect_file(path)
    raw = path.read_bytes()
    try:
        objects = native(raw)
        result['objects'] = {key: objects[key] for key in OBJECT_FIELDS if key in objects}
    except (ValueError, KeyError) as exc:
        result['objects'] = {'status': 'not_read', 'reason': str(exc)}
    try:
        layout = scene(path, terrain_id)
        result['scene'] = {key: value for key, value in layout.items() if key not in SCENE_SKIP}
    except (ValueError, KeyError) as exc:
        if terrain_id is not None:
            raise
        result['scene'] = {'status': 'not_read', 'reason': str(exc)}
    return result
