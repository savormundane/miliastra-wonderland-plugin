"""Skills of characters and creatures: the settings, the animation timeline, and the graphs it runs.

A skill without animations runs its graph the moment it is used. One with animations plays them one
after another; its graph runs at the start or some milliseconds into a clip, and an effect can be
shown on the body meanwhile. A held skill loops its middle clip until the button is let go, an aimed
one looks over the shoulder meanwhile, and a combo goes on to its next clip with the next press.
"""
from level_authoring import flt, integer, msg, set_section, text
from level_inventory import container, unique
from miliastra.native.components import ROOT_POINT, Problem, flag, keys, listed, on, one_of, real, space, whole, words
from miliastra.native.core import get
from miliastra.native.gameplay import config_name, config_record, config_records, next_config_id, put_config, select_graph
from miliastra.native.scene import encode_vector
from miliastra.native.scene_edits import append_library_entries

GRAPH_TRACK, STATE_TRACK, CLIP, EVENT, STEP = 0x30000001, 0x30000008, 0x10000001, 0x40000001, 7
CHARACTER, CREATURE = (6, 0x41800000, 12, 2800, 20002), (28, 0x47000000, 61, 6900, 20008)
CREATURE_MODEL = 20000000   # a creature's model number is its asset number less this
TIMELINE = ('clips', 'events', 'effects')
BRANCH = 0x50000001
# mode -> its number in the settings, the kind of its timeline, how a branch counts its clips, the closing number
MODES = {'hold': (1, 23, 3, 1), 'aim': (4, 24, 1, 2), 'combo': (3, 25, 0, 5)}


def clips_of(spec, label):
    rows = []
    for n, item in enumerate(listed(spec, label, 10), 1):
        row = {'animation': item} if type(item) is int else item
        where = f'{label}[{n}]'
        keys(row, ('animation', 'portion'), ('animation',), where)
        rows.append((whole(row['animation'], where + '.animation', 1), real(row.get('portion', 1), where + '.portion', 0, 100, above=True)))
    return rows


def timeline(data, op, category, label, *, creature):
    """The clips, the moments graphs run, and the effects shown, in the order the editor stores them."""
    clips = clips_of(op['clips'], label + ' 的 clips')
    more = flt(9, 1000) + integer(11, 1) if creature else b''
    track = lambda name, kind, ident: msg(2, text(1, name) + integer(2, kind) + integer(3, 1) + integer(4, 1) + integer(6, ident) + more)
    clip_id = lambda n: CLIP + STEP * n
    out = track('节点图事件轨道', 1, GRAPH_TRACK) + track('状态轨道', 2, STATE_TRACK)
    for n, (animation, portion) in enumerate(clips):
        out += msg(3, (integer(1, n) if n else b'') + integer(2, animation) + flt(3, portion) + integer(6, clip_id(n)) + (flt(8, 1) if creature else b''))
    ident = EVENT
    starts, timed, shown = b'', b'', b''
    for n, item in enumerate(listed(op['events'], label + ' 的 events', 20), 1):
        where = f'{label} 的 events[{n}]'
        keys(item, ('graph', 'at_ms', 'clip'), ('graph',), where)
        graph = select_graph(data, item['graph'], category)['id']
        clip = clip_id(whole(item.get('clip', 1), where + '.clip', 1, len(clips)) - 1)
        if 'at_ms' in item:
            at = real(item['at_ms'], where + '.at_ms', 0, 600000)
            timed += msg(6, integer(1, graph) + (b'' if creature else text(3, '节点图事件轨道')) + (flt(4, at) if at else b'') + integer(5, ident)
                         + integer(6, clip) + integer(7, GRAPH_TRACK))
        else:
            starts += msg(4, integer(1, graph) + integer(3, ident) + integer(4, clip))
        ident += STEP
    for n, item in enumerate(listed(op['effects'], label + ' 的 effects', 10) if 'effects' in op else (), 1):
        where = f'{label} 的 effects[{n}]'
        keys(item, ('id', 'at', 'start_ms', 'ms', 'scale', 'clip'), ('id', 'ms'), where)
        start = real(item.get('start_ms', 0), where + '.start_ms', 0, 600000)
        look = (integer(1, whole(item['id'], where + '.id', 1)) + text(2, words(item.get('at', ROOT_POINT), where + '.at')) + msg(3) + msg(4)
                + flt(5, real(item.get('scale', 1), where + '.scale', 0, 50, above=True)) + integer(6, 1) + integer(7, 1) + msg(8) + integer(9, 1))
        shown += msg(7, (b'' if creature else text(2, '状态轨道')) + (flt(3, start) if start else b'') + flt(4, real(item['ms'], where + '.ms', 0, 600000, above=True))
                     + integer(5, 1) + integer(6, ident) + integer(7, clip_id(whole(item.get('clip', 1), where + '.clip', 1, len(clips)) - 1))
                     + integer(8, STATE_TRACK) + msg(21, integer(1, 1) + msg(11, look)))
        ident += STEP
    pairs = b''.join(msg(n, integer(1, 1) + integer(2, 1)) for n in (9, 10))
    return out + starts + timed + shown + pairs + (integer(16, len(clips)) if creature else b'')


def staged_timeline(data, op, label):
    """The timeline of a held, aimed or combo skill."""
    mode = op['mode']
    clips = listed(op['clips'], label + ' 的 clips', 20)
    branches = listed(op['branches'], label + ' 的 branches', 5) if mode != 'combo' else []
    track_id, clip_id, branch_id = (lambda n: GRAPH_TRACK + STEP * n), (lambda n: CLIP + STEP * n), (lambda n: BRANCH + STEP * n)
    tracks = ['节点图事件轨道']
    ids = iter(range(EVENT, EVENT + STEP * 1000, STEP))

    def on_track(name):
        if name not in tracks:
            tracks.append(name)
        return integer(8, track_id(tracks.index(name)))

    def at_clip(item, where):
        return whole(item.get('clip', 1), where + '.clip', 1, len(clips)) - 1

    def state(name, kind, clip, start, length, content, order):
        return msg(7, (flt(3, start) if start else b'') + flt(4, length) + integer(5, order) + integer(6, next(ids)) + integer(7, clip_id(clip)) + on_track(name)
                   + msg(21, integer(1, kind) + msg(10 + kind, content)))

    shown = b''
    for n, item in enumerate(clips):
        where = f'{label} 的 clips[{n + 1}]'
        keys(item, ('animation', 'portion', 'slot', 'branch'), ('animation',), where)
        slot = whole(item.get('slot', n), where + '.slot', 0, 20)
        branch = whole(item['branch'], where + '.branch', 1, len(branches)) - 1 if 'branch' in item else None
        shown += msg(3, (integer(1, slot) if slot else b'') + integer(2, whole(item['animation'], where + '.animation', 1))
                     + flt(3, real(item.get('portion', 1), where + '.portion', 0, 600, above=True)) + (integer(5, branch_id(branch)) if branch is not None else b'')
                     + integer(6, clip_id(n)) + flt(8, 1))
    starts, timed, states = b'', b'', b''
    for n, item in enumerate(listed(op['events'], label + ' 的 events', 40), 1):
        where = f'{label} 的 events[{n}]'
        keys(item, ('graph', 'at_ms', 'clip'), ('graph',), where)
        graph, clip = select_graph(data, item['graph'], 20002)['id'], integer(6, clip_id(at_clip(item, where)))
        at = real(item.get('at_ms', 0), where + '.at_ms', 0, 600000)
        if at:
            timed += msg(6, integer(1, graph) + flt(4, at) + integer(5, next(ids)) + clip + integer(7, GRAPH_TRACK) + integer(8, 1))
        else:
            starts += msg(4, integer(1, graph) + integer(3, next(ids)) + integer(4, clip_id(at_clip(item, where))))
    for n, item in enumerate(op.get('effects', []), 1):
        where = f'{label} 的 effects[{n}]'
        keys(item, ('id', 'at', 'start_ms', 'ms', 'scale', 'clip'), ('id', 'ms'), where)
        look = (integer(1, whole(item['id'], where + '.id', 1)) + text(2, words(item.get('at', ROOT_POINT), where + '.at')) + msg(3) + msg(4)
                + flt(5, real(item.get('scale', 1), where + '.scale', 0, 50, above=True)) + integer(6, 1) + integer(7, 1) + msg(8))
        states += state('特效轨道', 1, at_clip(item, where), real(item.get('start_ms', 0), where + '.start_ms', 0, 600000),
                        real(item['ms'], where + '.ms', 0, 600000, above=True), look, 1)
    if mode == 'aim':
        view = keys(op.get('aim', {}), ('ms', 'fov_deg', 'offset_m', 'pitch_deg'), ('ms',), label + ' 的 aim')
        length = real(view['ms'], label + ' 的 aim.ms', 0, 1e6, above=True)
        down, up = view.get('pitch_deg', [-45, 45])
        states += state('瞄准轨道', 8, 0, 0, length, flt(1, real(view.get('fov_deg', 45), label + ' 的 aim.fov_deg', 1, 179))
                        + msg(2, encode_vector(space(view.get('offset_m', [.76, .27, -1.75]), label + ' 的 aim.offset_m'))) + flt(3, .2) + flt(4, .2)
                        + flt(5, real(down, label + ' 的 aim.pitch_deg', -89, 0)) + flt(6, real(up, label + ' 的 aim.pitch_deg', 0, 89)), 6)
        states += state('准星轨道', 9, 0, 0, length, b'', 7)
    for n, item in enumerate(op.get('free', []), 1):
        # From here on moving, or another skill, may cut the clip short.
        where = f'{label} 的 free[{n}]'
        keys(item, ('clip', 'start_ms', 'ms', 'by'), ('start_ms', 'ms', 'by'), where)
        start, length = real(item['start_ms'], where + '.start_ms', 0, 600000), real(item['ms'], where + '.ms', 0, 1e6, above=True)
        kind, name, content, order = one_of(item['by'], {'moving': (4, '允许运动打断', integer(4, 1) + flt(5, .25), 5), 'others': (4, '允许其他打断', b''.join(integer(k, 1) for k in (1, 2, 3)), 5),
                                                          'skills': (5, '允许释放技能', b'', 4)}, where + '.by')
        states += state(name, kind, at_clip(item, where), start, length, content, order)
    lanes = lambda names, first: b''.join(msg(2, text(1, name) + integer(2, 1 if name == '节点图事件轨道' else 2) + integer(3, 1) + integer(4, 1)
                                                + integer(6, first + STEP * n) + flt(9, 1000) + integer(11, 1)) for n, name in enumerate(names))
    if len(tracks) == 1:
        tracks.append('状态轨道')
    number, line_kind, counts, closing = MODES[mode]
    pairs = b''.join(msg(n, integer(1, 1) + integer(2, 1)) for n in (9, 10))
    out = lanes(tracks, GRAPH_TRACK) + shown + starts + timed + states + pairs
    if mode == 'combo':
        out += msg(12, integer(1, 1) + integer(2, 1))
        windows = listed(op['windows'], label + ' 的 windows', 10)
        order = [whole(item['clip'], label + ' 的 windows.clip', 1, len(clips)) - 1 for item in windows]
        for n, item in enumerate(windows):
            where = f'{label} 的 windows[{n + 1}]'
            keys(item, ('clip', 'open', 'back'), ('clip', 'open'), where)
            first = real(item['open'], where + '.open', 0, 1, above=True)
            goes = [(order[0], first, 1)]
            if n + 1 < len(order):
                last = real(item.get('back', 1), where + '.back', first, 1, above=True)
                goes = [(order[n + 1], first, last), *([(order[0], last, 1)] if last < 1 else [])]
            out += msg(13, integer(1, next(ids)) + integer(3, clip_id(order[n])) + flt(6, 1) + msg(21, integer(1, 7) + msg(17, flt(1, first)
                       + b''.join(msg(2, integer(1, clip_id(target)) + flt(2, begin) + flt(3, end)) for target, begin, end in goes) + flt(4, .2))))
    else:
        parts, begin = b'', 0.0
        for n, item in enumerate(branches):
            where = f'{label} 的 branches[{n + 1}]'
            keys(item, ('name', 'until'), (), where)
            end = real(item.get('until', 1), where + '.until', begin, 1, above=True)
            out += msg(11, integer(1, branch_id(n)) + text(2, words(item.get('name', f'分支{n + 1}'), where + '.name')) + integer(3, 1) + integer(4, counts)
                       + (integer(5, n) if n else b''))
            parts += msg(1, integer(1, branch_id(n)) + (flt(2, begin) if begin else b'') + flt(3, end))
            begin = end
        if begin != 1:
            raise Problem(f'{label}：最后一个分支要到 1（按住动作的结尾）')
        out += msg(12, integer(1, 1) + integer(2, 1)) + msg(14, msg(21, integer(1, 6) + msg(16, parts)))
    out += integer(16, closing)
    # A combo also has a line for its charged ending, which stays empty.
    spare = msg(4, lanes(['节点图事件轨道', '状态轨道'], track_id(len(tracks))) + pairs) if mode == 'combo' else b''
    return msg(1, out) + integer(2, line_kind) + integer(3, 260128) + spare


def character_blocks(data, op, name):
    animated, mode = 'clips' in op, op.get('mode')
    if mode is not None and mode not in MODES:
        raise Problem(f"技能 {name} 的 mode 须是 {'、'.join(MODES)} 之一")
    if animated == ('graph' in op) or any(key in op for key in TIMELINE) and not (animated and 'events' in op):
        raise Problem(f'技能 {name}：没有动作的写 graph；有动作的写 clips（角色动画编号）和 events（哪一刻运行哪张技能图）')
    where = f'技能 {name} 的 '
    cooldown = real(op.get('cooldown_seconds', 0), where + 'cooldown_seconds', 0, 86400)
    uses = whole(op.get('charges', 1), where + 'charges', 1, 999)
    search = keys(op.get('target', {}), ('radius_m', 'height_m', 'angle_deg'), (), where + 'target')
    fan = 'angle_deg' in search
    radius, height = (real(search.get(k, 1), f'{where}target.{k}', 0, 500, above=True) for k in ('radius_m', 'height_m'))
    numbers = (on(2, cooldown) + integer(3, round(cooldown * 1000) or 2) + on(4, 'charges' in op) + integer(5, uses) + integer(9, 1 if fan else 2)
               + msg(10, flt(1, 1) + flt(2, 1) + flt(3, 1)) + flt(11, radius if fan else 1) + flt(12, height if fan else 1)
               + flt(13, real(search.get('angle_deg', 120), where + 'target.angle_deg', 0, 360, above=True))
               + flt(15, 1 if fan else radius) + flt(16, 1 if fan else height))
    life = on(1, 'total_uses' in op) + integer(2, whole(op.get('total_uses', 1), where + 'total_uses', 1, 9999))
    head = (integer(4, MODES[mode][0] if mode else 2) if animated else b'') + integer(7, whole(op.get('icon', 20001), where + 'icon', 1))
    basics = on(3, flag(op.get('in_air', False), where + 'in_air')) + (text(4, words(op['note'], where + 'note', 200)) if 'note' in op else b'')
    start = b'' if animated else msg(5, integer(1, select_graph(data, op['graph'], 20002)['id']) + integer(2, EVENT))
    pairs = b''.join(msg(n, integer(1, 1) + integer(2, 1)) for n in (9, 10))
    line = b'' if mode else timeline(data, op, 20002, '技能 ' + name, creature=False) if animated else pairs
    body = staged_timeline(data, op, '技能 ' + name) if mode else msg(1, line) + integer(2, 21 if animated else 2) + integer(3, 250422)
    ready = on(2, op.get('can_move', False)) if mode == 'aim' else b''
    return [integer(1, 21) + msg(30, msg(1, msg(1, head) + msg(2, basics) + msg(3, numbers) + msg(4, life) + start
                                         + msg(6, ready + flt(4, 1)) + msg(7, integer(1, 1) + flt(3, 1) + flt(4, 10)))),
            integer(1, 35) + msg(45, body), integer(1, 36) + msg(46)]


def creature_blocks(data, op, name):
    keys({k: v for k, v in op.items() if k in ('clips', 'events')}, ('clips', 'events'), ('clips', 'events'), f'造物技能 {name}')
    asset = whole(op['creature'], f'造物技能 {name} 的 creature', 30000000, 39999999)
    general = on(1, flag(op.get('interrupts', False), 'interrupts')) + on(2, flag(op.get('face_target', True), 'face_target')) + integer(4, 1) + integer(5, 1)
    return [integer(1, 73) + msg(78, msg(1, msg(1, integer(1, 20001) + integer(2, 2)) + msg(2, integer(1, asset - CREATURE_MODEL)) + msg(3, general))),
            integer(1, 35) + msg(45, msg(1, timeline(data, op, 20008, '造物技能 ' + name, creature=True)) + integer(2, 51) + integer(3, 260128)),
            integer(1, 36) + msg(46)]


def native_skill(data, op):
    creature = 'creature' in op
    keys(op, ('op', 'key', 'replaces', 'name', 'graph', *TIMELINE, *(('creature', 'interrupts', 'face_target') if creature else
              ('cooldown_seconds', 'charges', 'total_uses', 'in_air', 'icon', 'note', 'target', 'mode', 'branches', 'windows', 'aim', 'free', 'can_move'))), ('name',), 'native_skill')
    name = words(op['name'], '技能 name', 60)
    kind, anchor, tab, code, _ = CREATURE if creature else CHARACTER
    _, root = container(data)
    section, mirrors, library = (unique(root, n, default=b'') for n in (15, 16, 6))
    earlier = config_record(section, op['replaces'], kind) if 'replaces' in op else None
    if any(get(row, 2, 0) == kind and config_name(row) == name and row != earlier for row in config_records(section)):
        raise Problem(f'关卡里已经有叫 {name} 的技能')
    ident = op.get('replaces') or next_config_id(section, anchor)
    blocks = (creature_blocks if creature else character_blocks)(data, op, name)
    live = integer(1, ident) + integer(2, kind) + b''.join(msg(4, b) for b in (integer(1, 1) + msg(11, text(1, name)), *blocks))
    copy = integer(1, ident) + integer(2, ident) + b''.join(msg(3, b) for b in (integer(1, 1) + msg(11), *blocks))
    data = set_section(data, 15, put_config(section, live))
    data = set_section(data, 16, put_config(mirrors, copy))
    data = set_section(data, 6, append_library_entries(library, tab, code, [ident], create=True))
    return data, {'skill_id': ident, 'name': name, 'kind': 'creature' if creature else 'animated' if 'clips' in op else 'instant',
                  **({'key': op['key']} if 'key' in op else {})}


SKILL_EDITS = {'native_skill': native_skill}
