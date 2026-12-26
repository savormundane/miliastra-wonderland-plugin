"""The nodes of server graphs: entities, variables, timers, movers, statuses, skills, bags, screens and results."""
import datetime
import math

from miliastra.play.combat import ALL, FROM_GRAPH
from miliastra.play.machine import act, value
from miliastra.play.space import Mover
from miliastra.play.timers import Sequence
from miliastra.play.values import NOWHERE, Fault, add, equal, facing, joined, sub, turned, unit as one_long, zero
from miliastra.play.world import CHANGED, OF_KIND

GRAPH_CHANGED, SIDE_CHANGED, PRESET_CHANGED = 351, 251, 67
UNDECIDED = 4100


def on(*names, ids=()):
    """A node that does something."""
    return act(*names, side='server', ids=ids)


def ask(*names, ids=()):
    """A node that looks something up."""
    return value(*names, side='server', ids=ids)


def need(unit):
    if unit is None:
        raise Fault('目标实体是空的')
    if not unit.alive:
        raise Fault('目标实体已经不在场上')
    return unit


def player(unit):
    unit = need(unit)
    unit = unit.player if unit.kind == 'character' else unit
    if unit.kind != 'player':
        raise Fault('目标不是玩家')
    return unit


def hero(unit):
    unit = need(unit).here()
    if unit.kind != 'character':
        raise Fault('目标不是角色')
    return unit


def everyone(w, given):
    return [player(one) for one in given]


def given(site, k):
    """Whether something was put into a pin at all."""
    return k in site.node.inputs


# ---- variables ----

@on('设置自定义变量', '原生设置CustomValue')
def _(w, f, site, unit, name, one, _, tells):
    w.change(need(unit), name, one, tells or not given(site, 4))


@ask('获取自定义变量', '原生查询CustomValue')
def _(w, f, site, unit, name, *_):
    held = need(unit).vars
    if name not in held:
        w.missing(f.plan, unit, name)
        return zero(site.outs[0], w.words)
    return held[name]


@ask('查询自定义变量快照')
def _(w, f, site, held, name):
    return held[name] if held and name in held else zero(site.outs[0], w.words)


@on('设置节点图变量')
def _(w, f, site, name, one, tells):
    held = f.inst.variables
    if name not in held:
        raise Fault(f'节点图没有声明变量「{name}」')
    old, held[name] = held[name], one
    if (tells or not given(site, 2)) and not (not isinstance(one, (list, dict)) and equal(old, one)):
        plain = not isinstance(one, (list, dict))
        w.emit(f.inst.unit, GRAPH_CHANGED, f.inst.unit, f.inst.unit.guid, name, old if plain else None, one if plain else None, token=f.inst.plan.variables[name][0])


@ask('获取节点图变量')
def _(w, f, site, name):
    if name not in f.inst.variables:
        raise Fault(f'节点图没有声明变量「{name}」')
    return f.inst.variables[name]


@on('设置预设状态', '设置复杂造物的预设状态值')
def _(w, f, site, unit, number, one):
    old, unit.presets[number] = need(unit).presets.get(number, 0), one
    if old != one:
        w.emit(unit, PRESET_CHANGED if site.name == '设置预设状态' else 799, unit, unit.guid, number, old, one)


ask('获取预设状态', '获取复杂造物的预设状态值')(lambda w, f, site, unit, number: need(unit).presets.get(number, 0))


# ---- entities ----

ask('获取自身实体')(lambda w, f, site: f.inst.unit)


@ask('以GUID查询实体')
def _(w, f, site, guid):
    found = w.units.get(guid)
    return found if found is not None and found.guid == guid else None


ask('以实体查询GUID')(lambda w, f, site, unit: need(unit).guid)
ask('获取实体类型')(lambda w, f, site, unit: OF_KIND[need(unit).kind])
ask('查询实体是否在场')(lambda w, f, site, unit: unit is not None and unit.alive)
ask('获取拥有者实体')(lambda w, f, site, unit: need(unit).owner)
ask('获取实体拥有的实体列表')(lambda w, f, site, unit: [one for one in w.units.values() if one.owner is unit])
ask('获取场上所有实体')(lambda w, f, site: list(w.units.values()))
ask('获取场上指定类型实体')(lambda w, f, site, kind: [one for one in w.units.values() if OF_KIND[one.kind] == kind])
ask('获取场上指定元件ID的实体')(lambda w, f, site, template: [one for one in w.units.values() if one.template == template])
ask('获取指定元件ID的实体列表')(lambda w, f, site, rows, template: [one for one in rows if one and one.template == template])
ask('获取指定类型的实体列表')(lambda w, f, site, rows, kind: [one for one in rows if one and OF_KIND[one.kind] == kind])
ask('获取指定阵营的实体列表')(lambda w, f, site, rows, side: [one for one in rows if one and one.faction == side])
ask('获取指定范围的实体列表')(lambda w, f, site, rows, middle, radius: [one for one in rows if one and one.kind != 'level' and math.dist(one.here().pos, middle) <= radius])
ask('获取单位标签的实体列表')(lambda w, f, site, tag: [one for one in w.units.values() if tag in one.tags])
ask('获取实体单位标签列表')(lambda w, f, site, unit: list(need(unit).tags))
ask('查询实体阵营')(lambda w, f, site, unit: need(unit).faction)
ask('查询阵营是否敌对')(lambda w, f, site, one, two: w.combat.hostile(one, two))


@on('设置实体阵营')
def _(w, f, site, unit, side):
    unit = need(unit)
    for one in dict.fromkeys([unit, *(other for other in (unit.player, unit.character) if other)]):
        old, one.faction = one.faction, side
        if old != side:
            w.emit(one, SIDE_CHANGED, one, one.guid, old, side)


@on('实体添加单位标签')
def _(w, f, site, unit, tag):
    if tag not in need(unit).tags:
        unit.tags.append(tag)


@on('实体移除单位标签')
def _(w, f, site, unit, tag):
    need(unit).tags[:] = [one for one in unit.tags if one != tag]


on('实体清空单位标签')(lambda w, f, site, unit: need(unit).tags.clear())
on('创建实体')(lambda w, f, site, guid, tags: w.bring(guid, tags) and None)


@on('创建元件')
def _(w, f, site, template, pos, rot, owner, follow, own_level, level, tags):
    if template not in w.templates:
        raise Fault(f'关卡里没有编号为 {template} 的元件')
    unit = w.create(template, pos, rot, owner, level if own_level else None, tags)
    return [unit]


@on('创建投射物')
def _(w, f, site, template, pos, rot, owner, target, own_level, level, tags):
    unit = w.skills.shoot(owner or f.inst.unit, template, pos, rot, target)
    unit.owner, unit.tags = owner, unit.tags + list(tags)
    if own_level:
        unit.level = level
    return [unit]


@on('创建元件组')
def _(w, f, site, group, pos, rot, owner, follow, level, tags, own_level):
    rows = w.members(group)
    if rows is None:
        raise Fault(f'关卡里没有编号为 {group} 的元件组')
    made = []
    for ident, template, offset, turn in rows:
        unit = w.create(ident, add(pos, turned(rot, offset)), joined(rot, turn), owner, level if own_level else None, tags)
        if unit is not None:
            unit.template = template
            made.append(unit)
    return [made]


@on('激活/关闭实体布设组')
def _(w, f, site, group, there):
    if group not in w.groups:
        raise Fault(f'关卡里没有索引为 {group} 的实体布设组')
    w.groups[group]['active'] = there
    for guid in w.groups[group]['holds']:
        w.bring(guid) if there else w.remove(w.units.get(guid))


ask('查询当前激活的实体布设组列表')(lambda w, f, site: [ident for ident, row in w.groups.items() if row['active']])
on('销毁实体')(lambda w, f, site, unit: w.remove(need(unit), destroyed=True))
on('移除实体')(lambda w, f, site, unit: w.remove(need(unit)))


# ---- where things are ----

ask('获取实体位置与旋转')(lambda w, f, site, unit: [need(unit).here().pos, unit.here().rot])
for name, way in {'获取实体向前向量': (0.0, 0.0, 1.0), '获取实体向右向量': (1.0, 0.0, 0.0), '获取实体向上向量': (0.0, 1.0, 0.0)}.items():
    ask(name)(lambda w, f, site, unit, way=way: turned(need(unit).here().rot, way))


@ask('查询预设点位置旋转')
def _(w, f, site, number):
    row = w.points.get(number)
    if row is None:
        raise Fault(f'关卡里没有索引为 {number} 的预设点')
    return [row['pos'], row['rot']]


ask('以单位标签获取预设点位列表')(lambda w, f, site, tag: [number for number, row in w.points.items() if tag in row['tags']])


@ask('获取指定路径点信息')
def _(w, f, site, number, k):
    points = w.minds.path(number)
    if not 0 < k <= len(points):
        raise Fault(f'路径 {number} 没有第 {k} 个路点')
    return [points[k - 1], facing(sub(points[k % len(points)], points[k - 1]))]


ask('获得全局路径的路点个数')(lambda w, f, site, number: len(w.minds.path(number)))


@on('传送玩家(超限)', '传送玩家(经典)')
def _(w, f, site, one, pos, rot):
    w.space.teleport(player(one), pos, rot)


ask('查询角色当前移动速度')(lambda w, f, site, unit: w.space.pace(hero(unit)))


# ---- movers ----

@on('添加匀速直线型基础运动器')
def _(w, f, site, unit, name, seconds, velocity):
    w.space.add_mover(Mover(need(unit), name, 'straight', seconds, velocity=velocity))


@on('添加匀速旋转型基础运动器')
def _(w, f, site, unit, name, seconds, speed, axis):
    w.space.add_mover(Mover(need(unit), name, 'spin', seconds, speed=speed, axis=one_long(axis)))


@on('添加朝向目标旋转型基础运动器')
def _(w, f, site, unit, name, seconds, turn):
    w.space.add_mover(Mover(need(unit), name, 'to', seconds, turn=turn))


@on('开启定点运动器')
def _(w, f, site, unit, name, how, speed, goal, turn, keeps_turn, by_time, seconds):
    unit = need(unit)
    if how == 5500:
        w.space.move(unit, goal, None if keeps_turn else turn)
        return
    if by_time != 5601:
        if speed <= 0:
            raise Fault('定点运动器的速度须大于 0')
        seconds = math.dist(goal, unit.pos) / speed
    w.space.add_mover(Mover(unit, name, 'to', seconds, goal=goal, turn=None if keeps_turn else turn))


on('激活实体组件上的基础运动器')(lambda w, f, site, unit, name: w.space.start_mover(need(unit), name))
on('停止并删除基础运动器')(lambda w, f, site, unit, name, every: w.space.stop_mover(need(unit), None if every else name))


@on('暂停基础运动器', '恢复基础运动器')
def _(w, f, site, unit, name):
    if name not in need(unit).movers:
        raise Fault(f'实体上没有基础运动器「{name}」')
    unit.movers[name].paused = site.name == '暂停基础运动器'


@on('激活/关闭跟随运动器')
def _(w, f, site, unit, _, there):
    if not need(unit).follow:
        raise Fault('实体没有跟随运动器组件')
    unit.follow['on'], unit.follow['since'] = there, w.now


@on('以实体切换跟随运动器的目标', '以GUID切换跟随运动器的目标')
def _(w, f, site, unit, target, point, offset, turn, space, mode):
    if not need(unit).follow:
        raise Fault('实体没有跟随运动器组件')
    unit.follow.update(target=w.units.get(target) if isinstance(target, int) else target, offset=offset, turn=turn, space=space, mode=mode or 1100, since=w.now)


ask('获取跟随运动器的目标')(lambda w, f, site, unit: [need(unit).follow and unit.follow['target'], unit.follow['target'].guid if unit.follow and unit.follow['target'] else 0])


# ---- triggers and options ----

on('激活/关闭碰撞触发器')(lambda w, f, site, unit, number, there: w.space.switch_trigger(need(unit), number, there))
ask('获取碰撞触发器内所有实体')(lambda w, f, site, unit, number: [one for one in need(unit).inside.get(number, ()) if one.alive])


@on('激活/关闭碰撞触发源')
def _(w, f, site, unit, _, there):
    need(unit).source_on = there
    w.space.stirred.add(unit)


@on('激活/关闭选项卡')
def _(w, f, site, unit, number, there):
    if number not in need(unit).options:
        raise Fault(f'实体上没有序号为 {number} 的选项')
    unit.options[number] = there


@on('激活/关闭模型显示')
def _(w, f, site, unit, there):
    need(unit).shown = there


@on('激活/关闭原生碰撞')
def _(w, f, site, unit, there):
    need(unit).solid = there


# ---- timers ----

@on('启动定时器')
def _(w, f, site, unit, name, loops, times, context):
    times = [float(one) for one in times]
    if not times or times[0] < 0 or any(b < a for a, b in zip(times, times[1:])):
        raise Fault('定时器序列须是从小到大的秒数')
    if name in need(unit).timers:
        unit.timers.pop(name).stop()
    unit.timers[name] = Sequence(w, unit, name, times, loops, context)


@on('暂停定时器', '恢复定时器', '终止定时器')
def _(w, f, site, unit, name):
    timer = need(unit).timers.get(name)
    if timer is not None:
        {'暂停': timer.pause, '恢复': timer.resume, '终止': timer.stop}[site.name[:2]]()
        if site.name[:2] == '终止':
            del unit.timers[name]


@on('启动全局计时器')
def _(w, f, site, unit, name):
    if not w.start_clock(need(unit), name):
        raise Fault(f'计时器管理里没有「{name}」')


@on('暂停全局计时器', '恢复全局计时器', '终止全局计时器')
def _(w, f, site, unit, name):
    clock = need(unit).clocks.get(name)
    if clock is not None:
        {'暂停': clock.pause, '恢复': clock.resume, '终止': clock.stop}[site.name[:2]]()
        if site.name[:2] == '终止':
            del unit.clocks[name]


@on('增加全局计时器的值')
def _(w, f, site, unit, name, seconds):
    if name not in need(unit).clocks:
        raise Fault(f'实体上没有在走的计时器「{name}」')
    unit.clocks[name].add(seconds)


ask('获取全局计时器当前时间')(lambda w, f, site, unit, name: need(unit).clocks[name].value() if name in need(unit).clocks else 0.0)
ask('查询游戏已进行时间')(lambda w, f, site: int(w.now))
MOMENT = datetime.datetime(2026, 1, 1, 12, tzinfo=datetime.timezone.utc)
ask('查询时间戳（UTC+0时区）')(lambda w, f, site: int(MOMENT.timestamp() + w.now))
ask('查询服务器时区')(lambda w, f, site: 8)


@ask('根据时间戳计算格式化时间')
def _(w, f, site, stamp):
    at = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
    return [at.year, at.month, at.day, at.hour, at.minute, at.second]


ask('根据格式化时间计算时间戳')(lambda w, f, site, *parts: int(datetime.datetime(*parts, tzinfo=datetime.timezone.utc).timestamp()))
ask('根据时间戳计算星期几')(lambda w, f, site, stamp: datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).isoweekday())
ask('查询当前环境时间')(lambda w, f, site: [(w.daytime + w.now * w.day_speed) % 24, int((w.daytime + w.now * w.day_speed) // 24)])


@on('设置当前环境时间')
def _(w, f, site, hour):
    w.daytime = hour - w.now * w.day_speed


@on('设置环境时间流逝速度')
def _(w, f, site, speed):
    w.daytime += w.now * (w.day_speed - speed / 60)
    w.day_speed = speed / 60


# ---- players ----

ask('获取在场玩家实体列表')(lambda w, f, site: list(w.players))
ask('获取指定玩家所有角色实体')(lambda w, f, site, one: [player(one).character])
ask('获取指定玩家的前台角色')(lambda w, f, site, one: player(one).character)
ask('获取角色归属的玩家实体')(lambda w, f, site, unit: unit.player if unit is not None and unit.kind == 'character' else unit if unit is not None and unit.kind == 'player' else None)
ask('根据玩家序号获取玩家GUID')(lambda w, f, site, number: next((one.guid for one in w.players if one.number == number), 0))
ask('根据玩家GUID获取玩家序号')(lambda w, f, site, guid: next((one.number for one in w.players if one.guid == guid), 0))
ask('查询对局游玩方式及人数')(lambda w, f, site: [len(w.players), 5701 if len(w.players) > 1 else 5700])
ask('获取玩家昵称')(lambda w, f, site, one: player(one).name)
ask('获得玩家客户端输入设备类型')(lambda w, f, site, one: 5800)
ask('查询玩家角色是否全部倒下')(lambda w, f, site, one: player(one).character.down)
ask('获取玩家剩余复苏次数')(lambda w, f, site, one: player(one).lives or 0)
ask('获取玩家复苏耗时')(lambda w, f, site, one: int(one.revive_delay if player(one).revive_delay is not None else w.space.revive_rules(one)['delay']))


@on('设置玩家剩余复苏次数')
def _(w, f, site, one, lives):
    player(one).lives = max(0, lives)


@on('设置玩家复苏耗时')
def _(w, f, site, one, seconds):
    player(one).revive_delay = seconds


@on('允许/禁止玩家复苏')
def _(w, f, site, one, may):
    player(one).can_revive = may


@on('激活复苏点', '注销复苏点')
def _(w, f, site, one, number):
    spots = player(one).spots
    if number in spots:
        spots.remove(number)
    if site.name == '激活复苏点':
        spots.append(number)


on('复苏角色', '复苏当前场上角色')(lambda w, f, site, one: w.combat.rise(player(one), here=True))
on('复苏玩家所有角色')(lambda w, f, site, one, costs: w.combat.rise(player(one), spend=costs))
on('击倒玩家所有角色')(lambda w, f, site, one: w.combat.fall(player(one).character, None, FROM_GRAPH))


# ---- fighting ----

@on('发起攻击')
def _(w, f, site, target, coefficient, extra, offset, turn, name, own, by, holder):
    holder = need(holder or f.inst.unit).here()
    row = next((row for row in holder.parts.get('abilities', ()) if row.get('name') == name), None)
    if row is None:
        raise Fault(f'「{holder.name}」上没有能力单元「{name}」')
    row = dict(row)
    if row.get('kind') == 'area_attack' and (any(offset) or any(turn)):
        row['offset_m'], row['rotation_deg'] = add(row.get('offset_m', NOWHERE), offset), add(row.get('rotation_deg', NOWHERE), turn)
    w.skills.do(holder, row, need(target).here(), by.here() if by else None, {'coefficient': coefficient, 'damage': extra} if own else None)


@on('恢复生命')
def _(w, f, site, target, amount, name, own, by):
    holder = f.inst.unit.here()
    row = next((row for row in holder.parts.get('abilities', ()) if row.get('name') == name), None) or {}
    w.combat.heal(need(target), amount if own or not row else row.get('heal', 0), by or holder)


@on('直接恢复生命')
def _(w, f, site, by, target, amount, plain, more, extra, tags):
    w.combat.heal(need(target), amount, by, tags, plain)


@on('损失生命')
def _(w, f, site, target, amount, deadly, stops, lock_stops, shows, by):
    w.combat.lose(need(target), amount, by, deadly or not given(site, 2), not stops, not lock_stops)


@on('添加单位状态')
def _(w, f, site, by, target, status, layers, values):
    return list(w.combat.add(by, need(target), status, layers, values))


@on('移除单位状态')
def _(w, f, site, target, status, how, why, by):
    w.combat.take_off(need(target), status, how or ALL, why, by)


def slot(w, unit, status, number):
    return next((one for one in need(unit).here().statuses if one.id == status and one.slot == number), None)


ask('查询实体是否具有单位状态')(lambda w, f, site, unit, status: any(one.id == status for one in need(unit).here().statuses))
ask('查询单位状态的槽位序号列表')(lambda w, f, site, unit, status: [one.slot for one in need(unit).here().statuses if one.id == status])
ask('根据槽位序号查询单位状态层数')(lambda w, f, site, unit, status, number: getattr(slot(w, unit, status, number), 'count', 0))
ask('根据槽位序号查询单位状态施加者')(lambda w, f, site, unit, status, number: getattr(slot(w, unit, status, number), 'source', None))


def numbers(w, unit):
    unit = need(unit).here()
    return unit, [unit.level, float(unit.health), w.combat.full(unit), w.combat.stat(unit, 'attack'), unit.base['attack']]


@ask('获取角色属性')
def _(w, f, site, unit):
    unit, found = numbers(w, unit)
    return found + [w.combat.stat(unit, 'defence'), unit.base['defence'], 100.0, 100.0, 5200]


@ask('获取物件属性')
def _(w, f, site, unit):
    unit, found = numbers(w, unit)
    return found + [w.combat.stat(unit, 'defence'), unit.base['defence']]


ask('获取造物属性')(lambda w, f, site, unit: numbers(w, unit)[1] + [100.0, 100.0, 5200, 0.0])
ask('获取实体进阶属性')(lambda w, f, site, unit: [.05, .5, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0])
ask('获取实体元素属性')(lambda w, f, site, unit: [0.0] * len(site.outs))
ask('查询实体的元素附着状态')(lambda w, f, site, unit: [False] * len(site.outs))


# ---- hate ----

on('设置指定实体的仇恨值')(lambda w, f, site, target, owner, amount: w.combat.set_hate(need(owner), need(target), amount))
on('将目标实体移除出仇恨列表')(lambda w, f, site, target, owner: w.combat.forget(need(owner), need(target).here()))
on('清空指定目标的仇恨列表')(lambda w, f, site, owner: w.combat.calm(need(owner)))
on('嘲讽目标')(lambda w, f, site, by, target: w.combat.taunt(need(by), need(target)))
ask('查询指定实体的仇恨值')(lambda w, f, site, target, owner: int(need(owner).hate.get(need(target).here(), 0)))
ask('查询指定实体的仇恨倍率')(lambda w, f, site, target: 1.0)
ask('查询全局仇恨转移倍率')(lambda w, f, site: float(w.settings.get('hate_moves', 1.2)))
ask('获取指定实体的仇恨目标', '获取造物当前目标')(lambda w, f, site, owner: need(owner).prey)
ask('获取目标所在仇恨列表的拥有者列表')(lambda w, f, site, target: [one for one in w.units.values() if need(target).here() in one.hate])
ask('获取以目标为仇恨目标的拥有者列表')(lambda w, f, site, target: [one for one in w.units.values() if one.prey is need(target).here()])
ask('获取指定实体的仇恨列表', '获取默认模式的造物仇恨列表')(lambda w, f, site, owner: list(need(owner).hate))
ask('查询指定实体是否已入战')(lambda w, f, site, unit: w.combat.in_fight(need(unit)))


@on('切换造物巡逻模板')
def _(w, f, site, unit, number):
    if not any(row.get('number') == number for row in need(unit).parts.get('patrols', ())):
        raise Fault(f'造物上没有序号为 {number} 的巡逻模板')
    unit.patrol = number


@ask('获取当前造物的巡逻模板')
def _(w, f, site, unit):
    number = getattr(need(unit), 'patrolling', None) or unit.patrol or 1
    row = next((row for row in unit.parts.get('patrols', ()) if row.get('number') == number), {})
    return [number, row.get('path', 0), getattr(unit, 'waypoint', 0) + 1]


# ---- classes and skills ----

ask('查询玩家职业')(lambda w, f, site, one: player(one).job)
ask('查询玩家职业的等级')(lambda w, f, site, one, job: one.job_level if player(one).job == job or not job else 0)
on('更改玩家职业')(lambda w, f, site, one, job, how: w.skills.become(player(one), job, keep=how == 2821))
on('更改玩家当前职业等级')(lambda w, f, site, one, level: w.skills.level(player(one), level))


@on('提升玩家当前职业经验')
def _(w, f, site, one, points):
    w.skills.learn(player(one), points)


def held_in(unit, slot):
    return hero(unit).skills.get(slot, [])


def top(unit, slot):
    found = held_in(unit, slot)
    if not found:
        raise Fault('这个技能槽位上没有技能')
    return found[0]


on('添加角色技能')(lambda w, f, site, unit, skill, slot, how: [w.skills.give(hero(unit), skill, slot, how or 2810)])


@on('以ID删除角色技能')
def _(w, f, site, unit, skill):
    for slot, rows in hero(unit).skills.items():
        rows[:] = [one for one in rows if one.config != skill]


@on('以槽位删除角色技能')
def _(w, f, site, unit, slot):
    hero(unit).skills[slot] = held_in(unit, slot)[1:]


@on('初始化角色技能')
def _(w, f, site, unit, slot):
    from miliastra.play.skills import SLOTS

    word = next((word for word, number in SLOTS.items() if number == slot), None)
    skill = ((w.config('class', player(unit).job) or {}).get('skills') or {}).get(word)
    if skill:
        hero(unit).skills[slot] = []
        w.skills.give(hero(unit), skill, slot)


ask('查询角色技能')(lambda w, f, site, unit, slot: held_in(unit, slot)[0].config if held_in(unit, slot) else 0)
ask('以技能实例ID查询技能配置ID')(lambda w, f, site, unit, ident: w.skills.find(hero(unit), ident).config)
ask('以技能配置ID查询所有技能实例ID')(lambda w, f, site, unit, skill: [one.id for one in w.skills.every(hero(unit)) if one.config == skill])
ask('以技能槽位查询所有技能实例ID')(lambda w, f, site, unit, slot: [one.id for one in held_in(unit, slot)])
ask('以技能槽位和技能配置ID查询技能实例ID')(lambda w, f, site, unit, slot, skill: next((one.id for one in held_in(unit, slot) if one.config == skill), 0))
ask('查询技能属性组值')(lambda w, f, site, unit, group: float((w.config('skill_group', group) or {}).get('value', 0)))
on('增加技能资源量')(lambda w, f, site, unit, resource, amount: w.bags.add_resource(need(unit), resource, amount))
on('设置技能资源量')(lambda w, f, site, unit, resource, amount: w.bags.add_resource(need(unit), resource, amount, put=True))


def wait(w, held, seconds, most):
    full = (w.config('skill', held.config) or {}).get('cooldown_seconds', 0)
    seconds = min(seconds, full) if most and full else seconds
    held.ready, held.stock = w.now + max(0.0, seconds), 0 if seconds > 0 else None


on('设置角色技能冷却')(lambda w, f, site, unit, slot, seconds, most: wait(w, top(unit, slot), seconds, most))
on('增加角色技能冷却')(lambda w, f, site, unit, slot, seconds, most: wait(w, top(unit, slot), max(0.0, top(unit, slot).ready - w.now) + seconds, most))
on('按最大冷却时间比例设置技能冷却')(lambda w, f, site, unit, slot, share, most: wait(w, top(unit, slot), share * (w.config('skill', top(unit, slot).config) or {}).get('cooldown_seconds', 0), most))
on('设置指定技能实例冷却')(lambda w, f, site, unit, ident, seconds, most: wait(w, w.skills.find(hero(unit), ident), seconds, most))
on('增加指定技能实例冷却')(lambda w, f, site, unit, ident, seconds, most: wait(w, w.skills.find(hero(unit), ident), max(0.0, w.skills.find(hero(unit), ident).ready - w.now) + seconds, most))


@on('施放指定槽位面板技能')
def _(w, f, site, unit, slot, checks):
    w.skills.use(hero(unit), top(unit, slot))


on('施放指定技能实例')(lambda w, f, site, unit, ident, checks: w.skills.use(hero(unit), w.skills.find(hero(unit), ident)) and None)


@on('创建自定义技能实例')
def _(w, f, site, unit, skill):
    w.skills.give(hero(unit), skill, 0, 2811)
    return [hero(unit).skills[0][0].id]


def unbind(unit, held):
    for rows in unit.skills.values():
        if held in rows:
            rows.remove(held)


@on('绑定自定义技能实例到指定槽位')
def _(w, f, site, unit, ident, slot, how):
    held, old = w.skills.find(hero(unit), ident), held_in(unit, slot)
    unbind(hero(unit), held)
    hero(unit).skills[slot] = [held] + (list(old) if how == 2811 else [])
    held.slot = slot
    if how == 2812:
        hero(unit).skills.setdefault(0, []).extend(old)
    return [old[0].id if old else 0]


@on('解绑技能实例', '销毁自定义技能实例')
def _(w, f, site, unit, ident):
    held = w.skills.find(hero(unit), ident)
    unbind(hero(unit), held)
    if site.name == '解绑技能实例':
        hero(unit).skills.setdefault(0, []).append(held)


@on('解绑槽位上的所有技能实例')
def _(w, f, site, unit, slot):
    rows = hero(unit).skills.pop(slot, [])
    hero(unit).skills.setdefault(0, []).extend(rows)
    return [[one.id for one in rows]]


# ---- bags, money and equipment ----

on('增加背包道具数量')(lambda w, f, site, unit, item, amount: w.bags.add(need(unit), item, amount))
on('增加背包货币数量')(lambda w, f, site, unit, money, amount: w.bags.pay(need(unit), money, amount))
ask('获取背包道具数量')(lambda w, f, site, unit, item: w.bags.count(need(unit), item))
ask('获取背包货币数量')(lambda w, f, site, unit, money: w.bags.holder(need(unit)).money[money])
ask('获取背包所有基础道具')(lambda w, f, site, unit: {item: n for item, n in w.bags.holder(need(unit)).items.items() if n})
ask('获取背包所有货币')(lambda w, f, site, unit: {money: n for money, n in w.bags.holder(need(unit)).money.items() if n})
ask('获取背包所有装备')(lambda w, f, site, unit: w.bags.owned(w.bags.holder(need(unit))))
ask('获取背包容量')(lambda w, f, site, unit: w.bags.holder(need(unit)).room)


@on('增加背包最大容量')
def _(w, f, site, unit, amount):
    w.bags.holder(need(unit)).room += amount


def affix(w, index, number):
    rows = w.bags.piece(index)['affixes']
    if not 0 < number <= len(rows):
        raise Fault(f'装备只有 {len(rows)} 条词条，没有第 {number} 条')
    return rows[number - 1]


@on('装备添加词条', '装备指定序号添加词条')
def _(w, f, site, index, ident, *rest):
    place, (own, number) = (rest[0], rest[1:]) if len(rest) == 3 else (None, rest)
    rows = w.bags.piece(index)['affixes']
    rows.insert(len(rows) if place is None else max(0, place - 1), [ident, number if own else w.bags._roll(ident)])


on('移除装备词条')(lambda w, f, site, index, number: w.bags.piece(index)['affixes'].remove(affix(w, index, number)))


@on('设置装备词条值')
def _(w, f, site, index, number, one):
    row = affix(w, index, number)
    old, row[1] = row[1], one
    piece = w.bags.piece(index)
    w.bags.tell(piece['owner'], piece['config'], 680, piece['owner'], piece['owner'].guid, index, number, old, one)


ask('获取装备词条列表')(lambda w, f, site, index: list(range(1, len(w.bags.piece(index)['affixes']) + 1)))
ask('获取装备词条配置ID')(lambda w, f, site, index, number: affix(w, index, number)[0])
ask('获取装备词条数值')(lambda w, f, site, index, number: float(affix(w, index, number)[1]))
ask('根据装备索引查询装备配置ID')(lambda w, f, site, index: w.bags.piece(index)['config'])
ask('查询装备标签列表')(lambda w, f, site, index: list((w.config('equipment', w.bags.piece(index)['config']) or {}).get('tags', ())))
on('替换装备到指定栏位')(lambda w, f, site, unit, row, column, index: w.bags.wear(need(unit), index, (row, column)))
ask('获取指定装备栏位的装备索引')(lambda w, f, site, unit, row, column: next((k for k in w.bags.owned(w.bags.holder(need(unit))) if w.bags.piece(k)['spot'] == (row, column)), 0))


@on('卸下指定槽位装备')
def _(w, f, site, unit, row, column):
    holder = w.bags.holder(need(unit))
    for index in w.bags.owned(holder):
        if w.bags.piece(index)['spot'] == (row, column):
            w.bags.strip(holder, index)


on('触发战利品掉落')(lambda w, f, site, unit, how: w.bags.drop_loot(need(unit)))


@on('设置战利品掉落内容')
def _(w, f, site, unit, content):
    need(unit).drops = dict(content)


@on('增加掉落物组件道具数量', '增加掉落物组件货币数量')
def _(w, f, site, unit, what, amount):
    need(unit).pile[what] = max(0, unit.pile[what] + amount)


ask('获取掉落物组件道具数量', '获取掉落物组件货币数量')(lambda w, f, site, unit, what: need(unit).pile[what])
ask('获取掉落物组件所有道具')(lambda w, f, site, unit: {what: n for what, n in need(unit).pile.items() if not w.bags.is_money(what)})
ask('获取掉落物组件所有货币')(lambda w, f, site, unit: {what: n for what, n in need(unit).pile.items() if w.bags.is_money(what)})


@on('设置背包掉落道具/货币数量', '设置背包道具掉落内容')
def _(w, f, site, unit, what, *rest):
    pile = dict(what) if isinstance(what, dict) else {what: rest[0]}
    holder = w.bags.holder(need(unit))
    left = w.create(10007002, unit.here().pos)
    if left is None:
        return
    for one, amount in pile.items():
        w.bags.pay(holder, one, -amount) if w.bags.is_money(one) else w.bags.add(holder, one, -amount)
        left.pile[one] += amount


# ---- shops ----

@on('打开商店')
def _(w, f, site, one, unit, number):
    w.bags.shop(need(unit), number)
    w.screens[player(one)].shop = unit, number


@on('关闭商店')
def _(w, f, site, one):
    w.screens[player(one)].shop = None


@on('向自定义商店出售表中新增商品')
def _(w, f, site, unit, number, item, price, tab, limited, left, order, on_sale):
    goods = w.bags.shop(need(unit), number)['goods']
    goods[max(goods, default=0) + 1] = {'item': item, 'price': dict(price), 'on_sale': on_sale, 'left': left if limited else None, 'tab': tab, 'order': order}
    return [max(goods)]


@on('设置自定义商店商品出售信息')
def _(w, f, site, unit, number, good, item, price, tab, limited, left, order, on_sale):
    w.bags.shop(need(unit), number)['goods'][good] = {'item': item, 'price': dict(price), 'on_sale': on_sale, 'left': left if limited else None, 'tab': tab, 'order': order}


on('从自定义商店出售表中移除商品')(lambda w, f, site, unit, number, good: w.bags.shop(need(unit), number)['goods'].pop(good, None) and None)
ask('查询自定义商店商品出售列表')(lambda w, f, site, unit, number: list(w.bags.shop(need(unit), number)['goods']))


@ask('查询自定义商店商品出售信息')
def _(w, f, site, unit, number, good):
    row = w.bags.shop(need(unit), number)['goods'].get(good)
    if row is None:
        raise Fault(f'商店里没有序号为 {good} 的商品')
    return [row['item'], dict(row['price']), row['tab'], row['left'] is not None, row['left'] or 0, row['order'], row['on_sale']]


@on('向背包商店出售表中新增商品', '设置背包商店商品出售信息')
def _(w, f, site, unit, number, item, price, tab, order, on_sale):
    w.bags.shop(need(unit), number)['from_bag_goods'][item] = {'price': dict(price), 'tab': tab, 'order': order, 'on_sale': on_sale}


on('从背包商店出售表中移除商品')(lambda w, f, site, unit, number, item: w.bags.shop(need(unit), number)['from_bag_goods'].pop(item, None) and None)
ask('查询背包商店物品出售列表')(lambda w, f, site, unit, number: list(w.bags.shop(need(unit), number)['from_bag_goods']))


@ask('查询背包商店商品出售信息')
def _(w, f, site, unit, number, item):
    row = w.bags.shop(need(unit), number)['from_bag_goods'].get(item, {'price': {}, 'order': 0, 'on_sale': False})
    return [dict(row['price']), row['order'], row['on_sale']]


@on('向物品收购表中新增物品', '设置物品收购表中道具收购信息')
def _(w, f, site, unit, number, item, price, on_sale):
    w.bags.shop(need(unit), number)['buys'][item] = {'price': dict(price), 'on_sale': on_sale}


on('从物品收购表中移除物品')(lambda w, f, site, unit, number, item: w.bags.shop(need(unit), number)['buys'].pop(item, None) and None)
ask('查询商店收购物品列表')(lambda w, f, site, unit, number: list(w.bags.shop(need(unit), number)['buys']))


@ask('查询商店物品收购信息')
def _(w, f, site, unit, number, item):
    row = w.bags.shop(need(unit), number)['buys'].get(item, {'price': {}, 'on_sale': False})
    return [dict(row['price']), row['on_sale']]


# ---- the screen ----

@on('设置界面控件(组)状态')
def _(w, f, site, one, control, state):
    w.screens[player(one)].set_state(control, state)


@on('激活控件组库内界面控件组')
def _(w, f, site, one, control):
    screen = w.screens[player(one)]
    screen.set_state(control, 1901)
    screen.added.add(control)


@on('移除控件组库内界面控件组')
def _(w, f, site, one, control):
    w.screens[player(one)].added.discard(control)


@on('切换当前界面布局')
def _(w, f, site, one, layout):
    screen = w.screens[player(one)]
    if not screen.controls.get(layout, {}).get('layout'):
        raise Fault(f'没有索引为 {layout} 的界面布局')
    screen.layout = layout


ask('获取玩家当前界面布局')(lambda w, f, site, one: w.screens[player(one)].layout)


@on('唤起卡牌选择器')
def _(w, f, site, one, index, seconds, results, shown, least, most, *rest):
    w.screens[player(one)].ask(index, seconds, list(results), list(shown), least, most, list(rest[3]) if len(rest) > 3 else [])


@on('关闭卡牌选择器')
def _(w, f, site, one, index):
    screen = w.screens[player(one)]
    for choice in [choice for choice in screen.cards if choice.index == index]:
        screen.answer(choice, [], 3505)


@on('唤起悬浮交互页')
def _(w, f, site, one, index, rows):
    w.screens[player(one)].pages[index] = {key: list(held) for key, held in rows.items()}


on('关闭悬浮交互页')(lambda w, f, site, one, index: w.screens[player(one)].pages.pop(index, None) and None)


@on('更新悬浮交互页列表数据')
def _(w, f, site, one, number, rows, first):
    for page in w.screens[player(one)].pages.values():
        if number in page:
            page[number] = list(rows)


# ---- results ----

on('结算关卡')(lambda w, f, site, *_: w.end('结算关卡'))


@on('设置玩家结算成功状态')
def _(w, f, site, one, state):
    w.results[player(one)] = state


@on('设置阵营结算成功状态')
def _(w, f, site, side, state):
    w.team_results[side] = state


ask('获取玩家结算成功状态')(lambda w, f, site, one: w.results.get(player(one), UNDECIDED))
ask('获取阵营结算成功状态')(lambda w, f, site, side: w.team_results.get(side, UNDECIDED))


@on('设置玩家结算排名数值', '设置阵营结算排名数值')
def _(w, f, site, one, number):
    w.ranks[one if isinstance(one, int) else player(one)] = number


ask('获取玩家结算排名数值', '获取阵营结算排名数值')(lambda w, f, site, one: w.ranks.get(one if isinstance(one, int) else player(one), 0))


@on('设置玩家结算计分板展示数据')
def _(w, f, site, one, order, name, shown):
    w.scores.setdefault(player(one), {})[order] = name, shown


@on('以整数设置玩家排行榜分数', '以浮点数设置玩家排行榜分数', '更新玩家排行榜分数')
def _(w, f, site, numbers, score, board):
    for one in w.players:
        if one.number in numbers:
            w.boards.setdefault(board, {})[one] = score


on('设置玩家逃跑合法性')(lambda w, f, site, one, may: setattr(player(one), 'may_leave', may))
ask('获取玩家逃跑合法性')(lambda w, f, site, one: getattr(player(one), 'may_leave', True))


# ---- counters: achievements and tasks ----

def goal(kind):
    def full(w, unit, number, count):
        row = w.config('achievement', number) if kind == 'achievement' else None
        return count >= (row or {}).get('goal', 1)
    return full


@on('设置成就进度计数', '增加成就进度计数', '设置任务计数', '增加任务计数')
def _(w, f, site, unit, number, count):
    key = need(unit), site.name[2:4], number
    w.counts[key] = count if site.name.startswith('设置') else w.counts[key] + count


ask('查询成就是否完成')(lambda w, f, site, unit, number: goal('achievement')(w, unit, number, w.counts[need(unit), '成就', number]))
ask('查询指定任务是否完成')(lambda w, f, site, unit, number: goal('task')(w, unit, number, w.counts[need(unit), '任务', number]))
ask('查询指定任务计数')(lambda w, f, site, unit, number: w.counts[need(unit), '任务', number])
on('转发事件')(lambda w, f, site, unit: w.forward(f.inst, need(unit)))
ask('获取玩家段位信息')(lambda w, f, site, one: [0, 0, 0, 0])


# ---- what only shows, sounds or belongs to the platform: it is taken note of and nothing else happens ----

@on('播放限时特效', '清除循环特效', '根据特效资产清除特效', '激活/关闭原生碰撞可攀爬性', '激活/关闭额外碰撞', '激活/关闭额外碰撞可攀爬性', '激活/关闭原生推挤碰撞', '激活/关闭额外推挤碰撞',
    '激活/关闭寻路阻挡功能', '激活/关闭寻路阻挡', '激活/关闭光标碰撞盒', '切换主镜头模板', '激活实体镜头', '停用实体镜头', '激活注目镜头', '停止注目镜头', '激活屏幕震动', '设置玩家镜头跟随实体', '重置玩家镜头跟随实体',
    '关闭指定音效播放器', '启动/暂停指定音效播放器', '调整指定音效播放器', '启动/暂停玩家背景音乐', '调整玩家背景音乐音量', '设置玩家背景音乐', '玩家播放单次2D音效', '添加实体生效铭牌', '删除实体生效铭牌', '设置实体生效铭牌',
    '切换生效的文本气泡', '设置小地图缩放', '设置小地图标识生效状态', '设置可见小地图标识的玩家列表', '设置追踪小地图标识的玩家列表', '设置小地图标识的玩家标记', '切换自定义地图', '设置环境配置', '开关实体光源', '播放界面动效控件',
    '修改模型颜色和材质', '修改物件模型参数配置', '更新消息队列', '切换战斗文字提示过滤模板', '设置角色扰动装置', '激活/关闭角色扰动装置', '设置造物扰动装置', '设置扫描标签的规则', '设置扫描组件的生效扫描标签序号',
    '设置聊天频道开关', '设置玩家频道权限', '设置玩家当前频道', '设置玩家聊天语音范围', '设置玩家聊天文字权限', '设置玩家聊天语音权限', '设置玩家光标是否常驻', '设置玩家光标点击可选取目标', '设置玩家光标是否穿透UI控件',
    '打开礼盒界面', '设置玩家段位变化分数', '切换玩家竞技段位生效的计分组', '设置角色元素能量', '增加角色元素能量')
def _(w, f, site, first, *_):
    if site.node.row['in'] and first is None and site.node.row['in'][0][1] == 'Ety':
        raise Fault('目标实体是空的')


@on('挂载循环特效', '添加音效播放器')
def _(w, f, site, *given):
    if (given[1] if site.name == '挂载循环特效' else given[0]) is None:
        raise Fault('目标实体是空的')
    w.serial += 1
    return [w.serial]


__all__ = ['CHANGED']
