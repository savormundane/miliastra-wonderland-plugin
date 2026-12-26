# 联合场景

[自动试玩](level-play.md)让玩家自己找路。想固定步骤反复检查时，写一份场景：几个客户端脚本、一个关卡、按顺序的操作和断言。

```text
python scripts/qianxing.py simulate run SCENE.json --timeout 30 --out NEW_REPORT.json
```

```json
{
  "schema": 2,
  "clients": [],
  "server": {"source": "level.gil", "players": 1},
  "steps": [
    {"op": "walk", "to": [8, 0, 0]},
    {"op": "tick", "dt": 4},
    {"op": "observe", "entity": "player:1", "path": "variable", "variable": "score", "name": "第一枚金币"},
    {"op": "tick", "dt": 60}
  ],
  "assertions": [
    {"entity": "level", "path": "ended", "equals": true},
    {"entity": "player:1", "path": "result", "equals": "lose"}
  ]
}
```

## 选择验证范围

AI 按要验证的玩法写场景。一般关卡用下文的 `players`、`seed` 和 `walk` 等操作，检查从开局到结算的表现。要精确检查挂载、路线、计时器或存档时，用 `server.graph_ids` 指定本轮验证的图。也可以用 `route`、`settle`、`reenter` 等步骤，或指定客户端读取的 `variables`，进入同一套按图验证的模型。

这两种场景分开运行。按图验证时不写 `players`、`seed` 和客户端的 `player`，仅服务端或涉及画面点击时列出实际挂载的 `graph_ids`。用到模拟初值或手工指定的实例时，按报告里的来源限定结论。不要让创作者提供图编号或决定挂载位置。

## 先看看玩家的画面

AI 可以在指定时刻加入 `{"op":"screen","client":1086324737}`，用实际玩家编号。MCP `simulate` 返回最近两张观察图，一次最多取十二张。让 AI 从看得到的图案选择点位，再加 `tap` 和 `expect` 分别检查实际命中和文字绘制。只观察没有断言时保留未验收状态。画面列表中的文字可能被遮挡，不单独作为可见性证明。

同一份 `level` 和 `simulation` 制作中，符合范围的单人或两人界面会附带[同屏试玩](playtest-recording.md#一台设备上各点各的画面)。浏览器模型须对上关卡联测的每个断言、消息、计时器和最终变量。每次打开还会在浏览器内检查一遍，再用新的运行环境开局。测试中的丢包、迟到、重复输入不会带入自由试玩。

## 两人抢同一束光

可以直接委托「两个人等灯亮了再抢，先点到的人赢。上一轮迟到的点击不算」。AI 可从[完整样本](../../samples/creator-demos/first-light/job.json)制作独立副本。测试在灯亮前点一次，第一轮让第二人的请求延迟到下一次开灯的瞬间，重复投递首位玩家的请求和得分回信，再让第二人赢。核对两边实际显示的轮次与各自得分，以及关卡总胜场。

这个按图验证的坐标联测中，在场玩家列表只含从同一成品读到并实际接入模拟的玩家，按场景客户端声明顺序排列。不能用关卡实体或任意数字替代玩家。信号到达顺序采用下文的模型时钟约定。这里没有验证平台匹配、真实网络延迟或多个设备的同时输入。

## 从最终关卡点到保存结果

需要判断「我退出再回来还能接上吗」时，先把界面、生成的存档图和检查场景放入同一次制作。由 AI 从关卡找出玩家和图，或沿用已核对的本轮声明。下面是灯塔值班的片段，数字仅用于这个样本。完整的两人故障实验见[灯塔回归](../../scripts/test_creator_journeys.py)。

```json
{
  "schema": 2,
  "clients": [{"id":1086324737,"source":"@level","mapping":"watch.lua"}],
  "server": {"source":"@level","graph_ids":[1074100100]},
  "steps": [
    {"op":"tick","dt":0.03},
    {"op":"expect","client":1086324737,"path":"text","control":"记录","equals":"值班 0 次"},
    {"op":"tap","client":1086324737,"x":930,"y":450,"hit":"值班"},
    {"op":"tick","dt":0.03},
    {"op":"expect","client":1086324737,"path":"text","control":"记录","equals":"值班 1 次"},
    {"op":"settle"},
    {"op":"reenter"},
    {"op":"restart_client","client":1086324737},
    {"op":"tick","dt":0.03},
    {"op":"expect","client":1086324737,"path":"text","control":"记录","equals":"值班 1 次"}
  ]
}
```

- `tap` 从画布左下角按坐标点击，`hit` 可要求命中特定的动态控件。支持 1600×900 和 1280×720。它通过最终 GIL 的默认布局、动态模板、挂载脚本及随包 Studio 的点击检测运行。多脚本或多个生效界面无法唯一定位时拒绝推断。需要画布依赖，首次可能下载。带服务端的画面和逻辑必须来自同一关卡。按图验证时，点击测试限定为真实玩家实体及已挂载图，不接受凭空指定的挂载。
- `expect` 在当前步骤检查可见文字或实体状态。带 `tap` 时，非空普通文本还检查行布局，并逐行去掉文字比较绘制结果。这能发现整行遮挡、透明和溢出。局部遮挡、手机上的可读性、系统界面与引擎行为仍需另验。单独调用 `cursor` 或 `invoke` 不证明实际点击可达。
- `restart_client` 销毁该客户端的 Lua 实例，用同一份源码、模板和当前选定变量重新启动。先让在途消息送达或明确丢弃。`settle` 和 `reenter` 只在模型里操作持久层。需要检查双方隔离时，给第二名玩家也加入操作和结果。模拟首次丢包时可指定 `target`，否则每个来源、目标及消息名组合各自计次。
- 只从本次成品读取、实际按坐标操作且通过画面检查时，`produce` 还会保存 `replay.html`。这是合成场景的关键画面回放。只包含画面、检查到的文字和定位信息，不含脚本或工作区路径。达到 80 幕或图像预算时会提示后续省略。反馈在页面内临时保留，按复制按钮才写入剪贴板。界面绘制出的内容会进入回放，测试数据应使用虚构值。
- 对话交付优先使用可交互的 `continuation.playtest.path`。只有 `continuation.replay.path` 时，给出「看操作回放」。AI 收到意见后按版本标记匹配关卡摘要，在 `simulation.json` 的 `keyframes` 按幕次定位 `step` 和玩家，改副本后重跑同一场景及保留项。

## 客户端和关卡

`clients` 的每一项写 `id` 和 `source`，`source` 是 Lua 文件或 GIL。GIL 里有几个脚本时用 `mapping` 选，另可写 `canvas`、`params`。第几项就是第几个玩家，也可以用 `player` 指定。每个客户端有自己的 Lua 5.3.6 运行时，需要 Node 22。

`server.source` 是关卡 GIL，在 `produce` 的 `simulation` 里写 `@level` 表示本轮的关卡。`players` 是人数，`seed` 固定随机数。关卡从开局开始运行，挂好的节点图、计时器、造物和战斗都会工作。关卡给玩家脚本发的信号送到对应的客户端；客户端能读到关卡、自己和自己角色的自定义变量，变量变化时收到通知。

只检查脚本时不写 `server`，只检查关卡时 `clients` 写 `[]`。

## 步骤

| `op` | 内容 |
| --- | --- |
| `tick` | 过 `dt` 秒，时间只由它推进。 |
| `walk` | 玩家的角色走向 `to`：坐标，或物件的名字。走到要用 `tick` 等。 |
| `option` | 选 `entity` 的第 `number` 个选项，角色要站在它的范围里。 |
| `press` | 按平台自带的按钮，`button` 写按钮名。 |
| `card` | 选卡牌，`results` 写选中的编号。 |
| `skill` | 用技能，`name` 写技能名。 |
| `cursor`、`key` | 在客户端 `client` 的控件 `control` 上触发鼠标或按键事件 `event`。 |
| `invoke`、`lifecycle` | 调用脚本里的函数；触发 `OnEnable`、`OnDisable`、`OnDestroy`。 |
| `signal` | 从 `source` 向 `target` 送一个信号，写 `name` 和 `params`。 |
| `observe` | 记下此刻的一个值，`name` 是记录名。 |

`walk`、`option`、`press`、`card`、`skill` 用 `player` 指定玩家，默认第 1 个。

## 断言和观察

断言在全部步骤之后比较，写 `equals`；`observations` 只记录，写 `name`。看脚本时写 `client` 和脚本里的全局路径 `path`。看关卡时写 `entity` 和下面的 `path`：

| `path` | 值 |
| --- | --- |
| `variable` | 自定义变量，变量名写在 `variable`。 |
| `position_m`、`visible`、`health` | 位置、是否显示、生命值。 |
| `exists` | 摆好的物件是否还在场上。 |
| `ended`、`result` | 关卡是否结束；这名玩家是 `win`、`lose` 还是 `null`。 |

`entity` 写 `level`、`player:1`、`character:1`、物件的名字或 GUID。

布尔值和数字分别比较，整数和数值相等的浮点数算相同。失败时报告指出第一处不一致的位置 `value_path`、预期值和实际值。没有断言，或关卡里没有节点图运行时，结果是 `not_checked`。

## 网络故障

`faults` 写信号名 `name` 和动作 `drop`、`duplicate`、`delay`、`reorder`，后两种写 `delay` 秒数。`source`、`target`、`occurrence` 限定方向和第几次。必需的故障没有发生时结果是 `not_checked`，只想观察时写 `"required": false`。结束时还有包在路上，用 `expected_pending_packets` 写明个数。

`clock` 的 `start` 指定开始时间。同一时刻先推进客户端，再推进关卡，最后送达信号；真实的同帧顺序需要进游戏确认。

## 复跑失败的场景

失败报告里的 `replay` 保存了场景和各输入的摘要，`trace` 保留当时的步骤和时间。

```text
python scripts/qianxing.py simulate replay NEW_REPORT.json --out REPLAY_REPORT.json
```

MCP 的 `simulate` 也接受场景、带 `replay` 的报告或单独保存的 `replay`。输入文件变过时拒绝执行。

`produce` 声明了 `simulation` 时，场景没有通过就不交付。场景的结果是离线证据，没有模拟的内容见[自动试玩](level-play.md#能算到什么程度)。
