# 复用一段行为，只调整一个实例

插件在制作时把组件和手写界面脚本装配成普通客户端 Lua。每个实例各自创建状态。控件、输入、反馈、重开时机都由游戏自己的脚本指定。千星编辑器负责原生对象、场景接线、导入与运行调试。

组件写在[游戏描述](game.md#界面)的 `ui.components` 里，和场景、规则、界面一起交给 `produce`。可以先[从两个独立计数器开始](#从两个独立计数器开始)，再[用同一局验证修改范围](playtest-recording.md#检查实例的修改范围)。

## 从两个独立计数器开始

在已配置开发环境的插件根目录打开 PowerShell。先查看可用类型，再切换到一个新目录。下面使用同一脚本和两份绑定，方便检查两个实例能否独立变化。

```powershell
$tool = (Resolve-Path scripts/qianxing.py).Path
$launcher = (Resolve-Path scripts/mcp_launcher.cjs).Path
python $tool project components
$trial = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("components-" + [guid]::NewGuid()))
Set-Location -LiteralPath $trial.FullName
```

这里用一块点击区域和一个文字控件显示每个实例的状态。`controls` 保存游戏给控件起的唯一名称。脚本负责实际创建控件并使用这些名称。把下面的脚本保存为 `game.lua`：

```lua
local function bind(item, x)
    local function create(template, name)
        local c = game.InstantiateClientUIControl(template, script.object)
        c.name = name
        c:SetAnchorMin(0.5, 0.5)
        c:SetAnchorMax(0.5, 0.5)
        c:SetPivot(0.5, 0.5)
        c:SetSizeDelta(180, 100)
        c:SetAnchoredPosition(x, 0)
        c:SetActive(true)
        c:SetVisible(true)
        return c
    end
    local label = create(TEMPLATES.Label, item.controls.value)
    label.text = tostring(item.get())
    local area = create(TEMPLATES.Area, item.controls.input)
    area.raycastTarget = true
    area:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
        label.text = tostring(item.trigger())
    end)
end
function OnStart()
    script.object.showCursor = true
    bind(COMPONENTS.Left, -200)
    bind(COMPONENTS.Right, 200)
end
```

游戏描述 `game.json` 只有界面，没有场景：

```json
{
  "schema": "miliastra-game/v1",
  "name": "两个计数器",
  "ui": {
    "script": "game.lua",
    "templates": [
      {"name": "Label", "kind": "text", "size": [180, 100]},
      {"name": "Area", "kind": "area", "size": [180, 100]}
    ],
    "templates_as": "TEMPLATES",
    "components": {
      "instances": {
        "Left": {"type": "counter@1", "controls": {"input": "LeftInput", "value": "LeftValue"}},
        "Right": {"type": "counter@1", "controls": {"input": "RightInput", "value": "RightValue"}}
      }
    },
    "case": {
      "events": [],
      "asserts": [
        {"at": 0.1, "kind": "control", "name": "LeftValue", "field": "text", "equals": "0"},
        {"at": 0.1, "kind": "control", "name": "RightValue", "field": "text", "equals": "0"}
      ]
    }
  }
}
```

```powershell
python $tool produce game.json --out build1
node $launcher --play build1/level/play.json --record take
```

`produce` 会在生成的关卡上先跑一遍 `ui.case`，两个初始值都对才交付。两边各点两次，点「保存并复盘」。两边应分别显示 2。`build1/level/play.json` 绑定这次生成的 GIL，里面有实例和控件的对应关系。

## 改一次，再恢复一次

在复盘页点「调整参数」，将 Right 的 `step` 改为 3，点「导出参数修改」，把文件保存到当前工作目录。页面只导出修改，旧关卡、历史画面和游戏描述保持原样。导出的 `base_script_sha256` 会阻止把修改套在另一份组件脚本上。

```powershell
python $tool game update game.json --from build1 --review component-edits.json --out build2
node $launcher --review build2/level/play.json --recording take/recording.json --compare --out changed
```

`--review` 先把修改写进 `game.json` 的 `ui.components`，再把改动写进上次的关卡。打开 `changed/review.html`，点 Right 的「定位差异」。第一次点右边时应看到 1 变为 3，最后左边仍为 2，右边为 6。切换到新版，点「调整参数」，在 Right 的 `step` 旁点「恢复默认」，导出为 `reset.json`。切换版本会改变面板的修改依据。

```powershell
python $tool game update game.json --from build2 --review reset.json --out build3
node $launcher --review build3/level/play.json --recording take/recording.json --compare --out restored
```

打开 `restored/review.html` 核对原版和恢复版。若还有差异，先检查[实例对照与逐帧观察](playtest-recording.md#检查实例的修改范围)。不要把未操作的区域判为通过。

## 组件怎么复用

| 层次 | 写在哪里 | 修改的效果 |
| --- | --- | --- |
| 定义 | 内置库或 `components.definitions` | 版本固定，定义参数类型、约束、默认值和创建实例的 Lua。 |
| 游戏默认 | `components.defaults` | 按类型调整同一游戏的继承值，例如 `{"counter@1":{"step":2}}`。 |
| 实例 | `components.instances` | 用稳定名称指定 `type`、可选局部 `overrides` 和可选 `controls`。 |
| 手写逻辑 | `ui.script` 指向的 Lua | 用 `COMPONENTS["实例名"]` 访问实例，调用方法并连接游戏自己的事件。 |

- `counter@1` 的 `initial` 为整数，默认 0。`step` 为正整数，默认 1。`toggle@1` 的 `initial` 为布尔值，默认 `false`。两个类型都提供 `get()`、`trigger()` 和 `reset()`，分别读取、推进、重置本局状态，返回操作后的值。
- `core.capacity@1` 用正整数 `limit` 指定容量。`trigger()` 尝试占用一次，`release()` 尝试归还，返回是否接受。`get()` 查看剩余量。`core.once@1` 的 `trigger(allowed)` 仅在条件为真且本轮尚未触发时接受，`get()` 查看是否已触发。两者都可以在无控件的逻辑中调用，何时 `reset()` 由游戏决定。
- 改参数时直接改实例：`"Right": {"type": "counter@1", "overrides": {"step": 3}}` 只改 Right 的步长。删掉这项覆盖就恢复游戏默认值，游戏未指定时回到定义默认值。其他参数保持原样。显式设置与默认值相同的数仍是一项覆盖。复盘页导出的修改用同样的规则写进描述。
- 新增实例时在 `instances` 里加一项，再在脚本里接入事件。新增实例不会自动生成界面。
- 交付目录的 `source/ui/component-map.json` 列出每个实例每项参数的 `value` 和 `source`，给出当前值和来源。`default` 和 `default_source` 给出恢复后的值和来源，`definition_default` 保留原定义值。
- 接着改游戏时改交付目录里的 `source/game.json`，再按[生成后接着改](game.md#生成后接着改)制作。生成的 `-components.lua` 每次从描述重新装配，不要手改。

## 组合与成员

将两个或更多行为声明在 `components.compositions` 中。下面是一份 `ui.components`。`pair@1` 把计数和开关接成一个整体。`advance()` 先读开关，再决定是否推进计数。游戏可以多次使用同一个类型。

```json
{
  "compositions": {
    "pair@1": {
      "parameters": {
        "amount": {"label": "增量", "type": "integer", "default": 1}
      },
      "members": {
        "meter": {
          "type": "counter@1",
          "parameters": {"step": "amount"},
          "controls": {"input": "press", "value": "display"}
        },
        "gate": {
          "type": "toggle@1",
          "defaults": {"initial": true},
          "controls": {"input": "switch", "value": "status"}
        }
      },
      "lua": "return {advance = function() if members.gate.get() then return members.meter.trigger() end return members.meter.get() end}"
    }
  },
  "instances": {
    "Left": {"type": "pair@1"},
    "Right": {"type": "pair@1", "controls": {"display": "LocalReadout"}}
  }
}
```

组件作者在成员的 `parameters` 中用「成员参数」指向「组合公开参数」。多个成员可共用一个公开参数，类型需一致，数值范围取各约束的交集。未公开的参数可以在该成员的 `defaults` 里指定。组合的可选 `lua` 接收 `members` 和 `controls`，返回本组的操作方法表。每份组合分别创建这张表和全部成员。当前每个成员可引用一个内置或游戏自定义行为，支持一层组合。

成员的 `controls` 将局部角色指向组合角色。每个角色由一个成员持有。组合自动给出 `实例名/角色` 作为游戏创建控件时可用的名字。例如 `Left/press`，也可像 Right 一样在实例中指定实际名字。请在手写 Lua 中创建对应控件并设置名称。插件不会根据名字自动挂接千星场景对象。

### 接入手写脚本

沿用上面的 `bind` 函数时，将它的签名改为 `bind(item, x, action)`，将点击回调内的赋值改为 `label.text = tostring((action or item.trigger)())`。用下面的入口挂两组控件。将 `ui.case.asserts` 换成 `[{"kind":"log","contains":"mounted"}]` 可先检查装配。另行检查启用、暂停和重开时的反馈。

```lua
function OnStart()
    script.object.showCursor = true
    local a, b = COMPONENTS.Left, COMPONENTS.Right
    bind(a.members.gate, -500)
    bind(a.members.meter, -200, a.advance)
    bind(b.members.meter, 200, b.advance)
    bind(b.members.gate, 500)
    print("mounted")
end
```

### 只改目标位置

改实例后用 `game update` 写进上次的关卡。也可以在复盘页的「调整参数」中展开成员和控件绑定，导出带版本校验的修改，用 `--review` 写回。

| 目的 | 实例的写法 |
| --- | --- |
| 整体新增一组，另在脚本接入事件 | 加 `"Extra": {"type": "pair@1"}` |
| 右组的公开增量改成 3 | `"overrides": {"amount": 3}` |
| 右组计数成员单独改用 5 | `"member_overrides": {"meter": {"step": 5}}` |
| 仅撤销成员覆盖，步长回到 3 | 删掉 `member_overrides` 里的 `step` |
| 撤销组合覆盖，增量回到 1 | 删掉 `overrides` 里的 `amount` |
| 给右组的显示控件换名 | `"controls": {"display": "NewReadout"}` |
| 删除显示角色上的自定义名，回到 `Right/display` | 删掉 `controls` 里的 `display` |

公开参数依次采用组合实例覆盖、游戏中该组合的默认值、组合定义值。成员局部覆盖 `member_overrides` 优先。清除后，有公开连接的成员重新跟随该参数，其他成员依次采用成员默认值、游戏中该行为的默认值、行为定义值。手写代码仍决定何时调用运行中的 `reset()`。

复盘时先按两组的计数按钮，再分别切换两边的开关。只调整右组增量时，确认 `Right/meter` 的反馈变化，同时检查 `Right/gate` 和左组。任一成员未按到或缺少可唯一定位的控件，都要补测。

### 带到另一个游戏

组合和自定义行为都写在游戏描述里。把 `compositions` 里的组合和它直接使用的 `definitions` 复制到另一份描述的 `ui.components`，再写那个游戏自己的 `instances`。有同名类型时先核对版本和内容。游戏默认值、界面、控件名覆盖、手写脚本和历史记录留在原游戏。组合方法和自定义行为包含 Lua，复用前请审阅其中的依赖。

## 添加自定义类型

在 `components.definitions` 里声明版本，例如下面这个按比例换算的行为。定义和实例标识以英文字母开头，可使用英文字母、数字、下划线、点和连字符，类型另加 `@` 和正整数版本。更新行为时换版本号，保留仍有实例在用的旧定义。

```json
{
  "scale@1": {
    "parameters": {
      "factor": {"label": "倍率", "type": "number", "default": 1, "min": 0}
    },
    "lua": "return { apply = function(value) return value * params.factor end }"
  }
}
```

每次创建都会传入新的 `params` 和 `controls` 表。函数体应返回独立的实例表，`controls` 字段留给游戏绑定。参数支持 `integer`、`number`、`boolean`、`string`，数值可带 `min` 和 `max`。自定义 Lua 属于游戏源码，使用前应审阅。录制文件仅提供输入和观察。

## 声明入口依赖与行为接口

在 `ui.wiring` 里写依赖。以下是两个纯逻辑实例的接线。它们可以来自按钮、计时回调或上层行为，不要求特定界面。

```json
{
  "components":{"instances":{"Budget":{"type":"core.capacity@1"},"First":{"type":"core.once@1"}}},
  "wiring":{
    "required":["Budget","First"], "optional":[], "trace":true,
    "links":[{"from":"Budget","to":"First","reason":"仅在本次占用成功后允许首次触发"}]
  }
}
```

在脚本回调中显式调用 `local accepted = COMPONENTS.Budget.trigger()` 和 `COMPONENTS.First.trigger(accepted)`。连接只描述依赖，事件顺序与状态更新由手写 Lua 控制。`optional` 列出入口能安全处理缺席的实例。`links` 两端必须存在，可指向基础实例、`组合/成员` 或独立持有动作状态的组合。未纳入必需或可选列表的实例会出现在 `wiring.undeclared`。

自定义定义或组合可用 `interface` 说明方法及反馈。下面是组合定义中的一个字段。`store` 是已有成员，`apply`、`amount` 是该组合公开的控件角色。

```json
{
  "interface":{
    "startup":["apply","amount"],
    "actions":{
      "take":{"label":"占用","owner":"store","input":"apply","feedback":["amount"]},
      "reset":{"label":"重置","owner":"store","feedback":["amount"]}
    },
    "reset":"reset"
  }
}
```

- `actions` 对应返回表中可调用的方法。`owner` 指向组合的状态成员，省略时归动作自身。`input` 和 `feedback` 是角色，基础行为使用自身角色。脚本直接调用时可省略输入。`reset` 指明重置方法，入口安排调用时机。
- `startup` 只列启动时就应存在的控件。制作时在干净会话逐一查找，缺失或同名会报告实例和角色。按需创建的控件放在相应操作后的回归里验证。启动检查无法证明回调已经连好。
- 声明接口后，工厂可调用 `observe("take", accepted, reason, before, after)`。每次调用报告一次，`accepted` 用布尔值，`reason` 用文本或 `nil`，前后值可用有限数字、布尔值、文本或 `nil`。文本请控制在 512 字节内。`wiring.trace=true` 时，这些报告由生成的普通 Lua 使用 `print` 写出，避免包含私密内容。关闭观察时报告函数为空操作，判定用例需同时调整。
- 先试接受和拒绝，再重置并重复操作。用[试玩复盘](playtest-recording.md#从一次操作看规则反馈)核对脚本报告、控件和画面。千星编辑器的导入、场景接线、原生运行和设备表现仍需单独核对。

## 通过助手制作

在 [MCP](../../docs/mcp.md#玩法组件) 中用 `capabilities` 查看 `component_library`。把上面的游戏描述交给 `produce`。修改时改描述，把 `{"schema": "miliastra-game-update/v1", "description": "game.json", "previous": "上次的输出目录", "review": "component-edits.json"}` 交给 `produce`，`review` 可省略。最后把新关卡的 `level/play.json` 和原始记录交给 `simulate` 做对照。
