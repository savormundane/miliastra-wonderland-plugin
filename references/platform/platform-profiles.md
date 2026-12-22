# 平台版本与配置检查

能力名为 `platform-profiles`。通过 `qianxing.py` 的 `docs`、`platform` 和 `capabilities` 命令使用。查询资料和检查配置只需 Python 标准库及随包的资料和规则，无需联网或读取游戏文件。默认只检查配置声明。显式提供 GIL 和 `native_bindings` 时，可额外核对已校准的定时器常量。导入和游戏内表现需另行验证。

## 资料查询和版本选择

```text
python scripts/qianxing.py docs search "造物扰动装置" --version 7.2
python scripts/qianxing.py docs show mh74ae9fsg8i --version 7.2
python scripts/qianxing.py docs diff --from 7.1 --to 7.2
python scripts/qianxing.py docs diff --from 7.1 --to 7.2 --id mhnmcmipncrg
python scripts/qianxing.py docs diff --from 7.2 --to 7.3
python scripts/qianxing.py platform profile --version 7.2 --mode classic
```

显式选择已登记的平台版本，目前有 7.1、7.2 和 7.3。模式为 `classic`（经典）或 `beyond`（超限）。`search` 先匹配空格分隔的词，全角拉丁字母和数字可按半角形式匹配。未命中时，再按中文词片、标题匹配和相关度查找。`--limit` 接受 1 至 100。凭结果中的文档 ID 或官方文章链接再次调用 `docs_search`，可直接定位同一版本的条目。`show` 返回索引条目与可用的随包说明。`diff` 比较原文校验值，指定 `--id` 时也可查看两侧可读文本的差异。

`scripts/platform-sources.json` 记录文档 ID、来源类型、官方链接、原文校验值及所需技术事实。资料沿 `base` 逐级回溯，取最近版本的声明；结果提供 `requested_version`、`source_version` 和 `inherited`。`path` 和 `sha256` 对应随包索引，`source_sha256` 对应登记的原文。

CLI 和 MCP 的随包结果均标为 `content_kind=bundled_index`。`content_scope=rule_notes` 表示可读 `notes` 中的规则要点，回答时仍需核对来源版本。`index_only` 表示只有标题或章节索引，按 `content_hint` 打开 `official_url` 确认细节。访问失败时，说明本次未查到规则依据。

如持有可在本地使用的原文副本，按 `source_path` 布置后，可向 `docs search/show/diff` 传 `--source-root 资料目录`。校验值匹配时显示 `content_kind=local_original` 和 `content_scope=original`。缺少本地文件时使用随包索引，校验值不匹配时会报错。

新版本通过 `limits`、`mode_limits` 和 `conflicts` 记录规则差异，默认沿用已有规则。若更新了某项规则的依据，用 `rules` 中的 `true` 登记已确认的沿用或修订，用 `false` 停用规则。缺少审定记录时，该规则在新版本返回 `not_checked`。

## 配置合同

配置使用schema 2，必填version、mode和objects。对象id须唯一且非空；未知字段和类型拒绝。objects应覆盖本次要检查的对象，不能将局部数量当作整个关卡的总量。

| kind | 必填参数 | 检查范围 |
| --- | --- | --- |
| creature | skill_count | 非负整数；7.1最多50，7.2最多100 |
| movers | active | linear、rotation、target_rotation、path、point、level_path的同时生效组合 |
| timer | entity、sequence | 同一entity最多100个声明定时器；每序列1至100个非负有限时间点，严格递增，相邻间隔至少0.03秒 |
| photo_button | trigger、cooldown_origin | 7.2均为photo_close；classic最多两个声明拍照按钮 |
| combat_text_filter | entity_kind、filters_per_template | 7.2仅player；列表项为各模板内过滤器数，模板和单模板过滤器数均最多100 |
| prefab_group | members | 7.2每个成员包含唯一id及布尔dynamic，全部为动态单位 |

运动器枚举分别表示匀速直线、匀速旋转、朝向目标旋转、路径、定点和关卡路径。7.1资料对定点与两类旋转的正文和表格冲突，该组合返回not_checked；7.2明确不可叠加，返回failed。不得把旧版冲突自动判为可用。

第一套配置可检查经典模式的造物、运动器和定时器：

```json
{
  "schema": 2,
  "version": "7.1",
  "mode": "classic",
  "objects": [
    {"id":"creature-a","kind":"creature","skill_count":50},
    {"id":"movement-a","kind":"movers","active":["linear","point"]},
    {"id":"timer-a","kind":"timer","entity":"entity-a","sequence":[0.03,0.06,1]}
  ]
}
```

第二套配置可检查7.2超限模式中的拍照、过滤器和元件组：

```json
{
  "schema": 2,
  "version": "7.2",
  "mode": "beyond",
  "objects": [
    {"id":"photo-a","kind":"photo_button","trigger":"photo_close","cooldown_origin":"photo_close"},
    {"id":"filter-a","kind":"combat_text_filter","entity_kind":"player","filters_per_template":[2,4]},
    {"id":"group-a","kind":"prefab_group","members":[{"id":"part-a","dynamic":true},{"id":"part-b","dynamic":true}]}
  ]
}
```

将所选配置保存为platform.json，运行：

```text
python scripts/qianxing.py platform check platform.json
```

通过只表示列出的配置规则满足；报告scope为declared_configuration、artifact_verified为false，并附配置摘要和实际引用的文档摘要。空objects、旧版本没有登记的规则或资料冲突为not_checked；明确违反规则为failed。两者均返回非零退出码。非整数数量、未知字段等输入错误直接拒绝。

可选native_bindings将已声明timer对象关联到最终普通节点图，例如`"native_bindings":{"timer-a":{"graph":1073741900,"node":1,"entity":42,"name":"clock"}}`。键必须对应timer对象，graph/node必须唯一；同一逻辑entity不能绑定到不同实体编号。当前只支持已校准的开启定时器节点79，不以对象名称推断图或节点。

独立检查使用`platform check CONFIG.json --gil FINAL.gil`。produce的platform配置含native_bindings时，必须存在最终level.gil，并在所有原生修改及Lua写回后生成platform-native-report.json；任何绑定失败或not_checked均阻止提交。portable沿现有platform配置输入闭包携带绑定。

原生报告逐项核对目标实体常量、定时器名称常量和序列常量。序列按声明数值编码为float32后精确比较，不把二进制浮点误差当成不同配置；平台规则本身仍按原声明检查。输入端或输出端记录了数据连接时不使用残留常量冒充实际值，报告connected_timer_inputs/not_checked。节点缺失、歧义、引用错误或常量漂移失败；其他常量表示保持not_checked。

该检查只对所选节点的常量执行回读。动态数据流、目标实体在运行时是否存在、循环行为和实际并发定时器数量需要单独验证。`scope` 为 `selected_native_timer_constants`，`whole_artifact_verified` 保持 `false`，`unbound_objects` 列出尚未关联的声明。编辑器导入和宿主运行以对应的实测证据为准。 [验证证据](../workflows/validation.md#核对验证证据)

反例：第一套skill_count改为51、时间点改为[1,1.01]；第二套trigger改为button_press，或成员dynamic为false，均不通过。将第二套version改为7.1时规则未登记，不能获得通过结果。

## 制作链接入

在现有produce schema 2任务增加platform字段，spec相对任务文件解析：

```json
{
  "schema": 2,
  "platform": {"spec":"platform.json"},
  "level": {"spec":"level.json"},
  "portable": {}
}
```

level.json 使用原生结构生成的合同。platform 在资源生成之前检查，failed 或 not_checked 阻止正式输出提交。通过后输出 platform-configuration.json 和 platform-report.json，记录配置、平台索引和对应的资料来源。portable 收纳可重建所需的配置、规则和索引。 [原生结构生成](../gil/native-authoring.md)

该阶段负责检查规则和已选绑定。对象写入及原生 GUID 分配交由制作中的相应阶段。其余字段是否写入以及引用是否正确，由最终 GIL 的原生审计核对。

## 分层能力证据

```text
python scripts/qianxing.py capabilities --platform 7.2 --mode classic
python scripts/qianxing.py capabilities --platform 7.2 --mode classic --evidence CHECKS_DIRECTORY/checks.json
```

`implementation` 表示该能力在相应验证层级的登记情况，`status` 表示本轮证据状态。软件预览、编辑器导入、游戏内运行和用户验收各有单独的层级，报告按实际证据填写。

通过证据必须满足[验证证据](../workflows/validation.md#核对验证证据)并实际执行该层required_cases。scope限定其覆盖范围，例如原生图模型仅覆盖已实现节点，不包含复合调用执行。选择平台仅附加配置上下文，platform_version_verified仍为false；编辑器和宿主不会由离线用例升级为通过。

宿主验证需导入实际文件，核对配置和运行表现。

## 7.2补充声明规则

以下kind同样放入objects，均要求唯一id。字段是声明合同，不是原生组件标签；只检查所声明的对象，不自动证明编辑器中的配置。7.1选择这些规则时返回not_checked。

| kind | 必需字段与语义 |
| --- | --- |
| disturbance | entity_kind=dynamic_object；devices每项index、type（launcher/tractor/force_field）、initial_active，可选expected_duration；selected_index、expected_active_index可为null。最多一个初始生效，空或不存在序号关闭全部。牵引器预期运行超过30秒失败，但不声称编辑字段最大值为30。 |
| push_collision | entity_kind=complex_creature、supported（true/false/null）、hook、shape（box/sphere/capsule）、center/scale/rotation三个有限XYZ向量、index、custom_native_enabled、controls_native。只有控制原生碰撞开关才要求开启自定义原生碰撞，不混同额外碰撞前置。supported=null表示需在编辑器确认，不根据名称猜支持。 |
| filter_semantics | active_templates、include/exclude/tags非重复字符串列表、expected_match布尔、owner_resolution=topmost_or_self、friendly_includes_self=false。计算全部包含、任意排除；最多一个模板生效。 |
| camera_takeover | entity_kind=object、skill_camera布尔、expected_during=skill、expected_after=configured_object。仅经典模式且明确适用技能镜头时检查接管和恢复，其他情况not_checked。 |
| clear_velocity | enabled、expected_clears_force均为布尔；清速度不清持续力，后者应为false。 |
| translations | languages非空语言列表、entries每项唯一id、origin（text/graph_variable/instance_override）、translations语言到文本映射；检查所需语言的空白或遗漏，不验证译文质量。 |
| arrival | radius非负有限数、accept_precise_sliding布尔；零半径触发精准移动／滑步，未明确接受则not_checked，不当作非法字段。 |

用 MCP `diagnose(spec=平台配置路径)` 或 CLI `platform check` 单独检查配置。声明的对象与限制可以在制作前检查，实际 GIL 中的绑定另用 `platform check 配置 --gil 关卡文件` 核对。在 `produce` 声明同一配置可复用检查。违反规则返回 `failed`，缺少适用依据返回 `not_checked`。必需阶段未通过时不提交正式输出。

## 7.3补充声明规则

7.3 新增以下 kind，写法与上一节相同。7.1 和 7.2 选择这些规则时返回 not_checked。7.3 的拍照按钮资料只调整了排版，photo_button 规则沿用 7.2。

| kind | 必需字段与语义 |
| --- | --- |
| level_capacity | players、factions、spawn_points、revive_points 均为非负整数或 null，null 表示不检查该项。超限模式进关人数最多 16，阵营、出生点、复苏点各最多 30。资料没有给出经典模式的对应上限，经典模式返回 not_checked。 |
| text_outline | control（text_box/popup/text_view）、outline 布尔、characters 非负整数。开启描边时超过 2166 个字失败，关闭描边时不受这项限制。 |
| player_notification | members 每项包含唯一 name、type 和布尔 list。type 可用 guid、int、bool、float、string、faction、vector3、component_id、config_id；entity、player_credential、struct、dict 不支持，出现即失败。单条通知数据量上限为 1000，需按实际发送内容试玩确认，返回 not_checked。 |
| mirror_archive | enabled_templates 非负整数、initializes_on_enter 布尔、published_change（none/additive/destructive）。同时启用的模板最多一个。镜像存档变量进关时不会自动声明，initializes_on_enter 为 false 时失败。已发布关卡只建议纯增量升级，声明 destructive 时失败。 |

```json
{
  "schema": 2,
  "version": "7.3",
  "mode": "beyond",
  "objects": [
    {"id":"level-a","kind":"level_capacity","players":16,"factions":4,"spawn_points":12,"revive_points":null},
    {"id":"text-a","kind":"text_outline","control":"text_box","outline":true,"characters":800},
    {"id":"notice-a","kind":"player_notification","members":[{"name":"积分","type":"int","list":false},{"name":"奖励","type":"config_id","list":true}]},
    {"id":"mirror-a","kind":"mirror_archive","enabled_templates":1,"initializes_on_enter":true,"published_change":"additive"}
  ]
}
```

反例：players 改为 17、characters 改为 3000、成员 type 改为 player_credential、initializes_on_enter 改为 false，均不通过。

7.3 新增的节点（玩家昵称、好友存档凭证、镜像存档、物件模型参数等）可以查询、编译和审计。请求向玩家发送通知、玩家通知获取时、镜像存档获取时三个节点的端口取决于通知或存档的结构，目前只能读取和审计。改名节点按旧名和新名都能查到，旧名写的 Graph Code 也照常编译：取余运算（7.2 称余运算，原名模运算），激活实体组件上的基础运动器（原名激活基础运动器）。
