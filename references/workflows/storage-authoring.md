# 存储与成就生成

只有玩法需要在玩家离开后保留进度时才接入。对于「换个赛季，别清掉大家的成绩」，由 AI 找回原始制作清单，从保留原有布局的副本开始。找不到对应旧版或发现会让进度错位的改动就停止升级，保留原件。不要向创作者索要技术编号或要求其判断字段顺序。

生成器位于 `scripts/miliastra/storage.py`，客户端事务和编码位于 `scripts/runtime_storage.lua`。本地联合演练用 Node 执行随包的 Lua 运行时。

```text
python scripts/qianxing.py storage build STORAGE.json --out NEW_DIRECTORY
python scripts/qianxing.py storage build STORAGE.json --previous OLD/manifest.json --out CHECKED_DIRECTORY
python scripts/qianxing.py storage compare OLD/manifest.json NEW/manifest.json
python scripts/qianxing.py storage inspect CURRENT.gil
python scripts/qianxing.py storage diagnose EVENTS.json
```

STORAGE 支持 schema 2 和 3。字段为name（ASCII标识符）、struct_id、template_id、graph_id、slots、capacity_bytes、fields，可选dictionary、previous_dictionary、achievements。三个ID是显式应用ID，生成前核对当前命名空间；slots为1..32，每槽一条结构体记录。fields为有序{name,type,default,confirm}；当前原生布局校准integer、boolean、integer_list。confirm为equal、min、max、contains_bits，后面三种只用于整数。容量由当前布局配置确定，不沿用其他游戏数字。

输出storage.py、resources、contract.lua、runtime.lua、client_adapter.lua和storage.json，附输入／产物清单。`resources` 包含从同一份配置生成的编译器字段结构及局内存档定义。原生持久化类型以局内存档的写入配置为准。schema 2 的 `produce` 通过 `storage:{spec:路径}` 接入，基底可取本轮 `level` 或指定的 `storage.base`。原生声明、槽位、信号和生成图一并写入，再回读最终文件。

原生请求按真实信号来源实体读写。信号名称为name_read_槽号、name_write_槽号及对应_reply；回复由最终原生图中的定向客户端信号节点发送，不能把全局广播当作Lua回包。client_adapter.lua返回function(game,script,slot,timeout,retries)，构建事务对象。调用read、write(values,exitIntent)、tick、cancel_exit和close；成功读取后才允许写入。旧读取不清除待确认写入；内容不符合确认策略保持等待；重试使用同一请求号。取消退出不取消在途保存。

编码器通过codec(dictionary,limit,version)提供encode/decode、words/from_words。键排序确定、词典只追加，压缩容量和原生整数容量分别检查。未知版本、损坏数据和超限拒绝，不截断或自动清档。fields中的确认策略描述回读验收，业务是否合并、取极值仍须在调用方明确。

record_version可显式设为1..65535，默认1；原生记录增加保留的qx_record_version字段。读写都先检查已有记录版本和记录数，不兼容时返回失败并保留原数据。qx_前缀和生成器局部变量名不可作为业务字段。integer_list可给max_items；默认capacity_bytes整除8。capacity_bytes同时限制应用逻辑载荷（版本及整数各8字节、布尔1字节、列表每项8字节）与编码正文；它不是未经测量的平台配额。生成报告给出默认载荷与预算，客户端和原生写入入口分别检查。

适配器另提供encode(value,wordCount)、decode(words)及write_encoded(value,fieldIndex,wordCount,exitIntent)。只将编码数据存入显式integer_list字段，写前核验已有非空编码可解码；未知版本／损坏正文不得直接覆写。词典兼容由previous_dictionary前缀检查约束。编码字段的words数量仍须满足该字段及整条记录预算。

空整型列表用列表构造、局部变量和清除列表节点生成，声明与默认值仍是配置中的空列表。存档结构体和它的拼装、拆分、修改节点先写入基底，存档图再引用它们。

结构体 ID 已被关卡里别的结构体占用时拒绝生成。最终 native audit 同时检查存储结构体、节点声明与槽位引用，未被图使用的资源也不能悬空。

成就配置为{id,name,goal}，独立于存储确认；不能从请求发出推断平台已授奖。diagnose输入是事件数组，字段player、request、phase、artifact_sha256及可选fields，输出按玩家、请求、交付摘要关联的分段时间线；它只整理已观察事实。

新建level时，存储图挂到生成器唯一匹配的校准控制器并登记图资源；已有base必须显式提供host_entity_id。生成图保持配置graph_id。成就使用tx.achievement:request(id)，原生计数后独立查询完成状态再回包；close移除其监听，不将本地发送成功视为确认。

验收包含空记录、异常记录、两种槽位配置、旧回复、内容不符、超时、容量边界、跨玩家隔离及原生图回读。编辑器保存、同一发布关卡重进和平台奖励仍需人工宿主证据。

## 改版与演练

在制作任务中写入原版清单的相对路径。以下示意包含三个不同用途的文件。

```json
{"schema":2,"level":{"spec":"level.json"},"storage":{"spec":"storage.json","previous":"old/manifest.json"}}
```

- 先核对原版 `manifest.json` 登记的 `level.gil` 和 `storage/storage.json` 是否仍然匹配。再比对字段顺序、名称、类型、默认值、列表上限、确认方式、字典、槽位、容量、引用及传输方式。最后从生成的 GIL 核对结构体、存档模板和挂载。便携包会带入原版关卡、存档配置及精简的校验清单，分享前需有相应权限。
- `storage compare` 与 MCP `native_diff(scope="storage")` 只读两份输入。内容不符时为 `failed`。只给 GIL 或配置，即使相同也只能得到 `not_checked`。单独 `storage build` 只能预检配置。完整制作的比对报告在 `storage-comparison.json`。未提供旧版时不能将新建验收当成兼容证明。只有真正的新项目可以从零开始。
- schema 3 客户端模式下，具备本地 Lua 运行时的制作任务在最终成品上执行合成演练。适配器连接到实际挂载的存档图，在旧图写入测试值，换新图读回。另测回执丢失后重试、迟到写入、重进、超时恢复及异常记录保护。有多名玩家或多槽位时抽查第二名玩家、末槽隔离。报告在 `storage-rehearsal.json`。这些测试没有接触真实玩家进度。schema 2、纯原生服务端或环境不足时要查看 `storage_rehearsal` 的未验标记。
- 这一步独立运行生成的适配器。具体游戏的按钮、结算、重进和奖励逻辑需要用实际脚本再测。离线的 `passed` 不能代表平台配额、同一关卡的真实重进或升级成功。平台测试应使用隔离关卡和测试账号。

### 让游戏界面使用本次生成的存档

在有主脚本的 `level` 制作任务中，可以直接给本轮适配器起一个局部 Lua 名称。以灯塔值班为例，`storage.json` 使用 schema 3，只记一个整数，`try.json` 从最终界面实际点击按钮。

```json
{"schema":2,"level":{"spec":"level.json"},"storage":{"spec":"storage.json","client_as":"Ledger"},"simulation":{"spec":"try.json"}}
```

```lua
-- watch.lua 的模板别名是 UI。Hit 为 300×100 点击区，Count 为 400×60 文本。
local tx, count
function OnStart()
    local hit = game.InstantiateClientUIControl(UI.Hit, script.object)
    hit.name = '值班'
    hit:SetActive(true)
    hit:SetVisible(true)
    hit.raycastTarget = true
    count = game.InstantiateClientUIControl(UI.Count, script.object)
    count.name = '记录'
    count:SetActive(true)
    count:SetVisible(true)
    count:SetAnchoredPosition(0, 100)
    tx = Ledger(game, script, 1, .3, 1)
    tx:read()
    hit:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
        if tx.ready and not tx.pending then tx:write({tx.cache[1] + 1}) end
    end)
    script:EnableUpdate(true)
end
function OnUpdate(dt)
    tx:tick(dt)
    count.text = tx.pending and '正在核对' or tx.ready and '值班 '..tostring(tx.cache[1])..' 次' or '暂时无法确认'
end
function OnDestroy()
    if tx then tx:close() end
end
```

`storage.client_as` 由制作器在读取主脚本原稿后引入，不能与模板别名复用。原稿不必复制或维护一整份适配器。该选项用于客户端模式，服务端模式仍用原生信号。`storage_client` 仅核对最终脚本与绑定。是否点对按钮、保存成功后才显示结果、第二个人没被加分和离开再回来是否正确，要用[联合测试](joint-simulation.md#从最终关卡点到保存结果)分别验证。

## schema 3 会话与修订保护

新工程可显式设置schema=3，其余字段布局沿用schema 2。schema 2原有信号和记录保持兼容，不自动迁移既有记录。schema 3保留qx_record_version、qx_protocol、qx_session、qx_revision、qx_request五个整数元数据字段，逻辑头部为40字节；session、revision、ok及qx_前缀不得作为业务字段名。

信号使用name_v3_read_槽号、name_v3_open_槽号、name_v3_write_槽号及对应_reply。read请求为[request]，open为[request,session,revision]，write为[request,session,revision,业务字段...]；回复为[request,ok,session,revision,业务字段...]。revision在请求中是预期当前修订，在成功open/write回复中是更新后的修订。

客户端read成功后自动申请当前会话加一的open。服务端只在预期修订和前一会话与当前记录匹配时接受 `open`，保留业务内容并将修订加一。客户端进入 `ready=true` 后才能 `write`。写入要求会话匹配、请求号大于已接纳请求、预期修订匹配；成功后修订加一。完全相同的重复写请求返回现存结果，不重复写入；相同请求号但内容不同、旧会话、旧修订拒绝。列表内容逐项精确比较，包含空列表。确认策略仍只决定客户端如何确认回读，不改变服务端的业务合并策略。

超时重试沿用相同请求、会话和预期修订。旧回复或修订不符不会确认当前写入；失败或超时后重新read/open才能继续写。取消退出意图不取消在途保存。应用通过tick推进超时，close注销read/open/write及成就监听。新会话会使旧会话的后续写入失效，不提供多个同时活跃写入者的自动合并。

原生读写入口检查记录数、协议及记录版本、非负元数据和声明容量；不兼容或超限旧记录保持原样。写入后另建读取链检查会话、请求和修订，再由客户端检查字段内容。逻辑保存成功仍不等于真实平台结算、重进持久化或成就授奖。

## 原生服务端存档

在 schema 2 制作任务中设定 `storage:{"spec":"storage.json","transport":"server","host_section":4}`。在存档配置中把 `host_entity_id` 指向现有的玩家模板。制作链生成原生槽位、信号、带玩家作用域保护的 Graph Code，以及 `storage/server-signals.json`。把触发读、写和处理回包的业务图挂到同一个玩家模板。由实际玩家实体发起请求，接收回包时用信号来源和请求号确认归属。可在完成事件里等待本人的保存确认，所有参加者确认后再结算。

schema 3 可声明 `compatible_record_version` 指定一个较低版本。此时必须通过 `storage.previous` 或 `storage build --previous` 提供原版制作清单，只接受相同布局。先读取旧会话，再按原修订打开新会话。服务端保留旧字段值，刷新版本并回读。正式写入仍要求当前版本。需要改变外层字段或槽位时停止自动升级。[显式存档迁移](storage-migration.md)只处理可读记录内部的编码数据。

服务端生成目录提供原生信号和图。默认 `transport:"client"` 继续交付 Lua 适配器和定向回包。真实平台持久化以同玩家、同发布关卡的结算和重进结果为准。

diagnose可额外接收slot、session、expected_revision、revision。使用任一新字段时必须同时提供slot和session；按玩家、槽位、会话、请求和交付摘要分组，避免重连后请求号复用混淆日志。旧日志格式继续可读，日志内容不会作为命令执行。

用 `storage inspect` 查看最终 GIL 的存档声明，按 [联合场景](joint-simulation.md) 检查实际执行的保存路径、重复或迟到回复与隔离。试玩中用 `storage diagnose` 对照同一玩家、槽位和交付文件的记录。真实持久化按[证据等级](validation.md)记录。
