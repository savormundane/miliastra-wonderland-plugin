"""Session-only tint controls for native collection instances."""
import bpy
from bpy.props import EnumProperty, FloatProperty, FloatVectorProperty

from native_appearance import apply_native_appearance, _srgb_to_linear

SOURCES = {}
KEY = ''
BASE = 'mg_color_base'
TINT = 'mg_color_rgb'
BLEND = 'mg_color_blend'
OPACITY = 'mg_color_opacity'
PREVIEW_BASE = 'miliastra_preview_base_collection'


def capability(obj):
    pid = str(obj[KEY])
    catalog = SOURCES.get(pid)
    if not catalog:
        return False
    return catalog.entries[pid].get('capabilities', {}).get('appearance')


def appearance(obj):
    if TINT not in obj:
        return {}
    rgb, opacity, blend = obj[TINT], obj[OPACITY], obj[BLEND]
    if (type(rgb) is not int or not 0 <= rgb <= 0xffffff or not 0 <= opacity <= 100
            or blend not in (6700, 6701) or capability(obj) is False):
        raise ValueError(f"颜色设置无效 / {obj.name}")
    return dict(custom_color_enabled=True, color_rgb=rgb, color_argb=0xff000000 | rgb,
                opacity=opacity, blend_mode=blend)


def reset(obj):
    if obj.get(BASE):
        obj.instance_collection = obj[BASE]
    for key in (BASE, TINT, BLEND, OPACITY, PREVIEW_BASE):
        if key in obj:
            del obj[key]


def tint(obj, scene, cache):
    # Keep a real datablock reference so the untinted GLB survives save and reload.
    base = obj.get(BASE) or obj.instance_collection
    obj[BASE] = base
    obj[PREVIEW_BASE] = base.name
    obj[TINT] = sum(round(channel * 255) << shift
                    for channel, shift in zip(scene.mg_color, (16, 8, 0)))
    obj[BLEND] = int(scene.mg_blend)
    obj[OPACITY] = scene.mg_opacity
    gaps = apply_native_appearance(obj, appearance(obj), cache)
    variant = obj.instance_collection
    if not variant.get('mg_color_variant'):
        variant[KEY] = obj[KEY]
        variant['mg_color_variant'] = True
        # Solid mode reads diffuse_color, while Material Preview uses the shader graph.
        rgba = (*(_srgb_to_linear(c) for c in scene.mg_color), scene.mg_opacity / 100)
        for mesh in variant.all_objects:
            for slot in mesh.material_slots:
                if slot.link == 'OBJECT' and slot.material:
                    slot.material.diffuse_color = rgba
    return gaps


class MG_OT_color(bpy.types.Operator):
    bl_idname = "miliastra.color"
    bl_label = "编辑所选物件颜色"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[('APPLY', '应用', ''), ('CLEAR', '清除', ''), ('PICK', '读取', '')])

    def execute(self, context):
        scene = context.scene
        if self.action == 'PICK':
            obj = context.active_object
            if obj is None or TINT not in obj:
                self.report({'WARNING'}, "活动物件没有自定义颜色")
                return {'CANCELLED'}
            scene.mg_color = [((obj[TINT] >> shift) & 255) / 255 for shift in (16, 8, 0)]
            scene.mg_blend = str(obj[BLEND])
            scene.mg_opacity = obj[OPACITY]
            return {'FINISHED'}

        selected = [obj for obj in context.selected_objects if KEY in obj]
        skipped = unknown = incomplete = 0
        cache = {}
        for obj in selected:
            if self.action == 'CLEAR':
                reset(obj)
                continue
            support = capability(obj)
            base = obj.get(BASE) or obj.instance_collection
            if (support is False or not base or base.get(KEY) != obj[KEY]
                    or base.get('mg_color_variant')):
                skipped += 1
                continue
            unknown += int(support is None)
            incomplete += int(bool(tint(obj, scene, cache)))
        if not selected or skipped == len(selected):
            self.report({'WARNING'}, "请选中可着色的面板物件")
            return {'CANCELLED'}
        if skipped or unknown or incomplete:
            self.report({'WARNING'}, f"跳过 {skipped} 件，游戏着色未确认 {unknown} 件，透明度预览不完整 {incomplete} 件")
        return {'FINISHED'}


class MG_PT_color(bpy.types.Panel):
    bl_label = "颜色"
    bl_idname = "MG_PT_color"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Miliastra"

    def draw(self, context):
        ui = self.layout
        scene = context.scene
        row = ui.row(align=True)
        row.prop(scene, 'mg_color', text="")
        row.operator('miliastra.color', text="读取活动物件").action = 'PICK'
        ui.prop(scene, 'mg_blend', expand=True)
        ui.prop(scene, 'mg_opacity', slider=True)
        row = ui.row(align=True)
        row.enabled = context.mode == 'OBJECT'
        row.operator('miliastra.color', text="应用到所选").action = 'APPLY'
        row.operator('miliastra.color', text="恢复原色").action = 'CLEAR'
        ui.label(text="在材质预览模式查看混色与透明度")
        obj = context.active_object
        if obj and KEY in obj:
            support = capability(obj)
            if support is False:
                ui.label(text="当前模板不支持着色", icon='ERROR')
            elif support is None:
                ui.label(text="当前模板的游戏着色能力未确认", icon='INFO')


def register(sources, key, panel_id):
    global SOURCES, KEY
    SOURCES, KEY = sources, key
    MG_PT_color.bl_parent_id = panel_id
    bpy.types.Scene.mg_color = FloatVectorProperty(
        name="颜色", subtype='COLOR_GAMMA', size=3, min=0, max=1, default=(1, 1, 1))
    bpy.types.Scene.mg_blend = EnumProperty(
        name="混色", items=[('6700', '覆盖', ''), ('6701', '正片叠底', '')])
    bpy.types.Scene.mg_opacity = FloatProperty(name="不透明度", subtype='PERCENTAGE',
                                               min=0, max=100, default=100)
    bpy.utils.register_class(MG_OT_color)
    bpy.utils.register_class(MG_PT_color)
