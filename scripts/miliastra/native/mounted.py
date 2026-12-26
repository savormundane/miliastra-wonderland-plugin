"""Read the participants and their start conditions from one finished native level.

A character in the file is a prototype. Each connected slot gets a distinct, local
character handle. Those handles are never serialized as editor GUIDs.
"""
from collections import Counter
from dataclasses import dataclass
import math
import struct

from level_inventory import container, fields, unique, vals
from miliastra.native.core import get
from miliastra.native.gameplay import stream
from miliastra.native.model import NativeModel
from miliastra.native.scene import read_vector, spatial_objects, typed_record
from miliastra.native.scene_edits import read_box_trigger


class CoverageGap(ValueError):
    """No defensible simulation of this part of the file. Do not approximate a pass."""


def only(rows, label):
    values = list(rows)
    if len(values) != 1:
        raise CoverageGap(f'无法从成品唯一确定{label}')
    return values[0]


def rows(section, field=1):
    return vals(fields(section), field)


@dataclass(frozen=True)
class Box:
    owner: int
    number: int
    name: str
    center: tuple
    size: tuple

    def inside(self, point):
        return all(abs(x - c) < w / 2 for x, c, w in zip(point, self.center, self.size))

    def intervals(self, start, end):
        """Open-box crossings of one straight segment, ordered at the boundary."""
        near, far = 0.0, 1.0
        for a, b, c, w in zip(start, end, self.center, self.size):
            if a == b:
                if abs(a - c) >= w / 2:
                    return []
                continue
            entry, leave = sorted(((c - w / 2 - a) / (b - a), (c + w / 2 - a) / (b - a)))
            near, far = max(near, entry), min(far, leave)
            if near >= far:
                return []
        events = [] if self.inside(start) else [(near, 'enter')]
        if not self.inside(end):
            events.append((far, 'exit'))
        return events


def _spawn(settings):
    spawn = get(settings, 3, default=b'')
    group = only((s for s in rows(spawn, 2) if get(s, 1, 0) == get(spawn, 1, 0)), '出生组')
    point = only((s for s in rows(get(settings, 5, default=b'')) if get(s, 1, 0) == get(group, 2, 0)), '出生点')
    return read_vector(get(point, 2, default=b''))


def _players(settings, records, count):
    group = only(rows(get(settings, 6, default=b'')), '玩家组')
    slots = list(stream(get(group, 4, default=b'')))
    lower, upper = get(group, 3, 0, 1), get(group, 502, 0, len(slots))
    if (not 1 <= lower <= upper <= 16 or slots != list(range(1, upper + 1))
            or type(count) is not int or not lower <= count <= upper):
        raise CoverageGap(f'参与人数必须符合成品的玩家组，支持连续席位 {lower} 至 {upper} 人')
    players = sorted(key for key, record in records.items() if get(record, 8, 0) == 1000000)
    if len(players) < upper or players != list(range(players[0], players[0] + len(players))):
        raise CoverageGap('玩家模板实例不足或席位不连续')
    return players[:count], set(players[count:])


def _clocks(root, owners):
    settings = {}
    for row in rows(unique(root, 12, default=b'')):
        name = get(row, 1, default=b'').decode('utf-8')
        if not name or name in settings:
            raise CoverageGap('全局计时器名称缺失或重复')
        seconds = struct.unpack('<f', get(row, 2, 5, bytes(4)))[0]
        settings[name] = seconds if get(row, 3, 0, 0) == 1 else None
    clocks = {}
    for owner, record, parent in owners:
        carrier = typed_record(record, 7, 16, strict=True)
        if carrier is None and parent:
            carrier = typed_record(parent, 8, 16, strict=True)
        if carrier is None or get(carrier, 2, 0) != 1:
            continue
        for raw in rows(get(carrier, 26, default=b'')):
            name = raw.decode('utf-8')
            if (owner, name) in clocks or name not in settings:
                raise CoverageGap('无法关联全局计时器 ' + name)
            clocks[owner, name] = settings[name]
    return clocks


def _bindings(data, server, owner):
    direct = next((e for e in server.mount_origins if e['owner_entity'] == owner), None)
    detail = server.scene_objects.get(('entity', owner))
    if not detail or not direct or not direct['origins']:
        raise CoverageGap('触发区缺少实际的摆放或挂载')
    pose = detail['transform']
    if pose['scale'] != [1, 1, 1] or any(a % 360 for a in pose['rotation_deg']):
        raise CoverageGap(f'{owner} 的触发区带有额外旋转或缩放，尚未校准')
    try:
        offset, size = read_box_trigger(data, owner, 1)
    except ValueError as exc:
        raise CoverageGap(f'{detail["name"]}的触发区无法验证。{exc}') from exc
    center = tuple(c + d for c, d in zip(pose['position_m'], offset))
    if not all(math.isfinite(x) for x in center):
        raise CoverageGap('触发区位置无效')
    return Box(owner, 1, detail['name'], center, tuple(size))


class MountedLevel:
    def __init__(self, data, count):
        header, root = container(data)
        if header[1:4] != (1, 806, 2):
            raise CoverageGap('实际路线需要完整的 GIL 关卡')
        settings = unique(root, 11, default=b'')
        entries = rows(unique(root, 4, default=b''))
        templates = {get(x, 1, 0): x for x in entries}
        if None in templates or len(templates) != len(entries):
            raise CoverageGap('模板缺少唯一编号')
        placed = rows(unique(root, 5, default=b''))
        records = {get(x, 1, 0): x for x in placed}
        if None in records or len(records) != len(placed):
            raise CoverageGap('关卡实体缺少唯一编号')
        self.level = only((key for key, r in records.items() if get(r, 8, 0) == 10003004), '关卡实体')
        self.prototype = only((key for key, r in records.items() if get(r, 8, 0) == 1000001), '角色原型')
        self.players, absent = _players(settings, records, count)
        self.characters = {-(i + 1): owner for i, owner in enumerate(self.players)}
        self.spawn = _spawn(settings)

        from miliastra.native.core import model
        index = model(data)
        mounted = {row['graph_id'] for row in index['mounts']}
        graphs = [g['id'] for g in index['graphs'] if g['id'] in mounted
                  and get(get(g['raw'], 1, default=b''), 2, 0) == 20000]
        if not graphs or any(v != 1 for v in Counter(graphs).values()):
            raise CoverageGap('没有唯一可定位的已挂载服务端节点图')
        self.server = s = NativeModel(data, graph_ids=graphs, mounted_only=True)
        s.instances = [(g, e) for g, e in s.instances if e not in absent]
        s.mount_origins = [m for m in s.mount_origins if m['owner_entity'] not in absent]
        for name in s.listeners:
            s.listeners[name] = [m for m in s.listeners[name] if m[1] not in absent]
        s.entities -= absent
        if any(e == self.prototype for _, e in s.instances):
            raise CoverageGap('角色原型本身带有脚本，当前无法为各席位复制该逻辑')
        for owner, expected in [(self.prototype, 1000001), *((x, 1000000) for x in self.players)]:
            if get(templates.get(s.parent_templates.get(owner), b''), 2, 0) != expected:
                raise CoverageGap('玩家或角色原型与实际引用不一致')
        s.level_entity = self.level
        s.entity_guids = {str(e): e for e in s.entities if e != self.prototype}
        s.scene_objects = spatial_objects(header, root)
        from miliastra.native.footing import motion_targets
        self.motion_targets = motion_targets(records, s.parent_templates, templates)
        self.clocks = _clocks(root, [(o, records[o], templates.get(s.parent_templates.get(o)))
                                     for o in [*self.players, self.level]])
        self.boxes = {}
        for graph, owner in s.instances:
            if owner not in self.boxes and any(s.builtin_event(n, i) for n in graph['nodes'].values() for i in (91, 92)):
                self.boxes[owner] = _bindings(data, s, owner)
