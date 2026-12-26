"""Plays a level several times and says what was found: the endings that were reached and why others were not, what
fails, what never stops, what never ran.

An `error` keeps people from playing the level to its end. A `warning` is something that is written wrong or could not be
reached, though the level goes on. A `note` happens in most levels and rarely matters, such as a target that is gone.
"""
import hashlib
import re
import time

from miliastra.native.graph_frame import ENTRY, role
from miliastra.native.graph_words import COMPOSITE, LISTEN, SEND
from miliastra.native.record_views import Nameless
from miliastra.play.book import Book
from miliastra.play.machine import EVENT, FLOW, VALUE
from miliastra.play.player import Memory, Play
from miliastra.play.world import LEFT_OUT

WAYS = ('plays', 'waits', 'careless', 'plays', 'clicks', 'fights', 'plays', 'careless')
NAMES = {'win': '胜利', 'lose': '失败', 'over': '结束'}
STATES = {4101: 'win', 4102: 'lose'}
WON = {'win': {'text': ['胜利', '获胜', '你赢了', '通关']}, 'lose': {'text': ['失败', '落败', '你输了', '战败']}}
RESULTS = ('设置玩家结算成功状态', '设置阵营结算成功状态')
HEAVY = 1400                    # what a server bears in one second before it ends the level
CHANCE = ('目标', '列表', '除数', '幂运算')      # what a node may be given now and then without being wrong
LONG = 900                      # what one event may run before the rest of it is dropped
WHEN = {83: ('启动定时器', '没有节点启动定时器'), 315: ('启动全局计时器', '没有节点启动全局计时器')}


class Reading:
    """Looks into the graphs of a level after it was played."""

    def __init__(self, book):
        self.book, self.graphs = book, [*book.plans.values(), *book.composites.values()]
        self.sites = [site for plan in self.graphs for site in plan.sites.values()]
        self.before, self.senders, self.calls = {}, {}, {}
        self.missed = set()              # the nodes that decide about an ending nobody came to
        for site in self.sites:
            for branch, targets in site.flows.items():
                for target, _ in targets:
                    self.before.setdefault(target, []).append((site, branch))
            if site.does == SEND:
                self.senders.setdefault(site.fn, []).append(site)
            elif site.name == '发送信号' and site.args and site.args[0][0] is None:
                self.senders.setdefault(site.args[0][1], []).append(site)
            elif site.does == COMPOSITE:
                self.calls.setdefault(site.number, []).append(site)
        self.mounted = self._mounted()

    def _mounted(self):
        """The graphs anything in the level has, whether or not it ever stood there."""
        found, book = set(), self.book

        class Seen(Nameless):
            def name(self, kinds, number):
                if 'graph' in kinds:
                    found.add(number)
                return number

        from miliastra.native.component_views import PLACED, UNIT
        from miliastra.native.readback import CONFIGS

        kept, book.records.ctx = book.records.ctx, Seen()
        try:
            for kind, key in list(book.records.records):
                if kind in CONFIGS:
                    book.records.read(kind, key)
        finally:
            book.records.ctx = kept
        for record in book.templates.values():
            UNIT.read(record, Seen())
        for _, record in book.records.tables['entity']:
            PLACED.read(record, Seen())
        return found | {plan.id for plan in book.plans.values() if plan.used}

    # ---- why something never ran ----

    def why(self, goal, seen=None):
        """(whether it can never run, the reason) for a node no play came to."""
        seen = seen if seen is not None else set()
        open_, blocked, events = [goal], [], []
        while open_:
            site = open_.pop(0)
            if site in seen:
                continue
            seen.add(site)
            if site is not goal and site.runs:
                blocked.append(site)
                continue
            if site.does in (EVENT, LISTEN) or site.number and not self.before.get(site) and role(site.node.row) != ENTRY:
                events.append(site)
                continue
            if role(site.node.row) == ENTRY:
                calls = self.calls.get(self._owner(site), ())
                if not calls:
                    events.append(site)
                open_ += calls
            for source, branch in self.before.get(site, ()):
                if source.runs and (branch in source.taken or len(source.flows) < 2 and source.does != FLOW):
                    continue
                if source.runs:
                    seen.add(source)
                    blocked.append((source, branch))
                else:
                    open_.append(source)
        for row in blocked:
            if isinstance(row, tuple):
                return False, self.branch(*row)
        reasons = [self.event(site, seen) for site in events]
        never = [text for hard, text in reasons if hard]
        if reasons and len(never) == len(reasons):
            return True, never[0]
        return False, next((text for hard, text in reasons if not hard), '前面的节点没有走到这里')

    def holds(self, site, words=()):
        """Whether an ending nobody came to hangs on this node: it is on the way there, or works on a variable, timer or signal of that way."""
        if not self.missed and not words:
            return False
        if not hasattr(self, 'way'):
            self.way, open_ = set(), list(self.missed)
            while open_:
                one = open_.pop()
                if one is not None and one not in self.way:
                    self.way.add(one)
                    open_ += [source for source, _ in one.args]
            self.words = {word for one in self.way for word in named(one)}
        return site in self.way or not self.words.union(words).isdisjoint(named(site))

    def _owner(self, site):
        """The number a composite is called by."""
        return next((number for number, plan in self.book.composites.items() if plan is site.graph), None)

    def branch(self, site, way):
        where = f'图「{site.graph.name}」的「{site.name}」'
        if site.name == '双分支':
            found = self.condition(site.args[0][0])
            return f"{where}没有走过「{'是' if way == 0 else '否'}」这边" + (f'，{found}' if found else '')
        if site.name == '多分支':
            given = '、'.join(str(one) for one in (site.seen or [])[:6])
            cases = site.args[1][1] if site.args[1][0] is None else None
            wanted = f' {cases[way - 1]}' if way and isinstance(cases, list) and way <= len(cases) else ''
            return f"{where}没有走过第 {way} 条分支{f'（要等于{wanted}）' if wanted else ''}" + (f'，拿到过的值是 {given}' if given else '')
        return f'{where}没有走到第 {way + 1} 个出口'

    def condition(self, source):
        """The comparisons behind a condition with the numbers they saw."""
        found, open_, seen = [], [source], set()
        while open_ and len(found) < 2:
            site = open_.pop(0)
            if site is None or site in seen or len(seen) > 40:
                continue
            seen.add(site)
            if isinstance(site.seen, list) and len(site.seen) == 3 and site.name != '多分支':
                low, high, right = site.seen
                told = self.told(site.args[0][0])
                found.append(f"{told or '左边的值'}{f'一直是 {short(low)}' if low == high else f'只在 {short(low)} 到 {short(high)} 之间'}，要和 {short(right)} 比「{site.name}」")
                continue
            open_ += [one for one, _ in site.args]
        return '；'.join(found) or None

    def told(self, site):
        """What a value is called: the variable it was read from."""
        if site is None:
            return None
        if '变量' in site.name:
            name = next((given for source, given in site.args if source is None and isinstance(given, str) and given), None)
            if name:
                return f'变量「{name}」'
        return f'「{site.name}」'

    def event(self, site, seen=None):
        """(whether it can never come, the reason) for an event that never came."""
        plan, where = site.graph, f'图「{site.graph.name}」'
        if plan.composite is not None and role(site.node.row) == ENTRY:
            return True, f'复合节点「{plan.name}」没有被用到'
        if plan.composite is None and plan.id not in self.mounted:
            return True, f'{where}没有挂在任何东西上'
        if site.does == LISTEN or site.number == 300001:
            name = site.fn if site.does == LISTEN else site.args[0][1]
            senders = self.senders.get(name, ())
            if not senders:
                if any(name in source for _, source in getattr(self.book, 'sources', {}).values()):
                    return False, f'{where}在等脚本发出信号「{name}」，一次也没有等到'
                return True, f'{where}在等信号「{name}」，但是没有节点发送它'
            if seen is not None and not any(one.runs for one in senders):
                reasons = [self.why(one, seen) for one in senders if one not in seen]
                hard = bool(reasons) and all(row[0] for row in reasons)
                if reasons:
                    return hard, f'信号「{name}」没有发出过：{reasons[0][1]}'
            return False, f'{where}没有收到过信号「{name}」'
        if not plan.used:
            return False, f'有{where}的东西没有出现过，或者没有用到它'
        if site.number in WHEN:
            starts, none = WHEN[site.number]
            if site.number == 83 and not any(one.name == starts for one in self.sites):
                return True, f'{where}在等「{site.name}」，但是{none}'
        if not self.before.get(site) and site.does != EVENT:
            return True, f'{where}的「{site.name}」前面没有连任何事件'
        return False, f'{where}没有等到「{site.name}」'


def short(number):
    return f'{number:.2f}'.rstrip('0').rstrip('.') if isinstance(number, float) else str(number)


def named(site):
    """The variables, timers and signals a node is told by name."""
    return {given for source, given in site.args if source is None and isinstance(given, str) and given} if any(word in site.name for word in ('变量', '定时器', '计时器', '信号')) else set()


def shape(text):
    """What a problem says without the numbers in it, by which the same one is known again."""
    return re.sub(r'\d+(\.\d+)?', '#', text)


def usual_goals(book):
    """How to tell the end of a level that keeps the result to its script."""
    if any(site.name in RESULTS or site.name == '结算关卡' for plan in [*book.plans.values(), *book.composites.values()] for site in plan.sites.values()):
        return {}
    sources = [source for _, source in book.scripts()[1].values()]
    return {name: {'text': words} for name, goal in WON.items() if (words := [one for one in goal['text'] if any(one in source for source in sources)])}


def examine(raw, goals=None, seconds=900.0, budget=45.0, players=None, ways=WAYS, strict=False):
    """Play the level RAW and return the report as plain data.

    GOALS: how to tell an ending the level does not settle itself, {'win': {'text': '胜利'}}. SECONDS: the longest play,
    in the time of the level. BUDGET: the time all plays may take here.
    """
    book, memory, began = raw if isinstance(raw, Book) else Book(raw), Memory(), time.time()
    goals = goals if goals is not None else usual_goals(book)
    expected = set(goals) | {STATES[site.args[1][1]] for plan in [*book.plans.values(), *book.composites.values()] for site in plan.sites.values()
                             if site.name in RESULTS and site.args[1][0] is None and site.args[1][1] in STATES}
    plays, still = [], 0
    flows = any(plan.flow_sites() for plan in book.plans.values())
    for number in range(1, 200):
        manner = ways[(number - 1) % len(ways)] if flows or number < 4 else 'clicks'      # with a screen alone there is nothing to do but click
        left = budget - (time.time() - began)
        if plays and left < 1:
            break
        known = len(memory.ran) + len(memory.sights)
        play = Play(book, memory, manner, seed=number, players=players, seconds=seconds, strict=strict, goals=goals, wall=max(2.0, min(left, budget / (8 if manner == 'waits' else 3)))).run()
        plays.append(play)
        still = still + 1 if len(memory.ran) + len(memory.sights) == known else 0
        tried = {one.manner for one in plays}
        if still >= 2 and tried >= {'plays', 'waits', 'careless'} and set().union(*(one.endings() for one in plays)) >= expected:
            break
        active = any(hand.done for one in plays for hand in one.hands)
        if still >= (12 if goals else 5) or len(plays) >= 3 and not active:
            break
    return {'level_sha256': hashlib.sha256(book.raw).hexdigest(), 'goals': goals, **Report(book, plays, goals, expected).data()}


class Report:
    def __init__(self, book, plays, goals, expected):
        self.book, self.plays, self.goals, self.expected, self.reading, self.found = book, plays, goals, expected, Reading(book), []
        self.unseen = []                 # graphs that could run but did not in these plays

    def add(self, level, kind, text, where=None, **more):
        self.found.append({'level': level, 'kind': kind, **({'where': where} if where else {}), 'text': text, **more})

    def data(self):
        self._endings()
        self._stuck()
        self._failing()
        self._silent()
        self._load()
        order = {'error': 0, 'warning': 1, 'note': 2}
        self.found.sort(key=lambda row: order[row['level']])
        flows = [site for plan in self.reading.graphs for site in plan.flow_sites()]
        return {
            'plays': [self._play(play) for play in self.plays],
            'endings': self.endings,
            'problems': self.found,
            'nodes': {'ran': sum(bool(site.runs) for site in flows), 'all': len(flows)},
            'unseen': self.unseen,
            'left_out': list(LEFT_OUT) + self._unknown(),
        }

    def _play(self, play):
        done = play.hands[0].done
        world = play.world
        return {'manner': play.manner, 'players': len(world.players), 'seconds': round(world.now, 1), 'ending': play.ending(),
                'steps': [f'{at:g} 秒 {what}' for at, what in (done if len(done) <= 24 else done[:16] + done[-8:])]}

    def _unknown(self):
        found = sorted({name for plan in self.reading.graphs for name in plan.unknown})
        found = [f'节点「{name}」' for name in found[:8]]
        return found + [f'图「{name}」读不出来：{why}' for name, why in self.book.unread.items()]

    # ---- endings ----

    def _endings(self):
        reached = {}
        for play in self.plays:
            for ending in play.endings():
                reached.setdefault(ending, play)
        self.endings = {}
        for name in ('win', 'lose', 'over'):
            if name in reached:
                self.endings[name] = {'reached': True, 'manner': reached[name].manner, 'seconds': reached[name].reached.get(name, round(reached[name].world.now, 1))}
            elif name in self.expected:
                hard, why = self._missed(name)
                self.endings[name] = {'reached': False, 'why': why}
                self.add('error' if hard else 'warning', 'unreached_ending', f"没有玩出{NAMES[name]}：{why}")
        ends = [site for site in self.reading.sites if site.name == '结算关卡']
        if not self.expected and not ends and not reached:
            self.add('warning', 'no_ending', '关卡里没有「结算关卡」节点，也没有写明怎样算赢和输，玩不到结局')
        elif not ends and not self.goals:
            self.add('warning', 'no_ending', '设置了结算状态，但是没有「结算关卡」节点，关卡不会结束')
        idle = [play for play in self.plays if play.manner == 'waits']
        if len(self.plays[0].world.players) == 1 and any('win' in play.endings() for play in idle):
            self.add('warning', 'idle_win', '什么都不做也会赢')

    def _missed(self, name):
        """Why an ending was not reached: from the node that sets it, or from the one that ends the level."""
        if name in self.goals:
            goal = self.goals[name]
            wanted = goal.get('text')
            if wanted is None:
                shown = next((one for one in (play.world.level.vars if goal.get('on') == 'level' else play.world.players[0].vars for play in self.plays) if goal['variable'] in one), None)
                if shown is None:
                    return True, f"{'关卡' if goal.get('on') == 'level' else '玩家'}上没有变量「{goal['variable']}」"
                return False, f"变量「{goal['variable']}」最后是 {shown[goal['variable']]}"
            words = wanted if isinstance(wanted, list) else [wanted]
            sources = [source for _, source in self.book.scripts()[1].values()]
            if not any(one in source for one in words for source in sources):
                return True, f"脚本里没有写「{'」「'.join(words)}」"
            return False, f"画面上没有出现过「{'」「'.join(words)}」"
        number = {'win': 4101, 'lose': 4102}[name]
        setters = [site for site in self.reading.sites if site.name in RESULTS and site.args[1][0] is None and site.args[1][1] == number]
        ran = [site for site in setters if site.runs]
        if ran:
            ends = [site for site in self.reading.sites if site.name == '结算关卡']
            if not ends:
                return False, '没有「结算关卡」节点'
            rows = [self._why(site) for site in ends if not site.runs]
            return rows[0] if rows and len(rows) == len(ends) else (False, f'设置过{NAMES[name]}，但是关卡结束时不是这个结果')
        rows = [self._why(site) for site in setters]
        hard = all(row[0] for row in rows)
        return hard, next(why for one, why in rows if one == hard)

    def _why(self, site):
        seen = set()
        found = self.reading.why(site, seen)
        self.reading.missed |= seen
        return found

    # ---- what goes wrong while it runs ----

    def _stuck(self):
        rows = {}
        for play in self.plays:
            for (kind, plan, text), (count, first) in play.world.problems.items():
                row = rows.setdefault((kind, plan, text), [0, first, play])
                row[0] += count
        for (kind, plan, text), (count, first, play) in list(rows.items())[:20]:
            level = 'warning' if kind == 'unheard_signal' else 'error'
            self.add(level, kind, text, plan or None, times=count, seconds=first)

        screens = [screen for play in self.plays for screen in play.world.screens.values()]
        deaf = set().union(*(screen.deaf for screen in screens)) - set().union(*(screen.heard for screen in screens))
        if deaf:
            names = '」「'.join(sorted(deaf)[:6])
            self.add('error', 'no_pointer', f'脚本等着点击「{names}」，但是外层容器一直没有打开 showCursor，点不到')
        unfit = set().union(*(screen.unfit for screen in screens))
        if unfit:
            self.add('warning', 'text_overflow', f"界面上「{'」「'.join(sorted(unfit)[:6])}」的文字在框里没排下，玩家看到的会被截断")

    def _failing(self):
        rows, reading = {}, self.reading
        for play in self.plays:
            for (site, why), (count, first) in play.world.machine.failures.items():
                row = rows.setdefault((site, why), [0, first])
                row[0] += count
        total = {}
        for (site, _), (count, _) in rows.items():
            total[site] = total.get(site, 0) + count
        wanted = {goal['variable'] for name, goal in self.goals.items() if 'variable' in goal and not self.endings.get(name, {}).get('reached')}
        same = {}                        # one row for what goes wrong in the same way at the same kind of node of a graph
        for (site, why), (count, first) in sorted(rows.items(), key=lambda row: -row[1][0]):
            if self._follows(site, total):
                continue
            always, chance = total[site] >= site.runs, why.startswith(CHANCE)
            matters = reading.holds(site, wanted)
            level = 'note' if chance and not (always and matters) else 'warning' if chance or not (always and matters) else 'error'
            row = same.setdefault((site.graph.name, site.name, always, shape(why)), {'level': level, 'whys': [], 'nodes': [], 'times': 0, 'seconds': first})
            row['level'] = min(row['level'], level, key=('error', 'warning', 'note').index)
            row['whys'] += [why] if why not in row['whys'] else []
            row['nodes'] += [site.id] if site.id not in row['nodes'] else []
            row['times'], row['seconds'] = row['times'] + count, min(row['seconds'], first)
        for (graph, name, always, _), row in same.items():
            level, whys = row.pop('level'), row.pop('whys')
            more = f'，同样的还有 {len(whys) - 1} 个' if len(whys) > 1 else ''
            self.add(level, 'failing_node', f"「{name}」{'每次都失败' if always else '有时失败'}：{whys[0]}{more}", graph, **row)
        gone = {}
        for play in self.plays:
            for (plan, kind, name), (count, first, unit) in play.world.absent.items():
                row = gone.setdefault((plan, name, shape(unit)), [0, first, unit, set()])
                row[0] += count
                row[3].add(unit)
        for (plan, name, _), (count, first, unit, units) in gone.items():
            more = f'，同样的还有 {len(units) - 1} 个' if len(units) > 1 else ''
            self.add('warning', 'missing_variable', f'「{unit}」上没有自定义变量「{name}」，取到的一直是默认值{more}', plan, times=count, seconds=first)

    def _follows(self, site, failing):
        """Whether a node only fails because one that feeds it failed before."""
        open_, seen = [one for one, _ in site.args], set()
        while open_:
            one = open_.pop()
            if one is None or one in seen:
                continue
            if one in failing:
                return True
            seen.add(one)
            if one.does == VALUE:
                open_ += [other for other, _ in one.args]
        return False

    def _silent(self):
        """Graphs nothing of which ever ran."""
        reading = self.reading
        for plan in self.book.plans.values():
            starts = [site for rows in plan.events.values() for site in rows] + [site for rows in plan.signals.values() for site in rows if site.does == LISTEN]
            flows = plan.flow_sites()
            if not flows or any(site.runs for site in flows):
                for site in starts:
                    if not site.runs and site.does == LISTEN and site.flows and not reading.senders.get(site.fn):
                        hard, why = reading.event(site)
                        if hard:
                            self.add('warning', 'silent_event', why, plan.name)
                continue
            if plan.used and not starts:
                continue
            reasons = [reading.event(site, set()) for site in starts] or [(plan.id not in reading.mounted, f'图「{plan.name}」没有挂在任何东西上' if plan.id not in reading.mounted else f'没有用到图「{plan.name}」')]
            hard = all(row[0] for row in reasons)
            if hard:
                self.add('warning', 'silent_graph', '从来没有运行：' + reasons[0][1], plan.name)
            else:
                self.unseen.append(f'{plan.name}：{next(why for one, why in reasons if not one)}')

    def _load(self):
        heavy, long = (0, 0), ('', 0)      # the server gives up after about ten seconds of too much
        for play in self.plays:
            machine = play.world.machine
            heavy = max(heavy, max(((sum(machine.load.get(second + k, 0) for k in range(10)) // 10, second) for second in list(machine.load)), default=heavy))
            long = max(long, max(machine.longest.items(), key=lambda row: row[1], default=long), key=lambda row: row[1])
        if heavy[0] > HEAVY:
            self.add('warning', 'heavy_load', f'第 {heavy[1]} 秒起，每秒的运算量平均约 {heavy[0]}，长时间超过 {HEAVY} 时服务器会结束关卡', seconds=heavy[1])
        if long[1] > LONG:
            self.add('warning', 'long_event', f'一次触发约运行 {long[1]} 个节点，超过 {LONG} 时后面的节点可能不再运行', long[0])


def compare(report, before):
    """Mark what the level did wrong before it was changed, and add an ending that could be reached then and not now."""
    key = lambda row: (row['kind'], row.get('where'), shape(re.sub('，同样的还有.*', '', row['text'])) if row['kind'] != 'unreached_ending' else row['text'][:7])
    known = {key(row) for row in before['problems']}
    for row in report['problems']:
        if key(row) in known:
            row['before'] = True
    for name in lost(report, before):
        report['problems'] = [row for row in report['problems'] if row['kind'] != 'unreached_ending' or NAMES[name] not in row['text'][:7]]
        report['problems'].insert(0, {'level': 'error', 'kind': 'lost_ending', 'text': f"改之前能玩到{NAMES[name]}，现在玩不到" + (f"：{report['endings'][name]['why']}" if name in report['endings'] else '')})
    return report


def lost(report, before):
    """The endings that were reached before and are not now."""
    return [name for name, row in before['endings'].items() if row['reached'] and not report['endings'].get(name, {}).get('reached')]


def told(report):
    """The report in words."""
    lines = []
    for name, row in report['endings'].items():
        lines.append(f"{NAMES[name]}：" + (f"玩到了，{row['seconds']:g} 秒" if row['reached'] else f"没有玩到，{row['why']}"))
    for row in report['problems']:
        if row['level'] != 'note' and row['kind'] != 'unreached_ending' and not row.get('before'):
            lines.append(f"{'错误' if row['level'] == 'error' else '注意'}：" + (f"{row['where']}，" if row.get('where') else '') + row['text'])
    passed = [row['name'] for row in report.get('routes', ()) if row['status'] == 'passed']
    if passed:
        lines.append(f"路线：{'、'.join(f'「{name}」' for name in passed[:6])}{f' 等 {len(passed)} 条' if len(passed) > 6 else ''}走通了")
    old = sum(row['level'] != 'note' and bool(row.get('before')) and row['kind'] != 'unreached_ending' for row in report['problems'])
    small = sum(row['level'] == 'note' and not row.get('before') for row in report['problems'])
    if old:
        lines.append(f'改之前就有的问题 {old} 个，没有逐条列出')
    if small:
        lines.append(f'另有 {small} 处偶尔取不到目标之类的小毛病，多半不影响玩')
    if report['unseen']:
        lines.append('这几遍没有用到的图：' + '；'.join(report['unseen'][:12]) + (f"；等 {len(report['unseen'])} 张" if len(report['unseen']) > 12 else ''))
    return lines


__all__ = ['compare', 'examine', 'lost', 'told']
