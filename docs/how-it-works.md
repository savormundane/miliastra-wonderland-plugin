# 工作原理

插件由 4 个 Skill、一个本地 stdio MCP 服务和同源的 CLI 组成。Skill 告诉 AI 千星奇域的规则和做事步骤，MCP 工具在本机查询资料、编译、审阅和预览，产物另存到输出目录，再由创作者导入编辑器。这一页也是贡献者了解代码分工的起点。

[返回首页](../README.md) · [文档目录](README.md) · [本地 MCP 服务](mcp.md) · [源码索引](../scripts/README.md)

```mermaid
flowchart LR
  U["中文需求"] --> C["AI 客户端<br>ChatGPT/Codex · Claude · DSH"]
  C -- 读取 --> S["4 个 Skill<br>平台规则与流程"]
  C -- stdio MCP --> M["本地工具<br>查询 · 编译 · 审阅 · 预览"]
  M --> O["GIL · GIA · Lua<br>另存到输出目录"]
  O --> E["千星奇域编辑器<br>导入与试玩"]
```

## 一套实现，两个入口

MCP 工具（[`scripts/miliastra/mcp`](../scripts/miliastra/mcp)）和 CLI（[`scripts/qianxing.py`](../scripts/qianxing.py)）调用同一套领域代码，参数校验和结果结构一致。任务路由由 MCP `capabilities` 和 `qianxing.py plan --kind TASK` 共用，四个 Skill 的发现信息也由同一份[任务索引](../scripts/capability_index.py)生成，改任务归属只需改这一处。

## 设计边界

- **工程归创作者。** 玩法、变量、信号和资源配置由工程自己声明。跨阶段要共用同一份 GIL 或具名绑定时，由 `produce` 组合调度；各领域模块也能单独调用。 [组合制作](../references/workflows/produce.md)
- **平台事实看原文，原生写入看样本。** 规则以对应版本的官方正文为准。写 GIL 和 GIA 只动已识别的对象，字段布局以校准过的原生样本为依据。 [来源判断](../references/platform/knowledge-reliability.md)
- **证据分层登记。** 同一份产物的编译、模型、编辑器和实机结果分别记录，见下文[验证边界](#验证边界)。

## 随包资料

节点签名、客户端 Lua API 签名和规则要点随插件分发，可离线查询。部分平台资料只收录索引和官方链接，`docs_search` 会把结果标为 `index_only`，细节以官方原文为准；原文打不开时，助手应说明未查到规则依据，而不是凭记忆补充。 [来源判断](../references/platform/knowledge-reliability.md)

## 改 GIL 不写回原文件

1. `native_inspect` 或 `project_inspect` 只读定位对象、变量和引用，并返回输入文件的 SHA-256。
2. `native_plan` 预演修改，生成待审计划，绑定输入校验值和允许修改的范围。
3. 创作者确认计划后，`native_apply` 另存到新目录，返回副本校验值、实际变化字段和已识别引用的检查结果。原文件不写入。
4. `native_diff` 可再核对允许范围外的字节是否原样保留。

修改已发布关卡的存档模板或结构体时，先用 `docs_search` 查目标版本的「局内存档」，逐项比较新旧版本；可能导致老玩家读档重置的字段，要先告知创作者。 [审阅并另存](../references/gil/native-changes.md#审阅并另存已有工程)

## 验证边界

工具结果覆盖文件与静态检查、编译与写后读回、离线模型和软件预览。编辑器导入、游戏内运行和玩家验收需要人工完成。各层结果分开记录，一项通过只说明对应层和实际跑到的路径。 [验证等级](../references/workflows/validation.md)

## MCP 工具一览

参数和默认值以客户端的 `tools/list` 或 `python scripts/qianxing.py mcp schema TOOL` 为准。不确定该用哪个工具时，先调用 `capabilities`。

| 用途 | 工具 | 作用 |
| --- | --- | --- |
| 查询资料 | `docs_search` | 查随包规则要点及官方链接 |
| | `nodes_lookup` | 查节点签名和端口 |
| | `api_lookup` | 查客户端 Lua API 签名和官方用法 |
| | `resources_lookup` | 按版本和模式查模型、模板、音效、特效 |
| | `capabilities` | 查看插件版本、任务分组和可用工具 |
| 节点图 | `graph_check` | 检查 Graph Code 源文件和工程声明 |
| | `graph_build` | 编译独立 GIA，回读图名、图 ID 和节点数 |
| 读取与修改 GIL | `project_inspect` | 查看工程概览，按关键词找对象和引用 |
| | `native_inspect` | 读取原生文件中的对象和声明 |
| | `native_audit` | 只读审计类型、引用和编辑器上限 |
| | `native_plan` | 预演修改并生成待审计划 |
| | `native_apply` | 按确认的计划另存 GIL |
| | `native_diff` | 比较两份原生文件，核对保护范围 |
| 制作玩法 | `project_start` | 从 [Starter Kit](../references/workflows/gameplay-components.md#starter-kit) 或自定义源码创建客户端玩法，复用[行为和组合](../references/workflows/gameplay-components.md#组合与成员)，按实例或成员调参、恢复绑定 |
| | `project_kit` | 从组件工程生成离线选择页，按清单试制并保存独立模板 |
| | `project_inspect` | [检索本地组件库、比较模板与预览升级](../references/workflows/gameplay-components.md#浏览本地库与升级)，查看实例参数和声明的接线 |
| | `produce` | 按任务配置制作产物并另存，执行作者声明的[回归用例](../references/workflows/playtest-recording.md#回归用例) |
| Lua 检查与模拟 | `client_check` | 定位 Lua 语法错误，按需检查 API 调用；装了 LuaLS 时可加查类型 |
| | `simulate` | 离线启动检查、联合模拟、界面预览与[试玩复盘](../references/workflows/playtest-recording.md) |
| | `experiment_run` | 按种子和策略运行离线 Lua 模拟 |
| | `experiment_compare` | 配对比较两份观察报告 |
| 界面素材 | `asset_preview` | 按目标尺寸比较原图和图元方案 |
| | `asset_fit` | 在整图预算内拟合素材并生成动画挂载 Lua |
| | `asset_generate` | 生成选定素材，可直接预览挂载效果 |
| 静态布景 | `scene_catalogue` | 从原生样本提取静态布景模板 |
| | `scene_build` | 按布景配置导出静态 GIA |
| | `scene_preview` | 画出布局的俯视图和侧视图 |
| 诊断与校验 | `doctor` | 检查依赖、加载版本和已绑定的工程目录 |
| | `diagnose` | 按平台配置检查工程文件和官方规则 |
| | `logs_diagnose` | 分析日志，结合产物校验值定位问题 |
| | `verify` | 校验产物与来源，可从可信输入重建 |

## 随插件运行的上游组件

| 组件 | 负责 | 接入点 |
| --- | --- | --- |
| Ayaya | 固定版本的 Graph Code 解析、节点定义、编译与内置样本 | [`ayaya_bridge.py`](../scripts/ayaya_bridge.py) |
| Beyond | 在本地执行界面 Lua，回放控件和信号 | [`beyond_backend.py`](../scripts/beyond_backend.py) |
| Canvas | 把 Beyond 的控件树画成软件预览图 | [`beyond_native.py`](../scripts/beyond_native.py) |
| luaparse | Lua 语法树检查 | [`client_ast.cjs`](../scripts/client_ast.cjs) |

插件自己负责校准规则、选择和绑定工程输入，以及审核写入和交付。上游的版本锁、本地修订和更新流程见[维护与发行](contributing/maintenance.md#更新上游)，许可见[第三方声明](../THIRD_PARTY_NOTICES.md)。
