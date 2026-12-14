# 本地 MCP 服务

插件的本地工具（查资料、读取和审阅工程文件、制作关卡与素材）都通过一个 stdio MCP 服务提供。这一页写给要手动连接 MCP、自己写调用、查路径和校验值规则或调整超时的人。工具只负责生成和检查文件，导入编辑器和进游戏运行的结果要另外核对，见[验证等级](../references/workflows/validation.md)。

## 依赖与启动

客户端用 Node 运行 `scripts/mcp_launcher.cjs`。手动连接时，把启动器的绝对路径传给 `node` 即可。已经装好插件依赖的 Python 也可以直接启动 stdio 服务，命令如下。只查随包资料的话，可以不写后面两个目录参数。 [运行要求](installation.md#运行要求) · [工程绑定](runtime-environment.md#连接-mcp-或切换工程) · [Codex 手动配置示例](#调整客户端超时)

```text
python scripts/qianxing.py mcp serve --project PATH_TO_PROJECT --output-root PATH_TO_OUTPUTS
```

协议消息走 stdout，运行日志走 stderr 或请求指定的临时日志文件。

## 工具与参数

想看有哪些工具、每个参数是什么类型、默认值是多少：客户端里用 `tools/list`，终端里用下面的命令，两边看到的是同一份。不知道某个任务该用哪个工具时，先调用 `capabilities`。29 个工具按用途分组的一览见[工作原理](how-it-works.md#mcp-工具一览)。 [创作者教程](../samples/creator-demos/README.md) · [任务路由](../scripts/capability_index.py)

```text
python scripts/qianxing.py mcp schema
python scripts/qianxing.py mcp schema native_plan
```

[关卡修改](../references/gil/native-changes.md) · [素材试算与生成](../references/assets/image-to-primitives.md) · [自己编写可试玩玩法](../references/workflows/staged-production.md#从一句话到可试玩的客户端原型)

## CLI 与 MCP 共同约定

```text
python scripts/qianxing.py mcp call request.json --project PATH_TO_PROJECT --output-root PATH_TO_OUTPUTS
```

```json
{"schema":2,"operation":"native_inspect","arguments":{"input":"level.gil","sha256":"填写实际文件的 SHA-256 校验值"}}
```

CLI 和 MCP 共用同一套任务调度逻辑。结果包含 `schema`、`operation`、`status`、`result` 和 `output`。参数错误由 SDK 返回。执行失败时，工具会返回结构化的结果和诊断信息，CLI 则以非零退出码退出。产物报告记录检查范围和结果。

## 文件路径和校验值

输入可以使用相对工程根目录的路径，或工程根、输出根内的绝对路径。Windows 路径比较会统一同一文件夹的长短名称。`output` 指向输出根内尚不存在的目录，其父目录须存在。工具可创建按工程生成的默认输出根。若目录经过 Windows 目录联接或符号链接，请改用文件夹的实际位置。 [工程与输出根目录](runtime-environment.md#连接-mcp-或切换工程)

通过 MCP Roots 同时授权多个工程时，先调用 `doctor`。在 `result.project_context.output_roots` 中按工程目录找到对应的输出根，给 `project_start.output` 填写该根下新目录的绝对路径。续改时沿用上一步返回的输入文件绝对路径。若多个工程共用输出根，新建时请只打开目标工程或显式绑定工程目录。

MCP 从 2026-07-28 协议版本起将 Roots 标为弃用。接入不提供 Roots 的客户端时，从客户端配置或 `runtime.json` 绑定目录。 [MCP SDK 弃用说明](https://py.sdk.modelcontextprotocol.io/deprecated/)

`sha256` 对应输入文件原始字节。`native_plan` 返回的 `result.apply_arguments` 包含 `input`、`sha256`、`plan` 和 `plan_sha256`，其中最后一项对应已保存的计划文件；文件内部的同名字段用于核对计划内容。

只读诊断、样本采集和观察报告比较可直接传入选定文件，工具计算校验值并在 `inputs_sha256` 按参数名返回。主动传入校验值时，文件变化会使调用失败。编辑既有 GIL 时把 `inputs_sha256.input` 交给 `native_plan`；审阅、按计划另存和可信重建分别沿用上一步确认的校验值。

调用步骤见 [PNG 试算与生成](../references/assets/image-to-primitives.md#单张-png-试算与生成) · [拟合与预览](../references/assets/asset-fit.md#生成可挂载的-lua-和软件预览) · [静态布景](../references/editor/native-scene.md) · [诊断日志](../references/workflows/log-diagnostics.md#读取编辑器调试日志) · [审阅并另存已有工程](../references/gil/native-changes.md#审阅并另存已有工程)。

## 取消和输出保护

工程文件在检查校验值后读入。修改、取消与失败会保留原文件；成功后才写入新的交付目录。编译、制作、便携重建执行工程输入，请只使用可信来源。 [路径和权限](runtime-environment.md#连接-mcp-或切换工程)

## 连续修改与试玩

连续修改玩法时，从 `produce` 的 `result.continuation` 找到原配置和源文件。使用内置预览且脚本、控件都来自成品关卡时，`produce` 在副本旁交付 `play.json`。用返回的 `result.play_arguments` 加一个新 `output` 调用 `simulate`，或在插件根目录用 `node scripts/mcp_launcher.cjs --play 配置路径` 打开鼠标试玩。原工程继续修改后，旧版仍运行自己目录里的 GIL。 [玩法制作与修订](../references/workflows/staged-production.md#从一句话到可试玩的客户端原型)

### 复盘桌面试玩记录

要复盘已经保存的[桌面试玩记录](../references/workflows/playtest-recording.md)，用目标版本的 `play_arguments` 调用 `simulate`。保留 `spec`、`sha256`、`preview=true`，追加 `recording` 指向 `recording.json`、`recording_sha256` 填文件摘要、`output` 填新目录。两个输入都须在授权的工程或输出目录中。对照新版再加 `compare=true`。原记录只提供指针输入及观察，挂载由当前配置解析，不传 `mapping`。

结果包含第一处差异、首次按下目标变化、标记数和当前关键帧。可用的原图和重放图随结果返回，相同画面只返回一张。打开输出目录的 `review.html` 可逐步查看两版。MCP 复盘无需打开桌面窗口，`passed` 只代表软件重放完成。

### 组件工程

需要复用行为时，`capabilities` 的 `component_library` 列出内置类型和参数。用 `project_start(starter="components")` 创建[组件工程](../references/workflows/gameplay-components.md)。`project_inspect(scope="source", summary=true)` 返回每个实例的有效值、默认值和来源。使用 `revision_arguments` 另存时，将复盘页导出的 JSON 对象作为 `game` 传入。`simulate` 对照时返回 `component_scope`，列出改过参数的实例、观察到变化的实例及[判断依据](../references/workflows/playtest-recording.md#检查实例的修改范围)。

复用[组合](../references/workflows/gameplay-components.md#组合与成员)时，先用 `project_inspect(scope="source", summary=true)` 查看 `composition_types`。选定版本后，改传 `composition` 并省略 `summary`，把返回的 `recipe` 与新工程的 `instances` 合成 `game.components`。修订可在 `edits` 中按实例提供 `set`、`reset`、`members`、`bind` 和 `unbind`。`parameter_changes`、`member_changes` 和 `binding_changes` 分别列出实例、成员和控件绑定的变动。

从 `project_inspect(scope="source")` 读取 `kit` 和 `wiring`。`required`、`optional`、`undeclared` 和 `links` 描述手写入口的依赖。制作核对 `evidence.wiring.startup`。在启用 `wiring.trace` 的工程，`simulate` 重放返回 `original_rules`、`rules`、`rule_difference_count` 和 `visual_difference_count`，分别核对动作、拒绝和可见变化。`component_scope.linked` 是声明过的联动路径，`outside` 包含路径之外的变化。

### 制作检查与回归用例

`produce(summary=true)` 的 `checks.wiring` 给出未声明实例、连接数量、动作观察开关、启动控件检查和产物摘要。`checks.regressions` 列出每条用例的执行数量和状态。`simulate` 传入 `play_arguments` 可再跑一次，传入 `recording` 和对应摘要时还会重放实际输入。此时 `status` 表示重放是否完成，`result.regressions.status` 单独说明当前版本的回归结果。原始输入、手写断言、千星导入和实机验证分别记录。

追加[标记生成的用例](../references/workflows/playtest-recording.md#从标记追加用例)时，以对应版本的 `revision_arguments` 续改，将下载文件中的 `base_script_sha256` 和 `additional_regressions` 一起作为 `game`，用新的 `output` 另存。预期由创作者确认。若仅有 `incident.json`，先检查中断原因，不能用它重放或推断通过。

### Starter Kit

从空目录创建时，`capabilities` 的 `starter_kits` 列出模板版本、组合、默认值及用例。调用 `project_start(starter="kit", output="v1", game={"kit":"confirm@1","defaults":{"track@1":{"goal":7}},"edits":{"Track":{"bind":{"advance":"Tap"}}}})`。也可传入完整的 [Starter Kit 对象](../references/workflows/gameplay-components.md#starter-kit)。收据中的 `kit` 记录原模板摘要及需在千星核对的事项。以后用 `revision_arguments` 里的 `components` 独立修改。

把已有工程保存成模板时，先调用 `project_kit(input="v1/job.json", output="draft")`，生成[离线选择页](../references/workflows/gameplay-components.md#从现有工程提取模板)并返回 `selection` 和用例依赖。在已授权目录保存页面导出的清单后，调用 `project_kit(input="v1/job.json", spec="choice.json", output="library")`。也可以用 `selection` 直接提交完整的清单对象。`sha256` 对应原工程的 `job.json`，`spec_sha256` 对应清单。保留清单中的 `expected_files` 以核对同一版五份源文件。

保存会执行可信的手写 Lua 和所选回归用例。通过后，用返回的 `start_arguments` 加上新的 `output` 调用 `project_start`。若另存了模板文件，可用 `starter="kit"`、`spec` 和模板文件的 `sha256` 新建。工程后续修改沿用 `revision_arguments`，无需再次读取模板。

### 本地组件库与升级

`project_inspect(input="kits", scope="library", query="容量")` 只读检索已授权目录中的模板和组合。可省略 `query`。先看 `conflicts` 和 `problems`，核对所需文件的 `file_sha256`。选择模板后，可以使用其 `start_arguments` 创建新工程。`verification=metadata_only` 表示没有运行模板代码。

| 目的 | 调用与核对项 |
| --- | --- |
| 对照两个版本 | `project_inspect(scope="kit", input="kits/v1/kit.json", other="kits/v2/kit.json")`。用 `sha256`、`other_sha256` 核对两份文件，查看 `changes` 和 `metadata_changes`。 |
| 预览保留本地修改的升级 | `project_inspect(scope="upgrade", input="v1/job.json", before="kits/v1/kit.json", other="kits/v2/kit.json")`。可提供 `expected_files`、`sha256`、`before_sha256` 和 `other_sha256`。只有匹配工程来源的更高版本可以升级。 |
| 单独生成新版 | 核对 `local_changes` 和 `proposed_changes`。若 `ready=false`，先处理 `conflicts` 或 `validation_error`。否则将完整的 `start_arguments` 和新的 `output` 交给 `project_start`，重新制作并复盘。 |

## 调整客户端超时

「启动等多久」和「单次工具调用等多久」由客户端分别控制。第一次启动就超时，通常是在准备 Python 环境，先在客户端之外[准备好环境](runtime-environment.md#提前准备-python-环境)。长任务做到一半被打断，就把客户端的工具时限设得比插件的任务时限稍长一点，这样客户端能收到结果或诊断信息。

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
  "MILIASTRA_WONDERLAND_LUALS",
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
