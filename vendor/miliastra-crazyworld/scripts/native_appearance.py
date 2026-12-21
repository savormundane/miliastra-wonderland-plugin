"""Plugin-free native-asset appearance preview; never changes export fields."""
import bpy


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def apply_native_appearance(root, appearance, cache, *, use_alpha=True):
    """Set a cached per-appearance collection, preserving source assets and mesh data.

    Return unsupported fields so callers can report approximations explicitly.
    """
    base_name = root.get('miliastra_preview_base_collection')
    base = bpy.data.collections.get(base_name) if base_name else root.instance_collection
    if base is None:
        raise ValueError(f'Native preview collection missing for {root.name}')
    root['miliastra_preview_base_collection'] = base.name
    app = appearance or {}
    color_on = bool(app.get('custom_color_enabled'))
    material_on = bool(app.get('custom_material_enabled'))
    argb = int(app.get('color_argb', 0xFFFFFFFF)) & 0xffffffff
    alpha = float(app.get('opacity', 100.0)) / 100.0 if color_on and use_alpha else 1.0
    blend = int(app.get('blend_mode', 6700))
    fill = int(app.get('fill_material', 0)) if material_on else None
    unsupported = []
    if color_on and blend not in (6700, 6701):
        unsupported.append(f'blend_mode {blend}')
        color_on = False
    if material_on and fill not in (6710, 6711):
        unsupported.append(f'fill_material {fill}')
        material_on = False
    if not color_on and not material_on and alpha == 1.0:
        root.instance_collection = base
        return unsupported

    key = (base.name, argb if color_on else None, blend if color_on else None, fill if material_on else None, alpha)
    if key in cache:
        variant, preview_gaps = cache[key]
        root.instance_collection = variant
        return unsupported + preview_gaps

    tint = tuple(_srgb_to_linear(((argb >> shift) & 255) / 255.0) for shift in (16, 8, 0)) if color_on else (1.0, 1.0, 1.0)
    strength = ((argb >> 24) & 255) / 255.0
    materials = {}
    fill_mat = _fill_material(fill, tint, alpha) if material_on else None
    alpha_previewed = []

    def changed_material(original):
        if fill_mat is not None:
            return fill_mat
        if original is None:
            return None
        if original not in materials:
            material = original.copy()
            if color_on:
                _tint_material(material, tint, strength, blend)
            if alpha < 1.0:
                alpha_previewed.append(_apply_material_alpha(material, alpha))
            materials[original] = material
        return materials[original]

    variant = clone_collection_with_materials(base, changed_material, fallback_material=fill_mat)
    preview_gaps = ['opacity on display materials without a Principled shader'] if (
        alpha < 1.0 and fill_mat is None and (not alpha_previewed or not all(alpha_previewed))
    ) else []
    cache[key] = variant, preview_gaps
    root.instance_collection = variant
    return unsupported + preview_gaps


def clone_collection_with_materials(base, replacement, *, fallback_material=None):
    """Copy an instanced hierarchy with isolated material slots and identical geometry."""
    collections, objects = {}, {}

    def clone_collection(source):
        if source in collections:
            return collections[source]
        target = bpy.data.collections.new(source.name + '_appearance')
        target.instance_offset = source.instance_offset
        target.hide_render = source.hide_render
        target.hide_viewport = source.hide_viewport
        collections[source] = target
        for child in source.children:
            target.children.link(clone_collection(child))
        for original in source.objects:
            duplicate = objects.get(original)
            if duplicate is None:
                duplicate = original.copy()
                objects[original] = duplicate
                if original.instance_type == 'COLLECTION' and original.instance_collection:
                    duplicate.instance_collection = clone_collection(original.instance_collection)
                if original.type == 'MESH' and not original.material_slots and fallback_material is not None:
                    duplicate.data = original.data.copy()
                    duplicate.data.materials.append(fallback_material)
                else:
                    for slot in duplicate.material_slots:
                        material = replacement(slot.material)
                        if material is not None:
                            slot.link = 'OBJECT'
                            slot.material = material
            target.objects.link(duplicate)
        return target

    variant = clone_collection(base)
    for original, duplicate in objects.items():
        if original.parent in objects:
            duplicate.parent = objects[original.parent]
            duplicate.matrix_parent_inverse = original.matrix_parent_inverse.copy()
            duplicate.matrix_basis = original.matrix_basis.copy()
    return variant


def _tint_material(material, tint, strength, blend):
    material.use_nodes = True
    tree = material.node_tree
    for shader in [node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED']:
        base = shader.inputs.get('Base Color')
        if base is None:
            continue
        mix = tree.nodes.new('ShaderNodeMixRGB')
        mix.label = 'Native preview color'
        mix.blend_type = 'MIX' if blend == 6700 else 'MULTIPLY'
        mix.inputs[0].default_value = strength
        mix.inputs[2].default_value = (*tint, 1.0)
        if base.is_linked:
            source = base.links[0].from_socket
            tree.links.remove(base.links[0])
            tree.links.new(source, mix.inputs[1])
        else:
            mix.inputs[1].default_value = base.default_value
        tree.links.new(mix.outputs[0], base)


def _apply_material_alpha(material, factor):
    tree = material.node_tree
    if tree is None:
        return False
    applied = False
    for shader in tree.nodes:
        if shader.type != 'BSDF_PRINCIPLED':
            continue
        applied = True
        alpha = shader.inputs['Alpha']
        if alpha.is_linked:
            upstream = alpha.links[0].from_socket
            tree.links.remove(alpha.links[0])
            multiply = tree.nodes.new('ShaderNodeMath')
            multiply.operation = 'MULTIPLY'
            multiply.inputs[1].default_value = factor
            tree.links.new(upstream, multiply.inputs[0])
            tree.links.new(multiply.outputs[0], alpha)
        else:
            alpha.default_value *= factor
    if applied:
        if hasattr(material, 'surface_render_method'):
            material.surface_render_method = 'DITHERED'
        else:
            material.blend_method = 'BLEND'
    return applied


def _fill_material(fill, tint, alpha=1.0):
    mat = bpy.data.materials.new('NativePreview_Ice' if fill == 6710 else 'NativePreview_Petrified')
    mat.use_nodes = True
    tree = mat.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    noise = tree.nodes.new('ShaderNodeTexNoise')
    ramp = tree.nodes.new('ShaderNodeValToRGB')
    tree.links.new(noise.outputs['Fac'], ramp.inputs['Fac'])
    tree.links.new(ramp.outputs['Color'], shader.inputs['Base Color'])
    if fill == 6710:
        scale, detail, roughness = 7.0, 5.0, 0.65
        stops = [(0.25, (0.05, 0.35, 0.65)), (0.75, (0.8, 0.96, 1.0))]
        shader.inputs['Roughness'].default_value = 0.18
        shader.inputs['Metallic'].default_value = 0.08
        transmission = shader.inputs.get('Transmission Weight') or shader.inputs.get('Transmission')
        if transmission:
            transmission.default_value = 0.25
        shader.inputs['IOR'].default_value = 1.33
    else:
        scale, detail, roughness = 4.5, 8.0, 0.8
        stops = [(0.28, (0.08, 0.09, 0.1)), (0.48, (1.0, 0.35, 0.04)),
                 (0.53, (0.15, 0.16, 0.17)), (0.62, (0.48, 0.5, 0.52))]
        shader.inputs['Roughness'].default_value = 0.82
        shader.inputs['Metallic'].default_value = 0.0
    noise.inputs['Scale'].default_value = scale
    noise.inputs['Detail'].default_value = detail
    noise.inputs['Roughness'].default_value = roughness
    elements = ramp.color_ramp.elements
    elements[0].position, elements[1].position = stops[0][0], stops[-1][0]
    elements[0].color = tuple(stops[0][1][i] * tint[i] for i in range(3)) + (1.0,)
    elements[1].color = tuple(stops[-1][1][i] * tint[i] for i in range(3)) + (1.0,)
    for position, color in stops[1:-1]:
        elements.new(position).color = tuple(color[i] * tint[i] for i in range(3)) + (1.0,)
    if alpha < 1.0:
        _apply_material_alpha(mat, alpha)
    return mat
