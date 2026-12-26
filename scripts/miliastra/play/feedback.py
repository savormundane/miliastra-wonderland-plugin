"""Play a walk recorded on the browser page again on the same level. A recorded outcome is compared, never applied."""
from authoring_io import write_json
from miliastra.play.book import Book
from miliastra.play.live import LONGEST, Session
from miliastra.play.routes import same


def _validate(trace, seats):
    if (not isinstance(trace, dict) or set(trace) != {'mode', 'players', 'ticks', 'actions', 'observed'}
            or trace['mode'] != 'walk'):
        raise ValueError('需要本版试玩页保存的操作记录')
    n, ticks, actions = trace['players'], trace['ticks'], trace['actions']
    if (type(n) is not int or n not in seats or type(ticks) is not int or not 0 <= ticks <= LONGEST
            or not isinstance(actions, list) or len(actions) > 2 * LONGEST):
        raise ValueError('反馈人数或记录时长与关卡不符')
    elapsed = 0
    for row in actions:
        if isinstance(row, list) and len(row) == 3 and row[0] == 'press':
            if type(row[1]) is not int or not 1 <= row[1] <= n or not isinstance(row[2], str) or not 0 < len(row[2]) <= 80:
                raise ValueError('无效的按键记录')
            continue
        if (not isinstance(row, list) or len(row) != 1 + 2 * n or any(type(v) is not int for v in row)
                or not 1 <= row[0] <= ticks or any(abs(v) > 1000 for v in row[1:])
                or any(x * x + z * z > 1001415 for x, z in zip(row[1::2], row[2::2]))):
            raise ValueError('无效的步行方向或持续时间')
        elapsed += row[0]
    if elapsed != ticks:
        raise ValueError('操作与记录时长不符')
    observed = trace['observed']
    if not isinstance(observed, list) or len(observed) != n:
        raise ValueError('记录中的玩家人数不符')
    for item in observed:
        if (not isinstance(item, dict) or set(item) != {'text', 'position_m', 'result'}
                or item['result'] not in ('win', 'lose', 'unspecified', 'playing')
                or not isinstance(item['text'], dict) or len(item['text']) > 128
                or any(not isinstance(v, str) or len(v) > 8192 for v in item['text'].values())
                or not isinstance(item['position_m'], list) or len(item['position_m']) != 3
                or any(type(v) not in (float, int) or not -1e6 <= v <= 1e6 for v in item['position_m'])):
            raise ValueError('无效的记录终点')


def replay(raw, trace, stage):
    """Press the same keys on the same level tick by tick, and say where it came out the same."""
    session = Session(Book(raw), '', {})
    _validate(trace, session.scene['seats'])
    session.fresh(trace['players'], False)
    game = session.game
    stops, last, played = [], {}, []
    try:
        for row in trace['actions']:
            if game.world.ended is not None:
                break
            if row[0] == 'press':
                session.press(game.world.players[row[1] - 1], row[2])
                played.append(row)
                continue
            count, *directions = row
            done = 0
            for _ in range(count):
                if game.world.ended is not None:
                    break
                ways = [directions[i:i + 2] for i in range(0, len(directions), 2)]
                for number, reason in enumerate(session.advance(ways), 1):
                    if reason not in ('obstacle', 'gap', 'step'):      # only what stood in the way
                        last.pop(number, None)
                        continue
                    where = session.stops[number - 1]
                    stop, by = last.get(number), where.get('blocked_by')
                    if stop and (stop['reason'], stop['blocked_by'], stop['until']) == (reason, by, session.tick - 1):
                        stop.update(until=session.tick, attempts=stop['attempts'] + 1)
                        continue
                    last[number] = {'player': number, 'tick': session.tick, 'until': session.tick, 'attempts': 1,
                                    'reason': reason, 'blocked_at_m': where.get('blocked_at_m'), 'blocked_by': by}
                    stops.append(last[number])
                done += 1
            played.append([done, *directions])
        actual = session.observed()
        differences = [{'player': i, 'field': key} for i, (a, b) in enumerate(zip(actual, trace['observed']), 1)
                       for key in a if not same(a[key], b[key])]
        if session.tick != trace['ticks']:
            differences.append({'field': 'ticks'})
        crossings = [e for e in game.events if e['kind'] in ('enter', 'exit')]
        write_json(stage / 'walk.json', {'players': trace['players'], 'ticks': session.tick, 'actions': played,
                                          'events': game.events, 'interruptions': stops, 'observed': actual})
        at = round(game.world.now, 3)
    finally:
        game.close()
    return {'replay': 'different_walk' if differences else 'matched_walk',
            'at': at, 'ticks': session.tick, 'players': len(actual),
            'reported': trace['observed'], 'observed': actual, 'differences': differences,
            'interruptions': stops[-12:], 'interruption_count': len(stops),
            'route': crossings[-24:], 'crossings': len(crossings), 'replay_file': 'walk.json'}
