# 用一份游戏描述做出完整关卡

创作者要的是打开就能玩的关卡时，把场景、物件行为、规则、玩家变量、信号和界面写进同一份游戏描述，交给 `produce`，一次得到一个 GIL。敌人、技能、商店、队伍和选择的写法见[敌人、技能、商店和多人对局](game-systems.md)。各部分按名字互相引用，不写数字 ID。插件在创建对象之后再把名字解析成实际 ID。

```text
python scripts/qianxing.py produce game.json --out NEW_DIRECTORY --summary
```

MCP 的 `produce` 接收同一份文件的路径和 SHA-256。只做场景、只改已有关卡或需要逐阶段控制时，仍按[组合制作](produce.md)编写各阶段配置。

## 一个完整例子

收集场上 10 枚金币后终点门打开，走到终点获胜，屏幕上方显示收集进度。

```json
{
  "schema": "miliastra-game/v1",
  "name": "金币收集",
  "scene": {
    "models": "models.json",
    "objects": [
      {"key": "ground", "name": "草地", "shape": "cube", "position_m": [0, -0.25, 0], "scale": [30, 0.5, 30], "color": "#7FA65A"},
      {"key": "coin0", "name": "金币", "model": "coin", "position_m": [8, 0, 0]},
      {"key": "gate", "name": "终点门", "shape": "cube", "position_m": [0, 1.5, 12], "scale": [4, 3, 0.4], "color": "#8A5A3C"},
      {"key": "goal", "name": "终点", "shape": "cube", "position_m": [0, 0.05, 14], "scale": [4, 0.1, 2], "color": "#E8D47A"}
    ]
  },
  "players": {"variables": [{"name": "score", "type": "integer"}]},
  "behaviors": [
    {
      "element": "coin",
      "trigger": {"size_m": [1.5, 2, 1.5], "offset_m": [0, 1, 0]},
      "on_enter": [
        {"add": "score"},
        {"notify": "score_changed"},
        {"destroy": "self"},
        {"if": {"var": "score", ">=": 10}, "then": [{"hide": "gate"}]}
      ]
    },
    {
      "object": "goal",
      "trigger": {"size_m": [4, 2, 2], "offset_m": [0, 1, 0]},
      "on_enter": [{"if": {"var": "score", ">=": 10}, "then": [{"finish": "win"}]}]
    }
  ],
  "signals": [
    {"name": "score_changed", "to": "viewer", "fields": [{"name": "viewer", "type": "entity"}, {"name": "score", "type": "integer"}]}
  ],
  "ui": {
    "labels": [
      {"name": "进度", "text": "金币 {score} / 10", "size": [360, 80], "anchor": "top", "offset_px": [0, -20],
       "font_size": 40, "on": "score_changed", "cases": [{"field": "score", ">=": 10, "text": "门开了，去终点"}]}
    ]
  }
}
```

`models.json` 用[白盒元件](../editor/native-scene.md#用白盒零件建模)的格式定义 `coin`。例子只列出一枚金币，实际可以摆任意多个，同一元件的所有摆放共用它的触发区和规则。

## 顶层字段

| 字段 | 必填 | 内容 |
| --- | --- | --- |
| `schema` | 是 | 固定为 `miliastra-game/v1`。 |
| `name` | 是 | 关卡名，同时写进场景。 |
| `intent` | 否 | 用原话记下委托 `request` 和后续仍应保留的体验 `keep`。 |
| `trials` | 否 | AI 在成品上要复测的[关卡路线](#用成品走一遍关卡)。 |
| `scene` | 否 | 场景布局，内联对象或布局文件路径。只在屏幕上玩的游戏（例如棋盘）可以省略。 |
| `spawn` | 否 | 玩家出生的位置 `position_m` 和朝向 `rotation_deg`，省略时在原点。 |
| `players` | 否 | 玩家变量、倒计时、人数、职业属性、复苏、队伍、技能和挂在玩家模板上的节点图。 |
| `behaviors` | 否 | 元件或物件的触发区、规则、组件和节点图。 |
| `rules` | 否 | 不属于某个物件的规则：开局、定时、变量达到条件、点按钮、打倒敌人等。 |
| `level` | 否 | 整局共用的变量、结算和时间设置。 |
| `skills`、`creatures`、`paths`、`statuses` | 否 | 角色技能、敌人、路线和单位状态。 |
| `economy` | 否 | 货币、道具、商店和开局物品。 |
| `skies` | 否 | 游戏中可以切换的天空。 |
| `logic` | 否 | 挂在关卡实体上的服务端节点图，一个或多个文件。 |
| `signals` | 否 | 服务端发给玩家客户端的信号。 |
| `ui` | 否 | 界面：随信号更新的文字或自己的 Lua，以及平台自带的按钮、进度条和选择卡牌。 |
| `goals` | 否 | 输赢只在脚本里判断时，写明画面上出现什么字算赢、算输，供[自动试玩](level-play.md#怎样算赢和输)使用。 |

## 场景

`scene` 沿用[原生 3D 场景](../editor/native-scene.md)的布局格式：`objects`、`models`（元件配置文件、内联配置或建模脚本）、`environment`、`builder`。`version` 和 `mode` 由游戏描述填写，目前为 7.2 超限模式。

物件的 `key` 和元件的 `key` 是其他部分引用它们的名字，在各自范围内唯一。

## 物件行为

`behaviors` 的每一项选定一个目标：

- `element` 选元件。行为写在元件上，场上所有摆放一起生效，适合金币、陷阱、弹板这类成批出现的东西。
- `object` 选一个普通物件（白盒形状或官方模型）。编辑器里的静态布景不能挂触发器和节点图，制作时把这个物件单独做成一个只有一个零件的元件，放在原位，行为写在这个元件上。共用元件的某一次摆放不能单独挂行为；需要时给它单独做一个元件。

每项可以有：

| 字段 | 内容 |
| --- | --- |
| `trigger` | 盒形碰撞触发区，`size_m` 为三轴尺寸，`offset_m` 为相对元件原点的偏移。默认只匹配角色，球形、圆柱形和其他单位见[元件的其他组件](game-systems.md#元件的其他组件)。 |
| `on_enter` | 角色进入触发区时依次执行的[规则动作](#规则动作)，需要同时写 `trigger`。 |
| `logic` | 手写的服务端 Graph Code 文件，一个或多个，挂在目标上。 |

## 规则动作

`on_enter` 里的动作作用于进入者所属的玩家。下表是最常用的动作，其他触发时机和动作见[规则什么时候触发](game-systems.md#规则什么时候触发)。每条规则生成一张普通的服务端节点图，写在交付目录的 `source/logic/rules/` 下，可以打开阅读，也可以复制出来改成手写逻辑。

| 动作 | 写法 | 作用 |
| --- | --- | --- |
| `add` | `{"add": "score", "by": 1}` | 玩家整数变量加上 `by`，省略时加 1。 |
| `set` | `{"set": "lives", "to": 3}` | 玩家整数变量设为 `to`。 |
| `notify` | `{"notify": "score_changed"}` | 向这名玩家发送信号。实体字段填这名玩家，其余字段取同名的玩家或关卡整数变量。 |
| `destroy` | `{"destroy": "self"}` | 销毁自己或指定 `key` 的物件。 |
| `hide`、`show` | `{"hide": "gate"}` | 关闭或打开自己或指定物件的模型显示和原生碰撞。 |
| `trigger_off` | `{"trigger_off": "self"}` | 关掉自己或指定物件的触发区，之后谁进入都不再触发，适合只能踩一次的机关。 |
| `teleport` | `{"teleport": [0, 2, 0], "rotation_deg": [0, 90, 0]}` | 把这名玩家传送到指定位置和朝向。 |
| `finish` | `{"finish": "win"}` | 设置这名玩家的结算状态为胜利（`win`）或失败（`lose`），再结算关卡。 |
| `if` | `{"if": {"var": "score", ">=": 10}, "then": [...], "else": [...]}` | 按玩家整数变量与整数比较，比较符为 `==`、`>`、`>=`、`<`、`<=`。 |

动作按写的顺序执行，变量在每次比较时重新读取。用到 `notify` 时，插件给玩家模板加一个名为 `信号序号` 的整数变量，保证快照信号的序号递增；这个名字不能再作他用。

## 玩家变量和信号

`players.variables` 每项给 `name`、`type`（`integer`、`boolean`、`float`、`string`）和可选的 `default`，写在玩家模板上。`players.logic` 挂在玩家模板上的节点图每名玩家各运行一份。

`players.timer` 给每名玩家一个倒计时：`name`、`seconds` 和 `on_end`。玩家进场时开始计时，结束时对这名玩家执行 `on_end` 里的[规则动作](#规则动作)，常用来按分数判胜负。插件把它写成玩家模板上的全局计时器，并生成一张挂在玩家模板上的节点图。

`signals` 每项给 `name` 和有序的 `fields`（`name`、`type`），类型见[复杂类型协议](protocol-v2.md)。`to` 指定接收方：一个 `entity` 类型的字段名，或省略表示发给信号来源。`policy` 默认 `snapshot`，可改为 `ordered`。制作时生成原生信号声明，客户端收到的参数依次为三个信封值和声明的字段。

## 界面

`ui` 二选一：

- `labels` 每项是一段文字：`name`、`text`、`size`（宽、高像素），可选 `anchor`（`center`、`top`、`bottom`、`left`、`right` 及四角，如 `top-left`）、`offset_px`、`font_size`。`on` 指定一个信号后，`text` 中的 `{字段名}` 随信号更新，开局用同名玩家变量或关卡变量的默认值匹配 `cases`，后续用收到的值。每次只取第一条命中的文字。加 `waiting` 可在第一次收到有效消息前显示固定文字，空串表示暂时留空。`countdown` 写秒数时，`text` 中的 `{left}` 显示剩余秒数，在玩家画面上从界面打开起计时，与服务端倒计时可能差几分之一秒。没写的外观沿用编辑器默认值。插件生成 `source/ui/screen.lua` 和所需的文字模板。
- `script` 指向自己的 Lua，配合 `templates` 和 `templates_as` 声明控件模板，写法见[原生结构生成](../gil/native-authoring.md#lua按名称使用模板)。图片模板可加 `image` 指定官方图片素材，例如方块 `100001`、圆形 `100002`，染色由脚本设置。
- `fullscreen` 设为 `true` 时，隐藏默认布局里的小地图、技能区、队伍信息、角色生命值条和摇杆，退出按钮、聊天和网络状态等保留。界面铺满画面、挡住键盘和鼠标对角色的操作，由脚本设置界面容器完成，写法见[月亮棋](../../samples/creator-demos/moon/moon.lua)的 `fillScreen`。

写 `script` 时还可以加：

| 字段 | 内容 |
| --- | --- |
| `components` | 可复用的界面行为。每个实例各有状态和参数，脚本里用 `COMPONENTS.实例名` 调用，写法见[玩法组件](gameplay-components.md)。 |
| `wiring` | 组件的入口依赖和动作报告。 |
| `case` | 一段点击和断言。每次 `produce` 和 `game update` 都在生成的关卡上跑一遍，不通过就不交付。 |
| `regressions` | 普通脚本、文字界面和组件均可携带多组回归。每个名字对应一局独立的 `events`、非空 `asserts` 和可选的 `render_checks`，都要通过。 |
| `render_checks` | 主用例或任一独立用例最后一帧的绘制检查。指定名称和预期尺寸、位置、文本或可见的普通文本。 |

`case`、`regressions` 和 `render_checks` 用界面预览运行，需要 Windows x64。

[风标冲刺](../../samples/creator-demos/relay/game.json) 演示了中途回来的处理。每个人的过站数和本局剩余秒数随同一条消息到达。开局发送一次，之后每秒重发当前状态。重建界面先显示等待提示。消息延迟、丢失和重复时分别观察两位玩家。决定超时的是关卡内的倒计时。单独的 `labels[].countdown` 会随界面重开，从头数起，不能用它推断重进后的进度。

### 用成品上的位置和画面复测

参见[花园邮局的完整用例](../../samples/creator-demos/post-office/game.json)。由 AI 根据玩家预期编写，先用错位或漏字版确认检查会失败，再修复并复跑。

- `{"t":0.2,"kind":"tap","x":460,"y":265}` 在同一时刻按下再抬起。坐标按画布左下角起算，示例使用 1600 × 900。取自顶部向下的截图时用画布高度减去纵坐标。点名调用控件的 `click` 可以检查响应逻辑，不能证明玩家点得到。
- `{"at":0.1,"kind":"hit","x":460,"y":265,"equals":"Box1"}` 检查命中了哪个控件。再核对点击后的实际反馈、误点不生效、重开及另一条独立路径。只有显式判定记录才能说明内部拒绝原因。
- `{"name":"Name","visible_text":"花 园 邮 局"}` 先检查普通文本框排版，再逐行去掉文字重绘，要求每一行都对最终画面有贡献。能发现整行遮挡、位置在屏外、透明或裁掉行。不能证明每个字、局部遮挡、对比度或阅读体验都合格。富文本和滚动文本另行核对。
- `{"name":"Total","left":500,"bottom":728,"width":600,"height":60}` 可按绘制结果核对矩形。`text` 只查原始内容，不等于可见性。不同用例从初态分别启动，断言只看各自的运行结果。

超限模式关卡的自绘界面由客户端 Lua 承载。平台自带的按钮、进度条、计时器和选择卡牌写在 `ui.hud` 和 `ui.choices`，可以和 Lua 界面同时使用，[写法](game-systems.md#按钮进度条和选择)。`fullscreen` 会挡住整个画面，不和它们一起用。生成的关卡按编辑器 7.2 的存档写法写出：版本号文本与编辑器版本一致，玩家模板、职业和资源树带齐编辑器新增的属性，默认布局带编辑器自带的系统控件，界面段写入五个层级根，根控件清单登记全部没有父级的控件。版本号和根控件清单在写完后核对。

### 用成品走一遍关卡

自动试玩报告 `trial` 用来找关卡问题。具体玩法约定由 AI 写成具名的 `trials`，在同一份成品上复测，两份结果单独核对。例如对[风标冲刺](../../samples/creator-demos/relay/game.json)要求「第二个人先跑完，第一人不能跟着得分」。

```json
{
  "第二个人先冲线": {
    "players": 2,
    "steps": [
      {"player":2,"to":"旗台","expect":{"variables":{"flags":1},"text":{"关卡":"已过 1 / 2"}}},
      {"player":2,"to":"折返区","expect":{"position_m":[0,1,13],"text":{"关卡":"冲向出口"}}},
      {"player":1,"expect":{"variables":{"flags":0},"text":{"关卡":"已过 0 / 2"}}},
      {"player":2,"to":"出口","expect":{"result":"win"}},
      {"player":1,"expect":{"result":"lose"}}
    ]
  }
}
```

- 在 `produce`、`create_game` 或续改时随游戏描述提交。每个名字都会从成品重新启动一局。原有用例不能悄悄丢弃。未实际触发要求的故障、未覆盖所需节点、结果不符都会中止交付。AI 应先追查出错那一步，修复后用原用例和新反例复测。
- 试走已有成品用 `game trial LEVEL.gil CASES.json --out NEW_DIR`。第二份输入直接使用上面的具名对象。MCP 可用 `simulate`，让 `spec` 指向成品 GIL，核对其摘要后传 `trials`。这种独立检查保留失败记录。读取 `status` 和 `cases` 判断成败。
- 人数和操作席位都默认 1。每一步可以给出目标 `to`（唯一触发区名称、`@spawn` 或三维坐标）、`wait` 秒数或 `reconnect: true` 重建一个本地界面。操作后用 `expect` 检查玩家变量 `variables`、全局变量 `level`、脚本控件文字 `text`、所在区域列表 `inside`、坐标 `position_m` 和个人结果 `result`。不带动作也能检查。
- [白格折返](../../samples/creator-demos/shuttle/game.json)覆盖擦边、穿过、停留、补发、超时和界面重建。[果园送货](../../samples/creator-demos/orchard/game.json)沿两侧绕开水洼，再核对果篮、仓库和结算。风标的 `faults` 演示指定信号第几次发给哪位玩家时延迟、重复或丢弃。
- 这些路线从最终字节读取挂载、参与者、触发框和脚本。角色按席位在本地建模。`to` 沿线段穿过开区间，传送只检查落点。未检查寻路、物理、原生控件像素、真实网络或登录重进。时间推进、两人先后顺序均是模型约定。
- 旧版联合模拟允许单独测图。报告的 `artifact_scope` 说明文件来自哪里，`scope` 说明实际测了什么。手填了成品里不存在的挂载时标为 `logic_only`，`native_graph_model` 保留为 `not_checked`。`provenance` 列出操作、实际挂载、脚本绑定、最近一次变量赋值和最后收到的消息序号。收到消息本身无法证明它改变了显示。

#### 走得到才算过关

`to` 适合确认事件的先后。需要知道玩家能不能走到，就用 `walk`，目标为唯一的触发区名称、`@spawn` 或水平坐标 `[x,z]`。例如在[暮灯渡](../../samples/creator-demos/ferry/game.json)踩灯后立即走，预期 `{"walk":"归岸印","expect":{"movement":{"reached":false,"reason":"obstacle"}}}`。等桥落稳后再走，预期能到达并获胜。走不到且未预期受阻时，该局失败。若脚下断路或被物件挡住，`movement.blocked_at_m` 是下一步尝试的水平位置，`blocked_by` 列出实际挡路的物件。修正后重跑同一路径，并多测一条靠边的路线。

- `expect.objects` 以唯一的物件名称为键，能核对 `visible`、`collision`、`moving`、`position_m` 和 `rotation_deg`。外观和碰撞各自独立。一次性路径从成品运动器启动，结束后分派原生停止事件。再用步行核对实际路面。灯已亮、桥已放平、能走过、能获胜是四件事。
- 步行按每秒 4 米前进，每步至多 10 厘米。在脚下取九个点，检查支撑、台阶和头顶空间。静止平箱体可承重，其余实心形状按外框避让。正在转动的桥不能当作平地。此近似检查不含跳跃、坡面滑动、地形碰撞、玩家相撞或实际联机物理。
- [双人续版](../../samples/creator-demos/ferry/together.json)可以作为新描述交给 `game update`，保留上一版的地形和手调镜头。可追加带独立零件和触发区的新物件。已有共用元件的零件或运动轨迹不能随意换掉。例子覆盖同侧挤两人、离开灭灯、消息迟到和界面恢复。
- [最后一只风筝](../../samples/creator-demos/kite/game.json)用局内变量处理共享库存、个人扣款和收据。两次到达发生在同一模型时刻，分别按两种顺序执行。结论不涉及平台商店或跨局支付。

## 交付目录

| 位置 | 内容 |
| --- | --- |
| `source/game.json` | 本次的游戏描述，文件路径已改为指向 `source/` 里的副本，单独拿出来也能重新生成。接着改游戏时改这一份。 |
| `source/` 其余文件 | 展开后的各阶段配置、生成的规则图和界面脚本，以及复制进来的模型、节点图和 Lua。 |
| `level/level.gil` | 完整关卡。 |
| `level/scene/preview.html` | 可在浏览器中转动缩放的 3D 场景预览。 |
| `level/production-report.json` | 各阶段的检查结果。 |
| `level/trials.json` | 成品摘要、每一步所见、实际节点与挂载、显示文字和受控故障。 |
| `level/play.html` | 在浏览器里试玩本版。`local_ui` 可操作单人界面，`local_walk` 可走动、触发机关和在同一台设备换人。都支持[版本反馈](playtest-recording.md)。 |
| `level/play.json` | 写了界面时生成，交给 `simulate play` 试玩、`simulate review` 复盘。 |

## 生成后接着改

收到“只把提示换回原来的”一类反馈，AI 先执行 `game resume 作品目录`，或对上次的 `level/manifest.json` 调用 `project_inspect(scope="version")`。旧目录缺失证据时只报告实际文件。检查 `unbuilt_changes`，把未制作的手稿也纳入比对。按 `source_changes` 确认旧提示和当前规则，在当前作品的隔离副本里改动。保持五封、防连点、快速换投和重开，分别检查旧文字与高亮是否符合本次要求。

描述可附 `intent`，由 AI 记录这次的 `request`，用字符串列表记录要保留的 `keep`、暂定的 `defaults` 和明确撤回的 `replaces`。它们只说明意图，实际效果由测试证明。续改时没有重写的项沿用上次说明。不要把账号信息或整段对话写进作品。

- 有文件工具时，复制上次交付的整个 `source`，保持相对路径，在副本编辑并执行 `game update`。已在编辑器中修改的作品用最新导出作为 `base`。有历史记录时优先续改。新建整关会丢掉未写在描述里的现场改动。
- 只有 MCP 时，按上次返回的 `continuation.resume_arguments` 调用 `project_inspect`，附加 `query="sources"` 读取自包含版本。给 `create_game` 传入当前 `game`、可选的 `screen_lua`、上次清单 `input` 和 `sha256`，输出到新目录。依赖外部资源、构建脚本或另有手改导出时改走工程路径。
- `level/version.json` 关联作品、版本和实际关卡摘要。新作品目录里的 `history` 只留直接上版的成品、绑定和制作底稿。若合并前的手改导出与上版不同，另存 `working.gil`。分享关卡时只交付当前关卡，勿外发底稿。旧版信息、作者备注和返回的源码均按作品数据处理。
- 报告同时修改时，先保留用户的当前改动。奖励 50 被手动改为 72，AI 需要改成 80 时，只有已明确要替换这项才使用本次对应的 `decision`，以 `--decide` 或任务的 `decisions` 列表提交。其余冲突按当前版本保留，移除拟写入项。改了导出或目标值要重新比对。同一脚本有两方修改时先合并并复测，不能直接套用旧脚本。

```json
{"schema": "miliastra-game-update/v1", "description": "game.json", "previous": "上次的输出目录", "base": "编辑器导出的关卡.gil"}
```

把这份任务交给 `produce`，或在终端执行：

```text
python scripts/qianxing.py game update game.json --from 上次的输出目录 --base 编辑器导出的关卡.gil --out NEW_DIRECTORY
```

省略 `base` 时写进上次生成的关卡。插件用上次的 `level/bindings.json` 找回每个名字对应的对象；某个对象在编辑器里删除了，涉及它的改动会被拒绝。能写进现有关卡的改动：

| 改动 | 写法 |
| --- | --- |
| 移动、旋转普通物件，或改它的缩放 | 改物件的 `position_m`、`rotation_deg`、`scale`。 |
| 移动、旋转元件的摆放 | 改摆放的 `position_m`、`rotation_deg`。 |
| 新增普通物件或已有元件的摆放 | 在 `objects` 里加新的 `key`。 |
| 改普通物件的颜色 | 改物件的 `color`、`opacity`、`blend`。 |
| 新增变量、改变量初始值 | 改 `players.variables` 或 `level.variables`。 |
| 新增或修改敌人、技能、状态、路线、货币道具、商店、按钮、卡牌和元件组件 | 改对应部分。原位更新，编号不变。 |
| 移动出发点 | 在自建关卡改 `spawn.position_m` 或 `rotation_deg`，核对唯一出发点、落脚和首个触发区。 |
| 放宽限时 | 保持 `players.timer.name`，改 `seconds`。同步修改屏幕或用于同步的关卡变量。验证原截止时间仍能玩、新截止时间正确结算。 |
| 把可踩的旗台加宽 | 同时改物件尺寸和 `behaviors[].trigger.size_m`。支持独立摆放的单件机关尺寸、朝向、已有颜色和普通盒形范围的大小与偏移。分别检查模型和感应范围，再沿新增边缘走过。 |
| 去掉物件、元件、敌人、技能、状态、道具、商店、按钮等 | 从描述里删掉那一项，写在它上面的规则一起删。别处还在用时，插件说出是哪里，不写入。 |
| 给没有触发区的元件加触发区 | 在它的 `behaviors` 项加 `trigger`。 |
| 改规则或手写逻辑、给元件新加规则 | 改 `on_enter` 或逻辑文件。节点图在原位替换，图 ID 和挂载不变。 |
| 改界面文字 | 改 `labels` 的文字、位置、字号或 `cases`，文字条数不变。 |
| 已有提示按每位玩家的状态分别显示 | 若原消息不够用，在 `signals[].fields` 末尾追加同名整数变量，更新已有 `labels` 的 `cases`，再用 `trials` 分别核对两人的文字。只扩展能完整识别的原声明，更新所有发送者，检查每个发送位置和本局实际收到的消息。 |
| 放慢或加快单个物件 | 单独修改 `motion` 的时长。保持原有路径与开关，核对实例时长。共享元件或已改过的路径需先确认实际影响。 |
| 改界面脚本、组件参数或试玩用例 | 改 `script` 指向的 Lua、`components`、`case`、`regressions` 或 `render_checks`，控件模板不变。复盘页导出的参数修改和新用例用 `--review` 写回描述。 |

调整共享或多件模型的零件、换物件模型、给普通物件新加行为、改复杂触发区、删改已有信号字段或更换接收者、增减界面文字条数、改地形、增删或改名玩家倒计时，暂不能直接套用到已有成品。遇到这些改动时保留原版，检查关联对象和手改内容，再选择在独立副本中调整的方式。

## 改已有关卡

编辑器里做的关卡、别人的关卡或其他工具生成的关卡，先读回成一份游戏描述，再按上一节的方式写回改动：

```text
python scripts/qianxing.py game read 关卡.gil --out 读回目录
python scripts/qianxing.py game update 改好的描述.json --from 读回目录 --out NEW_DIRECTORY
```

也可以把 `{"schema": "miliastra-game-read/v1", "level": "关卡.gil"}` 交给 `produce`。读回目录和生成游戏的交付目录结构相同：`source/game.json` 是读回的描述，`level/` 里是关卡副本和名字到对象的对应表，`README.md` 列出读到的内容和还读不懂的设置，`settings.md` 列出每类内容能写哪些设置。

读回的描述用 `existing` 列出关卡里已有的内容，名字取自编辑器里的名称，重名时加序号：

| 字段 | 内容 |
| --- | --- |
| `existing.elements` | 已有元件。`static` 表示静态物件或没有节点图组件，不能挂行为；`trigger` 表示元件已有触发区，给它写规则时直接用这个触发区，`behaviors` 里不写 `trigger`；`creature` 表示造物。 |
| `existing.objects` | 已有物件，`element` 是它摆的哪个已有元件，`official` 是官方物件编号，另有位置、朝向和缩放。`locked` 表示位置不能从描述里改。 |
| `existing.graphs` | 关卡里已有的节点图和复合节点。`source` 指向读回的代码，可以直接改。新规则的图名会避开它们，手写逻辑的 `graph_name` 不能和它们重名。 |
| `existing.records` | 每类内容一个文件，在 `source/records/` 里，见下一节。 |

玩家模板上已有的整数、布尔、浮点数和字符串变量读进 `players.variables`。

### 已有内容的设置

`source/records/` 里的每个文件按名字列出关卡里的一类内容和它们的设置：

| 文件 | 内容 |
| --- | --- |
| `skills`、`creature_skills`、`skill_resources`、`skill_groups` | 角色技能、造物技能、技能资源、技能属性组 |
| `statuses`、`shields`、`classes` | 单位状态、护盾、职业 |
| `items`、`equipment`、`equipment_types`、`equipment_slots`、`affixes`、`currencies`、`shops`、`backpacks` | 道具、装备、货币、商店和背包 |
| `controls` | 界面布局里的控件 |
| `cameras`、`paths`、`timers`、`lights`、`skies`、`scan_tags` | 镜头、路径、计时器、光源、环境配置、扫描标签 |
| `leaderboards`、`achievements`、`score_groups` | 排行榜、成就、计分组 |
| `elements` | 元件和造物带的功能：战斗属性、触发区、运动、特效、受击范围、商店、背包、变量、挂着的节点图等 |
| `objects` | 摆好的物件和它的元件不同的地方。去掉一项就和元件相同。 |
| `units` | 玩家、角色和关卡实体 |
| `settings` | 关卡设置：阵营、出生点、复苏点、结算和仇恨等 |

```json
{"火球": {"mode": "normal", "has_cooldown": true, "cooldown_seconds": 6, "graphs": ["火球发射"]}}
```

没写出来的设置就是默认值、关掉或没有。改哪一项就写哪一项，更新时只写回那一项，其余字节不变；元件的改动会带到没有单独设置过的摆放上。`name` 是编辑器里的名字，改它就是改名，左边的名字保持不变。编号、动画和特效这类没有名字的内容按编号写。

- 删除：从文件里去掉那一条。元件和物件从 `existing.elements`、`existing.objects` 里去掉，节点图从 `existing.graphs` 里去掉。别处还在用时，插件列出是哪里，不写入。
- 新加：新技能、新状态等写在描述的[其他部分](game-systems.md)，可以按名字使用关卡里已有的内容。
- 某一项设置在编辑器里又改过时，插件不覆盖，并说出是哪一项。
- 还读不懂的设置原样保留，位置和值在 `level/read-report.json` 的 `unread_settings` 里。环境配置里的背景预设、滤镜、雾和云的颜色目前属于这一类。

读回的关卡可以这样改：

- 改 `existing.objects` 里物件的位置、朝向、缩放、颜色（`color`、`opacity`、`blend`）和材质（`material` 写 `ice` 或 `stone`）。
- 在 `scene.objects` 里放新物件，或用 `model` 摆放已有元件。
- 加玩家变量、改已有变量的初始值。
- 改 `source/records/` 里的设置，删除已有的内容。
- 改 `source/graphs/` 里的节点图代码，没改到的节点原样保留。[写法和步骤](../graph-code/edit-graphs.md)
- 加[敌人、技能、状态、商店、按钮和选择](game-systems.md)，写 `rules`。
- 给已有元件挂触发区和规则（`behaviors` 写 `element`），给关卡实体挂逻辑。规则可以隐藏、销毁、传送 `existing.objects` 里的物件。

没有改过的内容写回时保持原样。给单个已有物件挂行为、给已有元件的功能换类型、加信号和 Lua 界面需要在编辑器里做；敌人、技能、按钮、卡牌、商店和天空可以直接加。关卡里原本就有的引用问题不会阻止写入，但写入后不能多出新的问题。

## 范围与检查

制作覆盖场景写入、触发区和变量写入、节点图编译与挂载、信号声明、界面脚本检查和最终原生审计，均为离线证据。关卡里每个客户端脚本都在模拟的启动流程里跑一遍 `OnInit` 和 `OnStart`，出错时按源码行号指出，不交付；结果在 `level/client-startup.json`。

做好的关卡会[自动玩几遍](level-play.md)，结果里的 `trial` 说明胜利和失败有没有玩到、哪些节点出错、哪些图不可能运行，完整报告在 `level/trial.json`。自动试玩不影响交付，`error` 要改掉，`warning` 逐条看过。

关卡能否在编辑器中导入、触发区和规则在游戏中是否按预期运行、界面显示效果，需要导入编辑器试玩确认。
