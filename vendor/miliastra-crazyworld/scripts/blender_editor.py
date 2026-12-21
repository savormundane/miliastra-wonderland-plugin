"""Session-only Yuanxing editor. Launch in Blender with --python."""
import math
import os
import sys
from pathlib import Path

import bpy
import bpy.utils.previews
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ExportHelper

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_gia import HOST_PREFAB_ID, export_request_to_gia
from offline_asset_preview import NativeAssetPreview
import blender_editor_color as colors
import blender_editor_gil as gil
import blender_editor_drag as drag
from doctor import find_miliastra_assets, CATALOG_NAME
from offline_gia.offline_blend_extract import GIL_AXIS_SWAP, entity_local_matrix, matrix_error

KEY = "miliastra_editor_template"
PAGE = 6
sources = {}
index = {}
icons = None


def preview(pid):
    if pid not in icons:
        path = thumb_root / f'{pid}.png'
        if path.is_file():
            icons.load(pid, str(path), 'IMAGE')
    return icons.get(pid), sources[pid].entries[pid]['name']


def matches(query, category='ALL'):
    terms = query.casefold().split()
    return [pid for pid, text in index.items()
            if (category == 'ALL' or sources[pid].entries[pid]['category'] == category)
            and all(t in text for t in terms)]


def parts(context, selected):
    objects = context.selected_objects if selected else context.scene.objects
    return [obj for obj in objects if KEY in obj]


def document(context, selected, name):
    context.view_layer.update()
    entities = []
    for obj in parts(context, selected):
        pid = obj[KEY]
        collection = obj.instance_collection
        if (str(pid) not in index or obj.instance_type != 'COLLECTION'
                or not collection or collection.get(KEY) != pid):
            raise ValueError(f"模型与模板不一致 / {obj.name}")
        world = obj.matrix_world
        location, quaternion, scale = (GIL_AXIS_SWAP @ world @ GIL_AXIS_SWAP).decompose()
        angles = quaternion.to_euler('ZXY')
        if min(scale) <= 0 or not all(map(math.isfinite, (*location, *angles, *scale))):
            raise ValueError(f"变换无效 / {obj.name}")
        entity = dict(prefab_id=pid, name=obj.name, appearance=colors.appearance(obj),
                      position=dict(zip('xyz', location)),
                      rotation=dict(zip('xyz', map(math.degrees, angles))),
                      scale=dict(zip('xyz', scale)))
        if matrix_error(entity_local_matrix(entity), world) > 1e-4:
            raise ValueError(f"不支持剪切变形 / {obj.name}")
        entities.append(entity)
    if not entities:
        raise ValueError("导出范围内没有通过本面板添加的物件")
    return dict(name=name, entities=entities)


class MG_OT_place(bpy.types.Operator):
    bl_idname = "miliastra.place"
    bl_label = "放到 3D 游标或替换活动物件"
    bl_options = {'REGISTER', 'UNDO'}
    pid: IntProperty()
    position: FloatVectorProperty(size=3, subtype='TRANSLATION', options={'SKIP_SAVE'})
    replace: BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        key = str(properties.pid)
        if key not in sources:
            return cls.bl_label
        item = sources[key].entries[key]
        action = "替换活动物件并恢复原色" if properties.replace else "添加到 3D 游标"
        return f"{action} · {item['name']} · {key}"

    def execute(self, context):
        active = context.active_object
        if self.replace and (not active or KEY not in active or not active.select_get()):
            self.report({'ERROR'}, "请先选中面板添加的物件")
            return {'CANCELLED'}
        key = str(self.pid)
        if key not in index:
            return {'CANCELLED'}
        catalog = sources[key]
        # Blender undo and file loads invalidate cached RNA handles.
        collection = next((c for c in bpy.data.collections if c.get(KEY) == self.pid
                           and not c.get('mg_color_variant')), None)
        if collection is None:
            catalog.collections.clear()
            try:
                catalog.prepare([key])
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
            collection = catalog.collections[key]
            collection[KEY] = self.pid
        name = catalog.entries[key]['name']
        if self.replace:
            obj = active
            colors.reset(obj)
            obj.name = name
        else:
            obj = bpy.data.objects.new(name, None)
            context.scene.collection.objects.link(obj)
            obj.location = self.position if self.properties.is_property_set('position') else context.scene.cursor.location
            obj.empty_display_size = 0.25
        obj[KEY] = self.pid
        obj.instance_type = 'COLLECTION'
        obj.instance_collection = collection
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


class MG_OT_export(bpy.types.Operator, ExportHelper):
    bl_idname = "miliastra.export_gia"
    bl_label = "导出 GIA"
    filename_ext = ".gia"
    filter_glob: StringProperty(default="*.gia", options={'HIDDEN'})
    prefab: BoolProperty(name="单个静态元件", default=True)

    def execute(self, context):
        try:
            data = document(context, context.scene.mg_selected, Path(self.filepath).stem)
            export_request_to_gia(data, self.filepath, backend='prefab' if self.prefab else 'static',
                                  overwrite=False)
        except (OSError, ValueError, RuntimeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已导出并回读校验 {len(data['entities'])} 个物件")
        return {'FINISHED'}


def reset_page(self, context):
    self.mg_page = 1


def clamp_page(self, context):
    last = max(1, math.ceil(len(matches(self.mg_query, self.mg_category)) / PAGE))
    if self.mg_page > last:
        self.mg_page = last


class MG_PT_editor(bpy.types.Panel):
    bl_label = "渊星素材库"
    bl_idname = "MG_PT_editor"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Miliastra"

    def draw(self, context):
        ui = self.layout
        scene = context.scene
        ui.prop(scene, 'mg_query', text='', icon='VIEWZOOM')
        ui.prop(scene, 'mg_category', text='')
        found = matches(scene.mg_query, scene.mg_category)
        pages = max(1, math.ceil(len(found) / PAGE))
        row = ui.row()
        row.label(text=f"{len(found)} 项 · {pages} 页")
        row.prop(scene, 'mg_page', text="页")
        start = (min(scene.mg_page, pages) - 1) * PAGE
        obj = context.active_object
        editable = obj and KEY in obj and obj.select_get()
        box = ui.column()
        box.enabled = context.mode == 'OBJECT'
        page = found[start:start + PAGE]
        if not page:
            box.label(text="未找到匹配的物件")
        grid = box.grid_flow(columns=2, even_columns=True, row_major=True)
        for pid in page:
            image, label = preview(pid)
            card = grid.box().row(align=True)
            if image:
                card.template_icon(icon_value=image.icon_id, scale=2.6)
            details = card.column(align=True)
            details.label(text=label)
            row = details.row(align=True)
            row.operator("miliastra.place", text="", icon='ADD').pid = int(pid)
            if editable:
                op = row.operator("miliastra.place", text="", icon='FILE_REFRESH')
                op.pid, op.replace = int(pid), True
        if page:
            box.operator("miliastra.drag", icon='ORIENTATION_CURSOR').ids = ' '.join(page)
        if editable:
            ui.label(text=f"{obj.name} · {obj[KEY]}")
        ui.separator()
        ui.label(text="仅导出面板物件 · 原点为枢轴")
        ui.prop(scene, 'mg_selected')
        count = len(parts(context, scene.mg_selected))
        row = ui.row()
        row.enabled = 0 < count <= 999
        row.operator("miliastra.export_gia", text=f"静态元件 ({count}/999)").prefab = True
        row = ui.row()
        row.enabled = count > 0
        row.operator("miliastra.export_gia", text=f"独立静态实体 ({count})").prefab = False


def register():
    global icons, thumb_root
    root, _ = find_miliastra_assets(os.environ.get('YUANXING_LIBRARY'))
    if not root or not (Path(root) / CATALOG_NAME).is_file():
        raise ValueError('Set YUANXING_LIBRARY to the Yuanxing library folder')
    catalog = NativeAssetPreview(root)
    for pid, item in catalog.entries.items():
        display = item['display']
        if (int(pid) == HOST_PREFAB_ID or display.get('precision') == 'id_only'
                or not display.get('root_name') or not display.get('file')
                or not (catalog.root / display['file']).is_file()):
            continue
        sources[pid] = catalog
        index[pid] = ' '.join([pid, item['name'], item['category'], *item['tags']]).casefold()
    if not index:
        raise ValueError("No Yuanxing models available")
    thumb_root = Path(os.environ.get('MILIASTRA_THUMBS', bpy.app.tempdir))
    icons = bpy.utils.previews.new()
    bpy.types.Scene.mg_query = StringProperty(name="名称、分类或模板 ID", update=reset_page)
    categories = sorted({catalog.entries[k]['category'] for k in index})
    bpy.types.Scene.mg_category = EnumProperty(name="分类", update=reset_page,
        items=[('ALL', '全部分类', '')] + [(c, c, '') for c in categories])
    bpy.types.Scene.mg_page = IntProperty(default=1, min=1, update=clamp_page)
    bpy.types.Scene.mg_selected = BoolProperty(name="仅选中的物件")
    for cls in (MG_OT_place, MG_OT_export, MG_PT_editor):
        bpy.utils.register_class(cls)
    colors.register(sources, KEY, MG_PT_editor.bl_idname)
    gil.register(document, MG_PT_editor.bl_idname)
    drag.register(preview)


if __name__ == '__main__':
    register()
    if not bpy.app.background:
        def show_panel(attempt=0):
            for area in bpy.context.screen.areas:
                if area.type == 'VIEW_3D':
                    area.spaces.active.show_region_ui = True
                    region = next(r for r in area.regions if r.type == 'UI')
                    # Sidebar categories only become writable after its first draw.
                    if region.is_property_readonly('active_panel_category'):
                        if attempt < 8:
                            bpy.app.timers.register(lambda: show_panel(attempt + 1), first_interval=0.25)
                        return None
                    with bpy.context.temp_override(area=area, region=region):
                        region.active_panel_category = "Miliastra"
                    area.tag_redraw()
            return None

        bpy.app.timers.register(show_panel, first_interval=0.8)
