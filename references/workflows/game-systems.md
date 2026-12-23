# 敌人、技能、商店和多人对局

[游戏描述](game.md)里除了场景、触发区和文字界面，还可以写敌人、技能、单位状态、商店、选择、队伍、结算和天空。它们和其他部分写在同一份文件里，用名字互相引用，由同一次 `produce` 做进关卡。本页列出这些部分的写法。

## 完整例子：守营地

敌人沿路走向营地，走到就扣营地血量；玩家用两个技能打敌人，击倒得金币，按按钮提前叫下一波，撑过 10 波获胜。

```json
{
  "schema": "miliastra-game/v1",
  "name": "守营地",
  "scene": {
    "models": "models.json",
    "objects": [
      {"key": "ground", "name": "草地", "shape": "cube", "position_m": [0, -0.25, 0], "scale": [60, 0.5, 60], "color": "#7FA65A"},
      {"key": "camp0", "name": "营地", "model": "camp", "position_m": [20, 0, 0]}
    ],
    "environment": {"sky": {"hour": 19, "stars": true}, "lights": [{"position_m": [20, 3, 0], "radius_m": 8}]}
  },
  "players": {"class": {"health": 500, "attack": 50}, "skills": ["挥剑", "射箭"]},
  "level": {"variables": [{"name": "波次", "type": "integer"}, {"name": "营地血量", "type": "integer", "default": 10}]},
  "economy": {"currencies": [{"key": "金币"}]},
  "paths": [{"key": "进攻路线", "points": [[-25, 0, 0], [0, 0, 5], [20, 0, 0]]}],
  "skills": [
    {"key": "挥剑", "cooldown_seconds": 1, "hit": {"coefficient": 1, "radius_m": 4}},
    {"key": "射箭", "cooldown_seconds": 3, "shoot": "arrow"}
  ],
  "creatures": [
    {"key": "小兵", "creature": "打手丘丘人", "health": 80, "attack": 10,
     "idle": {"path": "进攻路线"}, "attacks": [{"coefficient": 1, "range_m": 2}]}
  ],
  "behaviors": [
    {"element": "camp", "trigger": {"radius_m": 3, "targets": ["creature"]},
     "on_enter": [{"destroy": "visitor"}, {"add": "营地血量", "by": -1}]},
    {"element": "arrow", "projectile": {"velocity": [0, 0, 20]}, "strike": {"damage": 30, "radius_m": 0.4}},
    {"element": "小兵", "nameplates": [{"items": [{"health": true}], "height_m": 2}], "on_defeated": [{"give": "金币", "amount": 2}]}
  ],
  "rules": [
    {"when": {"every": 15}, "do": [
      {"add": "波次"},
      {"spawn": "小兵", "at": [-25, 0, 0], "count": 3},
      {"if": {"var": "波次", ">=": 10}, "then": [{"finish": "win"}]}]},
    {"when": {"var": "营地血量", "<=": 0}, "do": [{"finish": "lose"}]}
  ],
  "ui": {"hud": [
    {"name": "叫下一波", "button": "下一波", "anchor": "bottom-right", "offset_px": [-140, 90], "do": [{"spawn": "小兵", "at": [-25, 0, 0], "count": 3}]}
  ]}
}
```

`models.json` 定义元件 `camp` 和 `arrow`。

## 规则什么时候触发

`behaviors` 里的 `on_…` 从某个元件或物件触发，`rules` 写不属于某个物件的规则，每项是 `when` 和 `do`。

| 写在哪里 | 写法 | 什么时候执行 | 这名玩家 |
| --- | --- | --- | --- |
| `behaviors` | `on_enter`、`on_leave` | 进入、离开触发区 | 进出的角色所属的玩家 |
| `behaviors` | `options`：`[{"text": "打开", "do": […]}]` | 走近后在选项里选中这一条 | 选的人 |
| `behaviors` | `on_hit` | 每次受到攻击 | 攻击者 |
| `behaviors` | `on_defeated` | 生命归零 | 打出最后一击的玩家；不是角色打的，算第一名玩家 |
| `rules` | `"start"` | 关卡开始 | 无 |
| `rules` | `"join"` | 每名玩家进场 | 进场的玩家 |
| `rules` | `"down"`、`"revived"` | 玩家的角色全部倒下、复苏 | 倒下或复苏的玩家 |
| `rules` | `{"every": 秒数}` | 每隔一段时间 | 无 |
| `rules` | `{"var": "分数", ">=": 10}` | 整数变量第一次达到条件时 | 玩家变量是变量的主人，关卡变量没有 |
| `rules` | `{"defeated": "小兵"}` | 这种元件或造物被打倒 | 同 `on_defeated` |
| `rules` | `{"button": "叫下一波"}` | 点了这个按钮，和按钮自己的 `do` 作用相同 | 点的人 |
| `rules` | `{"skill": "挥剑"}` | 角色用了这个技能 | 放技能的人 |

没有玩家的规则里，涉及玩家的动作写在 `{"each_player": […]}` 里，对每名在场玩家各执行一次。被 `destroy` 拿掉的单位不算被打倒。

## 规则动作

[基础动作](game.md#规则动作)之外还有：

| 动作 | 写法 | 作用 |
| --- | --- | --- |
| `spawn` | `{"spawn": "小兵", "at": [0, 0, 0], "count": 3, "spread_m": 1.5}` | 造出元件或造物。`at` 也可以写 `"self"`。 |
| `after` | `{"after": 3, "do": […]}` | 过几秒再执行。 |
| `chance` | `{"chance": 30, "then": […], "else": […]}` | 按百分比随机。 |
| `heal`、`hurt` | `{"heal": 50}`、`{"hurt": 20, "on": "visitor"}` | 恢复或损失生命。 |
| `revive` | `{"revive": true}` | 复苏这名玩家的角色。 |
| `status`、`clear_status` | `{"status": "减速", "layers": 1}` | 加上或移除[单位状态](#单位状态)。 |
| `give`、`take` | `{"give": "金币", "amount": 5}` | 给或收走货币、道具。 |
| `open_shop` | `{"open_shop": "self"}` | 打开目标身上的商店。 |
| `choose` | `{"choose": "奖励"}` | 让玩家从[一组卡牌](#按钮进度条和选择)里选一张。 |
| `show_ui`、`hide_ui` | `{"hide_ui": "叫下一波"}` | 显示或隐藏 `ui.hud` 里的控件。 |
| `sound`、`music` | `{"music": "逐火如弦"}` | 播放音效、换背景音乐，写素材的名字或编号。 |
| `effect` | `{"effect": "白色烟尘", "on": "self", "scale": 1}` | 播放限时特效。 |
| `sky`、`clock` | `{"sky": "夜晚"}`、`{"clock": 20}` | 换成 `skies` 里的一种天空，或把时间拨到几点。 |
| `trigger_on` | `{"trigger_on": "self"}` | 重新打开触发区。 |
| `rank` | `{"rank": "名次"}` | 设置结算时用来排名的数值。 |
| `result` | `{"result": "击倒", "value": "击倒数"}` | 在结算计分板上给这名玩家加一列。 |
| `finish` | `{"finish": "win", "others": "lose"}` | 结算整局。`others` 给其他人的结果；`"team": true` 按这名玩家的队伍结算；没有玩家的规则写 `"team": "红队"`，这一队得到结果，其他队相反。 |

- **作用对象：** `on`、`destroy`、`hide` 等可以写 `"self"`（规则所在的物件）、`"visitor"`（进来的、选择的或攻击的那个单位）或物件的 `key`。`heal`、`hurt`、`status`、`effect` 不写 `on` 时作用于这名玩家的角色。
- **数值：** `by`、`to`、`amount`、`heal` 等可以写整数、变量名，或 `{"random": [最小, 最大]}`。
- **条件：** `if` 除了 `var`，还可以比较 `item`（道具数量）、`currency`（货币数量），或只写 `{"team": "红队"}` 判断玩家在哪一队。
- **变量：** `add` 和 `set` 用于 `players.variables` 和 `level.variables` 里的整数变量。

规则都生成可以打开和改写的节点图，在 `source/logic/rules/` 下。

## 玩家和对局

| 字段 | 内容 |
| --- | --- |
| `players.count` | `{"min": 2, "max": 8}`，开局人数。 |
| `players.class` | 生命 `health`、攻击 `attack`、防御 `defence`、体力 `stamina`，以及 `jump`、`sprint`、`climb`、`glide` 是否允许。 |
| `players.revive` | 复苏：等待秒数 `delay_seconds`、次数 `lives`、恢复比例 `health_percent`、是否自动 `automatic` 等。 |
| `players.teams` | `[{"name": "红队", "players": [1, 2], "spawn": {"position_m": [-15, 0, 0]}}]`。`players` 是玩家序号，不同队互为敌对，技能可以打到对方。`spawn` 是这一队的出生位置。 |
| `players.skills` | 角色带的技能，按顺序放进四个技能槽，最多四个。要指定槽位写 `{"skill": "射箭", "slot": 2}`。 |
| `level.variables` | 整局共用的变量，写法同 `players.variables`，名字不能相同。 |
| `level.ranking` | 结算排名 `high_first`（数值大的在前）、`low_first` 或 `none`。 |
| `level.settle_by` | `player` 或 `team`，按个人或队伍结算。写了 `teams` 时默认 `team`。 |
| `level.start_hour`、`level.minutes_per_second` | 开局几点，每秒过几分钟。 |

## 技能

`skills` 的每一项是一个角色技能，按下就放：

- `hit` 打面前的敌人：伤害倍率 `coefficient` 或固定伤害 `damage`、半径 `radius_m`、角度 `angle_deg`、受击反应 `level`（`none`、`light`、`heavy`、`launch`）。
- `shoot` 朝面前发射一个元件。这个元件在 `behaviors` 里写 `projectile`（怎么飞）和 `strike`（碰到谁伤害谁）。
- `effect` 在脚下播放特效。
- `animations` 按顺序播放角色动作，`at_ms` 是放出上面这些效果的时刻。不写动作时按下立刻生效。
- `cooldown_seconds`、`charges`、`in_air`、`icon`、`note` 是冷却、可存次数、能否空中使用、图标和说明。

复杂的技能写 `graph`，指向自己的技能节点图。

## 敌人

`creatures` 的每一项是一种造物。`creature` 写造物的名字，例如 `打手丘丘人`，写错时会列出相近的名字。

| 字段 | 内容 |
| --- | --- |
| `health`、`attack`、`defence`、`scale` | 数值和大小。 |
| `idle` | 没发现玩家时做什么：`"stand"` 站着，`{"wander_m": 5}` 在附近走动，`{"path": "进攻路线", "pace": "run"}` 沿 `paths` 里的路线走。 |
| `attacks` | 每项是一种攻击：`animation` 动作名（不写时用造物自带的第一个攻击动作）、多近才出手 `range_m`、`cooldown_seconds`，伤害写法同技能的 `hit`；写 `shoot` 则发射元件。 |
| `chase` | 追人的速度 `pace` 和停下的距离 `stop_m`。 |
| `senses` | 发现玩家的距离 `notice_m`、放弃的距离 `leave_m`、活动范围 `territory_m` 等。 |
| `placed` | 开局就站在场上的：`[{"position_m": [0, 0, 5]}]`。之后出现的用 `spawn`。 |

没有写 `attacks` 的造物不追人也不攻击。决策、平时、战斗和每种攻击各生成一张节点图，在 `source/logic/client/` 下。

## 货币、道具和商店

```json
"economy": {
  "currencies": [{"key": "金币"}],
  "items": [{"key": "药水", "description": "恢复生命", "max_stack": 10}],
  "shops": [{"key": "杂货", "sell": [{"item": "药水", "currency": "金币", "price": 5, "stock": 3}], "buy": [{"item": "药水", "currency": "金币", "price": 2}]}],
  "start": {"金币": 10}
}
```

`sell` 是玩家能买的，`buy` 是商店收购的，`start` 是每个人开局带的东西。摊位在 `behaviors` 里写 `"shop": "杂货"`，再用 `options` 或触发区执行 `{"open_shop": "self"}`。

## 单位状态

`statuses` 的每一项写 `key`、持续秒数 `seconds`（不写就一直有）、最多叠几层 `stack_limit` 和 `effects`：

- **数值：** `speed_percent`、`max_health_percent`、`attack_percent`、`defence_percent`、`damage_percent`、`fall_damage_percent`、`stamina_cost_percent` 等按百分比改，`max_health`、`attack`、`defence` 按数值改。
- **行动：** `no_jump`、`no_sprint`、`no_climb`、`no_glide`、`rooted`、`super_jump`、`invincible`、`health_locked`、`hidden`。
- **外观：** `outline`、`see_through`、`effect`（一直跟着的特效）。
- **护盾和元素：** `shield` 写 `{"amount": 100}`；`attach` 附着、`immune` 免疫，值为 `fire`、`water`、`thunder`、`ice`。

同一个状态里的效果要有共同适用的单位，例如 `super_jump` 只用于角色，不能和只用于物件的 `invisible` 写在一起。

## 元件的其他组件

`behaviors` 的一项还可以给元件加这些组件：

| 字段 | 内容 |
| --- | --- |
| `trigger` | 除了盒形，也可以写球形 `radius_m` 或圆柱 `radius_m` 加 `height_m`；`targets` 写 `character`、`creature`、`object` 中哪些会触发。 |
| `hurtbox`、`health` | 能被打到的范围和生命。元件写 `on_hit`、`on_defeated` 时需要 `hurtbox`，造物自带。 |
| `strike` | 碰到敌对单位就造成伤害：`damage` 或 `coefficient`、`radius_m`、`once`。 |
| `projectile` | 出现后就飞：`velocity`（z 是前方）、`kind` 为 `straight`、`arc`（抛物线）或 `homing`（追踪）。 |
| `launcher`、`force_field` | 弹射角色、持续推动角色。 |
| `nameplates` | 头顶的铭牌：文字、图标、进度条或生命条。 |
| `bubbles` | 文本气泡，一句接一句地显示。 |
| `marker` | 小地图标识：`name`、`icon`、`description`。 |
| `collision`、`follow` | 额外碰撞、跟随运动器。 |

## 按钮、进度条和选择

`ui.hud` 用平台自带的界面控件，每项写 `name`、`anchor`、`offset_px`、`size`，再写一种内容：

- `button`：按钮上的字，点击执行 `do`。可选图标 `image`、颜色 `color`、冷却 `cooldown_seconds`。
- `bar`：显示哪个玩家整数变量，`min`、`max` 可以是数或变量名。
- `timer`：`players.timer` 的名字。
- `scoreboard`：按哪个玩家变量列出玩家，`players` 为显示人数。
- `image`：平台图片编号。

`ui.choices` 是一组可选的卡牌，用动作 `choose` 打开：

```json
"choices": [{"key": "奖励", "title": "选一个奖励", "seconds": 20, "cards": [
  {"title": "10 金币", "do": [{"give": "金币", "amount": 10}]},
  {"title": "回血", "description": "恢复 100 点生命", "do": [{"heal": 100}]}]}]
```

会变的文字仍写在 [`ui.labels`](game.md#界面)。

## 天空和灯光

- `scene.environment.sky` 是开局的天空：几点 `hour`、是否随时间变化 `follow_clock`、`stars`、`milky_way`、`clouds`。
- `scene.environment.lights` 是点光源：`position_m`、`radius_m`、`range_m`、`intensity`。
- `skies` 是备用的天空，写法同 `sky`，加 `key`，用动作 `sky` 切换。

## 改已有的内容

接着改游戏时，本页的内容都能写进现有关卡：新增的直接加入，改过的在原位更新，编号不变。改敌人血量、技能冷却、商品价格、卡牌文字、按钮位置和状态效果都属于这种改动。[步骤](game.md#生成后接着改)

- 去掉已有的内容要在编辑器里删。
- 某一项在编辑器里又改过时，插件不覆盖，并列出是哪一项。
- 已经分好的队伍、灯光的位置，以及造物换成另一种，需要在编辑器里改，或重新生成整关。

## 检查范围

敌人、技能、状态、按钮、卡牌、商店和天空的写法，都和编辑器保存的官方教学存档、官方模板逐项对照过结构。生成后的关卡经过原生审计。数值手感、动作时机和多人联机效果需要进游戏确认。

人物模型和镜像存档目前只能在节点图里使用对应节点，模型外观和存档模板要在编辑器里设置。
