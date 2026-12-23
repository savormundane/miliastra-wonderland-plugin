"""Rules of the whole level: clock, aggro, how the round is settled, and the teams players start in."""
from level_authoring import integer, msg, set_section, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.components import Problem, keys, listed, one_of, real, whole, words
from miliastra.native.core import get
from miliastra.native.scene_edits import patch_fields

# Players, objects and creatures of a new level start in these three factions; the first team keeps the players'.
PLAYER_FACTION, NEXT_FACTION = 1, 4
SLOTS = 16


def set_level_settings(data, op):
    """关卡设置: 基础 and 结算."""
    keys(op, ('op', 'start_hour', 'minutes_per_second', 'aggro', 'settle_by', 'ranking'), (), 'set_level_settings')
    _, root = container(data)
    level = unique(root, 11, default=b'')
    basics, settle = get(level, 1), get(level, 8, default=b'')
    if basics is None:
        raise Problem('关卡里没有基础设置')
    changes, ending = {}, {}
    if 'start_hour' in op:
        changes[17] = (0, whole(op['start_hour'], 'start_hour', 0, 23) or None)
    if 'minutes_per_second' in op:
        changes[18] = (5, real(op['minutes_per_second'], 'minutes_per_second', 0, 60) or None)
    if 'aggro' in op:
        changes[13] = (0, one_of(op['aggro'], {'default': None, 'custom': 1}, 'aggro'))
    if 'settle_by' in op:
        ending.update({1: (0, 1), 2: (0, one_of(op['settle_by'], {'player': None, 'team': 1}, 'settle_by'))})
    if 'ranking' in op:
        order = one_of(op['ranking'], {'none': None, 'high_first': 1, 'low_first': 0}, 'ranking')
        ending.update({1: (0, 1), 3: (0, None if order is None else 1), 4: (0, order if order is None else order or None)})
    if not changes and not ending:
        raise Problem('set_level_settings 至少要写一项')
    ordered = lambda raw, updates: b''.join(row[3] for row in sorted(fields(patch_fields(raw, updates)), key=lambda row: row[0]))
    updates = {}
    if changes:
        updates[1] = (2, ordered(basics, changes))
    if ending:
        updates[8] = (2, ordered(settle, ending))
    return set_section(data, 11, patch_fields(level, updates)), {key: op[key] for key in op if key != 'op'}


def set_native_teams(data, op):
    """Split the player slots into teams. Each team is a faction hostile to every other faction."""
    keys(op, ('op', 'teams'), ('teams',), 'set_native_teams')
    rows = listed(op['teams'], 'teams', 16)
    _, root = container(data)
    level = unique(root, 11, default=b'')
    held = get(level, 2, default=b'')
    records = {get(raw, 2, 0): raw for raw in vals(fields(held), 1)}
    if set(records) != {1, 2, 3} or 0 not in get(records[PLAYER_FACTION], 11, default=b''):
        raise Problem('队伍要写在还没有改过阵营的关卡里')
    taken, teams = set(), []
    for n, row in enumerate(rows, 1):
        where = f'teams[{n}]'
        keys(row, ('name', 'players'), ('name', 'players'), where)
        slots = [whole(slot, where + '.players', 1, SLOTS) for slot in listed(row['players'], where + '.players', SLOTS)]
        if taken & set(slots) or len(set(slots)) != len(slots):
            raise Problem(f'{where}：同一个玩家编号只能在一队')
        taken |= set(slots)
        teams.append({'name': words(row['name'], where + '.name', 20), 'players': slots,
                      'faction_id': PLAYER_FACTION if n == 1 else NEXT_FACTION + n - 2})
    if len({team['name'] for team in teams}) != len(teams):
        raise Problem('队伍名不能重复')
    everyone = sorted({1, 2, 3} | {team['faction_id'] for team in teams})
    by_id = {team['faction_id']: team for team in teams}
    listing = b''
    for ident in everyone:
        team, foes = by_id.get(ident), msg(13, b''.join(vi(other) for other in everyone if other != ident))
        if team is None:
            raw = records[ident]
            listing += msg(1, b''.join(row[3] for row in fields(raw) if row[0] not in (12, 13)) + foes)
            continue
        default = msg(11, get(records[ident], 11)) if ident in records else b''
        listing += msg(1, text(1, team['name']) + integer(2, ident) + text(3, f'UI_MarkPlayer_Faction_{(ident - 1) % 15}')
                       + msg(4, b''.join(map(vi, team['players']))) + default + foes)
    return set_section(data, 11, patch_fields(level, {2: (2, listing)})), {'teams': teams}


LEVEL_EDITS = {f.__name__: f for f in (set_level_settings, set_native_teams)}
