"""Play a level in the browser of this computer: `game play LEVEL --open`.

The page draws the whiteboxes of the level, the players and what the scripts write, and takes keys, clicks and
taps. The level itself runs here, in the model the automatic plays and the routes use, so what a page shows is what a
route would find. A played round can be kept with a note and played back with `game feedback`.
"""
import html
import json
import math
from pathlib import Path
import time

from miliastra.play.ground import SPEED
from miliastra.play.routes import Run

HERE = Path(__file__).parent
TICK = .05                      # seconds of the level a page step plays
LONGEST = 2400                  # ticks a recording keeps: two minutes
SHAPES = {10009001: 'box', 10009008: 'cylinder', 10009002: 'cap'}
IDLE = 1800                     # seconds without a page before the server stops


def scene(book, title, ident):
    """What the page draws: the whiteboxes as the level places them, where players start and the sky."""
    from level_inventory import container
    from miliastra.native.model_gia import apply_host_scale
    from miliastra.native.scene_settings import inspect_settings
    from miliastra.native.world import read_world

    owners = {}
    for key, owner in read_world(book.raw).items():
        base, look = owner['transform'], owner['look']
        parts = []
        for part in apply_host_scale(owner['parts'], base['scale']):
            tint = look if 'color' in look else part
            parts.append({**{k: part[k] for k in ('position_m', 'rotation_deg', 'scale')},
                          'shape': SHAPES.get(part['template_id'], 'box'), 'color': tint.get('color', '#DADFD8'),
                          'solid': part.get('solid', True), 'decoration': part['id'] is not None, 'id': part['id'], 'name': part['name']})
        owners[key] = {'name': owner['name'], 'parts': parts, 'solid': look.get('solid', True),
                       'position_m': base['position_m'], 'rotation_deg': base['rotation_deg']}
    settings = inspect_settings(container(book.raw)[1])
    most = max((len(row.get('players', ())) for row in book.settings.get('groups', ())), default=1)
    return {'schema': 2, 'name': title, 'id': ident, 'seats': [1, 2] if most >= 2 else [1], 'owners': owners,
            'view': {'environments': settings['environments'], 'cameras': settings['cameras'], 'lights': settings['point_lights']}}


class Session:
    """One page and the round it plays. Answers the messages of the page with messages to it."""

    def __init__(self, book, title, ident):
        self.book, self.scene = book, scene(book, title, ident)
        self.game = self.trace = None
        self.round = self.tick = 0
        self.fresh(self.scene['seats'][-1], False)
        self.scene['spawn'] = list(self.game.world.players[0].character.home[0])

    def handle(self, message):
        kind = message.get('type')
        if kind == 'start':
            self.drawn = {}
            return [{'type': 'ready'}, self.frame([])]
        if kind == 'fresh' and message.get('players') in self.scene['seats']:
            self.round = message.get('round', self.round + 1)
            self.fresh(message['players'], bool(message.get('record')))
            return [self.frame([])]
        if kind == 'step' and self.game.world.ended is None:
            movement = []
            for _ in range(max(1, min(3, int(message.get('steps', 1))))):
                movement = self.advance(message.get('directions', []))
                if self.game.world.ended is not None:
                    break
            return [self.frame(movement)]
        if kind == 'press' and self.game.world.ended is None:
            player = self.game.world.players[int(message['seat'])]
            reason = self.press(player, message['words'])
            return [self.frame([]), *([{'type': 'hint', 'text': reason}] if reason else [])]
        if kind == 'tap' and self.game.world.ended is None:
            player = self.game.world.players[int(message['seat'])]
            reason = self.tap(player, float(message['x']), float(message['y']))
            return [self.frame([]), *([{'type': 'hint', 'text': reason}] if reason else [])]
        if kind == 'plan':
            player = self.game.world.players[int(message['seat'])]
            return [{'type': 'path', 'path': steer(self.game, player, message['goal']), 'id': message['id'], 'seat': message['seat']}]
        if kind == 'forget':
            self.trace = None
            return [self.frame([])]
        if kind == 'save':
            value = {'schema': 'miliastra-feedback/v1', **self.scene['id'], 'note': str(message.get('note', ''))[:1200]}
            if self.trace:
                value['trace'] = {**self.trace, 'observed': self.observed()}
            return [{'type': 'feedback', 'value': value}]
        return []

    def fresh(self, players, record):
        if self.game:
            self.game.close()
        self.game, self.tick, self.drawn = Run(self.book, players), 0, {}
        self.trace = {'mode': 'walk', 'players': players, 'actions': [], 'ticks': 0} if record else None

    def advance(self, directions):
        """One tick: the level goes on, then each player takes a step the way the keys point."""
        game = self.game
        game.world.run(game.world.now + TICK)
        moved, row, self.stops = [], [], []
        for player, way in zip(game.world.players, list(directions) + [[0, 0]] * 2):
            dx, dz = (max(-1000, min(1000, int(v))) for v in way[:2])
            row += [dx, dz]
            reason = None
            if (dx or dz) and game.world.ended is None:
                x, _, z = player.character.pos
                share = TICK * SPEED / 1000
                reason = game.step(player, x + dx * share, z + dz * share)
            moved.append(reason)
            self.stops.append(dict(game.blocked) if reason else None)
        self.tick += 1
        if self.trace is not None:
            if self.tick > LONGEST:
                self.trace = None
            else:
                actions = self.trace['actions']
                if actions and actions[-1][0] != 'press' and actions[-1][1:] == row:
                    actions[-1][0] += 1
                else:
                    actions.append([1, *row])
                self.trace['ticks'] = self.tick
        return moved

    def press(self, player, words):
        try:
            self.game.press(player, words)
        except ValueError as exc:
            return str(exc)
        if self.trace is not None:
            self.trace['actions'].append(['press', player.number, words])
        return None

    def tap(self, player, x, y):
        """A click on the screen a script draws: the control there is pressed the way a route presses it."""
        screen = self.game.world.screens[player]
        screen.settle()
        row = screen.hit(x, y)
        if not row:
            return None
        words = row.get('text') or row.get('name')
        reason = self.press(player, words) if words else '这里没有能点的东西'
        if reason:                        # two controls say the same: press the one under the pointer
            screen.click(row['id'])
            self.game.world.settle_queue()
            reason = None
        return reason

    def picture(self, index, screen):
        """What the scripts of a seat draw, when it changed since the page last got it."""
        found = screen.picture()
        if not found:
            return None
        hot = [{'x': row['x'], 'y': row['y'], 'w': row['width'], 'h': row['height']}
               for row in screen.offers().get('controls', ()) if not row.get('covered')]
        value = {'width': found['width'], 'height': found['height'], 'paint': found['paint'], 'hot': hot}
        key = json.dumps(value, sort_keys=True)
        if self.drawn.get(index) == key:
            return None
        self.drawn[index] = key
        return value

    def observed(self):
        return [{key: state[key] for key in ('text', 'position_m', 'result')} for state in (self.game.state(p) for p in self.game.world.players)]

    def frame(self, movement):
        game, w = self.game, self.game.world
        w.space.catch_up()
        seats = []
        for index, player in enumerate(w.players):
            state = game.state(player)
            seat = {'text': state['text'], 'position_m': state['position_m'], 'result': state['result'],
                    'buttons': buttons(w.screens[player]) if w.ended is None else []}
            if (picture := self.picture(index, w.screens[player])) is not None:
                seat['screen'] = picture
            seats.append(seat)
        owners = self.scene['owners']
        poses, visible = {}, {}
        for key in owners:
            unit = w.units.get(key)
            if unit is None:
                visible[key] = False
                continue
            if (unit.pos, unit.rot) != unit.home:
                poses[key] = {'position_m': list(unit.pos), 'rotation_deg': list(unit.rot)}
            if not unit.shown:
                visible[key] = False
        clocks = [clock.value() for unit in (w.level, *w.players) for clock in unit.clocks.values() if clock.down]
        return {'type': 'frame', 'tick': self.tick, 'round': self.round, 'seats': seats,
                'feet': [list(player.character.pos) for player in w.players], 'poses': poses, 'visible': visible,
                'movement': movement, 'countdown': math.ceil(min(clocks) - 1e-8) if clocks else None,
                'done': w.ended is not None, 'recording': self.trace is not None}


def buttons(screen):
    """The words of what a player can press now: buttons of the editor and controls the scripts draw."""
    screen.settle()
    found = [words for _, words in screen.buttons()]
    found += [row.get('text') or row.get('name') for row in screen.offers().get('controls', ())]
    return list(dict.fromkeys(one for one in found if one))[:12]


def steer(game, player, goal):
    """Places to walk through to GOAL around what stands in the way, or just GOAL when there is no way round."""
    ground = game.ground
    x, h, z = player.character.pos
    straight = [goal]
    if ground.unknown or math.hypot(x - goal[0], z - goal[1]) > 35:
        return straight
    y, _, _ = ground.stand(x, z, h, start=True)
    if y is None:
        return straight

    def check(at, tx, tz):
        n = max(1, math.ceil(math.hypot(tx - at[0], tz - at[2]) / .10))
        height = at[1]
        for k in range(1, n + 1):
            height, _, _ = ground.stand(at[0] + (tx - at[0]) * k / n, at[2] + (tz - at[2]) * k / n, height)
            if height is None:
                return None
        return tx, height, tz

    start = (x, y, z)
    if check(start, *goal):
        return straight
    cost = lambda at: math.hypot(at[0] - goal[0], at[2] - goal[1])
    cell, best, came = .45, {(0, 0): 0.0}, {}
    open_ = [(cost(start), 0.0, (0, 0), start)]
    for _ in range(950):
        if not open_:
            break
        open_.sort(key=lambda row: row[0])
        _, total, key, at = open_.pop(0)
        if best.get(key, math.inf) < total:
            continue
        if cost(at) < .8 and check(at, *goal):
            chain = [at]
            while key in came:
                key, at = came[key]
                chain.insert(0, at)
            chain.append((goal[0], None, goal[1]))
            path, i = [], 0
            while i < len(chain) - 1:
                j = len(chain) - 1
                while j > i + 1 and not check(chain[i], chain[j][0], chain[j][2]):
                    j -= 1
                path.append([chain[j][0], chain[j][2]])
                i = j
            return path
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx or dz:
                    nxt = (key[0] + dx, key[1] + dz)
                    step = total + cell * math.hypot(dx, dz)
                    if best.get(nxt, math.inf) <= step + 1e-7:
                        continue
                    safe = check(at, x + nxt[0] * cell, z + nxt[1] * cell)
                    if safe:
                        best[nxt], came[nxt] = step, (key, at)
                        open_.append((step + cost(safe) * 1.05, step, nxt, safe))
    return straight


def page(data):
    """The page, with its modules and the scene in it. It talks to nothing but the server that sent it."""
    import base64
    import hashlib

    code = {key: (HERE / (key + '.mjs')).read_text(encoding='utf-8') for key in ('geometry', 'render', 'view', 'controls')}
    code['canvas'] = (HERE.parent / 'client/runtime/canvas.mjs').read_text(encoding='utf-8')
    template = (HERE / 'index.html').read_text(encoding='utf-8')
    boot = template.split('<script>', 1)[1].split('</script>', 1)[0]
    digest = base64.b64encode(hashlib.sha256(boot.encode('utf-8')).digest()).decode('ascii')
    body = json.dumps({'scene': data, 'code': code}, ensure_ascii=False).replace('<', '\\u003c')
    return (template.replace('@@HASH@@', digest, 1).replace('@@DATA@@', body, 1)
            .replace('@@TITLE@@', html.escape(data['name'], quote=True), 1))


def serve(raw, title, ident, *, port=0, browser=True, out=None):
    """Serve the page on this computer until it is left alone for half an hour or stopped with Ctrl+C."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    import webbrowser

    from miliastra.play.book import Book

    session = Session(Book(raw), title, ident)
    document = page(session.scene).encode('utf-8')
    lock, seen = threading.Lock(), [time.time()]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != '/':
                return self._send(404, b'', 'text/plain')
            seen[0] = time.time()
            self._send(200, document, 'text/html; charset=utf-8')

        def do_POST(self):
            if self.path != '/api' or self.headers.get('Origin') not in (None, f'http://{self.headers.get("Host")}'):
                return self._send(403, b'', 'text/plain')
            size = int(self.headers.get('Content-Length', 0))
            if size > 64 * 1024:
                return self._send(413, b'', 'text/plain')
            try:
                message = json.loads(self.rfile.read(size) or b'{}')
                with lock:
                    seen[0] = time.time()
                    replies = session.handle(message)
                    if out is not None:
                        for reply in replies:
                            if reply['type'] == 'feedback':
                                reply['saved'] = keep(out, reply['value'])
            except Exception as exc:
                replies = [{'type': 'failure', 'message': f'{type(exc).__name__}: {exc}'[:220]}]
            self._send(200, json.dumps(replies, ensure_ascii=False).encode('utf-8'), 'application/json')

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    address = f'http://127.0.0.1:{server.server_address[1]}/'
    print(json.dumps({'status': 'serving', 'url': address, 'stop': 'Ctrl+C，或半小时没有打开页面时自动结束'}, ensure_ascii=False), flush=True)
    if browser:
        webbrowser.open(address)
    def watch():
        while time.time() - seen[0] < IDLE:
            time.sleep(5)
        server.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if session.game:
            session.game.close()
    return {'status': 'stopped', 'url': address}


def keep(folder, value):
    """Write the feedback of a page next to the level, under a name nobody else uses."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for n in range(100):
        path = folder / f'试玩反馈-{stamp}{"-" + str(n) if n else ""}.json'
        if not path.exists():
            path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
            return str(path)
    raise ValueError('反馈文件太多了')


__all__ = ['Session', 'scene', 'serve']
