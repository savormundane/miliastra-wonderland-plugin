"""Re-drive bounded movements on the archived GIL. Never apply a recorded outcome."""
from authoring_io import write_json
from game_trials import same
from miliastra.native.footing import SPEED
from miliastra.native.route import Trial

DT = .05


def _validate(trace, seats):
    if (not isinstance(trace, dict) or set(trace) != {'mode', 'players', 'ticks', 'actions', 'observed'}
            or trace['mode'] != 'walk'):
        raise ValueError('需要本版的步行反馈')
    n, ticks, actions = trace['players'], trace['ticks'], trace['actions']
    if (type(n) is not int or n not in (1, 2) or n not in seats
            or type(ticks) is not int or not 0 <= ticks <= 2400
            or not isinstance(actions, list) or len(actions) > ticks):
        raise ValueError('反馈人数或记录时长与关卡不符')
    elapsed = 0
    for row in actions:
        if (not isinstance(row, list) or len(row) != 1 + 2*n or any(type(v) is not int for v in row)
                or not 1 <= row[0] <= ticks or any(abs(v) > 1000 for v in row[1:])
                or any(x*x + z*z > 1001415 for x, z in zip(row[1::2], row[2::2]))):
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


def interruptions(events, players):
    """One signal per continuous obstruction, even while both players hold their keys."""
    active, runs = {}, []
    for e in events:
        if e['kind'] != 'walk':
            continue
        who = e['player']
        if 'blocked_at_m' not in e:
            active.pop(who, None)
            continue
        last = active.get(who)
        if (last and e['at'] - last['until'] <= DT + 1e-6 and last['reason'] == e['reason']
                and last['blocked_by'] == e['blocked_by']):
            last.update(until=e['at'], attempts=last['attempts'] + 1)
            continue
        row = {k: e[k] for k in ('at', 'reason', 'blocked_at_m', 'blocked_by')}
        row.update(player=players.index(who) + 1, until=e['at'], attempts=1)
        active[who] = row
        runs.append(row)
    return runs


def replay(raw, trace, seats, stage):
    _validate(trace, seats)
    step = DT * SPEED / 1000
    with Trial(raw, trace['players']) as game:
        game.start()
        ticks = 0
        played = []
        for count, *directions in trace['actions']:
            if game.actions.finished:
                break
            start = ticks
            for _ in range(count):
                if game.actions.finished:
                    break
                ticks += 1
                game.wait(DT)
                for player, dx, dz in zip(game.level.players, directions[::2], directions[1::2]):
                    if not game.actions.finished and (dx or dz):
                        x, _, z = game.positions[player]
                        game.walk(player, [x + step*dx, z + step*dz], advance=False)
            played.append([ticks - start, *directions])
        game.screens.verify()
        actual = [{key: s[key] for key in ('text', 'position_m', 'result')}
                  for s in (game.state(p) for p in game.level.players)]
        events = game.actions.events
        route = [{'player': game.level.players.index(e['player']) + 1,
                  **{k: e[k] for k in ('kind', 'at', 'box')}} for e in events if e['kind'] in ('enter', 'exit')]
        stops = interruptions(events, game.level.players)
        differences = [{'player': i, 'field': key} for i, (a, b) in enumerate(zip(actual, trace['observed']), 1)
                       for key in a if not same(a[key], b[key])]
        if ticks != trace['ticks']:
            differences.append({'field': 'ticks'})
        write_json(stage / 'walk.json', {'players': trace['players'], 'ticks': ticks, 'events': events, 'interruptions': stops,
                                          'actions': played, 'observed': actual})
        return {'replay': 'different_walk' if differences else 'matched_walk',
                'at': game.actions.time, 'ticks': ticks, 'players': len(actual),
                'reported': trace['observed'], 'observed': actual, 'differences': differences,
                'interruptions': stops[-12:], 'interruption_count': len(stops),
                'route': route[-24:], 'crossings': len(route), 'replay_file': 'walk.json'}
