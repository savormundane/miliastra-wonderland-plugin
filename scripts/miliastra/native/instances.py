"""Keep placed units in step with their template.

The editor stores every placed unit (players and characters included) as a full copy of its template's
blocks. So a component, variable or graph added to a template has to reach the units already placed. A
block the unit has a version of its own of stays as it is, apart from variables and graphs new to it.
"""
from level_authoring import msg, set_section
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get

CARRIERS = {6: 5, 7: 6, 8: 7}        # template field -> the same blocks on a placed unit
OWN = {(6, 1), (7, 1)}               # name and transform belong to the unit
LISTS = {(8, 1): (11, 2), (8, 3): (13, 1)}   # variables by name, graphs by reference: payload field, identity field


def _blocks(record, carriers):
    return {(n, get(v, 1, 0)): v for n, w, v, _ in fields(record) if w == 2 and n in carriers}


def _extended(own, old, new, payload, identity):
    """The unit's own list with the entries the template gained, and those changed that the unit had as they were."""
    rows = lambda block: vals(fields(get(block or b'', payload, default=b'')), 1)
    known = {get(row, identity) for row in (*rows(old), *rows(own))}
    added = b''.join(msg(1, row) for row in rows(new) if get(row, identity) not in known)
    now = {get(row, identity): row for row in rows(new)}
    altered = {row: now[get(row, identity)] for row in rows(old) if get(row, identity) in now and now[get(row, identity)] != row}
    held = get(own, payload)
    if held is not None and altered:
        held = b''.join(msg(1, altered[v]) if n == 1 and v in altered else raw for n, _, v, raw in fields(held))
        own = b''.join(msg(payload, held) if n == payload else raw for n, _, _, raw in fields(own))
    if not added:
        return own
    if held is None:
        return own + msg(payload, added)
    return b''.join(msg(payload, held + added) if n == payload else raw for n, _, _, raw in fields(own))


def _follow(unit, old, new):
    """The placed unit after its template went from OLD to NEW (blocks by carrier and kind)."""
    own = _blocks(unit, CARRIERS.values())
    for (carrier, kind), block in new.items():
        before = old.get((carrier, kind))
        if block == before or (carrier, kind) in OWN:
            continue
        field = CARRIERS[carrier]
        mine = own.get((field, kind))
        if mine == before or mine == block:
            fresh = block
        elif (carrier, kind) in LISTS and mine is not None:
            fresh = _extended(mine, before, block, *LISTS[carrier, kind])
        else:
            continue
        if mine is None:
            rows = fields(unit)
            at = next((n for n, row in enumerate(rows) if row[0] > field), len(rows))
            unit = b''.join(row[3] for row in rows[:at]) + msg(field, fresh) + b''.join(row[3] for row in rows[at:])
        elif fresh != mine:
            unit = b''.join(msg(field, fresh) if n == field and v == mine else raw for n, _, v, raw in fields(unit))
    return unit


def follow_templates(before, after):
    """AFTER with every placed unit brought in step with the templates changed since BEFORE."""
    old, new = (unique(container(data)[1], 4, default=b'') for data in (before, after))
    if old == new:
        return after
    earlier = {get(row, 1, 0): row for row in vals(fields(old), 1)}
    changed = {get(row, 1, 0): (_blocks(earlier[get(row, 1, 0)], CARRIERS), _blocks(row, CARRIERS))
               for row in vals(fields(new), 1) if get(row, 1, 0) in earlier and earlier[get(row, 1, 0)] != row}
    section = unique(container(after)[1], 5, default=b'')
    out = b''
    for number, wire, unit, raw in fields(section):
        locator = get(unit, 2, default=b'') if number == 1 and wire == 2 else b''
        source = changed.get(get(locator, 1, 0)) if locator and not get(locator, 2, 0, 0) else None
        out += msg(1, _follow(unit, *source)) if source else raw
    return set_section(after, 5, out) if out != section else after


def variable_effects(before, after, operations):
    """Compare final values, including independently edited copies that did not follow."""
    from miliastra.native.variables import read, scalar_default, scalar_payload

    targets = {(row['entity_id'], row['name']) for row in operations
               if row['op'] == 'set_custom_variable_default' and row['section'] == 4}
    if not targets:
        return []

    def values(root):
        owners = {}
        for row in vals(fields(unique(root, 5, default=b'')), 1):
            locator = get(row, 2, default=b'')
            if locator and not get(locator, 2, 0, 0):
                owners[get(row, 1, 0)] = get(locator, 1, 0)
        result = {}
        for record in read(root)['records']:
            entity, name = record['entity_id'], record['name']
            template = owners.get(entity)
            if record['section'] == 5 and (template, name) in targets:
                try:
                    result[template, name, entity] = scalar_default(scalar_payload(record), record['type_id'])
                except ValueError:
                    continue
        return result

    old, new = values(before), values(after)
    return [{'template_id': t, 'name': name, 'entity_id': e, 'before': old[t, name, e],
             'after': new[t, name, e], 'changed': old[t, name, e] != new[t, name, e]}
            for t, name, e in sorted(old.keys() & new.keys())]
