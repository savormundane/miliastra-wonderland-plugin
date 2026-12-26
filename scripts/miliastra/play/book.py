"""What a level file says, read once and shared by every play of it."""
import struct

from level_inventory import fields, vals
from miliastra.native.component_views import PLACED, UNIT
from miliastra.native.core import get, model
from miliastra.native.graph_words import Words
from miliastra.native.readback import LEVEL_ENTITY, Level
from miliastra.native.record_views import Nameless
from miliastra.native.scene import spatial_objects
from miliastra.native.value_views import WORDS, read_value
from miliastra.play.values import NOWHERE

RAW = Nameless()
TOKENS = {'entity': 'Ety', 'guid': 'Gid', 'integer': 'Int', 'boolean': 'Bol', 'float': 'Flt', 'string': 'Str', 'vector': 'Vec', 'faction': 'Fct', 'config': 'Cfg', 'element': 'Pfb',
          'struct': 'Struct', 'dict': 'D'}


def vector(record):
    return tuple(struct.unpack('<f', get(record, k, 5) or bytes(4))[0] for k in (1, 2, 3))


def numbers(packed):
    """Numbers written one behind the other."""
    found, number, shift = [], 0, 0
    for byte in packed:
        number |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            found.append(number)
            number = shift = 0
    return found


def held(value):
    """A stored variable as a running graph holds it."""
    kind = WORDS.get(get(value, 1, 0))
    rows = lambda: vals(fields(get(value, get(value, 1, 0) + 10, default=b'')), 1)
    if kind == 'struct':
        return {get(row, 501, default=b'').decode('utf-8'): held(row) for row in rows()}
    if kind == 'struct_list':
        return [held(row) for row in rows()]
    if kind == 'dict':
        return {key: one for key, one in ([held(side) for side in vals(fields(get(row, 35, default=b'')), 1)] for row in rows())}
    found = read_value(value, RAW)
    if kind == 'vector':
        return tuple(map(float, found or NOWHERE))
    if kind == 'vector_list':
        return [tuple(map(float, one or NOWHERE)) for one in found]
    if kind == 'float':
        return float(found or 0)
    if kind in ('config_list', 'element_list'):
        return [one or 0 for one in found]
    if kind in ('config', 'element', 'guid', 'faction', 'integer'):
        return found or 0
    return found


def token_of(kind):
    word = WORDS.get(kind, '')
    return f"L<{TOKENS[word[:-5]]}>" if word.endswith('_list') else TOKENS.get(word)


class Book:
    def __init__(self, raw):
        from miliastra.play import client_nodes, common, server_nodes  # noqa: F401  they fill the table of nodes
        from miliastra.play.machine import read_plans

        self.raw, self.contents, self.records = raw, model(raw), Level(raw)
        self.words = Words(self.contents)
        self.names, self.records.ctx = self.records.ctx, RAW
        self.numbers = {}                     # (kind, number) -> the key of the record
        for (kind, key), number in self.records.records.items():
            self.numbers.setdefault((kind, number), key)
        self.settings = self.records.read('settings', '') or {}
        self.configs, self.template_parts, self.placed_parts = {}, {}, {}
        self._points()
        self._templates()
        self._declared()
        self.plans, self.composites, self.unread = read_plans(self.contents, self.words)

    def config(self, kind, ident):
        """The settings of a record of the level: a status, a skill, an item ..."""
        key = kind, ident
        if key not in self.configs:
            name = self.numbers.get(key)
            self.configs[key] = self.records.read(kind, name) if name is not None else None
        return self.configs[key]

    def label(self, kinds, ident):
        found = self.names.name(kinds if isinstance(kinds, tuple) else (kinds,), ident) if ident else ident
        return str(found)

    def _points(self):
        self.points = {}
        for page in vals(self.records.root, 11):
            for row in vals(fields(get(page, 5, default=b'')), 1):
                self.points[get(row, 1, 0)] = {'name': get(row, 501, default=b'').decode('utf-8', 'replace'), 'pos': vector(get(row, 2, default=b'')), 'rot': vector(get(row, 3, default=b'')),
                                               'tags': numbers(get(row, 4, default=b''))}
        self.groups = {}                      # 实体布设组
        for page in vals(self.records.root, 33):
            for row in vals(fields(page), 1):
                self.groups[get(row, 1, 0)] = {'name': get(row, 2, default=b'').decode('utf-8', 'replace'), 'holds': numbers(get(row, 4, default=b'')), 'active': bool(get(row, 8, 0))}

    def members(self, group):
        """What a 元件组 is made of: (its own element, the element it is a copy of, place, rotation)."""
        record = self.templates.get(group)
        if record is None:
            return None
        found = []
        for part in vals(fields(record), 6):
            if get(part, 1, 0) == 61:
                for row in vals(fields(get(part, 65, default=b'')), 1):
                    own, base = get(row, 1, 0), get(row, 5, 0)
                    found.append((own if own in self.templates else base, base or own, vector(get(row, 2, default=b'')), vector(get(row, 3, default=b''))))
        return found or None

    def _templates(self):
        self.templates, self.template_names, self.models = {}, {}, {}
        for ident, record in self.records.tables['template']:
            self.templates[ident], self.models[ident] = record, get(record, 2, 0)
        self.placed = {}
        for (kind, ident), row in spatial_objects(self.records.header, self.records.root, [], creatures=True).items():
            if kind == 'template':
                self.template_names[ident] = row['name']
            elif kind == 'entity' and ident != LEVEL_ENTITY:
                self.placed[ident] = row['template']['id'], row['transform'], row['name']

    def parts_of(self, template):
        if template not in self.template_parts:
            record = self.templates.get(template)
            self.template_parts[template] = UNIT.read(record, RAW) if record is not None else {}
        return self.template_parts[template]

    def placed_as(self, guid):
        """The parts of an object that was placed in the editor."""
        if guid not in self.placed_parts:
            self.placed_parts[guid] = PLACED.read(self.records.tables['entity'].get(guid) or b'', RAW)
        return self.placed_parts[guid]

    def _declared(self):
        self.declared = {}
        for row in self.contents['custom_variables']['records']:
            self.declared.setdefault((row['section'], row['entity_id']), []).append((row['name'], token_of(row['type_id']), row['value']))

    def seats(self):
        """The numbers of the players the level needs at least."""
        return sorted({number for row in self.settings.get('groups', ()) for number in list(row.get('players', ()))[:row.get('least_players', 1)]}) or [1]

    def saved(self, unit):
        """局内存档: every player starts with the usual values of its structures."""
        for page in vals(self.records.root, 31):
            for template in vals(fields(page), 1)[:1]:
                for row in vals(fields(get(template, 2, default=b'')), 2):
                    kind = get(row, 2, default=b'')
                    ident = get(kind, 2, 0) or get(get(kind, 2, default=b''), 2, 0)      # the plugin writes the number, the editor a message
                    name = get(row, 4, default=b'').decode('utf-8')
                    unit.tokens[name], unit.vars[name] = 'L<Struct>', [self.usual_struct(ident) for _ in range(get(row, 3, 0) or 1)]

    def usual_struct(self, ident):
        body = next((body for raw in self.contents['structs'] for body in (get(raw, 1, default=b''),) if get(body, 1, 0) == ident), b'')
        return {get(row, 501, default=get(row, 5, default=b'')).decode('utf-8'): held(get(row, 3, default=b'')) for row in vals(fields(body), 3)}

    def scripts(self):
        """The scripts of the level: what the editor bound where, and (path, source) by number."""
        if not hasattr(self, 'bindings'):
            from joint_simulator import script_from_gil
            from level_authoring import inspect_bindings

            self.bindings = inspect_bindings(self.raw)
            self.sources = {row['id']: (row['name'], script_from_gil(self.raw, row['name'], bindings=self.bindings)[0]) for row in self.bindings['scripts']}
        return self.bindings, self.sources
