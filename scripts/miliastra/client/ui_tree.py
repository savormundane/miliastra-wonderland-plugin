"""Client controls of a level as the client runtime takes them: a tree of controls with their Lua field values.

One reader for every place that plays a level's screen: `game play`, `simulate`, the preview of a build and the
browser page. It reads what the editor saved and never writes.
"""
import struct

from level_inventory import container, fields, unique, vals
from miliastra.native.core import get
from miliastra.native.section_views import CONTROL
from miliastra.play.book import RAW

CANVASES = {'pc-16-9': (1600, 900), 'mobile-16-9': (1280, 720)}
# The detail a control part holds tells its kind.
KINDS = {79: 'container', 75: 'textbox', 76: 'cursor', 81: 'button', 84: 'image', 80: 'grid', 83: 'keyhint',
         77: 'reference', 86: 'animation', 87: 'fullscreen'}
ALIGN = {0: 'Left', 1: 'Middle', 2: 'Right'}
VALIGN = {0: 'Top', 1: 'Middle', 2: 'Bottom'}
FILLS = ['Unused', 'Horizontal', 'Vertical', 'Radial90', 'Radial180', 'Radial360']


def ui_records(data):
    _, root = container(data)
    return {get(raw, 501, 0): raw for raw in vals(fields(unique(root, 9, default=b'')), 502)}


def details(raw):
    """Each part's detail by its number: {75: bytes of the text settings, ...}."""
    found = {}
    for part in vals(fields(raw), 505):
        for n, w, v, r in fields(get(part, 503, default=b'')):
            if w == 2 and n < 500:
                found.setdefault(n, v)
    return found


def kind_of(raw):
    held = details(raw)
    return next((KINDS[n] for n in (81, 75, 84, 76, 80, 83, 77, 86, 87, 79) if n in held), 'container')


def _number(value):
    return round(float(value), 6)


def whole(b, n, default=0):
    return get(b, n, 0, default)


def real(b, n, default=0.0):
    raw = get(b, n, 5)
    return round(struct.unpack('<f', raw)[0], 6) if raw else default


def _place(raw, device):
    place = CONTROL.frames.read(raw, RAW) or {}
    place = {**place, **place.get(device, {})} if device != 'pc' else place
    spec = {}
    for key, names in (('position_px', ('anchoredPositionX', 'anchoredPositionY')), ('size_px', ('sizeDeltaX', 'sizeDeltaY')),
                       ('anchor', ('anchorMinX', 'anchorMinY')), ('anchor_to', ('anchorMaxX', 'anchorMaxY')),
                       ('pivot', ('pivotX', 'pivotY')), ('scale', ('localScaleX', 'localScaleY', 'localScaleZ'))):
        values = place.get(key, {'anchor': [.5, .5], 'anchor_to': [.5, .5], 'pivot': [.5, .5], 'scale': [1, 1, 1]}.get(key, [0, 0]))
        spec.update(zip(names, map(_number, values)))
    if place.get('rotation_deg'):
        spec['localRotationZ'] = _number(place['rotation_deg'])
    return spec


def control(records, guid, device='pc', seen=None):
    """One control and those inside it, top of the editor list first."""
    seen = set() if seen is None else seen
    if guid in seen or guid not in records:
        raise ValueError(f'界面控件 {guid} 缺失或重复')
    seen.add(guid)
    raw = records[guid]
    held = details(raw)
    kind = kind_of(raw)
    spec = {'authoringId': guid, 'name': CONTROL.name.read(raw, RAW) or str(guid), 'kind': kind, **_place(raw, device)}
    state = held.get(14, b'')
    if whole(state, 502):
        spec['active'] = False
    if whole(get(state, 17, default=b''), 503):
        spec['visible'] = False
    if kind == 'container':
        box = held.get(79, b'')
        for n, field in zip((501, 502, 503, 504), ('isolateNavigation', 'disableKeyEventPassthrough', 'disableCursorEventPassthrough', 'showCursor')):
            if whole(box, n):
                spec[field] = True
    elif kind == 'textbox':
        t = held[75]
        spec.update(text=get(get(t, 510, default=b''), 501, default=b'').decode('utf-8', 'replace'), fontSize=whole(t, 512, 20) or 20,
                    minimumFontSize=whole(t, 513, 10) or 10, adaptiveFontSize=bool(whole(t, 502)), fontColor=whole(t, 504, 0xFFFFFFFF),
                    bgColor=whole(t, 505), enableOutline=whole(t, 506) != 1, outlineColor=whole(t, 507, 0xFF000000),
                    horizontalAlignment=ALIGN.get(whole(t, 508), 'Left'), verticalAlignment=VALIGN.get(whole(t, 509), 'Top'))
    elif kind == 'image':
        slot, look = held.get(84, b''), held.get(85, b'')
        spec.update(imageId=whole(slot, 503), imageColor=whole(slot, 502, 0xFFFFFFFF), imageSource='StaticReference',
                    imageType='Stretch' if whole(slot, 504) == 1 else 'Basic', enableMask=bool(whole(look, 501)),
                    reverseMaskArea=bool(whole(look, 516)))
        if whole(look, 514):
            spec.update(fillType=FILLS[whole(look, 515)] if whole(look, 515) < len(FILLS) else 'Unused', fillAmount=whole(look, 508, 100) / 100)
    elif kind == 'button':
        b = held[81]
        spec.update(interactable=bool(whole(b, 505)), raycastTarget=bool(whole(b, 507)), clickAudioId=whole(b, 506),
                    **{name: whole(b, n) for n, name in ((501, 'defaultChild'), (502, 'hoverChild'), (503, 'pressedChild'), (504, 'disabledChild')) if whole(b, n)})
    elif kind == 'cursor':
        spec['raycastTarget'] = whole(held[76], 501) == 1
    elif kind == 'grid':
        g = held[80]
        size, gap, near, far = (get(g, n, default=b'') for n in (502, 503, 504, 505))
        spec.update(cellSizeX=real(size, 501, 50.0), cellSizeY=real(size, 502, 50.0), spacingX=real(gap, 501), spacingY=real(gap, 502),
                    paddingLeft=real(near, 501), paddingTop=real(near, 502), paddingRight=real(far, 501), paddingBottom=real(far, 502))
    children = [c for c in _children(raw) if c in records]
    if children:
        spec['children'] = [control(records, c, device, seen) for c in children]
    return spec


def _children(raw):
    from level_authoring import stream
    out = []
    for n, w, v, r in fields(raw):
        if n == 503:
            out.extend(stream(v) if w == 2 else [v])
    return out


def project(data, root_guid, canvas='pc-16-9'):
    """The screen under one client root: the canvas, the tree, every client template and the scripts on the tree."""
    from level_authoring import inspect_bindings
    from joint_simulator import script_from_gil
    if canvas not in CANVASES:
        raise ValueError('画布只支持 pc-16-9 和 mobile-16-9')
    device = 'pc' if canvas == 'pc-16-9' else 'touch'
    records = ui_records(data)
    if root_guid not in records:
        raise ValueError(f'关卡中没有界面控件 {root_guid}')
    binding = inspect_bindings(data)
    root = control(records, root_guid, device)
    under = set()
    walk(root, lambda c: under.add(c['authoringId']))
    templates = {}
    for t in binding['templates']:
        if t['reciprocal_reference_verified'] and t['template_guid'] in records and t['template_guid'] not in under:
            try:
                templates[t['instantiation_index']] = control(records, t['template_guid'], device)
            except ValueError:
                continue
    names = {s['id']: s['name'] for s in binding['scripts']}
    mounts = [{'control': b['control_guid'], 'script_guid': b['script_guid'], 'mapping': names[b['script_guid']]}
              for b in binding['script_bindings'] if b['control_guid'] in under and b['script_guid'] in names]
    for row in mounts:
        row['path'] = row['mapping'].removesuffix('.lua')
        row['source'], _ = script_from_gil(data, row['mapping'], bindings=binding)
    width, height = CANVASES[canvas]
    return {'canvas': {'id': canvas, 'width': width, 'height': height}, 'root': root, 'templates': templates}, mounts, binding


def walk(spec, visit):
    visit(spec)
    for child in spec.get('children', ()):
        walk(child, visit)


def client_roots(data):
    """The client roots the layouts of a level put up, in the order the level lists them."""
    found = []
    for raw in ui_records(data).values():
        shown = whole(details(raw).get(73, b''), 501)
        if shown and shown not in found:
            found.append(shown)
    return found


def live_roots(data):
    """The client roots of the layout players see at start; the level also keeps prototype and library layouts."""
    records = ui_records(data).values()
    layouts = {whole(raw, 501): set(_children(raw)) for raw in records
               if any((whole(m, 501), whole(m, 502)) == (5, 7) for m in vals(fields(raw), 502))}
    found = []
    for raw in records:
        if whole(raw, 504) in layouts and whole(raw, 501) in layouts[whole(raw, 504)]:
            shown = whole(details(raw).get(73, b''), 501)
            if shown and shown not in found:
                found.append(shown)
    return found


def interactive_screen(data, binding, mapping, canvas):
    """The screen a player taps in a joint test: the one client root that carries the script MAPPING."""
    preset = {(1600, 900): 'pc-16-9', (1280, 720): 'mobile-16-9'}.get(tuple(canvas))
    if not preset:
        raise ValueError('成品点击支持 1600×900 或 1280×720 画布')
    scripts = {row['id'] for row in binding['scripts'] if row['name'] == mapping}
    mounted = {row['control_guid'] for row in binding['script_bindings'] if row['script_guid'] in scripts}
    roots = [guid for guid in live_roots(data) if guid in mounted]
    if len(roots) != 1:
        raise ValueError('坐标试玩需要本人界面唯一挂载的实际脚本')
    shown, _, _ = project(data, roots[0], preset)
    return {'root_guid': roots[0], 'canvas': preset, 'project': shown}
