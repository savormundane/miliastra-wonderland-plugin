"""The nodes of client graphs: skills, filters and what a creature with graphs of its own decides.

A graph that says whether something fits is asked with the unit it stands on as itself and the other one as its target.
"""
import math

from miliastra.play.machine import act, flow, value
from miliastra.play.minds import RUN, WALK
from miliastra.play.server_nodes import need, player
from miliastra.play.skills import CALLED, KINDS, element_word
from miliastra.play.space import TARGETS, hurt_body, near_line
from miliastra.play.values import NOWHERE, Fault, add, back, facing, flat, sub, times, turned, unit as one_long, zero
from miliastra.play.world import OF_KIND

HATED, SELF, LEVEL = 6000, 6003, 6007
FAR = 30.0                      # where somebody without a target aims


def on(*names, ids=()):
    return act(*names, side='client', ids=ids)


def ask(*names, ids=()):
    return value(*names, side='client', ids=ids)


def aimed(f):
    held = f.inst.context or {}
    return held.get('target')


def who(w, f, given):
    """The unit a pin names: some nodes of creatures take a word for it."""
    if isinstance(given, int):
        given = {HATED: aimed(f), SELF: f.inst.unit, LEVEL: w.level}.get(given)
    return need(given)


def named(site, given):
    return {row[0]: one for row, one in zip(site.node.row['in'], given)}


ask('获取自身实体')(lambda w, f, site: f.inst.unit)
ask('获取当前角色')(lambda w, f, site: (f.inst.context or {}).get('viewer') or f.inst.unit)
ask('获取目标实体')(lambda w, f, site: aimed(f))
ask('获取关卡实体')(lambda w, f, site: w.level)
ask('获取单位攻击目标', '获取造物当前目标', '获取指定实体的仇恨目标')(lambda w, f, site, unit: need(unit).prey if unit.kind != 'character' else (f.inst.context or {}).get('target') if unit is f.inst.unit else None)


@ask('获取自定义变量')
def _(w, f, site, unit, name):
    held = who(w, f, unit).vars
    if name not in held:
        w.missing(f.plan, who(w, f, unit), name)
        return zero(site.outs[0], w.words)
    return held[name]


ask('以GUID查询实体')(lambda w, f, site, guid: next((unit for unit in (w.units.get(guid),) if unit is not None and unit.guid == guid), None))
ask('以实体查询GUID')(lambda w, f, site, unit: need(unit).guid)
ask('获取指定玩家的角色实体', '获取指定玩家的前台角色')(lambda w, f, site, one: player(one).character)
ask('获取玩家的角色列表')(lambda w, f, site, one: [player(one).character])
ask('获取角色归属的玩家实体')(lambda w, f, site, unit: player(unit))
ask('获取在场玩家实体列表')(lambda w, f, site: list(w.players))
ask('获取预设状态', '获取物件预设状态', '查询复杂造物的预设状态值')(lambda w, f, site, unit, number: who(w, f, unit).presets.get(number, 0))
ask('获取自身预设状态值')(lambda w, f, site, number: f.inst.unit.presets.get(number, 0))
ask('查询实体阵营')(lambda w, f, site, unit: who(w, f, unit).faction)
ask('查询阵营是否敌对')(lambda w, f, site, one, two: w.combat.hostile(one, two))
ask('获取实体位置')(lambda w, f, site, unit: who(w, f, unit).here().pos)
ask('获取实体旋转')(lambda w, f, site, unit: who(w, f, unit).here().rot)
ask('获取实体的类型')(lambda w, f, site, unit: OF_KIND[who(w, f, unit).kind])
ask('获取实体的单位标签列表')(lambda w, f, site, unit: list(need(unit).tags))
ask('获取单位标签的实体列表')(lambda w, f, site, tag: [unit for unit in w.units.values() if tag in unit.tags])
ask('获取子实体列表')(lambda w, f, site, unit: [one for one in w.units.values() if one.owner is need(unit)])
ask('获取碰撞触发器内所有实体')(lambda w, f, site, unit, number: [one for one in need(unit).inside.get(number, ()) if one.alive])
ask('实体是否携带指定单位状态')(lambda w, f, site, unit, status: any(one.id == status for one in need(unit).here().statuses))
ask('获取实体类型列表', '获取射线筛选类型列表')(lambda w, f, site, count, *rows: list(rows[:count]))
ask('获得玩家客户端输入设备类型')(lambda w, f, site: 5800)
ask('获取当前客户端时间')(lambda w, f, site: w.now)
ask('获取当前客户端时间（高精度）')(lambda w, f, site: [int(w.now), int(w.now * 1000) % 1000])
ask('获取玩家移动输入')(lambda w, f, site: [0.0, 1.0 if f.inst.unit in w.space.walkers else 0.0])


@ask('查询实体是否在场')
def _(w, f, site, unit):
    try:
        return who(w, f, unit).alive
    except Fault:
        return False


# ---- aiming ----

def ahead(w, f):
    """Where somebody looks: at what the skill is aimed at, or straight on."""
    unit, held = f.inst.unit.here(), f.inst.context or {}
    eye = add(unit.pos, (0, 1.4 * unit.scale, 0))
    target = held.get('target')
    goal = held.get('aim') or (add(target.here().pos, (0, .9, 0)) if target is not None and target.alive else None)
    return eye, one_long(sub(goal, eye)) if goal and math.dist(goal, eye) > 1e-6 else turned(unit.rot, (0.0, 0.0, 1.0))


ask('获取镜头朝向')(lambda w, f, site: ahead(w, f)[1])
ask('获取目标挂接点位置')(lambda w, f, site, unit, name: w.skills.point(need(unit), name)[0])
ask('获取目标挂接点旋转')(lambda w, f, site, unit, name: w.skills.point(need(unit), name)[1])


def ray(w, unit, start, way, far, camp, kinds):
    """The first unit on a line: (place, unit)."""
    end, best = add(start, times(one_long(way), far)), None
    wanted = [KINDS.get(kind, kind) for kind in kinds] or TARGETS
    for one in w.units.values():
        if one is unit or one.kind not in wanted or not w.combat.can_be_hit(one) or not w.combat.fits(unit, one, camp):
            continue
        for point, thick in hurt_body(one):
            if near_line(start, end, point) <= thick and (best is None or math.dist(start, point) < best[0]):
                best = math.dist(start, point), point, one
    return (best[1], best[2]) if best else (end, None)


@ask('镜头朝向检测数据')
def _(w, f, site, camp, start, near, far):
    eye, way = ahead(w, f)
    place, _ = ray(w, f.inst.unit.here(), eye, way, far or FAR, camp, ())
    if math.dist(place, eye) < near:
        place = add(eye, times(way, near))
    return [facing(sub(place, start)) if math.dist(place, start) > 1e-6 else f.inst.unit.rot, place]


value('镜头朝向检测数据', side='client')


@ask('获取射线检测结果')
def _(w, f, site, unit, start, way, far, camp, kinds, _):
    place, hit = ray(w, who(w, f, unit).here(), start, way, far, camp, kinds)
    return [place, hit if site.outs[1] == 'Ety' else hit is not None]


@ask('筛选球体范围内的实体列表', '筛选方形范围内的实体列表')
def _(w, f, site, *given):
    held = named(site, given)
    middle, me = held['中心位置'], f.inst.unit.here()
    found = []
    for one in w.units.values():
        if one.kind not in TARGETS or not one.alive or one.down:
            continue
        for point, thick in hurt_body(one):
            away = sub(point, middle)
            if '半径' in held:
                inside = math.hypot(*away) <= held['半径'] + thick
            else:
                away = back((0.0, me.rot[1], 0.0), away)
                inside = all(abs(part) <= size / 2 + thick for part, size in zip(away, (held['宽度'], held['高度'], held['长度'])))
            if inside:
                found.append(one)
                break
    if held['筛选规则'] == 1000003:
        found.sort(key=lambda one: math.dist(one.pos, middle))
    elif held['筛选规则'] == 1000002:
        w.rng.shuffle(found)
    return found[:held['筛选数量上限']] if held['筛选数量上限'] > 0 else found


# ---- what a skill does ----

@on('通知服务器节点图')
def _(w, f, site, *words):
    unit = f.inst.unit
    w.emit(unit, CALLED, unit, unit.guid, *words)


@on('玩家转向')
def _(w, f, site, how):
    unit, target = f.inst.unit.here(), aimed(f)
    if how in (2900, 2902, 2903, 2905) and target is not None and target.alive:
        w.space.move(unit, unit.pos, facing((target.here().pos[0] - unit.pos[0], 0.0, target.here().pos[2] - unit.pos[2])))


on('玩家转向指定朝向', '造物转向指定朝向')(lambda w, f, site, way: w.space.move(f.inst.unit, f.inst.unit.here().pos, facing(way)))


@on('设置自身攻击目标')
def _(w, f, site, target, turns):
    if f.inst.context is not None:
        f.inst.context['target'] = target
    if turns and target is not None:
        unit = f.inst.unit.here()
        w.space.move(unit, unit.pos, facing((target.pos[0] - unit.pos[0], 0.0, target.pos[2] - unit.pos[2])))


@on('重置技能目标')
def _(w, f, site):
    if f.inst.context is not None:
        f.inst.context['target'] = None


STRIKES = ('特定位置打攻击盒', '特定位置打球形攻击盒', '特定位置打矩形攻击盒', '特定位置打扇形攻击盒', '指定挂接点打攻击盒', '指定挂接点打球形攻击盒', '指定挂接点打矩形攻击盒', '指定挂接点打扇形攻击盒')


@on(*STRIKES)
def _(w, f, site, *given):
    held, unit = named(site, given), f.inst.unit.here()
    shape = next((number for word, number in (('球形', 401), ('矩形', 400), ('扇形', 402)) if word in site.name), held['攻击盒类型'] or 400)
    middle, turn = (held['位置'], held['旋转']) if '位置' in held else w.skills.point(unit, held['挂接点名称'], held['挂接点偏移'], held['挂接点旋转'])
    size = {'box': held['攻击盒为长方体时的缩放'], 'radius': held['攻击盒为扇形时的扇半径'] if shape == 402 else held['攻击盒为球体时的半径'], 'height': held['攻击盒为扇形时的高度'],
            'angle': held['攻击盒为扇形时的扇角度'], 'inner': held['攻击盒为扇形时的内半径']}
    damage = {'coefficient': held['伤害系数'], 'damage': held['伤害增量'], 'element': element_word(held['元素类型']), 'element_strength': held['元素攻击强效'], 'absolute': held['是否是绝对伤害'],
              'tags': held['攻击标签列表'], 'hate': held['本次攻击的仇恨倍率'], 'more_hate': held['本次攻击的仇恨增量'], 'level': max(0, held['受击等级'] - 3900)}
    w.skills.swing(unit, middle, turn, shape, size, damage, held['目标阵营筛选'], held['攻击盒实体类型筛选列表'])


@on('定点发射投射物')
def _(w, f, site, template, pos, rot, target, side):
    w.skills.shoot(f.inst.unit.here(), template, pos, rot, target, side)


@on('定点位移')
def _(w, f, site, seconds, fading, speed, goal, stops):
    unit = f.inst.unit.here()
    away, reach = math.dist(goal, unit.pos), speed * (seconds + fading / 2)
    if away > 1e-6:
        w.space.move(unit, goal if reach >= away else add(unit.pos, times(sub(goal, unit.pos), reach / away)))


on('复杂造物瞬移', '角色闪现')(lambda w, f, site, goal, turn: w.space.move(f.inst.unit, goal, turn if site.name == '复杂造物瞬移' else facing(turn)))


@on('复杂造物定点位移')
def _(w, f, site, goal, seconds, most, ignores):
    unit = f.inst.unit
    away = math.dist(goal, unit.pos)
    goal = goal if away <= most or not most else add(unit.pos, times(sub(goal, unit.pos), most / away))
    w.space.walk(unit, goal, away / max(seconds, .1), .1)


@on('添加单位状态')
def _(w, f, site, target, layers, status):
    w.combat.add(f.inst.unit, need(target), status, layers)


on('移除单位状态')(lambda w, f, site, target, status: w.combat.take_off(need(target), status, by=f.inst.unit))


@on('角色恢复生命值', '造物恢复生命值')
def _(w, f, site, target, amount, of_own, of_target, of_left, of_attack, hides, plain, tags, *_):
    unit, target = f.inst.unit.here(), need(target).here()
    amount += of_own * w.combat.full(unit) + of_target * w.combat.full(target) + of_left * target.health + of_attack * w.combat.stat(unit, 'attack')
    w.combat.heal(target, amount, unit, tags, plain)


on('设置指定实体的仇恨值')(lambda w, f, site, target, owner, amount: w.combat.set_hate(need(owner), need(target), amount))
on('增加指定实体的仇恨值')(lambda w, f, site, target, owner, amount: w.combat.set_hate(need(owner), need(target), need(owner).hate.get(need(target).here(), 0) + amount))
on('按比例设置指定实体的仇恨值')(lambda w, f, site, target, owner, share: w.combat.set_hate(need(owner), need(target), need(owner).hate.get(need(target).here(), 0) * share))
on('清空指定实体的仇恨列表')(lambda w, f, site, owner: w.combat.calm(need(owner)))
on('将目标实体移除出仇恨列表')(lambda w, f, site, target, owner: w.combat.forget(need(owner), need(target).here()))
on('嘲讽目标')(lambda w, f, site, by, target: w.combat.taunt(need(by), need(target)))
ask('获取指定实体的仇恨列表')(lambda w, f, site, owner: list(need(owner).hate))
ask('查询指定实体是否入战')(lambda w, f, site, unit: w.combat.in_fight(need(unit)))
ask('查询自身是否已入战')(lambda w, f, site: w.combat.in_fight(f.inst.unit))
on('施放指定技能实例')(lambda w, f, site, ident, checks: w.skills.use(f.inst.unit, w.skills.find(f.inst.unit, ident)) and None)
ask('根据技能实例ID获取技能配置ID')(lambda w, f, site, ident: w.skills.find(f.inst.unit, ident).config)
ask('查询指定槽位的技能实例列表')(lambda w, f, site, slot: [held.id for held in f.inst.unit.skills.get(slot, ())])
ask('查询指定槽位当前生效的技能实例')(lambda w, f, site, slot: next((held.id for held in f.inst.unit.skills.get(slot, ())), 0))


@on('施放指定槽位的技能')
def _(w, f, site, slot, checks):
    rows = f.inst.unit.skills.get(slot)
    if rows:
        w.skills.use(f.inst.unit, rows[0])


@ask('获取预瞄结果')
def _(w, f, site, *_):
    eye, way = ahead(w, f)
    place, hit = ray(w, f.inst.unit.here(), eye, way, FAR, 2002, ())
    return [place, place, hit, [hit] if hit else []]


ask('获取预瞄射线命中信息')(lambda w, f, site, *_: list(ray(w, f.inst.unit.here(), *ahead(w, f), FAR, 2002, ())))


# ---- creatures with graphs of their own ----

def rows_of(unit):
    if unit.kind != 'creature':
        raise Fault('自身不是造物')
    return unit


@on('造物的技能冷却清零')
def _(w, f, site, number):
    rows_of(f.inst.unit).cooldowns[number] = 0.0


@on('设置造物技能的当前冷却时间', '设置造物技能的冷却时间')
def _(w, f, site, number, seconds, *more):
    rows_of(f.inst.unit).cooldowns[number] = w.now + seconds


@on('设置造物的公共冷却时间')
def _(w, f, site, seconds):
    rows_of(f.inst.unit).shared = w.now + seconds


def prey_of(f):
    target = aimed(f) or f.inst.unit.prey
    return target if target is not None and target.alive else None


def apart(measure):
    def run(w, f, site):
        target = prey_of(f)
        return float(measure(f.inst.unit, target)) if target else 0.0
    return run


ask('查询自身距离目标的距离')(apart(lambda unit, target: math.dist(unit.pos, target.pos)))
ask('查询自身距离目标的水平距离')(apart(lambda unit, target: flat(unit.pos, target.pos)))
ask('查询自身距离目标的垂直距离')(apart(lambda unit, target: target.pos[1] - unit.pos[1]))
ask('查询自身距离目标的水平角度')(apart(lambda unit, target: math.degrees(math.atan2(*back((0.0, unit.rot[1], 0.0), sub(target.pos, unit.pos))[::2]))))
ask('查询自身距离目标的垂直角度')(apart(lambda unit, target: math.degrees(math.atan2(target.pos[1] - unit.pos[1], max(flat(unit.pos, target.pos), 1e-6)))))
ask('查询目标点是否寻路可达')(lambda w, f, site: prey_of(f) is not None)
ask('查询自身是否正在释放技能')(lambda w, f, site: [bool(rows_of(f.inst.unit).casting), f.inst.unit.casting])
ask('获取复杂造物当前施放的技能')(lambda w, f, site: rows_of(f.inst.unit).casting)
ask('查询自身是否处于交战中')(lambda w, f, site: f.inst.unit.fighting)
ask('查询自身是否在领地中')(lambda w, f, site: not rows_of(f.inst.unit).land or flat(f.inst.unit.pos, f.inst.unit.home[0]) <= f.inst.unit.land)
ask('获取自身当前执行状态')(lambda w, f, site: rows_of(f.inst.unit).state)
ask('获取前一帧执行状态')(lambda w, f, site: rows_of(f.inst.unit).was_state)
ask('获取出生点位置信息')(lambda w, f, site: list(f.inst.unit.home))
ask('查询入战时的坐标点')(lambda w, f, site: list(getattr(f.inst.unit, 'met', f.inst.unit.home)))
ask('获取目标生命值')(lambda w, f, site, unit: [who(w, f, unit).base['health'], w.combat.full(who(w, f, unit)), who(w, f, unit).health / w.combat.full(who(w, f, unit))])
ask('获取目标等级')(lambda w, f, site, unit: who(w, f, unit).level)
ask('获取目标攻击力')(lambda w, f, site, unit: [who(w, f, unit).base['attack'], w.combat.stat(who(w, f, unit), 'attack')])
ask('获取前一帧执行战术')(lambda w, f, site: [*(rows_of(f.inst.unit).last or (0, '')), 0.0])


def tactic(*names):
    """One way for a creature to act. FN gives back whether it can; if not, the graph goes on behind the node."""
    def keep(fn):
        def run(m, f, site, entry):
            w, unit = m.world, rows_of(f.inst.unit)
            given = [m.pull(f, site, k) for k in range(len(site.args))]
            held = named(site, given)
            if held.get('是否执行') is False or unit.casting and site.name != '切换自身执行状态' and not held.get('是否可以打断技能'):
                return 0
            if not fn(w, f, unit, held):
                return 0
            w.minds.chosen = True
            if site.name.startswith('战术'):
                unit.last = TACTICS.get(site.name, 0), held.get('战术上下文') or ''
            return None
        flow(*names, side='client')(run)
        return fn
    return keep


TACTICS = {'战术：静止不动': 6200, '战术：移动到目标点': 6201, '战术：移动到目标实体': 6202, '战术：旋转到指定朝向': 6203, '战术：旋转指定角度': 6204, '战术：地面追击': 6205, '战术：地面逃跑': 6206, '战术：地面闲逛': 6207,
           '战术：脱战后返回出生点': 6208, '战术：地面对峙': 6209, '战术：执行巡逻': 6210, '战术：旋转朝向目标实体': 6211, '战术：空中追击': 6212, '战术：空中逃跑': 6213, '战术：空中对峙': 6214, '战术：空中闲逛': 6215, '战术：空中降落': 6216}


def speed(held, key='移动速度'):
    return held.get('覆写移动速度') or (RUN if held.get(key) == 3602 else WALK)


tactic('切换自身执行状态')(lambda w, f, unit, held: w.minds.enter(unit, held['状态节点图配置ID']))
tactic('执行技能')(lambda w, f, unit, held: w.minds.cast(unit, held['技能序号']))


@tactic('战术：静止不动')
def _(w, f, unit, held):
    w.space.stand(unit)
    return True


@tactic('战术：地面追击', '战术：空中追击')
def _(w, f, unit, held):
    target = prey_of(f)
    if target is None:
        return False
    air = '触发追击的水平距离' in held
    away, stop = flat(target.pos, unit.pos), held['停止追击的水平距离' if air else '停止追击距离']
    going = unit.last and unit.last[0] in (6205, 6212)
    if away <= stop or not going and (away < held['触发追击的水平距离'] if air else not held['触发追击的最小距离'] <= away <= held['触发追击的最大距离']):
        return False
    pace = speed(held) if air else speed(held, '内圈追击速度' if away <= held['内圈半径'] else '外圈追击速度')
    goal = sub(target.pos, times(one_long(sub(target.pos, unit.pos)), stop * .9))
    w.space.walk(unit, (goal[0], target.pos[1] + (held['相对目标高度偏移下限'] if air else 0), goal[2]), pace, .1)
    return True


@tactic('战术：移动到目标点', '战术：移动到目标实体')
def _(w, f, unit, held):
    goal = held['目标点位置'] if '目标点位置' in held else held['目标实体'].here().pos if held['目标实体'] else None
    if goal is None or flat(goal, unit.pos) <= max(held['到达判定距离'], .1):
        return False
    w.space.walk(unit, goal, speed(held), max(held['到达判定距离'], .1))
    return True


@tactic('战术：旋转朝向目标实体', '战术：旋转到指定朝向', '战术：旋转指定角度')
def _(w, f, unit, held):
    if '指定角度' in held:
        goal = unit.rot[1] + held['指定角度']
    else:
        way = held['目标朝向'] if '目标朝向' in held else sub(held['目标实体'].here().pos, unit.pos) if held['目标实体'] else None
        if way is None:
            return False
        goal = facing((way[0], 0.0, way[2]))[1]
    away = (goal - unit.rot[1] + 180) % 360 - 180
    if abs(away) < 1:
        return False
    most = (held['水平旋转角速度'] or 180) * .1
    w.space.stand(unit)
    w.space.move(unit, unit.pos, (0.0, unit.rot[1] + max(-most, min(most, away)), 0.0))
    return True


@tactic('战术：地面闲逛', '战术：空中闲逛')
def _(w, f, unit, held):
    if unit in w.space.walkers:
        return True
    if w.now < getattr(unit, 'rest', 0.0):
        w.space.stand(unit)
        return True
    unit.rest = w.now + w.rng.uniform(held['闲逛最小间隔时长'], max(held['闲逛最小间隔时长'], held['闲逛最大间隔时长']))
    turn, far = w.rng.uniform(0, 2 * math.pi), w.rng.uniform(held['单次最小闲逛距离'], max(held['单次最小闲逛距离'], held['单次最大闲逛距离']))
    goal = add(unit.pos, (math.sin(turn) * far, 0.0, math.cos(turn) * far))
    if flat(goal, unit.home[0]) > held['闲逛半径']:
        goal = unit.home[0]
    w.space.walk(unit, goal, speed(held, '速度' if '速度' in held else '移动速度'))
    return True


@tactic('战术：地面逃跑', '战术：空中逃跑')
def _(w, f, unit, held):
    target = prey_of(f)
    if target is None or flat(target.pos, unit.pos) > held['逃跑触发距离'] and not (unit.last and unit.last[0] in (6206, 6213) and unit in w.space.walkers):
        return False
    if unit not in w.space.walkers:
        away = one_long((unit.pos[0] - target.pos[0], 0.0, unit.pos[2] - target.pos[2])) or (0.0, 0.0, 1.0)
        w.space.walk(unit, add(unit.pos, times(away, w.rng.uniform(held['逃跑距离最小值'], max(held['逃跑距离最小值'], held['逃跑距离最大值'])))), speed(held))
    return True


@tactic('战术：地面对峙', '战术：空中对峙')
def _(w, f, unit, held):
    target = prey_of(f)
    if target is None:
        return False
    away = flat(target.pos, unit.pos)
    if away > held['对峙距离外圈半径']:
        return False
    if away < held['对峙距离内圈半径']:
        w.space.walk(unit, add(unit.pos, times(one_long((unit.pos[0] - target.pos[0], 0.0, unit.pos[2] - target.pos[2])), 1.0)), WALK)
    else:
        w.space.stand(unit)
        w.space.move(unit, unit.pos, facing((target.pos[0] - unit.pos[0], 0.0, target.pos[2] - unit.pos[2])))
    return True


@tactic('战术：脱战后返回出生点')
def _(w, f, unit, held):
    if unit.fighting or flat(unit.pos, unit.home[0]) <= .5:
        return False
    if held['是否传送回出生点'] or held['强制触发传送距离'] and flat(unit.pos, unit.home[0]) > held['强制触发传送距离']:
        w.space.move(unit, *unit.home)
    else:
        w.space.walk(unit, unit.home[0], speed(held), .3)
    if not held['屏蔽脱战恢复生命值']:
        unit.health = w.combat.full(unit)
    return True


tactic('战术：执行巡逻')(lambda w, f, unit, held: w.minds.walk_path(unit, held['巡逻模板序号'], held['是否从最近路点开始']))


@tactic('战术：空中降落')
def _(w, f, unit, held):
    if unit.pos[1] - unit.home[0][1] <= max(held['判定降落时的离地高度'], .1):
        return False
    w.space.move(unit, add(unit.pos, (0.0, -speed(held) * .1, 0.0)))
    return True


@on('继续执行前一帧行为')
def _(w, f, site):
    w.minds.chosen = w.minds.chosen or f.inst.unit.last is not None


# ---- what only shows ----

on('播放限时特效', '强制退出瞄准状态', '移除指定角色扰动装置', '设置攻击权重', '打断当前技能', '完成当前预瞄准', '添加关键行为', '清空关键行为记录板')(lambda w, f, site, *_: None)


@flow('节点图结束(布尔型)', '节点图结束(整数)', '节点图结束', side='client')
def _(m, f, site, entry):
    return None


__all__ = ['NOWHERE']
