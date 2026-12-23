"""Put a new node graph into a level from Graph Code, for every kind of graph the editor has.

A new graph is an empty record in the level's graph section and its library, filled the way an
edited graph is written.
"""
from level_authoring import integer, msg, set_section, text
from level_inventory import container, fields, unique
from miliastra.native.components import Problem, one_of, words as short_text
from miliastra.native.core import get, model, put
from miliastra.native.graph_edit import edit
from miliastra.native.graph_file import heading_of
from miliastra.native.graph_words import Words
from miliastra.native.scene_edits import append_library_entries

# graph_category in the first lines of the file -> stored kind, library tab, library code, is it a client graph
CATEGORIES = {
    'server': (20000, 4, 800, False), 'status': (20003, 15, 2300, False), 'item': (20005, 20, 4300, False),
    'filter': (20001, 13, 2100, True), 'integer_filter': (20006, 57, 6300, True), 'skill': (20002, 14, 2200, True),
    'creation_decision': (20007, 58, 6600, True), 'creation_skill': (20008, 59, 6700, True),
    'creation_status': (20009, 60, 6800, True),
}
CLIENT, SERVER, STEP = 0x40800000, 0x40000000, 0x400000


# What the editor calls the client graphs, which the heading may use too.
EDITOR_NAMES = {'技能节点图': 'skill', '布尔过滤器节点图': 'filter', '整数过滤器节点图': 'integer_filter', '造物状态决策节点图': 'creation_decision',
                '造物技能节点图': 'creation_skill', '造物状态节点图': 'creation_status', '状态节点图': 'status', '道具节点图': 'item'}


def category_of(head, given=None):
    """The kind of a new graph, from its first lines or from the job that lists it. A client graph is a skill unless it says otherwise."""
    side = head.get('graph_type')
    kind = given or head.get('graph_category') or ('skill' if side == 'client' else 'server')
    kind = EDITOR_NAMES.get(kind, kind)
    if side not in ('server', 'client') or (side == 'client') != one_of(kind, CATEGORIES, 'graph_category')[3]:
        raise Problem('节点图开头要写 graph_type（server 或 client）；客户端图可再写 graph_category：'
                      + '、'.join(name for name, row in CATEGORIES.items() if row[3]))
    return kind


def category_id(raw):
    return get(get(raw, 1, default=b''), 2, 0)


def add_graph(data, code, replaces=None, names=None, category=None, number=None):
    """The level with one more graph, or with the graph REPLACES written anew: (level, report). The code's first lines give its name and kind."""
    head = heading_of(code)
    kind = category_of(head, category)
    stored, tab, library_code, client = CATEGORIES[kind]
    name = short_text(head.get('graph_name', ''), '节点图开头的 graph_name', 60)
    contents = model(data)
    used = {graph['id'] for graph in (*contents['graphs'], *contents['composite_graphs'])}
    if any(graph['name'] == name and graph['id'] != replaces for graph in contents['graphs']):
        raise Problem(f'关卡里已经有叫 {name} 的节点图')
    anchor = CLIENT if client else SERVER
    if number is not None and (type(number) is not int or not 2 ** 30 <= number < 2 ** 31 or number in used):
        raise Problem(f'节点图 {name} 指定的编号 {number} 不能用')
    ident = replaces or number or max((i for i in used if anchor < i < anchor + STEP), default=anchor) + 1
    if replaces and next((graph['raw'] for graph in contents['graphs'] if graph['id'] == replaces and category_id(graph['raw']) == stored), None) is None:
        raise Problem(f'关卡里没有要改的节点图 {name}，或者它的种类不同')
    locator = integer(1, 10000) + integer(2, stored) + integer(3, 21001) + integer(5, ident)
    record = msg(1, locator) + text(2, name) + (integer(100, 1) if client else b'')
    record = {'kind': 'ordinary', 'id': ident, 'name': name, 'raw': record, 'nodes': {}}
    raw, report = edit(record, code, Words(contents, names), new=True)
    _, root = container(data)
    rows = fields(unique(root, 10, default=b''))
    if replaces:
        parts = [msg(1, put(row[2], 1, raw)) if row[0] == 1 and get(get(get(row[2], 1, default=b''), 1, default=b''), 5, 0) == ident else row[3] for row in rows]
        return set_section(data, 10, b''.join(parts)), {'graph_id': ident, 'name': name, 'category': kind, 'nodes': report['added'], 'client': client}
    at = next((n for n, row in enumerate(rows) if row[0] > 1), len(rows))
    parts = [row[3] for row in rows]
    data = set_section(data, 10, b''.join([*parts[:at], msg(1, msg(1, raw)), *parts[at:]]))
    data = set_section(data, 6, append_library_entries(unique(root, 6, default=b''), tab, library_code, [ident], create=True))
    return data, {'graph_id': ident, 'name': name, 'category': kind, 'nodes': report['added'], 'client': client}


__all__ = ['add_graph', 'CATEGORIES']
