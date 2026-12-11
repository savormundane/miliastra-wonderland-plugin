# 本地 MCP 服务

stdio 服务提供本地文件读取、审计和制作工具。编辑器导入和游戏内运行按[验证等级](../references/workflows/validation.md)单独核对。

## 依赖与启动

客户端用 Node 运行 `scripts/mcp_launcher.cjs`。手动连接时，把启动器的绝对路径传给 `node`。已装好插件依赖的 Python 也能直接启动 stdio 服务。只查询随包资料时，可省略下面两个目录参数。 [运行要求](compatibility.md#运行要求) · [工程绑定](runtime-environment.md#连接-mcp-或切换工程) · [Codex 手动配置示例](#调整客户端超时)

```text
python scripts/qianxing.py mcp serve --project PATH_TO_PROJECT --output-root PATH_TO_OUTPUTS
```

协议消息通过 stdout 发送，执行日志使用 stderr 或请求的临时日志文件。

## 工具与参数

下面按用途说明常用输入和输出。字段类型、默认值和工具标注以 `tools/list` 为准。用 `capabilities` 核对当前加载版本的任务入口。 [创作者教程](../samples/creator-demos/README.md) · [单项工具与制作配置](../references/workflows/skill-map.md)

| 工具 | 参数与行为 |
| --- | --- |
| doctor | 返回依赖状态、当前加载路径、版本和 `plugin.capability_groups` 的分组校验值。用 CLI `doctor --compare PLUGIN_ROOT` 定位同版本的文件差异 |
| capabilities | 返回插件版本、任务中文名称和每类任务可调用的工具。用 CLI `plan --kind 任务名` 查看该任务的终端入口与操作顺序 |
| api_lookup | symbol，可选 version。按正式符号或中文用途检索。已核对的成员带官方用法、来源版本和章节，签名中推导的类型单独标记 |
| diagnose | spec，可选 sha256。可直接传平台配置 JSON，按其目标版本和模式检查声明。也可传诊断清单检查环境、Lua、GIL 和素材 |
| docs_search | version、query。接受中文提问、文档 ID 或官方文章链接，返回[规则要点或索引](../references/platform/platform-profiles.md#资料查询和版本选择)、来源版本和官方链接 |
| nodes_lookup | query、scope、limit 均可选。查询 Graph Code 调用、作用域、签名和端口。scope 为 all、client 或 server，limit 默认 20，范围 1 到 100 |
| graph_check | input 指向节点图或复合节点 .py。job 可读取图构建配置或制作任务，bindings 可提供具名绑定。返回诊断和实际读取文件的校验值 |
| graph_build | spec 可直接给一张图的 .py；多图或带工程资源时给 schema 1 配置。output 为新目录。graph_artifacts 将每个 GIA 的路径、校验值与回读到的图名、图 ID、节点数列在一起。加入已有 GIL 时交给 native_plan 审阅，再用 native_apply 另存 |
| resources_lookup | version 必填。默认查询模型和模板 ID，可通过 resource_type 查询音效 `sound` 或特效 `effect`。指定 catalogue 时读取经授权的补充目录 |
| native_inspect / native_audit | input，可选 sha256。读取或审计指定原生文件。native_audit 另返回不影响 status 的 `advisories`（未声明或未使用的图变量、只发不收的信号、未调用或循环调用的复合节点等）和编辑器上限余量 `limits`。 [提示规则](../references/gil/native-maintenance.md) |
| scene_preview | input、output，可选 sha256。读取场景草案 JSON 或 GIL 布局，返回俯视图、侧视图及产物校验值。GIL 可用 before 和 before_sha256 对照 |
| scene_catalogue | input、version、mode、output，可选 sha256。从实际 GIL/GIA 提取布景模板和样本校验值，生成 models.json |
| scene_build | spec、sha256、output。按已审阅的布景配置和样本证据生成静态 scene.gia，写入后重新读取并校验 |
| asset_preview | input 接收 PNG 或[基础图形 JSON](../references/assets/image-to-primitives.md#无需位图的基础图形)，output 指定新目录。可选 sha256、display（显示宽高）、step、alpha_min。用 max_controls 或 control_context 分配预算。target 选 compare 可从 by_template 比较图片控件和文本框。max_bytes 限制单个文本框的 UTF-8 字节数，含颜色标签 |
| asset_generate | input、sha256、report、report_sha256、candidate、output。按选定方案生成素材数据。传入图片或文本框模板的 template_index 可生成挂载 Lua。加 preview=true 即可运行它并返回成品截图 |
| asset_fit | input、spec、output。将 PNG 或分层图元做成界面素材，共用一份控件预算。配置 mount 后设 preview=true，可同时取得挂载脚本和截图。有 motion 时按动画配置取样。可用 sha256、spec_sha256 绑定输入。[翠鸟翼缘动画](../samples/creator-demos/png/README.md#让翼缘的金线动起来) |
| project_inspect | 对 GIL/GIA 可选 scene 或 gameplay，用 query、kind、limit 搜索对象，用 selector、transitive 查引用；target.default_value 给出已识别的标量默认值。对起步工程的 job.json 用 scope=source 读回玩法源码、控件和回放，summary=true 只取概览，expected_files 可核对上次的文件校验值。 |
| client_check | input 可传 Lua 或 GIL，用 mapping 选择内嵌脚本。check_api=true 核对随包 API 签名，source_map 定位原片段，contract 绑定工程专用检查。可用 sha256、source_map_sha256、contract_sha256 分别绑定这些输入。单个可继续检查的脚本返回 startup_arguments |
| project_start | 传 `game` 和新的 `output`，将本轮编写的玩法保存为可编辑工程。`produce_arguments` 用于制作，`revision_arguments` 用于另存修改。可选 `starter=board` 打开井字棋样例。 |
| produce | spec、sha256、output，可选 summary。`result.continuation` 给出本轮配置、可编辑输入及成品路径；生成了预览时直接附图。可用 `outputs_sha256` 中的清单校验值调用 `verify`。 |
| native_diff | input、other，可选 sha256、other_sha256、allowed_top_level_fields。给出允许范围时，核对其余字段的原始字节 |
| experiment_compare | input、other，可选 sha256、other_sha256。读取两份观察报告，按相同种子和策略配对比较，返回实际读取的文件校验值 |
| native_plan | input、sha256、output 加一个 patch 对象，或加 spec 和 spec_sha256 文件参数。可选 summary。移入已试玩的原型时，patch 可直接引用[本轮制作报告和目标容器](../references/gil/native-authoring.md#追加客户端界面模块)。返回待审的 plan.json 和 result.apply_arguments。 |
| simulate | spec、sha256、output。给 Lua 或 GIL 可直接检查启动，GIL 可加 mapping；给 JSON 则运行联合场景或复跑此前失败。对界面预览配置传 preview=true 可取得画面和断言。失败时返回诊断 |
| experiment_run | spec、sha256、output。按配置中的种子和策略运行 Lua 模拟，保存观察报告并返回其校验值。完成的观察报告会保留失败案例，仍可用 `experiment_compare` 对照 |
| logs_diagnose | spec，可选 sha256。只读解析 JSONL 或支持的编辑器调试日志，并返回可核对的关联证据 |
| verify | input 指向交付 manifest.json，sha256 必填。artifacts_only、portable、rebuild 默认为 false。校验 `asset_generate` 的清单时使用 artifacts_only=true。重建还需 portable=true 和 trusted_inputs_sha256 |
| native_apply | 确认后，把 native_plan 返回的 apply_arguments 加上新 output。返回另存的 GIL、实际操作、差异和磁盘副本的 readback 校验结果 |

在对话中先展示工具返回的图，再说明检查结果和下一步。试算图用于比较候选，生成或拟合时的素材预览则执行交付的挂载 Lua。结果的 `asset_preview.screenshot` 给出素材截图，`full_canvas` 保留整幅软件画面，`report` 给出运行报告。路径均相对于交付目录。预览失败时按状态和诊断说明定位问题。[界面预览诊断](../references/workflows/beyond-backend.md)

图元素材要在同一屏显示多份时，可向 `asset_preview` 传入 `"control_context": {"screen_budget": 160, "screen_used": 48, "reserve": 16, "instances": 2}`。按这个界面自定的额度，每份最多 48 个控件。省略 `screen_budget` 时按官方单屏上限计算。写入编辑器控件组时可另填 `group_used`。已知单份预算可直接填 `max_controls`，也可与上下文同时给出更低的上限。只有离线参考图时，挂载前填入实际用量或单份剩余预算再试算。 [素材预算与预览](../references/assets/image-to-primitives.md)

## 文件路径和校验值

连续修改玩法时，从 `produce` 的 `result.continuation` 找到原配置和源文件。使用内置预览且脚本、控件都来自成品关卡时，`produce` 在副本旁交付 `play.json`。用返回的 `result.play_arguments` 加一个新 `output` 调用 `simulate`，或在插件根目录用 `node scripts/mcp_launcher.cjs --play 配置路径` 打开鼠标试玩。原工程继续修改后，旧版仍运行自己目录里的 GIL。 [玩法制作与修订](../references/workflows/staged-production.md#从一句话到可试玩的客户端原型)

输入可以使用相对工程根目录的路径，或工程根、输出根内的绝对路径。Windows 路径比较会统一同一文件夹的长短名称。`output` 指向输出根内尚不存在的目录，其父目录须存在。工具可创建按工程生成的默认输出根。若目录经过 Windows 目录联接或符号链接，请改用文件夹的实际位置。 [工程与输出根目录](runtime-environment.md#连接-mcp-或切换工程)

现有客户端仍可通过 MCP Roots 提供会话目录。会话授权了多个工程时，可以用上一步产物的绝对路径继续验证。工具按产物所在的输出根定位工程，包括 `runtime.json` 为该工程指定的输出根。MCP 从 2026-07-28 协议版本起将 Roots 标为弃用。接入不提供 Roots 的客户端时，从客户端配置或 `runtime.json` 绑定目录。 [MCP SDK 弃用说明](https://py.sdk.modelcontextprotocol.io/deprecated/)

`sha256` 对应输入文件原始字节。`native_plan` 返回的 `result.apply_arguments` 包含 `input`、`sha256`、`plan` 和 `plan_sha256`，其中最后一项对应已保存的计划文件；文件内部的同名字段用于核对计划内容。

只读诊断、样本采集和观察报告比较可直接传入选定文件，工具计算校验值并在 `inputs_sha256` 按参数名返回。主动传入校验值时，文件变化会使调用失败。编辑既有 GIL 时把 `inputs_sha256.input` 交给 `native_plan`；审阅、按计划另存和可信重建分别沿用上一步确认的校验值。

调用步骤见 [PNG 试算与生成](../references/assets/image-to-primitives.md#单张-png-试算与生成) · [拟合与预览](../references/assets/asset-fit.md#生成可挂载的-lua-和软件预览) · [静态布景](../references/editor/native-scene.md) · [诊断日志](../references/workflows/log-diagnostics.md#读取编辑器调试日志) · [审阅并另存已有工程](../references/gil/native-changes.md#审阅并另存已有工程)。

## CLI 与 MCP 共同约定

```text
python scripts/qianxing.py mcp call request.json --project PATH_TO_PROJECT --output-root PATH_TO_OUTPUTS
```

```json
{"schema":2,"operation":"native_inspect","arguments":{"input":"level.gil","sha256":"填写实际文件的 SHA-256 校验值"}}
```

CLI 和 MCP 共用同一套任务调度逻辑。结果包含 `schema`、`operation`、`status`、`result` 和 `output`。参数错误由 SDK 返回。执行失败时，工具会返回结构化的结果和诊断信息，CLI 则以非零退出码退出。产物报告记录检查范围和结果。

## 取消和输出保护

节点查询首次读取所查范围的随包定义，同一服务进程内的后续查询复用索引。更新插件后重启 MCP 服务即可读取新定义。其余操作在独立临时目录内用指定的 Python 工作进程执行。需要写文件时，产物先暂存在输出根目录内。工具在任务开始和结束时核对输入文件的校验值，确认执行成功且任务未取消后，再将暂存目录改名为正式输出目录。已有目录不覆盖。取消时终止本次工作进程，Windows 同时终止其进程树。清理仅限该请求的临时目录。

进度依次报告输入核对、任务执行和结果检查。普通操作默认时限 120 秒，编译、制作、拟合、应用和重建为 900 秒。可分别设置 `MILIASTRA_WONDERLAND_MCP_TIMEOUT_SECONDS` 和 `MILIASTRA_WONDERLAND_MCP_BUILD_TIMEOUT_SECONDS`，范围为大于 0 且不超过 3600 秒。

工作进程通过路径检查和 Python 文件访问审计发现越界依赖，并允许读取插件及 Python 运行资源。编译、制作或重建时只使用可信的 Graph Code 等工程源码和后端。工作进程以及它们启动的程序受当前系统账号的权限约束。

## 调整客户端超时

启动时限和工具时限由客户端分别控制。首次启动超时时，先在客户端之外[准备 Python 环境](runtime-environment.md#提前准备-python-环境)。长任务仍被中断时，将客户端工具时限设得比插件的任务时限稍长，以便客户端收到结果或诊断。

**Codex** 手动连接本机 MCP 时，可在 `config.toml` 使用下面的条目。将路径换成当前插件目录内启动器的绝对路径。两个时限都以秒为单位。已有手动连接条目时，直接调整该条目的两个时限。 [Codex MCP 配置](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

```toml
[mcp_servers.miliastra-wonderland-local]
command = "node"
args = ['C:\插件\miliastra-wonderland\scripts\mcp_launcher.cjs']
startup_timeout_sec = 120
tool_timeout_sec = 960
env_vars = [
  "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
  "MILIASTRA_WONDERLAND_PYTHON", "MILIASTRA_WONDERLAND_RUNTIME_CONFIG",
  "MILIASTRA_WONDERLAND_PROJECT_ROOT", "MILIASTRA_WONDERLAND_OUTPUT_ROOT",
  "MILIASTRA_WONDERLAND_INSTALL_ROOT", "MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT",
  "MILIASTRA_WONDERLAND_MCP_TIMEOUT_SECONDS", "MILIASTRA_WONDERLAND_MCP_BUILD_TIMEOUT_SECONDS",
]
```

同时启用了从 GitHub 市场安装的插件时，可停用插件自带的 MCP 服务，继续使用插件的 Skills。通过 PowerShell 创建过独立市场的用户，可用 `codex plugin list --json` 找到对应的插件 ID，并替换下方的 ID。复用原运行绑定时，让手动服务通过 `MILIASTRA_WONDERLAND_RUNTIME_CONFIG` 读取原 `runtime.json`。

```toml
[plugins."miliastra-wonderland@miliastra-wonderland".mcp_servers.miliastra-wonderland]
enabled = false
```

**Claude Code** 可在启动客户端的 PowerShell 中设置 `$env:MCP_TIMEOUT = '120000'`，将握手等待设为 120 秒。若此前收紧了工具时限，可在同一终端设置 `$env:MCP_TOOL_TIMEOUT = '960000'`。这两个变量由 Claude Code 读取，单位为毫秒。服务器单独声明 `timeout` 时，工具时限以该声明为准。 [Claude Code 超时设置](https://code.claude.com/docs/en/mcp#time-limits-on-mcp-tool-calls)

**DeepSeek Harness** 通过 Cordis 的 `toolCallTimeoutMs` 配置 MCP 工具时限。随插件安装的值见 [Cordis 接入配置](../cordis.patch.yml)。

## 便携交付重建

用 `verify` 先检查交付清单，再由调用方确认可信输入和重建范围。`trusted_inputs_sha256` 将批准绑定到这组输入。完整调用顺序、校验值和重建产物以[便携交付与重建](../references/workflows/portable-delivery.md)为准。
