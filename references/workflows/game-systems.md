# 敌人、技能、商店和多人对局

[游戏描述](game.md)里除了场景、触发区和文字界面，还可以写敌人、技能、单位状态、商店、装备、选择、队伍、结算、镜头、排行榜、成就和天空。它们和其他部分写在同一份文件里，用名字互相引用，由同一次 `produce` 做进关卡。本页列出这些部分的写法。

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
| `rules` | `{"use": "药水"}` | 从背包里用了这种道具，和道具自己的 `on_use` 作用相同 | 使用的人 |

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
| `sound_on`、`sound_off` | `{"sound_on": "self", "number": 1}` | 开始或暂停物件自带的[音效](#元件的其他组件)，`number` 是第几个。 |
| `camera` | `{"camera": "俯视"}`、`{"camera": "跟车", "on": "car1"}`、`{"camera": "back"}` | 给这名玩家换[镜头](#镜头)。跟着物件的镜头写 `on`，`"back"` 从物件回到角色。 |
| `leaderboard` | `{"leaderboard": "总积分", "value": "积分"}` | 记录这名玩家在[排行榜](#排行榜成就和段位)上的成绩。 |
| `achieve` | `{"achieve": "百箱斩", "by": 1}` | 增加成就进度；写 `to` 时设成这个值。 |
| `score_group`、`rank_points` | `{"rank_points": 30, "for": "win"}` | 换用另一个段位计分组；改这名玩家在某种结局下的段位分变化，`for` 写 `win`、`lose`、`draw` 或 `escape`。 |
| `rank` | `{"rank": "名次"}` | 设置结算时用来排名的数值。 |
| `result` | `{"result": "击倒", "value": "击倒数"}` | 在结算计分板上给这名玩家加一列。 |
| `finish` | `{"finish": "win", "others": "lose"}` | 结算整局。`others` 给其他人的结果；`"team": true` 按这名玩家的队伍结算；没有玩家的规则写 `"team": "红队"`，这一队得到结果，其他队相反。 |

- **作用对象：** `on`、`destroy`、`hide` 等可以写 `"self"`（规则所在的物件）、`"visitor"`（进来的、选择的或攻击的那个单位）或物件的 `key`。`heal`、`hurt`、`status`、`effect` 不写 `on` 时作用于这名玩家的角色。
- **数值：** `by`、`to`、`amount`、`heal` 等可以写整数、变量名，或 `{"random": [最小, 最大]}`。
- **条件：** `if` 除了 `var`，还可以比较 `item`（道具数量）、`currency`（货币数量），或只写 `{"team": "红队"}` 判断玩家在哪一队、`{"achieved": "百箱斩"}` 判断是否完成了成就。
- **变量：** `add` 和 `set` 用于 `players.variables` 和 `level.variables` 里的整数变量。

规则都生成可以打开和改写的节点图，在 `source/logic/rules/` 下。

## 玩家和对局

| 字段 | 内容 |
| --- | --- |
| `players.count` | `{"min": 2, "max": 8}`，开局人数。 |
| `players.class` | 生命 `health`、攻击 `attack`、防御 `defence`、体力 `stamina`，以及 `jump`、`sprint`、`climb`、`glide` 是否允许。`camera` 是开局用的[镜头](#镜头)。 |
| `players.revive` | 复苏：等待秒数 `delay_seconds`、次数 `lives`、恢复比例 `health_percent`、是否自动 `automatic` 等。 |
| `players.teams` | `[{"name": "红队", "players": [1, 2], "spawn": {"position_m": [-15, 0, 0]}}]`。`players` 是玩家序号，不同队互为敌对，技能可以打到对方。`spawn` 是这一队的出生位置。 |
| `players.skills` | 角色带的技能，按顺序放进四个技能槽，最多四个。要指定槽位写 `{"skill": "射箭", "slot": 2}`。 |
| `level.variables` | 整局共用的变量，写法同 `players.variables`，名字不能相同。 |
| `level.ranking` | 结算排名 `high_first`（数值大的在前）、`low_first` 或 `none`。 |
| `level.settle_by` | `player` 或 `team`，按个人或队伍结算。写了 `teams` 时默认 `team`。 |
| `level.start_hour`、`level.minutes_per_second` | 开局几点，每秒过几分钟。 |

## 镜头

`cameras` 的每一项写 `key` 和 `mode`，其余不写时按编辑器新建这种镜头的数值：

| `mode` | 视角 |
| --- | --- |
| `third_person` | 默认的第三人称 |
| `over_shoulder` | 越肩，角色随镜头转身 |
| `top_down` | 固定俯视，不能转动。`pitch_deg` 是俯角，`yaw_deg` 是朝向 |
| `first_person` | 第一人称 |
| `object` | 跟着物件，例如载具。在 `behaviors` 里给元件写 `"camera": "跟车"`，再用动作 `camera` 交给玩家 |

常用的数值有距离 `distance_m`、可缩放的范围 `zoom_m`（`[近, 远]`）、视野 `fov_deg`、相对角色的偏移 `offset_m`、可转动的范围 `yaw_deg` 和 `pitch_deg`（`[最小, 最大]`）、是否穿过障碍 `ignore_collision`。`object` 还有跟随转动 `turns_with`、转回速度 `return_deg_per_second` 和阻尼 `damping`。

## 排行榜、成就和段位

这些内容在 `records` 里，结算后仍然保留：

```json
"records": {
  "leaderboards": [{"key": "通关用时", "shows": "time"}, {"key": "总积分"}],
  "achievements": [{"key": "百箱斩", "goal": 100, "rarity": "gold", "description": "打碎一百个箱子"}]
}
```

- **排行榜：** `shows` 写 `number`、`time` 或 `percent`。`first` 写 `high` 或 `low`，决定大的还是小的在前，用时默认小的在前。
- **成就：** `goal` 是要累计到多少，默认 1。`rarity` 写 `bronze`、`silver` 或 `gold`。
- **段位：** `score_groups` 的每一项写 `win`、`lose`、`draw`、`escape` 各加减多少分，`players` 是哪些序号的玩家用这一组。平台规定排行榜和段位在一个关卡里只能用一种。
- `in_rooms` 为 `false` 时，房间对局不计入。

成绩用动作 `leaderboard` 和 `achieve` 写入。

## 技能

`skills` 的每一项是一个角色技能。只写效果时，按下就放：

- `hit` 打面前的敌人：伤害倍率 `coefficient` 或固定伤害 `damage`、半径 `radius_m`、角度 `angle_deg`、受击反应 `level`（`none`、`light`、`heavy`、`launch`）。
- `shoot` 朝面前发射一个元件。这个元件在 `behaviors` 里写 `projectile`（怎么飞）和 `strike`（碰到谁伤害谁）。
- `effect` 在脚下播放特效。
- `animations` 按顺序播放角色动作，`at_ms` 是放出上面这些效果的时刻。不写动作时按下立刻生效。
- `cooldown_seconds`、`charges`、`in_air`、`icon`、`note` 是冷却、可存次数、能否空中使用、图标和说明。

连招、长按和瞄准各写一个字段，效果的写法不变：

```json
"skills": [
  {"key": "三连斩", "combo": {"weapon": "sword"}, "hit": {"coefficient": 1}, "held": "单手剑01"},
  {"key": "重击", "hold": {"longest_seconds": 5, "charged": {"after_seconds": 1.5, "hit": {"damage": 100, "radius_m": 6}}}, "hit": {"damage": 30}},
  {"key": "瞄准射击", "aim": {"fov_deg": 40}, "shoot": "arrow"}
]
```

- **`combo`：** 连续按依次打出三下，停下后从头开始。`weapon` 决定动作，写 `sword`、`claymore`、`polearm`、`catalyst`、`bow`、`dual` 或 `fists`。每一下效果不同时写 `steps`，如 `[{"hit": {"damage": 10}}, {"hit": {"damage": 40, "level": "launch"}}]`。
- **`hold`：** 按住蓄力，松手放出。`charged` 是按够 `after_seconds` 秒后松手的效果，`longest_seconds` 是最多按多久。
- **`aim`：** 按住瞄准，松手朝准星方向发射。`fov_deg` 和 `offset_m` 是瞄准时的视野和镜头偏移，`can_move` 是瞄准时能否走动，也可以写 `charged`。
- **`held`：** 出招时手里拿的东西，写循环特效的名字或编号，例如 `单手剑01`、`弓01`。

更复杂的技能写 `graph`，指向自己的技能节点图。

## 敌人

`creatures` 的每一项是一种造物。`creature` 写造物的名字，例如 `打手丘丘人`，写错时会列出相近的名字。

| 字段 | 内容 |
| --- | --- |
| `health`、`attack`、`defence`、`scale` | 数值和大小。 |
| `idle` | 没发现玩家时做什么：`"stand"` 站着，`{"wander_m": 5}` 在附近走动，`{"path": "进攻路线", "pace": "run"}` 沿 `paths` 里的路线走。 |
| `attacks` | 每项是一种攻击：`animation` 动作名（不写时用造物自带的第一个攻击动作）、多近才出手 `range_m`、`cooldown_seconds`，伤害写法同技能的 `hit`；写 `shoot` 则发射元件。 |
| `chase` | 追人的速度 `pace` 和停下的距离 `stop_m`。 |
| `senses` | 发现玩家的距离 `notice_m`、放弃的距离 `leave_m`、活动范围 `territory_m` 等。 |
| `loot` | 被打倒后掉在地上的[道具](#货币道具和商店)：`{"药水": 1}`。 |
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

道具还可以写稀有度 `rarity`（`gray`、`green`、`blue`、`purple`、`orange`），以及：

- **能用的道具：** `on_use` 写使用时做什么，如 `[{"heal": 100}]`。可加 `cooldown_seconds`，以及拿到就自动使用的 `auto_use`。
- **掉落物：** `drop` 写场景里的一个元件，它就是这种道具掉在地上的样子。摆在场景里可以直接捡，也可以写进造物或元件的 `loot`。

装备写在 `equipment` 里：

```json
"equipment": [{"key": "铁剑", "type": "武器", "rarity": "blue", "stats": {"attack": 20, "speed_percent": 10}, "drop": "sword"}]
```

`type` 是装备类型，名字自己取，每种类型有一个装备格，要更多格写 `"slots": {"戒指": 2}`。`stats` 可写 `attack`、`defence`、`max_health` 和对应的 `…_percent`，以及 `speed_percent`、`damage_percent`、`stamina_cost_percent`。`status` 让穿戴者带上 `statuses` 里的一种状态，这时用 `text` 说明效果。装备和道具一样能出售、掉落和作为开局物品。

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
| `effects` | 一直播放的特效：`[{"effect": "黄色球形光晕", "offset_m": [0, 1, 0], "scale": 1}]`。 |
| `sounds` | 物件发出的音效：`sound`、音量 `volume`、传播半径 `radius_m`、是否循环 `loop`。`"active": false` 时等动作 `sound_on` 再响。 |
| `hit_effects` | 被打中和被打倒时的特效：`{"hit": "白色烟尘", "defeated": "白色烟尘"}`。 |
| `loot` | 被打倒后掉落的道具，写法同造物。 |
| `trigger_source` | 让物件也能触发别人的触发区，写 `size_m` 或 `radius_m`。触发区的 `targets` 要包含 `object`。 |
| `cursor_box` | 光标能点到的范围。 |
| `scan` | 能被玩家对准选中：距离 `range_m`、图标 `icon`。 |
| `camera` | 跟着这个元件的[镜头](#镜头)。 |
| `lifetime` | 飞行的元件多久或飞多远后消失：`seconds`、`distance_m`。写了 `projectile` 时默认 10 秒或 100 米。 |

## 按钮、进度条和选择

`ui.hud` 用平台自带的界面控件，每项写 `name`、`anchor`、`offset_px`、`size`，再写一种内容：

- `button`：按钮上的字，点击执行 `do`。可选图标 `image`、颜色 `color`、冷却 `cooldown_seconds`，或用[图片](#图片)当整个按钮的外观。
- `bar`：显示哪个玩家整数变量，`min`、`max` 可以是数或变量名。
- `timer`：`players.timer` 的名字。
- `scoreboard`：按哪个玩家变量列出玩家，`players` 为显示人数。
- `image`：平台图片编号。
- `picture`：自己的图片，见[下一节](#图片)。

`ui.choices` 是一组可选的卡牌，用动作 `choose` 打开：

```json
"choices": [{"key": "奖励", "title": "选一个奖励", "seconds": 20, "cards": [
  {"title": "10 金币", "do": [{"give": "金币", "amount": 10}]},
  {"title": "回血", "description": "恢复 100 点生命", "do": [{"heal": 100}]}]}]
```

会变的文字仍写在 [`ui.labels`](game.md#界面)。

## 图片

把 PNG 直接放进界面。插件用旋转的矩形、椭圆和三角形控件把它拼出来，写进关卡，不用另外导出和导入：

```json
"hud": [
  {"name": "徽章", "picture": "badge.png", "size": [160, 160], "shapes": 120, "anchor": "top-left", "offset_px": [100, -100]},
  {"name": "开始", "button": "开始", "picture": "start.png", "size": [220, 90], "shapes": 60, "do": [{"show_ui": "横幅"}]},
  {"name": "横幅", "picture": "banner.json", "anchor": "top", "offset_px": [0, -80], "hidden": true}]
```

- `picture` 是图片文件，或一份[图形 JSON](../assets/image-to-primitives.md#图形文件)，后者每个图形原样变成控件，还能带文字。
- `size` 是显示框，图片等比放进去。不写时用图片大小。
- `shapes` 是最多用多少个控件，默认 120，最多 1,000。图标几十个就够，人物和复杂画面用两三百个。它们都计入同屏控件数。
- 写在 `button` 上时，图片就是按钮的外观，`button` 的字叠在上面；不想要字就写 `""`。
- 图片整体显示和隐藏，用 `show_ui`、`hide_ui` 加它的 `name`。

拼好的画面存在输出目录的 `source/pictures`，每张附 PNG 预览。接着改游戏时，没换的图片不会重拼，换掉的在原位更新，编号不变。

## 天空和灯光

- `scene.environment.sky` 是开局的天空，写法见下表。
- `scene.environment.lights` 是点光源：`position_m`、`radius_m`、`range_m`、`intensity`。
- `skies` 是备用的天空，写法同 `sky`，加 `key`，用动作 `sky` 切换。

```json
{"key": "黄昏", "hour": 18, "horizon": 3, "backdrop": {"sunward_low": "#FF6E00"}, "sun": {"color": "#FF4020", "size": 0.5}}
```

| 字段 | 内容 |
| --- | --- |
| `hour`、`follow_clock` | 固定在几点，或跟着关卡时间变化，二选一 |
| `stars`、`milky_way`、`clouds` | 写 `true` 或强度：星星 `density`、`strength`，银河 `strength`、`color`，云 `strength` |
| `brightness`、`blur`、`light_color`、`light_angle_deg` | 主光源的强度、模糊程度、受光颜色和角度 |
| `halo_color`、`halo`、`horizon` | 光晕颜色、光晕强度、天际线强度 |
| `backdrop` | 天空背景色：向阳一侧的上下层 `sunward_top`、`sunward_low`，背阳一侧的上下层 `away_top`、`away_low` |
| `ambient` | 环境颜色：顶面 `top`、侧面 `side`、地面 `ground` |
| `sun`、`moon` | `color`、`brightness`、`angle_deg`、`tilt_deg`、`size`，月亮另有圆缺 `phase` |

没写的项用编辑器新建环境的默认值。`follow_clock` 的天空可以把数字和颜色写成一天的时间表，例如 `"horizon": [["6:00", 0.5], ["18:00", 3], ["20:00", 0]]`。旧版编辑器保存的天空改到后面几行时，插件把它换成新版的存法，其余项用默认值。

## 改已有的内容

接着改游戏时，本页的内容都能写进现有关卡：新增的直接加入，改过的在原位更新，编号不变。改敌人血量、技能冷却、装备数值、商品价格、镜头距离、卡牌文字、按钮位置和状态效果都属于这种改动。[步骤](game.md#生成后接着改)

- 从描述里删掉一项，它就从关卡里去掉。别处还在用时，插件说出是哪里，不写入。
- 不是由描述生成的内容，先[读回关卡](game.md#已有内容的设置)再改。
- 某一项在编辑器里又改过时，插件不覆盖，并列出是哪一项。
- 已经分好的队伍、灯光的位置，以及造物换成另一种，需要在编辑器里改，或重新生成整关。

## 检查范围

本页各部分的写法，都和编辑器保存的官方教学存档、官方模板逐项对照过结构。生成后的关卡经过原生审计。数值手感、动作时机和多人联机效果需要进游戏确认。

人物模型和镜像存档目前只能在节点图里使用对应节点，模型外观和存档模板要在编辑器里设置。
