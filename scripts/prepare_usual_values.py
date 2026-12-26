"""Rebuild scripts/native-usual-values.json from levels the editor saved (maintainers only).

    python3 scripts/prepare_usual_values.py LEVEL.gil [LEVEL.gil ...]

The table says what a record holds beside its settings: labels and numbers of the editor's own lists (LABELS), and values
that are the same in most records that have the place. What is neither said by a setting nor in this table counts as unread
when a level is read back. Run it on many levels at once, such as the official templates, after a view has changed.
"""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path

from authoring_io import PLUGIN
from game_existing import opened
from game_read import contents
from miliastra.native import readback
from miliastra.native.readback import SETTINGS, edit, fields, leaves, walk

OUTPUT = PLUGIN / 'scripts/native-usual-values.json'
# Places that hold a number, a name or a kind the editor repeats for itself.
LABELS = {
    'every': '1 2 4.1 4.11.1',
    'element': '5.1 6.1 6.11 6.12.7 6.22 6.23.1.3 6.32.2 6.32.3 6.43.1.1 6.44.1.1 6.48.3 6.50 6.57.1.2.4 6.57.1.2.5 6.60 6.65 6.66 6.92 6.93 7.1 7.11 7.12 7.12.2 '
        '7.13.1.1.3 7.17.501 7.21 7.22.501 7.27 7.32 8.1 8.13.501 8.15.1.4.502 8.15.1.4.503 8.15.1.502 8.16.1.8 8.16.1.10 8.16.1.501 8.16.1.502 8.16.1.503 '
        '8.16.1.505 8.16.1.507 8.16.1.508 8.18.1.4.502 8.18.1.4.503 8.18.1.502 8.18.501 8.21.1.502 8.21.501 8.22.1.1.4 8.22.1.502 8.22.1.503 8.27.1.502 '
        '8.27.1.503 8.27.2.503 8.27.2.504 8.28.3 8.28.5 8.28.9.501 8.28.9.502 8.28.9.508 8.28.10.501 8.28.10.502 8.28.10.508 8.29.1.3.502 8.29.1.3.503 '
        '8.29.1.502 8.29.501 8.32.501.501 8.32.501.504 8.32.501.505 8.34.1.502 8.34.1.503 8.36.501.601 8.36.501.602 8.37 8.38.1 8.38.1.1 8.38.1.4 8.38.501.504 '
        '8.38.501.512 8.38.501.515 8.38.501.601 8.38.501.602 8.38.501.603 8.38.501.604 8.39.1 8.39.501.504 8.39.501.601 8.39.501.602 8.39.501.603 8.40.1.501 '
        '8.40.1.502 8.43.1 8.44 8.45.1 8.49.1.501 8.49.1.502 8.51 8.52.1.502.501.502 8.52.1.502.501.503 8.53 9',
    'control': '501 502 503 504 505.11.501 505.12 505.13 505.14 505.501 505.502 505.503.13.12.502 505.503.13.12.503 505.503.13.12.504 505.503.13.501 '
        '505.503.16.509.501 505.503.19.506 505.503.19.507 505.503.19.512 505.503.20.504.501 505.503.20.505.501 505.503.20.506.501 505.503.20.509 505.503.20.510 '
        '505.503.20.518 505.503.22.510.502.501 505.503.22.511.502.501 505.503.28.507.501 505.503.28.511.501 505.503.28.514.501 505.503.28.516.501 '
        '505.503.31.3.501 505.503.43.503 505.503.501 505.503.502 505.503.504',
    'skill': '4.30.1.5.2 4.45.1.2 4.45.1.4.3 4.45.1.4.4 4.45.1.5.3 4.45.1.5.4 4.45.1.6.5 4.45.1.6.7 4.45.1.6.8 4.45.1.7.5 4.45.1.7.6 4.45.1.7.7 4.45.1.7.8 '
        '4.45.1.8.4 4.45.1.8.5 4.45.1.8.6 4.45.1.9 4.45.1.10 4.45.1.11.4 4.45.1.12 4.45.1.13.1 4.45.1.16 4.45.2 4.45.3 4.45.4.2 4.45.4.4.2 4.45.4.4.3 '
        '4.45.4.4.4 4.45.4.5.3 4.45.4.5.4 4.45.4.6.5 4.45.4.6.7 4.45.4.6.8 4.45.4.7.5 4.45.4.7.6 4.45.4.7.7 4.45.4.7.8 4.45.4.8.4 4.45.4.8.5 4.45.4.8.6 '
        '4.45.4.9 4.45.4.10 4.45.4.12 4.45.4.13.1 4.45.4.16',
    'settings': '2.1.3 3.2.1 3.2.501 4.1.1 5.1.1 6.1.1',
    'timer': '1 501',
    'level': '5.1 6.1 6.11 7.1',
    'item': '4.49.1.5',        # the mark of what can be worn; its type and affixes are settings
    'path': '4.64.1.1 4.64.1.3.1 4.64.1.3.501',
    'leaderboard': '4',
    'score_group': '502',
    'equipment_type': '4.52.1.1',
    'shield': '4.61.1.501',
    'achievement': '2',
    'camera': '2.1',
    'environment': '4.75.1.1.1',
}


def messages(record, place=''):
    """The place of every message in a record, to know how often a field could have been there."""
    yield place
    for number, wire, value, _ in fields(record):
        if wire != 2 or not value:
            continue
        at = f'{place}.{number}' if place else str(number)
        try:
            word = value.decode('utf-8')
            if len(word) > 2 and word.isprintable():
                continue
        except UnicodeDecodeError:
            pass
        try:
            inner = list(messages(value, at))
        except (ValueError, IndexError):
            continue
        yield from inner


def level(raw):
    found = contents(raw)
    ids = {f"{kind}:{row['key']}": row['id'] for kind, rows in (('template', found['elements']), ('entity', found['objects'])) for row in rows}
    return opened(raw, ids)


def counted(paths):
    seen, held = defaultdict(lambda: defaultdict(Counter)), defaultdict(Counter)
    for path in paths:
        records = level(Path(path).read_bytes())
        for kind, key in [*records.records, ('settings', '')]:
            if kind == 'object':
                continue
            if kind == 'settings':
                record = SETTINGS.strip(records.settings)
            else:
                view, place, table = records.view(kind, key)
                record = records.tables[table].get(records.records[kind, key])
                if not place or walk(record, place) is not None:
                    record = edit(record, place, view.strip)
            kind = readback.table_of(kind, key)
            for at, value in leaves(record):
                seen[kind][at][value] += 1
            held[kind].update(messages(record))
    return seen, held


def table(paths):
    seen, held = counted(paths)
    out = {'every': {at: '*' for at in LABELS['every'].split()}}
    for kind, places in seen.items():
        labels = LABELS.get({'creature_skill': 'skill'}.get(kind, kind), '').split()
        rows = dict.fromkeys(labels, '*')
        inside = lambda at: any('.'.join(at.split('.')[:n]) in (*labels, *out['every']) for n in range(1, at.count('.') + 2))
        for at, values in places.items():
            total = sum(values.values())
            usual = [value for value, n in values.most_common(2) if n >= .8 * total or n >= .3 * total and len(values) <= 2 and total >= 10]
            if usual and not inside(at) and total >= .6 * held[kind][at.rpartition('.')[0]]:
                rows[at] = usual
        out[kind] = dict(sorted(rows.items()))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('levels', nargs='+')
    rows = table(parser.parse_args().levels)
    OUTPUT.write_text(json.dumps(rows, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8', newline='\n')
    readback.usual_values.cache_clear()
    print(f"{OUTPUT.name}: {sum(map(len, rows.values()))} places of {len(rows) - 1} kinds")


if __name__ == '__main__':
    main()
