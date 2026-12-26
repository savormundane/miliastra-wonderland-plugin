"""Everyday Python in Graph Code, turned into the node calls it stands for.

Only the shape is changed here. Whether a value is a list or a dictionary is known later, so what depends on it
keeps a call of its own: 取值, 改值, 删值, 包含 and 清空, which the reader resolves.
"""
import ast

PAIRS = {'max': ('取较大值', '获取列表最大值'), 'min': ('取较小值', '获取列表最小值')}
ROUNDING = {'round': '取整逻辑_四舍五入', 'floor': '取整逻辑_向下取整', 'ceil': '取整逻辑_向上取整', 'trunc': '取整逻辑_截尾取整'}
CASTS = {'int': '整数', 'float': '浮点数', 'str': '字符串', 'bool': '布尔值'}
MATHS = {'sqrt': '算术平方根运算', 'sin': '正弦函数', 'cos': '余弦函数', 'tan': '正切函数', 'asin': '反正弦函数', 'acos': '反余弦函数',
         'atan': '反正切函数', 'degrees': '弧度转角度', 'radians': '角度转弧度', 'log': '对数运算', 'pow': '幂运算', 'fabs': '绝对值运算'}
RANDOMS = {'randint': ('获取随机整数', '获取随机数'), 'uniform': ('获取随机浮点数', '获取随机数')}
OPERATORS = {ast.Mod: '取余运算', ast.Pow: '幂运算', ast.BitAnd: '按位与', ast.BitOr: '按位或', ast.BitXor: '按位异或',
             ast.LShift: '左移运算', ast.RShift: '右移运算'}
LOOKUPS = {'取值', '改值', '删值', '包含', '清空'}


class Sugar(ast.NodeTransformer):
    def __init__(self, names):
        self.names = names      # what a node, method or type of this file is already called

    def call(self, spot, name, *arguments, **keywords):
        made = ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=list(arguments),
                        keywords=[ast.keyword(arg=key, value=value) for key, value in keywords.items()])
        for item in ast.walk(made):
            if not hasattr(item, 'lineno') and not isinstance(item, (ast.expr_context, ast.operator)):
                ast.copy_location(item, spot)
        return made

    def known(self, *names):
        return next((name for name in names if name in self.names), names[0])

    def visit_Call(self, item):
        self.generic_visit(item)
        function = item.func
        if isinstance(function, ast.Name) and function.id not in self.names:
            return self.function(item, function.id) or item
        if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name) and function.value.id in ('math', 'random') \
                and not item.keywords:
            name = function.attr
            if function.value.id == 'random' and name in RANDOMS:
                return self.call(item, self.known(*RANDOMS[name]), *item.args)
            if name in ROUNDING:
                return self.function(item, name)
            if name in MATHS:
                return self.call(item, MATHS[name], *item.args)
        return item

    def function(self, item, name):
        one, two = len(item.args) == 1, len(item.args) == 2
        if item.keywords:
            return None
        if name == 'abs' and one:
            return self.call(item, '绝对值运算', *item.args)
        if name in PAIRS and (one or two):
            return self.call(item, PAIRS[name][one], *item.args)
        if name in PAIRS and len(item.args) > 2:
            result = item.args[0]
            for argument in item.args[1:]:
                result = self.call(item, PAIRS[name][0], result, argument)
            return result
        if name in ROUNDING and one:
            return self.call(item, '取整数运算', *item.args, 取整方式=ast.Constant(ROUNDING[name]))
        if name in CASTS and one:
            made = self.call(item, '数据类型转换', *item.args)
            made.cast = CASTS[name]
            return made
        if name == 'print' and one:
            return self.call(item, '打印字符串', *item.args)
        return None

    def visit_BinOp(self, item):
        self.generic_visit(item)
        if isinstance(item.op, ast.FloorDiv):
            return ast.copy_location(ast.BinOp(item.left, ast.Div(), item.right), item)
        name = OPERATORS.get(type(item.op))
        return self.call(item, name, item.left, item.right) if name else item

    def visit_UnaryOp(self, item):
        self.generic_visit(item)
        if isinstance(item.op, ast.UAdd):
            return item.operand
        if isinstance(item.op, ast.Invert):
            return self.call(item, '按位取补', item.operand)
        if isinstance(item.op, ast.USub) and not isinstance(item.operand, ast.Constant):
            return ast.copy_location(ast.BinOp(ast.copy_location(ast.Constant(0), item), ast.Sub(), item.operand), item)
        return item

    def visit_Compare(self, item):
        self.generic_visit(item)
        parts, left = [], item.left
        for sign, right in zip(item.ops, item.comparators):
            if isinstance(sign, (ast.In, ast.NotIn)):
                part = self.call(item, '包含', right, left)
                if isinstance(sign, ast.NotIn):
                    part = ast.copy_location(ast.UnaryOp(ast.Not(), part), item)
            else:
                part = ast.copy_location(ast.Compare(left, [sign], [right]), item)
            parts.append(part)
            left = right
        return parts[0] if len(parts) == 1 else ast.copy_location(ast.BoolOp(ast.And(), parts), item)

    # statements

    def visit_AugAssign(self, item):
        read = ast.copy_location(type(item.target)(**{**dict(ast.iter_fields(item.target)), 'ctx': ast.Load()}), item.target)
        made = ast.copy_location(ast.Assign([item.target], ast.copy_location(ast.BinOp(read, item.op, item.value), item)), item)
        return self.visit(made)

    def visit_Assign(self, item):
        if len(item.targets) == 1 and isinstance(item.value, ast.IfExp):
            return self.either(item, lambda value: ast.Assign(item.targets, value))
        self.generic_visit(item)
        if len(item.targets) == 1 and isinstance(item.targets[0], ast.Subscript):
            place = item.targets[0]
            return ast.copy_location(ast.Expr(self.call(item, '改值', place.value, place.slice, item.value)), item)
        return item

    def visit_AnnAssign(self, item):
        if isinstance(item.value, ast.IfExp):
            return self.either(item, lambda value: ast.AnnAssign(item.target, item.annotation, value, item.simple))
        return self.generic_visit(item)

    def either(self, item, made):
        """x = a if c else b, as the branch it is."""
        body, other = (ast.copy_location(made(value), item) for value in (item.value.body, item.value.orelse))
        return self.visit(ast.copy_location(ast.If(item.value.test, [body], [other]), item))

    def visit_Delete(self, item):
        self.generic_visit(item)
        if not all(isinstance(target, ast.Subscript) for target in item.targets):
            return item
        return [ast.copy_location(ast.Expr(self.call(item, '删值', target.value, target.slice)), item) for target in item.targets]

    def visit_Expr(self, item):
        self.generic_visit(item)
        call = item.value
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)) or call.keywords:
            return item
        owner, name, given = call.func.value, call.func.attr, call.args
        if isinstance(owner, ast.Name) and owner.id == 'self' or isinstance(owner, ast.Attribute) and owner.attr == 'game':
            return item
        made = {
            ('append', 1): lambda: self.call(call, '对列表插入值', owner, self.call(call, 'len', owner), *given),
            ('insert', 2): lambda: self.call(call, '对列表插入值', owner, *given),
            ('pop', 1): lambda: self.call(call, '删值', owner, *given),
            ('extend', 1): lambda: self.call(call, '拼接列表', owner, *given),
            ('clear', 0): lambda: self.call(call, '清空', owner),
            ('sort', 0): lambda: self.call(call, '列表排序', owner, 排序方式=ast.Constant('排序规则_顺序')),
        }.get((name, len(given)))
        return ast.copy_location(ast.Expr(made()), item) if made else item


class Values(ast.NodeTransformer):
    """What a dictionary's own methods give."""

    def __init__(self, sugar):
        self.sugar = sugar

    def visit_Call(self, item):
        self.generic_visit(item)
        if isinstance(item.func, ast.Attribute) and not item.keywords and not item.args and item.func.attr in ('keys', 'values') \
                and not (isinstance(item.func.value, ast.Name) and item.func.value.id == 'self'):
            return self.sugar.call(item, '获取字典中键组成的列表' if item.func.attr == 'keys' else '获取字典中值组成的列表', item.func.value)
        return item


def plain_calls(tree, names):
    """The same file with the short forms written out."""
    sugar = Sugar(names)
    return ast.fix_missing_locations(sugar.visit(Values(sugar).visit(tree)))


__all__ = ['LOOKUPS', 'plain_calls']
