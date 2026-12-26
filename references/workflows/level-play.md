# 自动试玩

`produce` 和 `game update` 做好关卡后会自动玩几遍，把结果写在关卡旁边的 `level/trial.json`。已有的关卡也能单独试：

```text
python scripts/qianxing.py game play LEVEL.gil --out REPORT.json
python scripts/qianxing.py game play BUILD_DIR
```

给 `build` 或 `update` 的输出目录时，按游戏描述里的 `goals` 判断输赢。`--players` 指定人数，默认取关卡要求的最少人数；`--seconds` 是每一遍最多玩多少关卡时间，`--budget` 是一共最多花多少秒。通过 MCP 时，把 GIL 交给 `simulate`，不写 `mapping`。

关卡直接从 GIL 读取：摆好的物件、节点图和复合节点、技能图、造物状态图、界面脚本都按文件里存的运行，不需要另外写配置。包含客户端脚本时需要 Node 22。

## 怎么玩

每一遍换一种玩法：认真玩、站着不动、乱走、只点界面、只打怪。玩家会走进触发区、选选项、按按钮、放技能、选卡牌、买东西、捡掉落物，也会点脚本画出来的控件。先试没试过的，再重复能带来新变化的；让自己倒下的地方下一遍会避开，走进死局的点法不再重复。没有碰到时间上限时，同一个关卡每次玩的过程相同。

所有结局都玩到、再玩也没有新变化，或者时间用完时停止。

## 报告

单独执行 `game play` 或通过 MCP `simulate` 试玩 GIL 时，只要发现一项 `error`，`status` 就是 `failed`，`error` 字段说明首个错误。只有警告或提示时为 `passed`。试玩完成后即使验收失败，CLI 仍会写出指定的 `--out` 报告并返回退出码 1，MCP 仍会保存 `simulation.json`。制作和更新关卡时，试玩结果单独记录在 `trial.json`，不影响已生成的关卡。

| 字段 | 内容 |
| --- | --- |
| `endings` | 胜利、失败各自有没有玩到。没玩到时写明卡在哪张图的哪个判断，判断的两边各是多少。 |
| `problems` | 发现的问题。`error` 让关卡玩不下去；`warning` 是写错了或没玩到，关卡还能继续；`note` 是偶尔取不到目标之类的小毛病，多半不影响玩。同一张图里同样的问题合成一条。 |
| `unseen` | 这几遍没有用到的图和原因。 |
| `plays` | 每一遍的玩法、时长、结局和主要操作。 |
| `nodes` | 所有节点图里跑到的流程节点数和总数。 |
| `left_out` | 没有模拟的内容，以及认不出的节点和读不出的图。 |

`problems` 的种类：

| `kind` | 含义 |
| --- | --- |
| `unreached_ending`、`no_ending` | 某个结局没有玩到；关卡里没有「结算关卡」节点。 |
| `lost_ending` | 改之前玩得到的结局，改完玩不到。 |
| `idle_win` | 站着不动也会赢。 |
| `endless_loop`、`endless_events` | 一次触发里的节点停不下来；事件互相触发，停不下来。 |
| `failing_node` | 节点执行失败，写明图、节点编号、原因和次数。 |
| `missing_variable` | 读取了没有声明的自定义变量，取到的是默认值。 |
| `silent_graph`、`silent_event` | 图或监听不可能运行，例如没有挂载、没有节点发送它等的信号、没有节点启动定时器。 |
| `script`、`no_pointer`、`unheard_signal` | 脚本报错；脚本等着点击，但是容器没有打开 `showCursor`；脚本发出的信号没有图监听。 |
| `text_overflow` | 界面脚本画的文字在框里没排下，玩家看到的会被截断。按本机字体排版，以游戏内为准。 |
| `heavy_load`、`long_event` | 每秒的运算量或一次触发的节点数接近服务器上限。 |

`error` 要改掉，自己刚写的内容里的 `warning` 也要改。结局的 `warning` 先看 `why` 里的数值：数值差得远，多半是条件写错了；只差一点，可能是模拟的玩家打不过，可以用[联合场景](joint-simulation.md)把关键几步写出来验证，或者进游戏试。

## 改已有的关卡

`game update` 把改动前后的关卡各玩一遍再比。改之前就有的问题标 `before: true`，`found` 里只报个数，`errors` 和 `warnings` 也只数这次多出来的。接着改时，改动前的结果直接用上一次的 `trial.json`。

## 路线

自动试玩用来找关卡里的问题。要确认某种玩法一定成立，比如「桥没放平之前走不过去」「后到的人也算赢」，在游戏描述里写 `routes`。每条路线从成品重新开一局，按步骤操作，每一步之后核对看到的结果：

```json
{"routes": {
  "等落稳再走": {"steps": [
    {"walk": "踏灯", "expect": {"text": {"航标": "桥正在落下，请稍等"}}},
    {"walk": "归岸印", "expect": {"movement": {"reached": false, "reason": "obstacle"}}},
    {"wait": 5, "expect": {"objects": {"落桥": {"moving": false, "rotation_deg": [90, 0, 0]}}}},
    {"walk": "归岸印", "expect": {"result": "win"}}
  ]}
}}
```

- 一条路线 1 或 2 人（`players`，默认 1）。每一步用 `player` 指定谁来做，默认 1 号，最多做一件事：
  - `walk`：按每秒 4 米走过去，看脚下有没有支撑、台阶迈不迈得上、有没有东西挡着。目标写唯一的触发区或物件名称、`@spawn` 或水平坐标 `[x,z]`。
  - `to`：直接放到那里，也可以写三维坐标 `[x,y,z]`。途中经过的触发区照常进出，不花时间，不看路。
  - `wait`：等几秒。
  - `press`：按画面上的按钮，按按钮上的字或控件名找，脚本画的控件也算。
  - `reconnect: true`：重开这名玩家的界面。
- `expect` 核对玩家变量 `variables`、关卡变量 `level`、界面文字 `text`、所在区域 `inside`、位置 `position_m`、结局 `result`（`playing`、`win`、`lose`），按名称核对物件 `objects` 的 `visible`、`collision`、`moving`、`position_m`、`rotation_deg`，以及 `walk` 的 `movement`。只写 `expect` 不做动作也行。
- `walk` 没走到又没有预期走不到时，这条路线失败。`movement` 写明原因 `reason`（`obstacle` 挡路、`gap` 脚下没有支撑、`step` 台阶太高、`settled` 途中已结算），以及停在哪儿 `blocked_at_m`、被哪个物件的哪个零件挡住 `blocked_by`。
- `faults` 让关卡发给界面的消息出故障，例如 `{"signal": "crossing", "occurrence": 1, "action": "delay", "seconds": 1.2, "player": 1}`。`action` 是 `drop`、`duplicate` 或 `delay`。安排的故障没有发生也算失败。

路线随自动试玩一起跑，结果在 `trial.json` 的 `routes` 里，每一步记下当时的状态。走不通的路线是 `error`，`found` 末尾一行写明哪些走通了。续改时原有路线不能悄悄去掉，也不能少核对原来核对过的项。已有关卡单独跑：

```text
python scripts/qianxing.py game play LEVEL.gil --routes ROUTES.json
```

MCP 的 `simulate` 用 `routes` 参数传同样的内容。

走路的检查是近似的：脚下取几个点看支撑，静止的平板能站，其他实心物件按外框避让，正在动的东西不能站，不算跳跃、斜坡滑动和玩家相撞。关卡里有非白盒的模型，或者地形有坡度、水面时，不检查脚下和挡路，报告会写明。

## 亲手玩

```text
python scripts/qianxing.py game play BUILD_DIR --open
```

在本机浏览器里打开一页，关卡在这台电脑上用同一套模拟运行，页面画出白盒，界面脚本画的控件叠在场景上，可以直接点，编辑器里的按钮列在下方。方向键或 WASD 走动，点地面会绕开挡路的东西走过去，两人局可以在同一台电脑上分屏玩。`--no-browser` 只打印地址，`--port` 指定端口。半小时没有打开页面时自动结束。

只在屏幕上玩、写了界面用例的游戏，打开的是制作时生成的 `level/play.html`，直接运行关卡里的界面脚本。

页面可以录下一局的操作，连同留言存成反馈文件，放在作品目录的 `feedback/`。`game feedback 作品目录 反馈.json` 在原版上按同样的按键重放，核对位置、文字和结局，并列出每次被什么挡住，见[试玩复盘](playtest-recording.md)。

## 怎样算赢和输

用规则动作 `finish` 或结算节点的关卡不用写。输赢只在脚本里判断的游戏，在游戏描述里写 `goals`：

```json
{"goals": {"win": {"text": "你赢了"}, "lose": {"text": ["少女赢了", "时间到"]}}}
```

`text` 是画面上出现的字，写几段时出现一段就算。也可以看变量：`{"variable": "分数", ">=": 10}`，`on` 写 `level` 时看关卡变量，默认看玩家变量，比较可写 `==`、`>=`、`<=`、`>`、`<`。都没写时，脚本里有「胜利」「你赢了」「失败」「你输了」这类字就按它们判断。

## 能算到什么程度

位置、阵营、生命和伤害、护盾、仇恨、单位状态、技能冷却和消耗、攻击范围、投射物、运动器、触发区、选项、背包、商店、装备、计时器、卡牌和结算都会计算。造物按简单规则行动：看见敌对目标就走过去，进入距离后按技能组攻击；带决策图和状态图的造物按图行动。

下面这些不模拟，需要进游戏确认：

- 画面、手感、音效和特效。
- 地形、碰撞和寻路。自动试玩里角色和造物走直线，会穿过墙；没有地面，掉下去的东西会被移走。要确认走不走得到，用路线的 `walk`。
- 官方造物每一招的动作和范围。
- 元素反应。
- 联机延迟和掉线，用[联合场景](joint-simulation.md)的 `faults` 单独检查。
- 平台存档的保存和重进、通知和好友数据。
