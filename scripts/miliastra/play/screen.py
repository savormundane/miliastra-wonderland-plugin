"""What a player has on the screen: the controls of the layout and the script that draws its own."""
from level_inventory import fields, vals
from miliastra.native.core import get
from miliastra.native.readback import CONTROL
from miliastra.play.book import RAW, numbers
from miliastra.play.values import Fault

CLOSED, OPEN, HIDDEN = 1900, 1901, 1902
OPENS = 1767268800                    # noon of a day in 2026, as for the graphs
PRESSED, CHOSEN, PAGE = 316, 633, 826
BY_PLAYER, TIMED_OUT, CALLED_OFF, BY_GRAPH = 3500, 3501, 3504, 3505
BUTTONS = ('button', 'custom_button', 'item_button', 'custom_switch', 'switch', 'toggle')


class Held(dict):
    """A control. A level may have thousands, so most of one is read only when somebody looks at it."""

    def __init__(self, ident, record):
        super().__init__(kind=CONTROL.kind(record)[1])
        self.ident, self.record = ident, record
        self['in'], self['layout'] = get(record, 504, 0) or 0, isinstance(self['kind'], list)

    def __missing__(self, key):
        if key == 'row':
            found = CONTROL.read(self.record, RAW)
        elif key == 'name':
            found = CONTROL.name.read(self.record, RAW) or str(self.ident)
        elif key == 'hidden':
            found = bool(CONTROL.hidden.read(self.record, RAW))
        elif key == 'text':
            found = self['row'].get('text') or ''
        else:
            raise KeyError(key)
        self[key] = found
        return found


def controls(book):
    """Every control of the level, those in layouts and those in the library."""
    if not hasattr(book, 'controls'):
        book.controls = {}
        for ident, record in book.records.tables['control']:
            book.controls[ident] = Held(ident, record)
        for ident, record in book.records.tables['control']:
            order = numbers(get(record, 503, default=b''))
            for k, one in enumerate(order):
                if one in book.controls:
                    book.controls[one]['order'] = k
            if book.controls[ident]['kind'] == 'client_layer':          # a layer shows one tree of the controls scripts draw with
                for part in vals(fields(record), 505):
                    shown = get(get(get(part, 503, default=b''), 73, default=b''), 501, 0)
                    if get(part, 502, 0) == 82 and shown in book.controls:
                        book.controls[shown]['in'] = ident
        for ident, row in sorted(book.controls.items(), key=lambda one: one[1].get('order', 0)):
            if row['in'] in book.controls:
                book.controls[row['in']].setdefault('holds', []).append(ident)
    return book.controls


def described(held, ident):
    """A control as the runtime of the scripts takes it, with those inside it."""
    row = held[ident]
    given, place = row['row'], row['row'].get('place') or {}
    kind = str(row['kind']).removeprefix('client_')
    found = {'authoringId': ident, 'name': row['name'], 'kind': kind, 'active': not row['hidden']}
    for key, names in (('position_px', ('anchoredPositionX', 'anchoredPositionY')), ('size_px', ('sizeDeltaX', 'sizeDeltaY')), ('anchor', ('anchorMinX', 'anchorMinY')),
                       ('anchor_to', ('anchorMaxX', 'anchorMaxY')), ('pivot', ('pivotX', 'pivotY')), ('scale', ('localScaleX', 'localScaleY'))):
        if key in place:
            found.update(zip(names, place[key]))
    if row['text']:
        found['text'] = row['text']
    if isinstance(given.get('image'), int):
        found.update(imageId=given['image'], imageSource='StaticReference')
    children = [described(held, one) for one in row.get('holds', ())]
    return {**found, 'children': children} if children else found


class Choice:
    """A 卡牌选择器 that is up."""

    def __init__(self, index, results, shown, least, most, usual):
        self.index, self.results, self.shown, self.least, self.most, self.usual, self.tick = index, results, shown, least, most, usual, None


class Screen:
    def __init__(self, world, player, scripts=True):
        self.world, self.player, self.controls = world, player, controls(world.book)
        self.state, self.added, self.cards, self.pages, self.shop, self.host, self.time = {}, set(), [], {}, None, None, world.now
        self.deaf, self.heard = set(), set()     # controls that wait for clicks while there is no pointer, and those that get them
        self.unfit = set()                       # controls whose text did not fit when last looked
        self.text = None                     # what the scripts write, as long as nothing happened to them
        self.looked = 0.0                    # when a player last looked for something to click
        self.scripts, self.shown, self.sent, self.quiet, self.up = scripts, {}, 0, False, {}
        layouts = [ident for ident, row in self.controls.items() if row['layout']]
        job = world.config('class', getattr(player, 'job', 0)) or {}
        self.layout = job.get('layout') or (layouts[0] if layouts else 0)

    # ---- the controls of the editor ----

    def set_state(self, ident, state):
        if ident not in self.controls:
            raise Fault(f'没有索引为 {ident} 的界面控件')
        self.state[ident] = state

    def visible(self, ident):
        at, seen = ident, set()
        while at in self.controls and at not in seen:
            seen.add(at)
            row = self.controls[at]
            if row['layout']:
                return at == self.layout
            if self.state.get(at, HIDDEN if row['hidden'] else OPEN) != OPEN and not (at in self.added and at not in self.state):
                return False
            if not row['in'] or row['in'] not in self.controls:
                return at in self.added
            at = row['in']
        return False

    def buttons(self):
        """(number, name) of every button the player can press now."""
        return [(ident, self._words(ident)) for ident, row in self.controls.items() if row['kind'] in BUTTONS and self.visible(ident)]

    def _words(self, ident):
        row = self.controls[ident]
        return row['text'] or row['name']

    def press(self, ident):
        """The event names the control and the outermost group it lies in."""
        top, at = ident, self.controls[ident]['in']
        while at in self.controls and not self.controls[at]['layout']:
            top, at = at, self.controls[at]['in']
        self.world.emit(self.player, PRESSED, self.player, self.player.guid, top, ident)

    # ---- cards ----

    def ask(self, index, seconds, results, shown, least, most, usual=()):
        choice = Choice(index, results, shown, least, most, list(usual))
        self.cards = [c for c in self.cards if c.index != index] + [choice]
        if seconds > 0:
            choice.tick = self.world.later(seconds, lambda: self.answer(choice, choice.usual, TIMED_OUT))
        return choice

    def answer(self, choice, picked, why=BY_PLAYER):
        if choice not in self.cards:
            return
        self.cards.remove(choice)
        if choice.tick:
            choice.tick.cancel()
        self.world.emit(self.player, CHOSEN, self.player, picked, why, choice.index)

    # ---- the scripts ----

    def begin(self):
        """Put up the layers whose controls carry scripts."""
        if not self.scripts:
            return
        w = self.world
        bindings, self.sources = w.book.scripts()
        self.on = {}                          # layer -> the scripts on its controls
        for row in bindings['script_bindings']:
            layer, at = row['control_guid'], row['control_guid']
            while at in self.controls and not self.controls[at]['layout']:
                layer, at = at, self.controls[at]['in']
            if row['control_guid'] in self.controls and row['script_guid'] in self.sources:
                self.on.setdefault(layer, []).append((row['control_guid'], row['script_guid']))
        if not self.on:
            return
        from lua_host import LuaHost

        templates = {row['template_guid']: described(self.controls, int(row['template_guid'])) for row in bindings['templates'] if int(row['template_guid']) in self.controls}
        self.host = LuaHost(None, timeout=30)
        self._ask('open', width=1600, height=900, templates=templates, files=dict(self.sources.values()), variables=self._variables(), now=(OPENS + w.seed) * 1000)
        self._layers()
        self.settle()

    def _layers(self):
        """Layers come up with the layout they are in and show when their state says so."""
        for layer, scripts in self.on.items():
            at = self.controls[layer]['in']
            if layer not in self.up:
                if at != self.layout and layer not in self.added:
                    continue
                self.up[layer] = None
                rows = [{'path': self.sources[script][0], 'source': self.sources[script][1], 'on': on} for on, script in scripts]
                self.up[layer] = self.visible(layer)
                self._ask('layer', guid=layer, spec={**described(self.controls, layer), 'active': self.up[layer]}, scripts=rows)
            elif self.up[layer] != self.visible(layer):
                self.up[layer] = self.visible(layer)
                self._ask('show', guid=layer, active=self.up[layer])

    def _ask(self, op, **given):
        if not self.host:
            return {}
        if op not in ('offers', 'words', 'screen', 'hit'):
            self.text = None
        try:
            found = self.host.request(op, soft=True, **given)
        except ValueError as exc:
            self.world.script_problem(str(exc))
            self.close()
            return {}
        for line in found.get('errors', ()):
            self.world.script_problem(line)
        return found

    def _variables(self):
        """The variables the scripts can read, those that changed since the last time."""
        found = []
        for scope, unit in (('Level', self.world.level), ('PlayerSelf', self.player), ('AvatarSelf', self.player.character)):
            for name, value in unit.vars.items():
                value = 0 if value is None and unit.tokens.get(name) == 'Ety' else plain(value)
                if value is not None and self.shown.get((scope, name), '\0') != value:
                    self.shown[scope, name] = value
                    found.append({'scope': scope, 'name': name, 'value': value})
        return found

    def receive(self, name, given):
        self._ask('receive', name=name, params=[0 if one is None else plain(one) for one in given], types=[{'type': kind_of(one)} for one in given])

    def settle(self):
        """Bring the scripts up to the time of the level and pass on what they send."""
        if not self.host:
            return
        self._layers()
        rows = self._variables()
        if rows:
            self._ask('variables', rows=rows, notify=True)
        gone = self.world.now - self.time
        if gone < .25 and not self.world.machine.plans and self.text is not None:      # nobody answers but the script itself
            return
        self.time = self.world.now
        found = self._ask('tick', dt=gone, take=True)
        self.text = found.get('words', '')
        for packet in found.get('packets', ()):
            self.sent, self.quiet = self.sent + 1, False
            given = [[] if kind.endswith('List') and one == {} else one for one, kind in zip(packet['params'], packet['types'])]
            self.world.from_script(self.player, packet['name'], given)

    def offers(self):
        """What the scripts let the player press: rows with id, name, text and place."""
        found = {'controls': [], 'keys': [], 'deaf': [], **self._ask('offers')}
        self.deaf.update(found['deaf'])
        self.heard.update(row['name'] for row in found['controls'])
        return found

    def words(self):
        """Everything the scripts write on the screen now."""
        if self.text is None:
            self.text = self._ask('words').get('words', '')
        return self.text

    def picture(self):
        """What the scripts draw now, as the drawing list of the plugin's runtime, or nothing without scripts."""
        return self._ask('screen') if self.host else None

    def hit(self, x, y):
        """The control a click at X, Y (1600 × 900, y up) reaches: id, name and text, or nothing."""
        return self._ask('hit', x=x, y=y) if self.host else {}

    def look(self):
        """Note text that does not fit its box now. Controls past the edges are left alone: backdrops reach past them on purpose."""
        picture = self.picture()
        if not picture:
            return
        from miliastra.client.draw import layout
        width, height = picture['width'], picture['height']
        for item in picture['paint']:
            box, name = item['box'], item.get('name') or str(item.get('id'))
            if item['left'] + item['width'] <= 0 or item['left'] >= width or item['bottom'] + item['height'] <= 0 or item['bottom'] >= height:
                continue                 # nobody sees it, so nobody sees it cut short
            if item.get('text') and item['kind'] in ('textbox', 'textwindow') and box['width'] > 0 and box['height'] > 0:
                try:
                    fits = layout(item)['fits']
                except OSError:          # no font on this computer to measure with
                    return
                if not fits:
                    self.unfit.add(name)

    def click(self, ident, share=(.5, .5)):
        self._ask('press', id=ident, share=list(share))

    def key(self, name):
        self._ask('key', name=name)

    def close(self):
        if self.host:
            try:
                self.look()
            except (ValueError, KeyError, TypeError):
                pass
            self.host.close()
            self.host = None


def kind_of(value):
    """The kinds of numbers a script would otherwise take for whole ones."""
    if isinstance(value, list):
        return kind_of(value[0]) + 'List' if value else ''
    return 'Float' if isinstance(value, float) else 'Vector3' if isinstance(value, tuple) else ''


def plain(value):
    """A value a script can take; nothing for entities and structures of them."""
    if isinstance(value, tuple):
        return {'x': value[0], 'y': value[1], 'z': value[2]}
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, list):
        found = [plain(one) for one in value]
        return found if all(one is not None for one in found) else None
    if isinstance(value, dict):
        found = {str(key): plain(one) for key, one in value.items()}
        return found if all(one is not None for one in found.values()) else None
    return getattr(value, 'guid', None) or None
