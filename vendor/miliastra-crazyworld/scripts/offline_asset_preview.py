"""Attach installed native display assets to Blender objects without an add-on.

The asset library and its images are read in place; this module contains no
game assets and does not alter the library. The displayed geometry is the
library's preview geometry, not a guarantee of in-game appearance/collision.
"""
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix

from doctor import XINGGOU_CATALOG, catalog_path, read_prefabs


class NativeAssetPreview:
    """Append and cache native preview collections by prefab ID for this build."""

    def __init__(self, library_root):
        self.root = Path(library_root).expanduser().resolve()
        catalog = catalog_path(self.root)
        self.xinggou = catalog.name == XINGGOU_CATALOG
        self.entries = {str(item['prefab_id']): item for item in read_prefabs(catalog)}
        self.collections = {}
        self.details = {}

    def prepare(self, prefab_ids, *, strict=True):
        """Batch-load assets. Non-strict mode returns {prefab_id: error}."""
        grouped = defaultdict(list)
        errors = {}
        for prefab_id in dict.fromkeys(str(value) for value in prefab_ids):
            if prefab_id in self.collections:
                continue
            item = self.entries.get(prefab_id)
            if item is None:
                errors[prefab_id] = f'Prefab not found in {self.root}'
                continue
            display = item.get('display') or {}
            if display.get('precision') == 'id_only' or not display.get('file') or not display.get('root_name'):
                errors[prefab_id] = 'Prefab has no native display geometry'
                continue
            source_path = self.root / display['file']
            if not source_path.is_file():
                errors[prefab_id] = f'Preview asset file not found: {source_path}'
                continue
            grouped[source_path].append((prefab_id, item))

        for source_path, items in grouped.items():
            if self.xinggou:
                for prefab_id, item in items:
                    try:
                        self._import_xinggou(source_path, prefab_id, item)
                    except (OSError, RuntimeError, ValueError, AttributeError) as exc:
                        errors[prefab_id] = f'GLB import failed: {exc}'
                continue
            selected = []
            try:
                with bpy.data.libraries.load(str(source_path), link=False) as (source, target):
                    available = set(source.objects)
                    for prefab_id, item in items:
                        if item['display']['root_name'] not in available:
                            errors[prefab_id] = f'Preview object missing from {source_path}: {item["display"]["root_name"]}'
                        else:
                            selected.append((prefab_id, item))
                    target.objects = [item['display']['root_name'] for _, item in selected]
            except (OSError, RuntimeError, ValueError) as exc:
                for prefab_id, _ in items:
                    errors[prefab_id] = f'{type(exc).__name__}: {exc}'
                continue
            for (prefab_id, item), template in zip(selected, target.objects):
                try:
                    if template is None or str(template.get('official_prefab_id')) != prefab_id:
                        raise ValueError('Preview object identity mismatch')
                    if template.type != 'EMPTY' or template.instance_type != 'COLLECTION' or not template.instance_collection:
                        raise ValueError(f'Unsupported preview root type: {template.type}')
                    if not template.matrix_local.is_identity or template.children:
                        raise ValueError('Preview root has unsupported transform or children')
                    collection = template.instance_collection
                    images = self._bind_images(collection, prefab_id)
                    collection.use_fake_user = True
                    self.collections[prefab_id] = collection
                    self.details[prefab_id] = {
                        'prefab_id': prefab_id,
                        'name': item.get('name', ''),
                        'source_file': str(source_path),
                        'precision': item['display'].get('precision', 'unknown'),
                        'image_count': images,
                    }
                except (OSError, RuntimeError, ValueError) as exc:
                    errors[prefab_id] = f'{type(exc).__name__}: {exc}'
                finally:
                    if template is not None:
                        bpy.data.objects.remove(template)
        if strict and errors:
            raise ValueError('Native preview unavailable: ' + '; '.join(f'{key}: {value}' for key, value in errors.items()))
        return errors

    def _import_xinggou(self, source_path, prefab_id, item):
        before = set(bpy.data.objects)
        prior_collections = set(bpy.data.collections)
        try:
            result = bpy.ops.import_scene.gltf(filepath=str(source_path), import_pack_images=True)
            objects = set(bpy.data.objects) - before
            if 'FINISHED' not in result or not any(o.type == 'MESH' for o in objects):
                raise ValueError('No mesh imported. Check the Blender glTF importer and the selected full ZIP.')
            # XingGou stores (-X,Y,Z). Blender's glTF importer gives (-X,-Z,Y);
            # the scene builder expects (X,Z,Y). Water retains a sample translation.
            correction = Matrix.Diagonal((-1.0, -1.0, 1.0, 1.0))
            correction[0][3] = {10005106: 8.71, 10005107: 8.71, 10005108: 14.239}.get(int(prefab_id), 0)
            collection = bpy.data.collections.new(f'XingGou_{prefab_id}')
            for obj in objects:
                if obj.parent is None:
                    obj.matrix_basis = correction @ obj.matrix_basis
                collection.objects.link(obj)
                for user in list(obj.users_collection):
                    if user != collection:
                        user.objects.unlink(obj)
            images = self._bind_images(collection, prefab_id)
            self.collections[prefab_id] = collection
            self.details[prefab_id] = {
                'prefab_id': prefab_id, 'name': item['name'], 'source_file': str(source_path),
                'precision': 'xinggou_glb', 'image_count': images,
            }
        finally:
            if prefab_id not in self.collections:
                for obj in set(bpy.data.objects) - before:
                    bpy.data.objects.remove(obj, do_unlink=True)
            for created in set(bpy.data.collections) - prior_collections:
                if created != self.collections.get(prefab_id):
                    bpy.data.collections.remove(created)

    def attach(self, obj, prefab_id):
        """Attach the cached preview to an existing EMPTY without changing its transform."""
        if obj.type != 'EMPTY':
            raise TypeError(f'Native preview requires an EMPTY root, got {obj.type}')
        key = str(prefab_id)
        self.prepare([key])
        obj.instance_type = 'COLLECTION'
        obj.instance_collection = self.collections[key]
        return dict(self.details[key])

    def _bind_images(self, collection, prefab_id):
        images = set()
        seen_collections = set()
        seen_trees = set()

        def visit_tree(tree):
            if tree is None or tree.as_pointer() in seen_trees:
                return
            seen_trees.add(tree.as_pointer())
            for node in tree.nodes:
                image = getattr(node, 'image', None)
                if image is not None:
                    images.add(image)
                visit_tree(getattr(node, 'node_tree', None))

        def visit_collection(current):
            if current.as_pointer() in seen_collections:
                return
            seen_collections.add(current.as_pointer())
            for obj in current.all_objects:
                for slot in obj.material_slots:
                    if slot.material and slot.material.use_nodes:
                        visit_tree(slot.material.node_tree)
                if obj.instance_type == 'COLLECTION' and obj.instance_collection:
                    visit_collection(obj.instance_collection)

        visit_collection(collection)
        for image in images:
            if image.packed_file is not None or image.source != 'FILE':
                continue
            light_path = image.get('miliastra_light_path')
            path = self.root / light_path if light_path else Path(bpy.path.abspath(image.filepath, library=image.library))
            if not path.is_file():
                raise FileNotFoundError(f'Preview texture missing for prefab {prefab_id}: {path}')
            image.filepath = str(path)
            image.reload()
            if min(image.size) <= 0:
                raise ValueError(f'Preview texture failed to decode for prefab {prefab_id}: {path}')
        return len(images)
