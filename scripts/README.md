# 源码索引

MCP 工具和 CLI 共用这里的同一套实现。先读[工作原理](../docs/how-it-works.md)了解组件分工，再从[任务索引](capability_index.py)按任务找到 CLI 命令、MCP 工具和负责的模块。

```text
python scripts/qianxing.py --help
python scripts/qianxing.py plan --kind game
python scripts/qianxing.py mcp schema
python scripts/qianxing.py mcp schema native_plan
```

[本地开发与检查](../docs/contributing/development.md) · [本地 MCP 服务](../docs/mcp.md)

## 入口与路由

| 文件 | 负责 |
| --- | --- |
| [`qianxing.py`](qianxing.py) | 统一 CLI：任务路由、节点查询、输入清点和图编译。`mcp serve` 和 `mcp call` 也从这里进入。 |
| [`mcp_launcher.cjs`](mcp_launcher.cjs) | 客户端用 Node 启动 MCP，选 Python、用 uv 准备锁定环境，提供 `--check`、`--setup`、`--play` 和 `--review`。 |
| [`miliastra/mcp/`](miliastra/mcp) | MCP 服务、工具分发和工程与输出目录的绑定。[`mcp_worker.py`](mcp_worker.py) 在隔离进程里执行固定操作，stdout 不作 MCP 传输。 |
| [`capability_index.py`](capability_index.py) | 任务归属，以及 CLI、MCP 入口和四个 Skill 发现信息的唯一来源。 |
| [`capabilities.py`](capabilities.py) | `capabilities` 工具背后的执行前提和能力证据。 |

## 领域实现

| 领域 | 主要模块 |
| --- | --- |
| GIL 和 GIA 的读取、审计与修改 | [`miliastra/native/`](miliastra/native)：校准过的原生模型、修改计划与另存（`changes.py`）、交叉引用和上限审计（`lint.py`）。只读清点见 [`level_inventory.py`](level_inventory.py)，按结构化输入生成见 [`level_authoring.py`](level_authoring.py)。 |
| 节点图 | [`node_build.py`](node_build.py) 隔离编译，[`graph_validation.py`](graph_validation.py) 接 Ayaya 的严格解析和校验，[`ayaya_bridge.py`](ayaya_bridge.py) 是随包 Ayaya 的离线入口，[`gia_backend_adapter.py`](gia_backend_adapter.py) 负责 schema 2 的 GIA 导出。端口合同在 [`node_contracts.py`](node_contracts.py) 和 `node-contracts.json`。 |
| 客户端 Lua | [`miliastra/client/`](miliastra/client)：装配、静态检查、API 目录和信号绑定。[`client_ast.cjs`](client_ast.cjs) 用 luaparse 取语法树，[`client_simulator.py`](client_simulator.py) 在 Lua 5.3 里运行明确的客户端 API 子集。 |
| 界面素材 | [`miliastra/assets/`](miliastra/assets)：图片转图元、整图预算拟合（`fit*.py`）、彩色文本行和素材检查。 |
| 制作与存档 | [`miliastra/production/`](miliastra/production/__init__.py) 执行 schema 2 制作并做最终审计，按准备、客户端与素材、场景、原生改动、逻辑、检查和交付分成几个模块，[`production_core.py`](production_core.py) 组合各阶段并按 schema 分发。存档槽位和成就在 [`miliastra/storage.py`](miliastra/storage.py)，信号协议在 [`protocol_codegen.py`](protocol_codegen.py)。 |
| 资料与资源查询 | [`knowledge.py`](knowledge.py) 按来源查询资料，[`platform_profiles.py`](platform_profiles.py) 按版本选择文档，[`resource_catalogue.py`](resource_catalogue.py) 管资源元数据。来源清单在 `platform-sources.json` 和 `knowledge-sources.json`。 |
| 工程索引与诊断 | [`project_index.py`](project_index.py)、[`project_diagnosis.py`](project_diagnosis.py) 和 [`log_diagnostics.py`](log_diagnostics.py)，都只读。 |
| 静态布景 | [`scene_authoring.py`](scene_authoring.py) 选模型并导出静态布景，[`scene_preview.py`](scene_preview.py) 画俯视图和侧视图。 |
| 模拟与预览 | [`joint_simulator.py`](joint_simulator.py) 联合模拟 Lua 客户端和节点图，[`experiments.py`](experiments.py) 跑带种子的对照实验。[`beyond_backend.py`](beyond_backend.py) 和 [`beyond_worker.mjs`](beyond_worker.mjs) 驱动 Beyond 预览，[`preview_player.py`](preview_player.py) 打开本地试玩窗口。 |
| 试玩记录 | [`playtest_session.mjs`](playtest_session.mjs) 记录和重放时间步，[`playtest_session.py`](playtest_session.py) 校验版本、汇总差异并生成[离线复盘页](playtest_review.html)。 |
| [玩法组件](../references/workflows/gameplay-components.md) | [`components.py`](miliastra/client/components.py) 校验基础行为与组合，解析成员参数和绑定，装配 Lua 或提取可移植定义。[`component_review.py`](miliastra/client/component_review.py) 核对成品映射和各成员的控件变化。 |
| [Starter Kit](../references/workflows/gameplay-components.md#starter-kit) | [`starter_catalog.py`](miliastra/client/starter_catalog.py) 保存模板内容。[`starter_kits.py`](miliastra/client/starter_kits.py) 选择组合并展开普通组件工程。[`regressions.py`](miliastra/client/regressions.py) 按当前实例解析回归用例中的控件角色。 |
| [模板创作](../references/workflows/gameplay-components.md#从现有工程提取模板) | [`kit_creator.html`](miliastra/client/kit_creator.html) 离线选择组合、参数、绑定和用例。[`kit_authoring.py`](miliastra/client/kit_authoring.py) 校验源工程、提取定义、从新目录试制并另存模板。 |
| [行为接口与规则观察](../references/workflows/gameplay-components.md#声明入口依赖与行为接口) | [`interfaces.py`](miliastra/client/interfaces.py) 校验动作、接线和来源，生成可选的 Lua 报告函数。[`observations.py`](miliastra/client/observations.py) 解析判定、状态和原因。 |
| [本地组件库](../references/workflows/gameplay-components.md#浏览本地库与升级) | [`library.py`](miliastra/client/library.py) 负责本地发现、比较和升级预检。[`library.html`](miliastra/client/library.html) 只显示导出的元数据。 |
| 便携交付 | [`portable_delivery.py`](portable_delivery.py) 封闭输入并隔离重建，[`portable_trust.py`](portable_trust.py) 只做数据校验，[`delivery_verify.py`](delivery_verify.py) 负责来源与产物核对。 |
| 验证证据 | [`evidence_report.py`](evidence_report.py) 统一证据格式，人工记录不会抬高其他层级。用例覆盖登记在 [`validation_evidence.py`](validation_evidence.py) 和 `validation-contract.json`。 |

`runtime_*.lua` 是随产物装配进关卡的 Lua 运行时模块，包括界面、存档、会话、多人和算法。

[`asset_core.py`](asset_core.py)、[`asset_pipeline.py`](asset_pipeline.py) 和 [`client_check.py`](client_check.py) 是旧入口，只为兼容已有调用而保留，新代码直接导入 `miliastra/` 下的模块。

## 安装、发行与仓库检查

| 文件 | 负责 |
| --- | --- |
| [`install_plugin.py`](install_plugin.py)、[`configure_runtime.py`](configure_runtime.py) | PowerShell 安装器背后的安装、登记和运行环境配置。只在显式调用时修改客户端登记。 |
| [`check-install.ps1`](check-install.ps1)、[`install_smoke.py`](install_smoke.py) | 安装自检和只读运行探测。 |
| [`dsh-paths.mjs`](dsh-paths.mjs)、[`dsh-runtime-check.mjs`](dsh-runtime-check.mjs) | DeepSeek Harness 的 Cordis 插件：提供 Skill 和启动器路径，以及 `/miliastra-check`。 |
| [`marketplace_release.py`](marketplace_release.py) | 生成市场条目、DSH Bundle 和 Skill 发现文件。 |
| [`prepare_release.py`](prepare_release.py)、[`package_release.py`](package_release.py) | 同步版本号，从干净提交打包。不推送也不发布。 |
| [`prepare_beyond_revision.py`](prepare_beyond_revision.py) | 准备 Beyond 本地修订的待审清单。 |
| [`check_repository.py`](check_repository.py)、[`check_public_scope.py`](check_public_scope.py) | 仓库结构、链接和版本号检查，以及公开范围检查。 |

测试文件以 `test_` 开头。按改动该跑哪些，见[按改动选检查](../docs/contributing/development.md#按改动选检查)。
