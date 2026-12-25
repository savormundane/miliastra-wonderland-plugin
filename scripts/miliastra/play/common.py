"""Nodes every kind of graph has: numbers, texts, lists, dictionaries, vectors, local variables, branches and loops."""
import math

from miliastra.play.machine import Break, act, flow, value
from miliastra.play.values import Fault, add, cross, dot, equal, facing, sub, text, times, turned, unit, whole, zero

SERVER, CLIENT = 'server', 'client'


def plain(*names, side=(SERVER, CLIENT)):
    """A node that only works something out of what it is given."""
    def keep(fn):
        value(*names, side=side)(lambda w, f, site, *given: fn(*given))
        return fn
    return keep


def watched(fn):
    """A comparison remembers how far the numbers on its left went."""
    def run(w, f, site, a, b, *_):
        if a.__class__ in (int, float):
            seen = site.seen
            if seen is None:
                site.seen = [a, a, b]
            else:
                seen[0], seen[1], seen[2] = min(seen[0], a), max(seen[1], a), b
        return fn(a, b)
    return run


def both(server, client, fn, compares=False):
    """A sum or a comparison: the client puts the kind of operation first."""
    if server:
        value(*server, side=SERVER)(watched(fn) if compares else lambda w, f, site, a, b, *_: fn(a, b))
    if client:
        value(*client, side=CLIENT)(lambda w, f, site, _, a, b: fn(a, b))


def divided(a, b):
    if not b:
        raise Fault('除数是 0')
    return a / b if isinstance(a, float) or isinstance(b, float) else whole(math.trunc(a / b)) if abs(a) < 1 << 50 else whole(abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1))


def rest(a, b):
    if not b:
        raise Fault('除数是 0')
    return int(math.fmod(a, b))


def power(a, b):
    try:
        found = a ** b
        return found if isinstance(found, float) else whole(found)
    except (OverflowError, ZeroDivisionError):
        raise Fault('幂运算的结果超出范围') from None


def number(value):
    return value if isinstance(value, float) else whole(value)


both(['是否相等'], ['是否相等'], equal, True)
both(['数值大于'], ['是否大于'], lambda a, b: a > b, True)
both(['数值大于等于'], ['是否大于等于'], lambda a, b: a >= b, True)
both(['数值小于'], ['是否小于'], lambda a, b: a < b, True)
both(['数值小于等于'], ['是否小于等于'], lambda a, b: a <= b, True)
both(['加法运算'], ['加法运算'], lambda a, b: number(a + b))
both(['减法运算'], ['减法运算'], lambda a, b: number(a - b))
both(['乘法运算'], ['乘法运算'], lambda a, b: number(a * b))
both(['除法运算'], ['除法运算'], divided)
both(['取余运算'], (), rest)
both(['幂运算'], (), power)
both(['取较大值'], (), max)
both(['取较小值'], (), min)
plain('枚举是否相等', side=SERVER)(equal)
plain('枚举匹配', side=CLIENT)(equal)


@value('三维向量加法')
def _(w, f, site, *given):
    return add(*given[-2:])


@value('三维向量减法')
def _(w, f, site, *given):
    return sub(*given[-2:])


@plain('对数运算', side=SERVER)
def _(a, base, *_):
    if a <= 0 or base <= 0 or base == 1:
        raise Fault('对数的真数和底数须大于 0，底数不能是 1')
    return math.log(a, base)


@plain('算术平方根运算', side=SERVER)
def _(a, *_):
    if a < 0:
        raise Fault('不能对负数开平方')
    return math.sqrt(a)


plain('绝对值运算')(lambda a, *_: abs(a))
plain('取符号运算', side=SERVER)(lambda a, *_: type(a)((a > 0) - (a < 0)))
plain('范围限制运算', side=SERVER)(lambda a, low, high, *_: max(low, min(high, a)))
plain('取整数运算', side=SERVER)(lambda a, how: {700: math.ceil, 701: math.floor, 703: math.trunc}.get(how, lambda v: math.floor(v + .5))(a))
plain('逻辑与运算')(lambda a, b, *_: a and b)
plain('逻辑或运算')(lambda a, b, *_: a or b)
plain('逻辑异或运算')(lambda a, b, *_: a != b)
plain('逻辑非运算')(lambda a, *_: not a)
plain('左移运算', side=SERVER)(lambda a, n: whole(a << (n & 63)))
plain('右移运算', side=SERVER)(lambda a, n: a >> (n & 63))
plain('按位与', side=SERVER)(lambda a, b: a & b)
plain('按位或', side=SERVER)(lambda a, b: a | b)
plain('按位异或', side=SERVER)(lambda a, b: a ^ b)
plain('按位取补', side=SERVER)(lambda a: ~a)
plain('按位写入', side=SERVER)(lambda a, b, low, high: whole(a & ~(((1 << (high - low + 1)) - 1) << low) | (b & ((1 << (high - low + 1)) - 1)) << low))
plain('按位读出', side=SERVER)(lambda a, low, high: a >> low & ((1 << (high - low + 1)) - 1))


# ---- angles ----

def angle(name, fn):
    value(name, side=SERVER)(lambda w, f, site, a, *_: fn(a))
    value(name, side=CLIENT)(lambda w, f, site, _, a: fn(a))


for name, fn in {'正弦函数': math.sin, '余弦函数': math.cos, '正切函数': math.tan, '反正切函数': math.atan, '弧度转角度': math.degrees, '角度转弧度': math.radians,
                 '反正弦函数': lambda a: math.asin(max(-1.0, min(1.0, a))), '反余弦函数': lambda a: math.acos(max(-1.0, min(1.0, a)))}.items():
    angle(name, fn)
plain('圆周率', side=SERVER)(lambda *_: math.pi)


# ---- vectors ----

for name, way in {'零向量': (0, 0, 0), '上方': (0, 1, 0), '下方': (0, -1, 0), '左侧': (-1, 0, 0), '右侧': (1, 0, 0), '前方': (0, 0, 1), '后方': (0, 0, -1)}.items():
    plain('三维向量：' + name, side=SERVER)(lambda *_, way=tuple(map(float, way)): way)


def between(a, b):
    a, b = unit(a), unit(b)
    return math.acos(max(-1.0, min(1.0, dot(a, b))))


plain('创建三维向量')(lambda x, y, z: (float(x), float(y), float(z)))
plain('拆分三维向量')(lambda a: a)
plain('三维向量缩放', side=SERVER)(times)
plain('三维向量缩放', side=CLIENT)(lambda k, a: times(a, k))
plain('三维向量旋转', side=SERVER)(turned)
plain('三维向量旋转', side=CLIENT)(lambda a, rotation: turned(rotation, a))
plain('三维向量夹角', side=SERVER)(between)
plain('三维向量夹角', side=CLIENT)(lambda a, b: math.degrees(between(a, b)))
plain('三维向量归一化')(unit)
plain('三维向量模运算')(lambda a: math.hypot(*a))
plain('三维向量内积')(dot)
plain('三维向量外积')(cross)
plain('两坐标点距离', side=SERVER)(math.dist)
plain('方向向量转旋转')(facing)
plain('朝向转旋转', side=CLIENT)(lambda ahead, *_: facing(ahead))


# ---- one type as another ----

@value('数据类型转换')
def _(w, f, site, *given):
    held = given[0] if site.number < 200000 else given[1]
    token = site.outs[0]
    if token == 'Str':
        return text(held)
    if token in ('Int', 'Flt', 'Bol'):
        if held is None or isinstance(held, (str, tuple)):
            raise Fault('这个值不能转成数')
        return whole(held) if token == 'Int' else float(held) if token == 'Flt' else bool(held)
    return held


# ---- lists: they are handed on as themselves, so changing one changes the variable it came from ----

def place(rows, k):
    if not 0 <= k < len(rows):
        raise Fault(f'列表只有 {len(rows)} 项，没有序号 {k}' if rows else f'列表是空的，没有序号 {k}')
    return k


def full(rows):
    if not rows:
        raise Fault('列表是空的')
    return rows


plain('拼装列表')(lambda count, *rows: list(rows[:count]))
plain('获取列表对应值', side=SERVER)(lambda rows, k: rows[place(rows, k)])
plain('获取列表对应值', side=CLIENT)(lambda k, rows: rows[place(rows, k)])
plain('获取列表长度')(len)
plain('列表是否包含该值', side=SERVER)(lambda rows, one: any(equal(one, other) for other in rows))
plain('列表是否包含该值', side=CLIENT)(lambda one, rows: any(equal(one, other) for other in rows))
plain('查找列表并返回值的序号', side=SERVER)(lambda rows, one: [k for k, other in enumerate(rows) if equal(one, other)])
plain('获取列表最大值')(lambda rows: max(full(rows)))
plain('获取列表最小值')(lambda rows: min(full(rows)))


def change(*names):
    def keep(fn):
        def run(w, f, site, held, *given):
            fn(held, *given)
        return act(*names, side=SERVER)(run)
    return keep


def insert(rows, k, one):
    if not 0 <= k <= len(rows):
        raise Fault(f'列表只有 {len(rows)} 项，不能插到序号 {k}')
    rows.insert(k, one)


change('对列表插入值')(insert)
change('对列表设置值')(lambda rows, k, one: rows.__setitem__(place(rows, k), one))
change('对列表移除值')(lambda rows, k: rows.pop(place(rows, k)))
change('清除列表')(lambda rows: rows.clear())
change('拼接列表')(lambda rows, more: rows.extend(list(more)))
change('列表排序')(lambda rows, how: rows.sort(reverse=how == 601))


@act('随机卡牌选择器选择列表', side=SERVER)
def _(w, f, site, rows, *_):
    w.rng.shuffle(rows)


# ---- dictionaries ----

plain('拼装字典')(lambda count, *pairs: {pairs[2 * k]: pairs[2 * k + 1] for k in range(count // 2)})
plain('建立字典')(lambda keys, rows: dict(zip(keys, rows)))
plain('查询字典是否包含特定键')(lambda held, key: key in held)
plain('查询字典是否包含特定值')(lambda held, one: any(equal(one, other) for other in held.values()))
plain('查询字典长度')(len)
plain('获取字典中键组成的列表')(lambda held: list(held))
plain('获取字典中值组成的列表')(lambda held: list(held.values()))


@value('以键查询字典值')
def _(w, f, site, held, key):
    return held[key] if key in held else zero(site.outs[0], w.words)


change('对字典设置或新增键值对')(lambda held, key, one: held.__setitem__(key, one))
change('以键对字典移除键值对')(lambda held, key: held.pop(key, None))
change('清空字典')(lambda held: held.clear())


def ranked(by):
    def run(w, f, site, held, how):
        pairs = sorted(held.items(), key=lambda pair: pair[by], reverse=how == 601)
        return [[key for key, _ in pairs], [one for _, one in pairs]]
    return run


act('对字典按键排序', side=SERVER)(ranked(0))
act('对字典按值排序', side=SERVER)(ranked(1))


# ---- chance ----

value('获取随机整数', side=SERVER)(lambda w, f, site, a, b: w.rng.randint(min(a, b), max(a, b)))
value('获取随机浮点数', side=SERVER)(lambda w, f, site, a, b: w.rng.uniform(a, b))
value('获取随机数', side=CLIENT)(lambda w, f, site, a, b: w.rng.uniform(a, b) if isinstance(a, float) else w.rng.randint(min(a, b), max(a, b)))


@value('权重随机', side=SERVER)
def _(w, f, site, weights):
    if not any(one > 0 for one in weights):
        raise Fault('权重列表是空的或全是 0')
    return w.rng.choices(range(len(weights)), [max(one, 0) for one in weights])[0]


# ---- local variables ----

def local(f, site, w):
    held = f.locals.get(site.id)
    return held if held is not None and held[0] == w.machine.serial else None


@value('获取局部变量', side=SERVER)
def _(w, f, site, first):
    held = local(f, site, w)
    if held is None:
        held = f.locals[site.id] = [w.machine.serial, first]
    return held, held[1]


@act('设置局部变量', side=SERVER)
def _(w, f, site, held, one):
    if held is None:
        raise Fault('没有接上要改的局部变量')
    held[1] = one


@act('设置局部变量', side=CLIENT)
def _(w, f, site, name, one):
    f.inst.variables[name] = one


@value('获取局部变量', side=CLIENT)
def _(w, f, site, name):
    return f.inst.variables[name] if name in f.inst.variables else zero(site.outs[0], w.words)


# ---- branches and loops ----

@flow('双分支')
def _(m, f, site, entry):
    return 0 if m.pull(f, site, 0) else 1


@flow('多分支')
def _(m, f, site, entry):
    one = m.pull(f, site, 0)
    if site.seen is None:
        site.seen = []
    if one.__class__ not in (list, dict) and len(site.seen) < 8 and one not in site.seen:
        site.seen.append(one)
    return next((k + 1 for k, other in enumerate(m.pull(f, site, 1)) if equal(one, other)), 0)


def loop(rounds, body=0, done=1):
    def run(m, f, site, entry):
        key = f, site
        if entry == 1:        # what 跳出循环 leads to
            if site.id in f.loops:
                raise Break(f, site)
            return None
        f.loops.add(site.id)
        try:
            for one in rounds(m, f, site):
                f.out[site.id] = [one]
                m.turn += 1
                if not m.body(f, site, body):
                    break
        finally:
            f.loops.discard(site.id)
        return done
    return run


flow('有限循环')(loop(lambda m, f, site: range(m.pull(f, site, 0), m.pull(f, site, 1) + 1)))
flow('列表迭代循环', side=SERVER)(loop(lambda m, f, site: list(m.pull(f, site, 0))))
flow('遍历实体列表', side=CLIENT)(loop(lambda m, f, site: list(m.pull(f, site, 0)), body=1, done=0))
act('跳出循环')(lambda w, f, site: None)


@flow('按顺序唯一执行', side=CLIENT)
def _(m, f, site, entry):
    """Tries its ways one after another and stays with the first that finds something to do."""
    for branch in sorted(site.flows):
        if m.world.minds.tried(m, f, site, branch):
            break
    return None


@act('打印字符串', side=SERVER)
def _(w, f, site, said):
    w.said(f.inst, said)
