"""What a level keeps about players outside the round (外围系统): leaderboards, achievements and ranked points."""
from level_authoring import integer, msg, set_section, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.components import Problem, flag, keys, listed, on, one_of, whole, words
from miliastra.native.core import get
from miliastra.native.scene_edits import patch_fields

RANKED, ACHIEVEMENTS, BOARDS = 2, 3, 4                 # the three pages of section 25
ENABLED, ROOMS = {RANKED: 1, ACHIEVEMENTS: 5, BOARDS: 1}, {RANKED: 3, ACHIEVEMENTS: 6, BOARDS: 2}
SHOWS = {'number': 0, 'time': 1, 'percent': 2}
EXAMPLES = ('默认', '配置', 'Default')              # how the editor names the entry a new level comes with
RARITY = {'gold': 0, 'silver': 1, 'bronze': 2}
ULTIMATE = 1                                           # the first achievement number belongs to the ultimate one


def signed(number, value):
    return integer(number, value & 0xffffffffffffffff) if value else b''


def names_of(rows, page):
    return [get(row, {RANKED: 502, BOARDS: 4, ACHIEVEMENTS: 2}[page], default=b'').decode('utf-8') for row in rows]


def put_row(data, op, page, listing, identity, first, record):
    """Write one entry of a page. The untouched example of a page nobody uses yet makes way for the first real one."""
    _, root = container(data)
    section = unique(root, 25, default=b'')
    body = get(section, page, default=b'')
    rows = [row for number, wire, row, _ in fields(body) if number == listing and wire == 2]
    used = bool(get(body, ENABLED[page], 0))
    if not used and 'replaces' not in op and len(rows) == 1 and (names_of(rows, page)[0] or '默认').startswith(EXAMPLES):
        rows = []
    held = [get(row, identity, 0, 0) for row in rows]
    if 'replaces' in op and op['replaces'] not in held:
        raise Problem(f"关卡里没有编号 {op['replaces']} 的这一项")
    ident = op['replaces'] if 'replaces' in op else max([first - 1, *held]) + 1
    if op['name'] in [name for name, n in zip(names_of(rows, page), held) if n != ident]:
        raise Problem(f"已经有叫 {op['name']} 的这一项")
    fresh = record(ident)
    rows = [fresh if n == ident else row for row, n in zip(rows, held)] + ([] if ident in held else [fresh])
    if page == RANKED:
        # Every player counts in one group: a slot moves to the group written last.
        mine = set(get(fresh, 501, default=b''))
        rows = [row if row == fresh else patch_fields(row, {501: (2, bytes(s for s in get(row, 501, default=b'') if s not in mine))}) for row in rows]
    body = patch_fields(body, {ENABLED[page]: (0, 1), ROOMS[page]: (0, 1 if flag(op.get('in_rooms', True), 'in_rooms') else None)})
    others = [row for row in fields(body) if row[0] != listing]
    at = next((n for n, row in enumerate(sorted(others, key=lambda row: row[0])) if row[0] > listing), len(others))
    others.sort(key=lambda row: row[0])
    body = b''.join(row[3] for row in others[:at]) + b''.join(msg(listing, row) for row in rows) + b''.join(row[3] for row in others[at:])
    if page in (RANKED, BOARDS) and get(get(section, RANKED + BOARDS - page, default=b''), ENABLED[page], 0):
        raise Problem('排行榜和竞技段位在一个关卡里只能用一种')
    return set_section(data, 25, patch_fields(section, {page: (2, body)})), ident


def native_leaderboard(data, op):
    keys(op, ('op', 'key', 'replaces', 'name', 'shows', 'first', 'priority', 'resets', 'in_rooms'), ('name',), 'native_leaderboard')
    name = words(op['name'], '排行榜 name', 20)
    shows = one_of(op.get('shows', 'number'), SHOWS, f'排行榜 {name} 的 shows')
    high = one_of(op.get('first', 'low' if op.get('shows') == 'time' else 'high'), {'high': True, 'low': False}, f'排行榜 {name} 的 first')
    priority = whole(op.get('priority', 0), f'排行榜 {name} 的 priority', 0, 999)
    data, ident = put_row(data, op, BOARDS, 3, 1, 1, lambda n: (
        integer(1, n) + (integer(2, priority) if priority else b'') + on(3, flag(op.get('resets', False), f'排行榜 {name} 的 resets'))
        + text(4, name) + (integer(5, shows) if shows else b'') + on(6, high)))
    return data, {'leaderboard_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


def native_achievement(data, op):
    keys(op, ('op', 'key', 'replaces', 'name', 'goal', 'description', 'rarity', 'in_rooms'), ('name',), 'native_achievement')
    name = words(op['name'], '成就 name', 20)
    goal = whole(op.get('goal', 1), f'成就 {name} 的 goal', 1)
    rarity = one_of(op.get('rarity', 'bronze'), RARITY, f'成就 {name} 的 rarity')
    about = text(4, words(op['description'], f'成就 {name} 的 description', 60)) if 'description' in op else b''
    data, ident = put_row(data, op, ACHIEVEMENTS, 4, 1, ULTIMATE + 1, lambda n: (
        integer(1, n) + text(2, name) + about + integer(6, goal) + (integer(7, rarity) if rarity else b'')))
    return data, {'achievement_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


def native_score_group(data, op):
    """竞技段位的计分组: what a win, a loss, a draw and an escape are worth to the players in it."""
    keys(op, ('op', 'key', 'replaces', 'name', 'win', 'lose', 'draw', 'escape', 'players', 'in_rooms'), ('name', 'win', 'lose'), 'native_score_group')
    name = words(op['name'], '计分组 name', 20)
    points = {k: whole(op.get(k, 0), f'计分组 {name} 的 {k}', -10000, 10000) for k in ('win', 'lose', 'draw', 'escape')}
    held = b''.join(get(row, 501, default=b'') for row in vals(fields(get(unique(container(data)[1], 25, default=b''), RANKED, default=b'')), 501))
    slots = sorted({whole(slot, f'计分组 {name} 的 players', 1, 16) for slot in listed(op.get('players', sorted(set(held)) or list(range(1, 17))), f'计分组 {name} 的 players', 16)})
    data, ident = put_row(data, op, RANKED, 501, 1, 1, lambda n: (
        integer(1, n) + signed(2, points['win']) + signed(3, points['lose']) + signed(4, points['draw']) + signed(5, points['escape'])
        + msg(501, b''.join(map(vi, slots))) + text(502, name)))
    return data, {'score_group_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


STANDING_EDITS = {f.__name__: f for f in (native_leaderboard, native_achievement, native_score_group)}
