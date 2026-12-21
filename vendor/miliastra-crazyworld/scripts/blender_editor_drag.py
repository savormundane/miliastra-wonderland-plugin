"""Viewport thumbnail tray. Make no changes until the mouse is released."""
import bpy
import blf
import gpu
from bpy.props import StringProperty
from bpy_extras import view3d_utils
from gpu_extras.presets import draw_texture_2d



def drop_point(context, region, xy, plane_only):
    view = context.space_data.region_3d
    origin = view3d_utils.region_2d_to_origin_3d(region, view, xy)
    ray = view3d_utils.region_2d_to_vector_3d(region, view, xy)
    if not plane_only:
        hit, point, *_ = context.scene.ray_cast(context.evaluated_depsgraph_get(), origin, ray)
        if hit:
            return point
    cursor = context.scene.cursor.location
    if abs(ray.z) < 1e-5:
        return view3d_utils.region_2d_to_location_3d(region, view, xy, cursor)
    distance = (cursor.z - origin.z) / ray.z
    return origin + distance * ray if distance >= 0 else None


def draw_tray(op):
    if bpy.context.region != op.region:
        return
    gpu.state.blend_set('ALPHA')
    try:
        for i, texture in enumerate(op.textures):
            x, y = op.corner(i)
            draw_texture_2d(texture, (x, y), op.size, op.size)
            blf.size(0, 13)
            blf.color(0, 1, 1, 1, 1)
            blf.position(0, x, y - 17, 0)
            blf.draw(0, op.labels[i][:7])
        if op.dragging is not None:
            x, y = op.xy
            draw_texture_2d(op.textures[op.dragging], (x + 12, y + 12), 56, 56)
            if op.point is not None:
                blf.position(0, x + 12, y - 14, 0)
                blf.draw(0, '  '.join(f'{v:.2f}' for v in op.point))
    finally:
        gpu.state.blend_set('NONE')


class MG_OT_drag(bpy.types.Operator):
    bl_idname = 'miliastra.drag'
    bl_label = "拖拽放置"
    bl_description = "从视口顶部拖出缩略图，松开时吸附到表面。Shift 忽略表面，Esc 取消"
    bl_options = {'UNDO', 'BLOCKING'}
    ids: StringProperty()

    def corner(self, i):
        return 54 + i * (self.size + 8), self.region.height - self.size - 48

    def invoke(self, context, event):
        self.region = next(r for r in context.area.regions if r.type == 'WINDOW')
        self.keys = self.ids.split()
        self.size = min(96, (self.region.width - context.space_data.show_region_ui *
                            next(r.width for r in context.area.regions if r.type == 'UI') - 75)
                        // len(self.keys) - 8)
        if self.size < 24:
            self.report({'WARNING'}, '请加宽视口或缩小搜索范围')
            return {'CANCELLED'}
        self.dragging = self.point = None
        self.textures, self.labels = [], []
        for key in self.keys:
            preview, label = get_preview(key)
            if not preview or not preview.image_size[0]:
                self.report({'WARNING'}, '缩略图尚未就绪，请稍后重试')
                return {'CANCELLED'}
            size = tuple(preview.image_size)
            pixels = gpu.types.Buffer('FLOAT', size[0] * size[1] * 4, list(preview.image_pixels_float))
            self.textures.append(gpu.types.GPUTexture(size, format='RGBA8', data=pixels))
            self.labels.append(label)
        self.handle = bpy.types.SpaceView3D.draw_handler_add(draw_tray, (self,), 'WINDOW', 'POST_PIXEL')
        context.area.header_text_set('从上方拖出缩略图 · 松开放置 · Shift 游标高度平面 · Esc 取消')
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
        self.textures.clear()
        context.area.header_text_set(None)
        context.area.tag_redraw()

    def modal(self, context, event):
        if event.type in {'RIGHTMOUSE', 'ESC', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        if event.type not in {'MOUSEMOVE', 'LEFTMOUSE', 'LEFT_SHIFT', 'RIGHT_SHIFT'}:
            return {'RUNNING_MODAL'}
        x, y = self.xy = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            for i in range(len(self.keys)):
                a, b = self.corner(i)
                if a <= x < a + self.size and b <= y < b + self.size:
                    self.dragging = i
                    break
        if self.dragging is not None:
            visible = (0 <= x < self.region.width and 0 <= y < self.corner(0)[1] - 18
                       and not any(r.type == 'UI' and r.width > 1 and r.x <= event.mouse_x < r.x + r.width
                                   for r in context.area.regions))
            self.point = drop_point(context, self.region, self.xy, event.shift) if visible else None
            if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                self.cancel(context)
                if self.point is None:
                    return {'CANCELLED'}
                return bpy.ops.miliastra.place(pid=int(self.keys[self.dragging]), position=self.point)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}


def register(preview):
    global get_preview
    get_preview = preview
    bpy.utils.register_class(MG_OT_drag)
