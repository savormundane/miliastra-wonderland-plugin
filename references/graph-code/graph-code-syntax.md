# Graph Code 语法参考

## 数据类型

| 类型名 | 说明 | 示例 |
|--------|------|------|
| `整数` | 整数值 | `0`, `100`, `-1` |
| `浮点数` | 浮点值 | `0.0`, `3.14` |
| `布尔值` | 真/假 | `True`, `False` |
| `字符串` | 文本 | `"hello"`, `"信号名"` |
| `实体` | 游戏实体引用 | 通过获取实体类节点获得 |
| `GUID` | 全局唯一标识符 | 通过 GUID 类节点获得 |
| `三维向量` | 3D 坐标/方向 | `(0.0, 1.0, 2.0)` 元组语法糖 |
| `阵营` | 阵营标识 | 通过阵营类节点获得 |
| `元件ID` | 元件配置 ID | 整数形式 |
| `配置ID` | 通用配置 ID | 整数形式 |
| `整数列表` | 整数数组 | `[1, 2, 3]` |
| `布尔值列表` | 布尔数组 | `[True, False]` |
| `浮点数列表` | 浮点数组 | `[1.0, 2.0]` |
| `字符串列表` | 字符串数组 | `["a", "b"]` |
| `实体列表` | 实体数组 | 通过获取实体列表类节点获得 |
| `结构体` | 复合数据类型 | 写成 `结构体:名字`，列表写成 `结构体列表:名字` |
| `字典` | 键值对 | 需指定键值类型 |
| `整数-整数字典` | 特定类型字典 | 键为整数，值为整数 |
| `整数-整数列表字典` | 特定类型字典 | 键为整数，值为整数列表 |

## 节点图元数据（docstring 必填字段）

```python
"""
graph_id: server_项目名_唯一标识       # 全局唯一，建议用英文下划线命名
graph_name: 中文显示名                  # 编辑器中显示的名称
graph_type: server                      # server 或 client
description: 功能描述                    # 可选，说明此图的作用
"""
```

客户端图默认是技能节点图，过滤器图加一行 `graph_category: 布尔过滤器节点图` 或 `整数过滤器节点图`。文件里写一个 class，事件方法叫 `on_事件名`，不需要 import。

## 复合节点元数据

```python
"""
composite_id: composite_功能名          # 全局唯一
node_name: 中文显示名                    # 节点面板中显示的名称
node_description: 功能说明               # 节点描述
scope: server                           # 目前只支持服务端节点图
"""
```

## 节点调用语法

调用节点时，第一个参数传入 `self.game`。

```python
# 算术运算
结果: "整数" = 加法运算(self.game, 左值=1, 右值=1)
差值: "浮点数" = 减法运算(self.game, 左值=10.0, 右值=3.5)

# 变量操作
值: "整数" = 获取自定义变量(self.game, 目标实体=self.owner_entity, 变量名="变量名")
设置自定义变量(self.game, 目标实体=self.owner_entity, 变量名="变量名", 变量值=新值, 是否触发事件=False)

# 节点图变量
值: "整数" = 获取节点图变量(self.game, 变量名="变量名")
设置节点图变量(self.game, 变量名="变量名", 变量值=新值, 是否触发事件=False)

# 信号
发送信号(self.game, 信号名="信号名")

# 服务端实体位置与旋转查询
位置, 旋转 = 获取实体位置与旋转(self.game, 目标实体=self.owner_entity)
```

## 可以直接写的表达式

下面的写法会变成对应的节点。直接调用这些节点时，用 `nodes_lookup` 核对端口名。

| 写法 | 对应的节点 |
| --- | --- |
| `a + b`、`a - b`、`a * b`、`a / b`、`a % b`、`a ** b` | 四则运算、取余和幂运算。两边类型要相同。 |
| `a == b`、`a != b`、`a > b`、`1 < a < 5` | 相等和数值比较。 |
| `a and b`、`a or b`、`not a` | 逻辑与、或、非。 |
| `abs(a)`、`min(a, b)`、`max(a, b)`、`round(a)` | 绝对值、取较小值、取较大值、四舍五入。`min(列表)` 和 `max(列表)` 取列表里的最值。 |
| `int(a)`、`float(a)`、`str(a)`、`bool(a)` | 数据类型转换。 |
| `容器[键]`、`len(容器)`、`值 in 容器` | 列表按序号取值，字典按键取值；长度；是否包含。 |
| `容器[键] = 值`、`列表.append(值)`、`列表.insert(序号, 值)`、`列表.pop(序号)`、`容器.clear()` | 改列表或字典里的内容。 |
| `x = a if 条件 else b` | 用局部变量保存选中的值。要先存成变量再用。 |
| `(0.0, 1.0, 2.0)`、`[1, 2, 3]` | 三维向量，以及用「拼装列表」做出的列表。 |

不能写切片、推导式、f 字符串、`while` 和 `sum`、`any`、`all`。报错会说明改用什么写法。

### 变量

`x = …` 给一个结果起名字，后面可以重新赋值，也可以在 `if`、`for` 里改。一个名字在不同分支里有不同的值，或者后面还要用到改动之前的值时，编译器用「获取局部变量」和「设置局部变量」保存。类型能从节点看出来时不用标注；从自定义变量、节点图变量里取出的值要写明，例如 `x: "整数" = 获取自定义变量(...)`。

### 可以留空的输入

有默认值的输入可以不写，编译器填编辑器新建节点时的默认值，例如「是否触发事件」默认为 `True`。实体、列表这类常常留空的输入也可以不写，例如「定点发射投射物」的追踪目标。其他输入漏写会报错。

## 控制流

```python
# 分支（→ 分支节点）
if 条件:
    ...
else:
    ...

# 列表遍历（→ 列表遍历节点）
for 元素 in 列表:
    ...

# 范围循环（→ 循环节点）
for i in range(10):
    ...

# 多分支（→ 多分支/switch 节点）
match 值:
    case 0:
        ...
    case 1:
        ...
    case _:  # 默认分支
        ...

# 退出循环（→ 退出循环节点）
break
```

技能节点图用同样的写法。其中 `for 实体 in 列表` 编译为「遍历实体列表」，只接受实体列表，也不能中途 `break`；需要提前退出时改用 `range`。过滤器图不含流程，从「节点图开始」算出结果后用 `return 变量` 返回。

`range` 对应「有限循环」，两个边界都会执行到，和 Python 不同：`range(0, 3)` 执行 4 次，`range(3)` 等于 `range(0, 3)`。按序号遍历长度为 `n` 的列表时写 `range(0, n - 1)`，并用空列表和最后一项核对范围。

## 事件系统

### 常用事件

以下是部分事件的端口。编写回调前用 `nodes_lookup` 查询完整签名；信号的附加端口以工程声明为准。

| 事件节点 | 数据输出 |
| --- | --- |
| `实体创建时` | `事件源实体`、`事件源GUID` |
| `实体销毁时` | `事件源实体`、`事件源GUID`、`位置`、`朝向`等 |
| `自定义变量变化时` | `事件源实体`、`事件源GUID`、`变量名`、`变化前值`、`变化后值`，容器类型无前后值 |
| `监听信号` | `事件源实体`、`事件源GUID`、`信号来源实体`，随后是所选信号定义的字段 |

显式声明 `事件源GUID` 时，其类型为 `"GUID"`。

### 监听事件

```python
def on_实体创建时(self, 事件源实体, 事件源GUID):      # 按事件节点的名称
    ...

def on_signal_example_move(self, 事件源实体, 事件源GUID, 信号来源实体, 参数甲):   # 按信号的 ID 或名称
    ...

# 方法想用别的名字时，在 register_handlers 里说明它监听什么
def register_handlers(self):
    self.game.register_event_handler("signal_example_move", self.收到移动, owner=self.owner_entity)
```

## 复合节点引脚声明

```python
@flow_entry()
def 方法名(self, 参数1: "整数"):
    # 流程引脚
    流程入("流程入")                       # 入口
    流程出("完成")                         # 出口
    
    # 数据引脚
    数据入("参数1", pin_type="整数")       # 输入引脚
    数据出("结果", pin_type="整数", variable="结果")  # 输出引脚
    
    # 实现逻辑
    ...
    return 结果
```

有几个出口时，把 `流程出("出口名")` 写在对应的分支里，走到那里就从这个出口离开。节点图里用 `match` 接：

```python
self.检查 = 够不够(game, owner_entity)      # 写在 __init__ 里

match self.检查.判断(数量=金币):
    case "够":
        ...
    case "不够":
        ...
```

只算数、没有要执行的步骤时，不写 `流程入` 和 `流程出`。

## GRAPH_VARIABLES 配置

```python
GRAPH_VARIABLES: list[GraphVariableConfig] = [
    GraphVariableConfig(
        name="变量名",              # 变量标识
        variable_type="整数",       # 数据类型
        default_value=0,            # 默认值
        description="变量说明",      # 描述
        is_exposed=False,           # 是否暴露为外部参数
    ),
]
```

报错的含义和改法见 [节点图报错与修正](validation-fixes.md)。

## 信号定义文件

```python
SIGNAL_ID = "signal_example_move"
SIGNAL_PAYLOAD = {
    "signal_name": "移动请求",
    "parameters": [
        {"name": "参数甲", "parameter_type": "整数"},
    ],
}
```

## 结构体定义文件

```python
STRUCT_ID = "200001"
STRUCT_PAYLOAD = {
    "type": "Struct",
    "struct_name": "结构体示例",
    "struct_ype": "basic",
    "fields": [
        {"field_name": "计数", "param_type": "整数", "default_value": {"value": 0}},
    ],
}
```

此示例采用已通过基础结构体写回测试的声明格式。`struct_ype` 是该格式中的字段名。实际 ID 必须来自工程并确认为可用。信号、基础结构体及局内存档结构体的导出或写回从顶层声明读取数据。 [构建与项目资源](node-graph-workflow.md#构建描述-schema-1)

## 完整文件示例

### 节点图文件结构

```python
"""
graph_id: server_example_counter
graph_name: 计数示例
graph_type: server
description: 初始化节点图变量
"""

GRAPH_VARIABLES: list[GraphVariableConfig] = [
    GraphVariableConfig(name="计数", variable_type="整数", default_value=0),
]

class Counter:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_实体创建时(self, 事件源实体: "实体", 事件源GUID: "GUID"):
        结果: "整数" = 加法运算(self.game, 左值=1, 右值=1)
        设置节点图变量(self.game, 变量名="计数", 变量值=结果, 是否触发事件=False)
```

### 复合节点文件结构

```python
"""
composite_id: composite_add_integers
node_name: 整数求和
node_description: 输出两个整数相加的结果
scope: server
"""

@composite_class
class 整数求和:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    @flow_entry()
    def 计算(self, 参数1: "整数", 参数2: "整数"):
        数据入("参数1", pin_type="整数")
        数据入("参数2", pin_type="整数")
        数据出("结果", pin_type="整数", variable="结果")
        结果: "整数" = 加法运算(self.game, 左值=参数1, 右值=参数2)
        return 结果
```

## 项目资源目录

构建配置的 `project_resources` 指向一个目录，里面按下面的位置放节点图要用到的声明：

| 内容 | 位置 |
|------|------|
| 复合节点 | `复合节点库/` |
| 信号 | `管理配置/信号/` |
| 结构体 | `管理配置/结构体定义/基础结构体/` |
| 局内存档结构体 | `管理配置/结构体定义/局内存档结构体/` |

信号和结构体写进关卡时，关卡里已有同名的会先核对参数或字段，不一致就报错。复合节点只写进用到的那些。

校验、编译和回读见 [节点图制作流程](node-graph-workflow.md)。
