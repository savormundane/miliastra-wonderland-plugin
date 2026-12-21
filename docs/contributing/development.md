# 本地开发与检查

从[工作原理](../how-it-works.md)和[源码索引](../../scripts/README.md)找到负责模块。以 `origin/main` 为基线，按改动范围运行检查，提交并按分支保护规则推送，查看对应提交的 Actions 结果。 [GitHub Actions](https://github.com/savormundane/miliastra-wonderland-plugin/actions)

普通开发在 CHANGELOG 的 `Unreleased` 记录面向创作者的行为变更。版本同步、标签与分发包归[定版流程](maintenance.md#定版与发行)。临时产物放到源码外，核对验证结果后清理可重建的副本及已合并分支。 [变更记录](../../CHANGELOG.md)

## 配置开发环境

从仓库根运行以下命令。只修改文档时，可直接用支持的系统 Python 运行仓库检查。

```powershell
python -B scripts/check_repository.py
```

需要运行工具时，用支持的 Windows x64、Python 和 Node.js 环境。已有插件专用 Python 可直接复用，或在仓库根创建锁定的专用环境。 [运行要求](../installation.md#运行要求) · [复用已安装的环境](../runtime-environment.md)

```powershell
uv sync --locked --no-build
$miliastraPython = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $miliastraPython -B scripts/qianxing.py doctor
```

检出路径过深时，可用 `git -c core.longpaths=true clone` 并选择较短的目标目录。修改 Python 源码时，可用 Ruff 0.15.0 对本次涉及的文件执行 `ruff format --check`。

## 按改动选检查

| 改了什么 | 在仓库根运行 |
| --- | --- |
| 文档、安装链接、清单 | `python -B scripts/check_repository.py` |
| Python 脚本 | `python -m compileall -q scripts` |
| GIL 容器和 Lua 替换 | `node scripts/test_gil.mjs` |
| MCP、原生修改计划和便携重建 | `& $miliastraPython -B scripts/test_mcp_native_workflow.py -v` |
| 图编译、信号与结构体写回 | `& $miliastraPython -B -m unittest discover -s scripts -p test_release_behaviors.py -v` |
| Beyond 原生资源、预览和失败诊断 | `& $miliastraPython -B scripts/test_beyond_native.py -v` |
| 桌面输入记录、重放和 MCP 版本对照 | `& $miliastraPython -B scripts/test_playtest.py -v` |
| 玩法实例、参数覆盖与恢复、同局对照和接入计划 | `& $miliastraPython -B scripts/test_components.py -v` |
| 组合实例、跨工程提取、成员覆盖、控件绑定和复盘归因 | `& $miliastraPython -B scripts/test_compositions.py -v` |
| 模板选择、独立工程、手改重建、回归失败拦截与同局复盘 | `& $miliastraPython -B scripts/test_starter_kits.py -v` |
| 从已有工程选择内容、模板保存前试制和跨目录重建 | `& $miliastraPython -B scripts/test_kit_authoring.py -v` |
| 接口与接线、规则判定、参数预期、纯逻辑行为和中断现场 | `& $miliastraPython -B scripts/test_interfaces.py -v` |
| 本地组件库、版本比较、保留局部修改的升级和冲突拦截 | `& $miliastraPython -B scripts/test_library.py -v` |
| 中文 API 检索、资料与节点查询 | `& $miliastraPython -B scripts/test_chinese_lookup.py -v` |
| 物件变换与字段保护 | `& $miliastraPython -B scripts/test_native_entity_transform.py -v` |
| 发行工件选择与 npm 发布 | `python -B -m unittest discover -s .github -bv`（离线测试，不上传） |
| 安装器、客户端声明和打包 | `& $miliastraPython -B scripts/test_agent_protocols.py -v`、`& $miliastraPython -B scripts/test_distribution.py -v`、`python -B scripts/test_release.py -v` |

`$miliastraPython` 为有锁定依赖的解释器绝对路径。完整公开 Python 用例可使用 `& $miliastraPython -B -m unittest discover -s scripts -v`。Beyond 测试可通过 `MILIASTRA_TEST_BEYOND_ARCHIVE` 指向已锁定的本地 Canvas ZIP。运行分发测试前按打包条件准备资产。测试输入用公开样例或由测试生成。 [Canvas 锁](../../vendor/beyond/native-canvas.json) · [公开验证清单](../../scripts/validation-contract.json) · [验证层级](../../references/workflows/validation.md)

MCP 流程测试覆盖[公开样例](../../samples/creator-demos/gil/README.md)的模板变量修改和过期输入。改客户端接入方式时，除了上表的测试，还要从打好的成品核对安装入口和客户端实际发现的工具。

## 文档维护

扩展玩法制作时，参看[玩法组件与 Starter Kit 的设计边界](gameplay-components.md)。已实现的录制、版本绑定与观察范围见[试玩记录与复盘](../../references/workflows/playtest-recording.md)。

| 信息 | 维护位置 |
| --- | --- |
| 安装入口、更新与排障 | [安装指南](../installation.md)。版本和依赖要求集中在[安装指南的运行要求](../installation.md#运行要求)，解释器和目录绑定集中在 [运行环境](../runtime-environment.md)。 |
| 调用参数和结果 | [MCP 工具](../mcp.md) 和各领域参考，核对工具定义、CLI 帮助和回归。样例展示完成任务的方法。 |
| 平台原文、版本、许可与样本依据 | 随包索引以原文校验值、版本和对应链接绑定依据，按平台资料维护流程更新。 [平台资料维护](platform-maintenance.md) |
| 组件分工、设计边界和 MCP 工具一览 | [工作原理](../how-it-works.md)。新增或改名 MCP 工具时同步这里的工具表。 |
| 开发协作和历史决策 | [参与贡献](../../CONTRIBUTING.md)、本页的退出计划及 [CHANGELOG](../../CHANGELOG.md)。 |
| 更新上游与发布 | [维护与发行](maintenance.md)。各次发布与本机安装的结果随对应候选和版本留证。 |

在用页面迁移时，先查 Markdown 链接和代码中的路径或锚点引用，再更新调用方。长期入口可保留指向新位置的短说明。来源正文、旧发布和回归记录用于追溯对应版本。参数名、版本和证据状态引用工具实际值。正文使用 SHA-256 校验值、读回校验、客户端、编辑器、游戏环境等具体名称。

## 旧配置的退出版本

| 从 V1.2.0 起列为弃用的入口 | 计划移除 | 现有配置如何处理 |
| --- | --- | --- |
| `produce` 顶层 schema 1 任务 | 已移除，见 CHANGELOG | 按 schema 2 改写任务并核对 GIL 映射和交付校验值。 [制作指南](../../references/workflows/produce.md) |
| `assets fit` 的 schema 1 配置和续跑 | 已移除，见 CHANGELOG | 使用 schema 2 参数，可通过 `--initial` 导入旧检查点中的图元。 [拟合指南](../../references/assets/asset-fit.md) |

两种旧入口已停用，执行时报错并说明如何改写。schema 2 的制作流程仍在内部复用资源、图编译和 Lua 写回阶段。
