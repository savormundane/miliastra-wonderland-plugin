# 知识可信度

入口为 `python scripts/qianxing.py knowledge api QUERY`、`knowledge sources` 和 MCP `api_lookup`。后者沿用 `symbol` 参数，可传正式符号、英文片段或中文用途。输出包含正式符号、随包索引的说明和行号、SHA-256 校验值、推导标记及冲突说明。非精确匹配最多返回 20 项。

`match_basis` 说明候选为何匹配。可直接粘贴 `ClientUIBaseControl:SetVisible(false)` 这类调用来查正式签名。枚举结果保留正式枚举名，匹配的成员及其索引行号见 `matched_values`。查不到匹配项时，`retry_hint` 提供重新查询的建议。

对照官方正文的 API 成员另有 `official_rule`。可用 `knowledge api OnLevelUpdate --version 7.2` 或向 MCP 的 `api_lookup` 传相同的版本。先读 `usage` 判断用途，再用 `source_version`、章节、行号和官方链接追溯。未指定版本时列出已核对的来源版本。目标版本沿用较早资料时会标出 `inherited`。方法表没有标注的参数类型仍按原来的推导状态处理。

## 中文查询

- 查平台规则用 `docs_search`。指定目标版本后，可直接查「怎么暂停定时器」这类中文问题。结果不够具体时，用「定时器 暂停」重查。按[资料范围](platform-profiles.md#资料查询和版本选择)判断条目能否支持回答，再核对来源版本和继承状态。
- 查 Lua API 用 `api_lookup`。先查用途或已知的正式符号。一句里有多个动作时，可拆成「按钮点击」和「隐藏控件」分别查。采用候选前，核对正式符号、说明和适用范围。中文短语只用于检索。
- 查 Graph Code 节点用 `nodes_lookup`。先按客户端或服务端作用域查「启动定时器」「创建实体」等节点，也可按端口关键词查找，例如「目标 GUID」。全角拉丁字母和数字可按半角形式匹配。
- 首次无匹配时，换用更短的平台术语、已知别名或正式名称再查。仍无匹配时说明这次未在所选资料中找到，并指出可补充的版本、作用域或正式名称。对平台能力的判断以有依据的资料为准。

## 来源和适用范围

`documented` 表示包内文档明确记载，`derived` 表示根据属性、描述或关联枚举整理出的类型提示，`unknown` 表示没有确认参数类型。未知查询返回 `not_checked`。只有文档明确声明的参数类型可据此给出硬错误。推导参数的 `parameter_enforced` 为 `false`，推导返回类型不会成为下游的已知类型。API 整理稿自身的发布版本和官方出处尚待核实时保留空值。

`nodes_lookup` 的作用域、调用签名与端口来自包内 Graph Code 编译器定义。结果提供实现路径、行号、SHA-256 校验值和校验范围。对应平台版本未知时 `platform_version` 为空。单独校准的端口资料见 `port_evidence`。服务端「创建实体」附带 7.1 官方文档两项入参和未列值出参的依据。其作用域和调用签名仍由编译器定义，其他版本上的可用性需单独核对。

原文、整理说明和实测结果分别记录。用 `docs search/show/diff` 查看官方资料的版本、原始链接和 SHA-256 校验值。7.2 沿用的旧资料标为未重新验证。资料冲突时，保留双方依据，结论限于资料明确支持的范围。标准 Lua 或其他引擎的行为只适用于各自环境。

来源索引将 `client_api` 整理稿关联到官方文档 `mhtakr07vej4` 的 7.1 镜像。2026-09-23 是该文档在 7.1 指南更新日志中的日期。签名查询、快照和静态检查读取同一份已核对校验值的整理稿。 [平台资料更新与兼容](../../docs/contributing/platform-maintenance.md)

图片资源 ID 用于标识资源。本地 PNG 能否加载，应以目标版本的加载接口说明和实测为依据。官方数量上限、工程预算与设备性能各有对应依据。编辑器导入、游戏内运行和用户验收按人工记录确认，写明产物的 SHA-256 校验值、实际环境和覆盖范围。

查询使用随包 API 索引。静态 Lua 检查还需要 Node 和 luaparse。`knowledge api game.GetUICanvasSize` 返回登记的签名，`knowledge api game.LoadAnyLocalPNG` 返回未确认。索引的 SHA-256 校验值与登记值不符时，工具拒绝查询。

兼容入口 `python scripts/qianxing.py api QUERY` 返回文本匹配位置和来源完整性；按符号核对正式签名和参数时用 `knowledge api`。
