# simulator/server

单进程薄服务端：关卡、最多 16 个玩家座位及其角色的自定义变量，以及客户端↔服务端信号队列。编辑器的服务端节点图将事件、取值和执行节点保存为 `serverLogic`。运行范围为下文列出的变量、结构体和信号操作，不导入或执行官方节点图文件。

```sh
cd simulator/server
npm test
```

## 已文档契约

- Lua `Enum.CustomVariableEntityType` 仍只有 `Level` / `PlayerSelf` / `AvatarSelf`。`PlayerSelf` / `AvatarSelf` 相对执行变量操作的客户端。
- 模拟器额外提供固定座位 `Player1`–`Player16` 与 `Avatar1`–`Avatar16`，供工具、服务端逻辑和快照区分玩家。
- 变量按名索引，同一实体槽上不可重名。
- `设置自定义变量` 即使新值等于旧值也会触发变化事件；`是否触发事件=否` 时不通知。
- 运行时整数合法范围 `-2147483648 ~ 2147483647`。模拟器对声明变量做合法性校验，拒绝非法写入。
- 客户端 `ServerSignal:SendSignal` 参数按添加顺序入队；`RegisterServerSignalHandler` 收到的 `params` 是值数组。
- 联机下服务器发信号最低延迟 100ms（官方）。配置里出现非信号/变量节点时加载失败。

## 模拟器策略（不是官方语义）

| 项 | 策略 | 原因 |
|---|---|---|
| Lua `GetGlobalCustomVariableValue` 读不存在的变量 | 返回 `nil`，并记一条 `engine` 日志 | Lua API 未写缺省；节点图「类型默认值」在无类型信息时无法构造 |
| 单人信号延迟 | 默认 0。Lua 发送时保存参数，挂载、当前输入或步进结束后 `flush` 执行规则，回调中新发的信号留到下一批。直接接 Runtime 的宿主也需调用 `flush`。正延迟按 `onlineLatencyMs` 投递 | SIGNAL73B 和 VAR73：回调在 `SendSignal()` 返回后，紧接着读取仍是旧值，同值写入也通知。具体帧未测 |
| 容器从 Lua Get | 每次推一张新表（值拷贝） | 节点图引用语义未在 Lua API 证实 |
| 未声明类型的 `setVar` | 按值推断并允许动态创建 | 节点图允许 `设置自定义变量` 动态建变量 |
| 试玩人数 | `playerCount` 1–16；每位玩家一份独立 Lua Runtime | 官方是多客户端连同一关卡；模拟器在同一进程内并列 |
| 节点中的 `PlayerSelf` | 仅在玩家挂载的规则中指该规则所属玩家 | 关卡没有当前玩家，见[信号定义](#信号定义) |

试玩层通过 `attachRuntime(runtime, { playerIndex })` 或 `attachRuntimes(list)` 接到 `lua-runtime`，不要在本目录实现 Lua 绑定。服务端日志只存在 `server.snapshot().logs` / 试玩快照的 `serverLogs`，不会写入客户端脚本 `print`/`printerr` 通道。

## Lua 信号与 JSON 中的整数

7.3 SIGNAL73/B 单人同名信号转发：Lua 发 `Int` 和 `IntList` 时整数值浮点数 2.0 收为整数 2，非整数 ±1.5 收为 0。Vector3 分量收为 float，缺 z 补 0.0。模拟器在发送端转换，不代表已确定原生转换位置。

试玩信号可以在 Lua 脚本之间转发完整的有符号 64 位整数。JavaScript 安全范围（`±9007199254740991`）内的整数在试玩 JSON 中直接写成数字。超出安全范围的整数用 `{"$int64":"9223372036854775807"}` 表示。`serverSend`、服务端规则参数、试玩快照和回放用例采用同一表示。只有一个 `$int64` 字段的对象保留给整数编码，字段值是十进制字符串。

全局自定义变量 `Int` 按组件自身的范围校验。信号里的大整数超出该范围时，写入保留上一次合法值。Studio 的 `test/autotest.test.mjs` 覆盖信号转发、超限写入、快照和回放，属于模拟器观测。

## 增量配置

MCP 和 DSH 的 `qxqy_studio_patch` 支持 `{"op":"patchServerLogic","expectedRevision":3,"changes":{"playerCount":4,"variables":{"saveSlot":2}}}`。先用 `qxqy_studio_get` 读取当前 `version` 和 `serverLogic`，把 `version` 传给 `expectedRevision`。Web 编辑器的 [WebMCP](../web/README.md#webmcp) 接受相同的 `expectedRevision` 和 `changes`。

- `changes` 可包含 `enabled`、`playerCount`、`signalSchemas`、`rules`、`mirrorCenter` 和 `variables`。`variables` 内可单独修改 `structs`、`saveStructs`、`defs`、`saveTemplates`、`activeTemplateIndex` 或 `saveSlot`。`mirrorCenter` 也按分区合并。`projectId` 由工程管理。局内存档变量根据模板生成，不填入 `defs`。
- 未传字段保留。数组整组替换，例如添加监听规则时，先把新规则追加到已有 `rules`，再提交完整数组。改名或调序时，同一次提交相关定义和引用。各分区合并后统一校验，失败时整次不生效。冲突后重新读取并计算修改。
- `setServerLogic` 仍用于整体替换。两种操作都修改当前工程，显式保存完整 JSON 后才写入磁盘。试玩中的 `serverSet` 仅修改本局变量值。

## 镜像存档中心

`serverLogic.mirrorCenter` 是可随工程保存的模拟样本。每个试玩和中心预览各自复制数据，重开恢复样本。镜像可反复查询，通知发送立即入队，按收件凭证和配置 ID 领取并移除。模拟器直接构造已上传的镜像，不依赖结算或外部服务，不模拟限流、网络故障和过期。MCP、WebMCP 和 DSH 可通过 `patchServerLogic` 提交以下 `changes`：

```json
{
  "variables": {
    "saveStructs": [{"name":"Score","fields":[{"name":"Gold","type":"Int"}]}],
    "structs": [{"name":"Mail","fields":[{"name":"Text","type":"String"}]}]
  },
  "mirrorCenter": {
    "players": [{"credential":"A","nickname":"阿岚","seat":1},{"credential":"B","nickname":"南星"}],
    "entries": [{"index":2,"struct":"Score","maxRows":3}],
    "mirrors": [{"credential":"B","key":7,"rows":{"2":[{"Gold":88}]}}],
    "notificationTemplates": [{"id":101,"name":"留言","struct":"Mail","maxLength":100}],
    "notifications": [{"from":"B","to":"A","configId":101,"content":{"Text":"一起挑战吧"}}]
  },
  "rules": [
    {"event":"entityCreated","entityType":"Level","actions":[{"kind":"requestMirrors","eventName":"score","mode":"players","credentials":["B"]}]},
    {"event":"mirrorReceived","eventName":"score","entityType":"Level","actions":[{"kind":"setCustomVariable","entityType":"Level","name":"Best","value":{"fromResult":"mirrors","index":0,"entry":2,"row":0,"field":"Gold"}}]}
  ]
}
```

- 凭证唯一，座位可选。玩家实体规则中的 `PlayerSelf` 代表该实体座位绑定的凭证。关卡规则需指定凭证。每人至多一份镜像。序号 1 为整数主键，列表条目从 2 起，按序号保存行。
- 查询输入 `{"fromPlayer":{"entityType":"PlayerSelf","field":"credential"}}` 取得当前实体的玩家凭证，`field:"nickname"` 获取玩家昵称。也可用 `Player1` 等明确座位。未绑定座位在查询时自动取得临时身份，不写入工程。试玩默认允许使用镜像。凭证字典的 `key` 可接同一查询、变量或回调中的单个凭证；以键查询缺失项时返回值类型的默认值，不插入新键。
- `requestPlayerNicknames` → `playerNicknamesReceived`，`nicknames` 是凭证到字符串的字典，查不到时对应昵称为空。指定镜像与昵称请求的 `credentials` 可接凭证列表变量或 `{"fromResult":"senders"}`。`requestFriendCredentials` 的 `to` 选择参局玩家，`friendCredentialsReceived` 返回 `credentials`。FRIEND75/78 在 7.3 单人试玩分别确认回调列表为空、结果枚举为成功。
- 范围请求在闭区间随机选择整数起点，再按主键升序连续取。空洞向后找、到末尾在范围内回绕、相同键保持样本顺序、每份至多取一次是模拟器策略，未实测线上边界。
- 编辑器限制每个模板新增试玩镜像至 50 份。镜像存档数据量上限 10000，主键 18。普通与镜像存档共用按 7.3 界面样本拟合的满载估算：行基础量 24，加各字段开销后乘以行数。见 `variables.js` 的 `estimateFieldBytes`。不等同于网络字节数或通知数据量。
- `PlayerCredential` 和 `PlayerCredentialList` 可用于常规变量和基础结构体，凭证也可作为镜像结果字典的键。服务端样本用字符串标识；Lua 读取声明的凭证时得到不透明的 `userdata / PlayerCredential`。7.3 默认凭证以及玩家实体创建时由「获取目标玩家凭证」写入的变量（CRED73D），重复读取不相等、不能互查 Lua 表键。CRED74 另确认非空凭证字典的原键可查值，重读字典或另取单值凭证不能查回原表。`ServerSignal:AddParam` 拒绝凭证和列表（含空列表）。
- 玩家通知模板最多 50 个，引用 `variables.structs` 中已有的基础结构体。成员支持 GUID、整数、布尔值、浮点数、字符串、阵营、三维向量、元件 ID、配置 ID 和对应列表。每位收件人跨模板合计最多 50 条。`maxLength` 限制该配置 ID 下的待收量（1–50）；`limitEnabled:false` 仅关闭模板限制。编辑器新建模板从 1 开始，旧档缺省或超过 50 时按 50 处理，已有超量样本保留。队列满时保留旧通知，发送回调 `success` 为 `false`。暂未模拟单条通知的数据量限制。
- 三种镜像请求共用单次最多 20 份的返回上限，随机请求可以抽到自己。依据 [7.3 创体服教程 7:18–8:44](https://www.bilibili.com/video/BV18FCvzGEvS/?t=438)，不是正式服实测。超量时按命中顺序取前 20 份是模拟策略；指定凭证缺失的项不占名额。试玩池容量与单次返回上限分开计算。
- 每个请求动作有自己的 `eventName`，对应同一实体的同名回调。`requestMirrors` → `mirrorReceived`。`mode` 可为 `random`（`count`）、`range`（`min`、`max` 含边界及 `count`）或 `players`（`credentials`）。回调提供 `count`、`credentials`、`mirrors`（凭证到镜像的字典），用 `index` 取对应镜像，`field:"key"` 读取主键。把 `{"fromResult":"mirrors","index":0}` 直接写入 `2_mirror_1` 时，模拟器按启用模板把序号映射为结构体成员名。
- `sendNotification` 携带 `from`、`to`、`configId`、`content` → `notificationSent`。发送者须是参局玩家；目标可接凭证查询。`contentSource` 可代替固定的 `content`，接同类型结构体变量或 `makeStruct`。`requestNotifications` 携带 `to`、`configId` → `notificationsReceived`。发送者和领取人可以选 `PlayerSelf`。领取返回 `recipient`（模拟实体用座位号）、`count`、`senders` 和逐项对应的 `contents`，例如 `{"fromResult":"contents","index":0,"field":"Text"}`。
- 领取事件是例外：指定 `struct` 时，同实体同结构体只由第一个启用节点处理，`eventName` 是请求传来的输出，不用再填写。旧工程没选结构体时仍按请求名匹配。未匹配或收件人离场时不消费。中心内手动领取是独立的预览操作。
- `server.centerResults` 记录回调，本局数据在 `server.mirrorCenter`。`status` 为模拟器结果标记 `success`、`queueFull` 或 `failed`，不代表真机枚举序号。`success` 布尔引脚保留供旧工程使用。

多模板格式把 `entries` 和 `mirrors` 放进 `templates`，每套模板独立持有自己的条目和镜像数据：

```json
{
  "players": [{"credential":"A","seat":1},{"credential":"B"}],
  "templates": [
    {"id":1,"name":"主模板","entries":[{"index":2,"struct":"Score","maxRows":2,"name":"分数"}],"mirrors":[{"credential":"A","key":7,"rows":{"2":[{"Gold":88}]}}]},
    {"id":2,"name":"活动模板","entries":[],"mirrors":[]}
  ],
  "activeTemplateId": 1,
  "notificationTemplates": [],
  "notifications": []
}
```

- 有 `templates` 即新格式；新格式不能同时带顶层 `entries`/`mirrors`，归一化后也不保留这两个顶层数组。模板内可省略空的 `entries`/`mirrors`。
- 启用模板后，模拟器为玩家生成 `2_mirror_1`（`Struct`，类型名 `镜像存档_<模板 id>`）。成员为整数 `主键` 和各条目对应的结构体列表。条目的 `name` 是成员名，省略时依序号生成 `数据内容`、`数据内容_1` 等。示例中对应的变量值为 `{"主键":7,"分数":[{"Gold":88}]}`。该变量每局先写后读，重开清空。写它不会改变试玩样本，也不参与局内存档导出。
- `activeTemplateId` 是启用的模板 id；`0` 停用，此时查询镜像返回空。省略时旧格式隐含 1，新格式优先用 id 1，否则用第一个模板。
- 旧格式继续按顶层 `entries`/`mirrors` 保存和运行。`patchServerLogic` 可提交 `templates` 从旧格式转入；已启用模板的工程收到旧 AI patch 的扁平 `entries` 或 `mirrors` 时更新当前启用模板，不会新增顶层副本。`templates` 与顶层 `entries`/`mirrors` 同时提交会被拒绝。

## 信号定义

在「服务端逻辑 → 信号定义」创建信号，按顺序添加参数名和类型。关卡监听 Lua 发来的信号时，无法自动取得发信玩家。若需要玩家序号，在已有请求参数末尾追加 `Player`，客户端按相同顺序调用 `AddInt`。在「服务端节点图」选择「引用监听信号参数 → Player」。以下示例把 `Pay(Amount, Player)` 广播成 `Paid(Total, Player)`。

```json
{
  "playerCount": 3,
  "signalSchemas": [
    { "name": "Pay", "params": [{ "name": "Amount", "type": "Int" }, { "name": "Player", "type": "Int" }] },
    { "name": "Paid", "params": [{ "name": "Total", "type": "Int" }, { "name": "Player", "type": "Int" }] }
  ],
  "rules": [{ "entityType": "Level", "signalName": "Pay", "actions": [
    { "kind": "sendClientScriptSignal", "target": "AllPlayers", "signalName": "Paid",
      "params": [{ "fromSignalParam": "Amount" }, { "fromSignalParam": "Player" }] }
  ] }]
}
```

- `serverLogic.signalSchemas` 支持 `Enum.ParamType` 的十种单值及对应列表。按名称匹配定义，先校验参数数量、类型和值。无效入站信号只记错误，不触发动作；无效出站信号不会投递。旧工程未声明的信号仍可按从 0 开始的参数序号取值。SIGNAL76 确认服务端下发的凭证单值和列表元素均为 Lua userdata，跨次投递对象身份仍属模拟策略。手动注入入站样本不代表客户端 `AddParam` 允许发送凭证。
- 编辑器内改名会同步更新节点引用，移动参数时同步重排发送节点。Lua 收发按参数顺序，修改信号时也要核对 Lua 源码。
- [千星沙箱《信号》](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhlaj0r9bldi)说明发送和接收都是全局的。模拟器将 Lua `ServerSignal:SendSignal()` 记为一次入站，按规则顺序触发所有启用的同名监听，不按发信座位过滤。
- `entityType` 是监听节点的挂载实体。`Level` 或省略挂载时执行一次。关卡规则不能用 `PlayerSelf` 读写变量、收发通知或回发信号。`PlayerSelf` 挂载在每位参局玩家上，按座位号各执行一次。`PlayerN` 只在该座位参局时执行一次。后两者的动作中 `PlayerSelf` 指该监听所属玩家。
- 旧规则若依赖隐式发信玩家，保存或加载时会提示出错位置。转发序号请按上例显式传参。指定固定座位时，选择 `PlayerN`。关卡下发信号须填 `target`。`inbound.playerIndex` 和 `inbound.from` 只供调试记录使用。客户端传入的序号是普通参数，不能证明发送者身份。
- `serverLogic.playerCount` 是工程默认试玩人数（1–16，未配置为 1）。显式试玩人数和回放用例人数优先；减员保留高座位的规则和存档。

## 自定义变量和局内存档

「高级数据管理」定义基础结构体和局内存档结构体；「自定义变量组件」定义关卡与玩家的常规变量；「局内存档管理」为每条存档数据选择结构体和长度。启用模板后，「自定义变量组件 → 玩家实体」左栏先显示局内存档变量，再显示常规变量。「服务端节点图」使用这些变量。以上配置与工具操作共用同一份工程数据。

以下是可直接作为 `logic` 提交的完整示例。`setServerLogic` 整体替换配置，修改已有工程时先读取原来的规则和变量。

```json
{
  "variables": {
    "version": 1,
    "structs": [{ "name": "RoundInfo", "fields": [{ "name": "Number", "type": "Int", "default": 1 }] }],
    "defs": [
      { "entityType": "Level", "name": "Round", "type": "Int", "default": 1 },
      { "entityType": "Level", "name": "Details", "type": "Struct", "struct": "RoundInfo" },
      { "entityType": "PlayerSelf", "name": "Ready", "type": "Bool", "default": false }
    ],
    "saveStructs": [{
      "name": "Wallet",
      "fields": [
        { "name": "Gold", "type": "Int", "default": 0 },
        { "name": "Items", "type": "IntList", "default": [], "maxLength": 20 }
      ]
    }],
    "activeTemplateIndex": 1,
    "saveSlot": 1,
    "saveTemplates": [{
      "index": 1, "name": "玩家进度",
      "entries": [{ "index": 1, "struct": "Wallet", "maxRows": 2 }]
    }]
  },
  "rules": [{
    "entityType": "Player1", "signalName": "SetGold",
    "actions": [{
      "kind": "modifyStruct", "entityType": "PlayerSelf", "name": "1_chip_1",
      "index": 0, "field": "Gold", "value": { "fromSignalParam": 0 }
    }]
  }]
}
```

任意客户端发出 `SetGold(42)` 后，只有监听所属的玩家 1 第 1 行的 `Gold` 变成 42。节点图的列表序号 `index` 和信号参数序号都从 0 开始。玩家 1 的 Lua 用 `game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.PlayerSelf, "1_chip_1")[1].Gold` 读取。不要在「实体创建时」无条件重写已恢复的进度。

### 声明校验

- `Level` 全局一份；`PlayerSelf` 为各参与座位独立创建。不同作用域可同名，同一实体最多 500 个变量。普通变量每局重置；未声明名称仍支持旧版动态写入。
- 11 个单值类型 `Int`、`Float`、`Bool`、`String`、`Vector3`、`Entity`、`Guid`、`PrefabId`、`ConfigId`、`Faction`、`PlayerCredential`，各自的 `List`，以及 `Struct`、`StructList`、`Dict`。`Int` 按有符号 32 位校验，`Float` 检查有限值和单精度范围，保留输入精度。字符串按 UTF-8 最多 1000 字节，列表最多 1000 项。
- `structs` 和 `saveStructs` 分别管理基础结构体、局内存档结构体，两类合计最多 999 个，名称全局唯一，每个 1–50 个成员。变量、嵌套成员和字典的结构体值通过 `struct` 引用基础结构体；存档条目只引用局内存档结构体。多个引用共享声明，运行值互相独立。旧写法的内联 `fields` 仍可导入。缺失字段补声明默认值，运行时写入未知字段会报错。
- 字典例：`{"entityType":"Level","name":"Rates","type":"Dict","keyType":"Int","valueType":"Float","default":{"7":1}}`。Lua 按声明读取整数键和浮点值，容器按值拷贝。节点图可用 `{"fromVariable":{"entityType":"Level","name":"Rates","key":"7"}}` 读一个值，用 `{"kind":"setCustomVariable","entityType":"Level","name":"Rates","key":"7","value":1.5}` 增改一项。省略 `key` 表示整张字典。字典仅用于常规变量和基础结构体，值不得嵌套字典。
- 编辑时校验声明和常量；执行时校验信号参数和手动写入。失败保留旧值，不派发变化事件。信号触发的错误见服务端日志。类型表、字段校验和空间估算见 [variables.js](variables.js)。

### 试玩读写

- 可配置 10 个模板，`activeTemplateIndex` 为 0 时关闭。每个模板绑定一种局内存档结构体作为列表的元素类型。模板 1 生成玩家变量 `1_chip_1`（`StructList`）。例如上面的 `Wallet` 列表可存 `[ {"Gold":42,"Items":[1]}, {"Gold":7,"Items":[]} ]`。两行字段相同、值相互独立。第二行用 `index:1` 访问，变量名不变。
- `entries` 保留存档的数组格式。未绑定时为空，绑定后只有一项，`index` 固定为 1，`struct` 引用 `saveStructs`，`maxRows` 设置长度（1–1000）。旧版多项配置需改为单个绑定，模拟器拒绝自动合并不同结构。每行有 1–50 个字段，可用上面的 18 类单值或列表类型（排除 `Entity`、`EntityList`）。列表字段的 `maxLength` 为 1–1000。
- 首次无档按 `maxRows` 填满独立默认行。正常停止或重开时，按列表 `maxRows` 和成员 `maxLength` 分别保留前 N 项，已保存的空列表和短列表按原长度恢复。每关 10000 字节采用模拟器估算：按字段宽度、实际列表长度和 UTF-8 字符串计算，配置时校验初值，运行时校验截断后的数据。满载估算只供参考。
- 关卡工程 v4 只保存定义、规则和首次启用时分配的 `projectId`。同一 `projectId`、试玩槽 `saveSlot`（1–50）和座位复用进度；复制含相同 ID 的工程也会共享试玩进度。不同座位互不覆盖。宿主写入工作区 `.qxqy/profiles/<projectId>/<saveSlot>/player-saves.json`；直接使用 `createStudio` 时进度仅保存在该实例内。
- 「对比模板」检查列表的元素类型、成员和长度。切换到兼容模板时保留已有值，新增成员补默认值。删除成员、改结构体名或字段类型、缩短容量等不兼容变更会记录警告并回到默认进度。改结构前可切换试玩槽。比较及截断规则见 [player-saves.js](player-saves.js)。
- 录制的回放用例可携带 `initialPlayerSaves`，在实体创建规则之前恢复。无此字段的回放以默认进度开始，回放结果不写回试玩档。

## 可执行服务端逻辑

`serverLogic` 是模拟器存档格式，不是官方节点图格式。每条规则按触发事件顺序执行 `actions`：

- **监听信号**：以 `signalName` 监听，`entityType` 指定挂载实体。省略 `event` 或设为 `"signal"` 均表示信号规则，见[信号定义](#信号定义)。
- **实体创建时**：设置 `event: "entityCreated"` 和 `entityType`。实体可选 `Level`、`PlayerSelf` 或 `Player1`–`Player16`。可使用字面量或读取已有变量，不引用信号参数或发送客户端脚本信号。
- **自定义变量变化时**：`{"event":"customVariableChanged","entityType":"PlayerSelf","name":"Score","actions":[...]}`。只匹配变量所属实体。标量可以用 `{"fromEvent":"before"}` 和 `{"fromEvent":"after"}` 读取变化前后的值；容器要重新查询变量。

动作与输入连线：

- `setCustomVariable`：写入整个变量，默认触发变化事件；`notify: false` 关闭通知。兼容旧版单字段写入 `row: 1, field: "Gold"`，其中 `row` 从 1 开始，编辑器显示为序号 0。
- `makeStruct`：「拼装结构体」按写入目标的结构体类型接收各成员的值，未连接的成员取声明默认值。例如 `{"kind":"setCustomVariable","entityType":"PlayerSelf","name":"1_chip_1","index":0,"value":{"makeStruct":{"Gold":{"fromSignalParam":0}}}}` 替换首行，`Items` 会恢复默认值。写单个结构体变量时省略 `index`。只想改金币并保留背包时用下面的「修改结构体」。
- `modifyStruct`：直接修改结构体成员，不触发变量变化事件。目标为结构体列表时指定 `index`，直接修改单个结构体时省略 `index`。
- `{"fromVariable":{"entityType":"PlayerSelf","name":"1_chip_1","index":0,"field":"Gold"}}` 用于值或信号参数，对应「获取自定义变量 → 获取列表对应值 → 拆分结构体」。省略 `index`、`field` 可读整个变量。
- `sendClientScriptSignal` 的 `target` 可选 `Player1`–`Player16` 或 `AllPlayers`（本局全部试玩玩家）。玩家实体规则还可选 `PlayerSelf`（监听所属玩家）。

动作的 `value` 或 `params` 中，`{ "fromSignalParam": 0 }` 表示引用监听信号的第一个参数（从 0 开始）；用于转发时会保留原始参数类型。

### 使用与停用

- 编辑器「使用服务端逻辑」控制整份逻辑是否参与试玩，对应 `serverLogic.enabled`；每条规则的「启用规则」对应 `rules[].enabled`。
- 两级开关都默认启用，旧存档省略字段时保持原行为。仅接受布尔值；设为 `false` 相当于不使用该逻辑／规则，但保留完整配置与顺序，重新启用无需重新填写规则。
- 总开关关闭时不执行任何初始化或信号规则；总开关打开时仅执行启用的规则，不覆盖各规则自己的开关状态。
- 开关随完整 JSON 存档保存，编辑器保存后**下次试玩／重建运行时**生效，不热切换已运行的试玩，也不回滚已经写入的变量。
- 停用只控制自动规则，不关闭薄服务端：客户端信号仍记录，Lua 变量读写和工具手动 `serverSet` / `serverSend` 仍可使用。停用规则仍须通过格式校验，不能当作保存不完整草稿的方式。这不是官方节点图挂载或 GIA 导出能力。

### 实体创建时初始化（模拟器策略）

在编辑器「服务端逻辑 → 服务端节点图」点击「＋ 实体创建时」，选择挂载实体，再添加变量名和值。也可用 `setServerLogic` 写入：

```json
{
  "rules": [{
    "id": "initialize-gold",
    "event": "entityCreated",
    "entityType": "PlayerSelf",
    "actions": [
      { "kind": "setCustomVariable", "entityType": "PlayerSelf", "name": "Gold", "value": 10 }
    ]
  }]
}
```

- 试玩先加载配置中的变量，再调用 `server.initializeEntities()`，最后启动客户端 Runtime / Lua。客户端 `OnStart` 首次读取即可取得初始化值。
- 每局按 `Level` → `Player1` → … → 本局最后一个座位派发；同一实体匹配的规则及其动作保持存档顺序。`Level` 只触发一次；`PlayerSelf` 对每位参与玩家分别触发，动作中的 `PlayerSelf` 指刚创建的玩家；固定座位规则只在该座位参与时触发。
- `Level` 创建事件没有当前玩家，因此拒绝向 `PlayerSelf` 写入，需指定 `Level` 或固定座位。初始视角不影响初始化结果。
- 初始化每局只执行一次；步进、暂停/继续、切换玩家视角不重复执行，重新开始或重建设备试玩时重新执行。直接使用薄服务端时应在配置完成后显式调用 `initializeEntities()`；`reset()` 后可再次初始化。
- 当前不建模中途加入、动态实体或角色创建事件；不宣称与官方实体生命周期的时序完全一致。

证据边界：`evidence_source=inferred`、运行端 `simulator`、`device_status=not_required`，这是本项目初始化策略，不是官方节点图实现。行为回归见 `server/test/server.test.mjs`、`studio/test/autotest.test.mjs`；浏览器编辑保存见 `web/test/server-logic-browser.test.mjs`。
