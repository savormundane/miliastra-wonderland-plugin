---
name: miliastra-editor
description: 从一句玩法需求开始做原神千星奇域（UGC）原型，试玩、修改规则或接入已有工程。查奇匠学院资料与客户端 API，定位关卡对象和引用，设计场景及界面，编写或修复 Lua，处理控件事件与动画。
---

# Miliastra Editor

从创作者手里的问题、文件或试玩现象出发。先给出能定位问题的结果，有文件要交付时再进入制作。下列命令行入口均为 `qianxing.py` 的子命令。

| 任务 | 入口 |
| --- | --- |
| 「做出来给我玩。」「把刚才的规则改一下。」 | 从玩家的操作、反馈和结算条件编写玩法。客户端界面用 `project_start` 传入本轮写的 Lua、控件定义及回放，再用 `produce` 运行生成的关卡。支持本地终端的会话可打开鼠标试玩。继续修改时沿用工程源，另存后用同一组操作比较两版。涉及多人共享状态、场景实体或服务端计时时，按实际需要接入节点图及协议。[从空工程开始与接续修改](../../references/workflows/staged-production.md#从一句话到可试玩的客户端原型) |
| 找出生点、变量、模板或引用 | `project_inspect` 传 `query`。同名候选先列出，再按所选对象键追引用。 |
| 查奇匠学院资料、平台规则或资源 | 用 `docs_search` 查规则要点。仅有索引时打开官方链接，打不开就说明未查到规则依据。模型和模板用 `resources_lookup`。 [资料范围](../../references/platform/platform-profiles.md#资料查询和版本选择) · [资源目录](../../references/platform/resource-catalogue.md) |
| 「我的按钮脚本为什么报错？」 | 对手里的 Lua 或 GIL 调 `client_check`，检查参数、写法时设 `check_api=true`。先给出出错行、原因和修改后的代码，用相同选项复检。若参数错误带有正式符号，可直接用 `api_lookup` 核对签名。 [修复示例](../../samples/creator-demos/lua/README.md) |
| 「合并后报错，原来是哪一段？」 | CLI `client assemble` 生成脚本和 `source-map.json`。对合并的脚本或最终 GIL 调 `client_check` 时传 `source_map`，报告会返回原片段名和行号。已有 GIL 可按 `mapping` 选择要查的脚本。 [装配方法](../../references/editor/lua/client-assembly.md) |
| 布设或核对场景、原生界面 | `project_inspect` 查实体和挂载。用 `scene_catalogue` 从样本提取布景模板，`scene_preview` 看草案，审阅后用 `scene_build` 另存静态场景 GIA。 [原生场景](../../references/editor/native-scene.md) · [UI 矩形布局](../../references/editor/native-ui-layout.md) |
| 「点击后界面有没有变化？」 | 用界面预览配置调用 `simulate`，设 `preview=true`。给出点击前提、实际画面、断言和脚本异常。预览图对应软件端的状态。 [按钮点击样例](../../samples/beyond-button/README.md) |
| 「修完后能启动吗？」 | 直接用同一个 Lua 或 GIL 调 `simulate`，给新的报告目录。有 `startup_arguments` 时沿用其中的文件、校验值和映射即可。返回启动日志或首条回调错误。 [客户端离线模型](../../references/workflows/client-simulation.md) |
| 「这个图标要在界面里动起来」 | 在 [Miliastra Assets](../miliastra-assets/SKILL.md) 选定素材、动画和同屏预算，在工程内沿用生成的 Lua、挂载位置和控件映射，再预览同一个界面。 |
| 「试玩时没反应，帮我看看日志」 | `logs_diagnose` 读取编辑器导出记录或工程 JSONL。先定位原始打印和事件。JSONL 有构建标识时，再沿对应 Lua、GIL 和源码映射查到实际脚本。 [日志诊断](../../references/workflows/log-diagnostics.md) |
| 「改了计时或策略，结果改善了吗？」 | 有联合场景配置时用 `simulate` 核对预期行为。有种子、策略及可比较的观测指标时，用 `experiment_run` 生成两次观察报告，再用 `experiment_compare` 给出配对差异。 [联合模拟](../../references/workflows/joint-simulation.md) · [观察实验](../../references/workflows/algorithms-experiments.md) |

## 原生工程

[工程索引](../../references/editor/project-index.md)说明对象键和引用。涉及机关、资源、技能或计时器时按实际对象和原文件核对允许的操作。写入后可重新读取 GIL，核对已校准的变换和布局。容器修改、计划和另存由 [Miliastra GIL](../miliastra-gil/SKILL.md) 处理，节点编写由 [Miliastra Graph Code](../miliastra-graph-code/SKILL.md) 处理。多个阶段共用同一交付时，按实际依赖选择 [produce 配置](../../references/workflows/produce.md)。 [原生玩法制作](../../references/editor/native-gameplay.md)

接续修改时把实际工程对象、原文件的 SHA-256 校验值和目标平台版本沿用到图编译、挂载和预览。只有对象不唯一或缺少目标版本依据时请用户补选。交付时优先给出最终文件与预览入口。

## Client Lua

设计需要处理传送、断线重连或多人信号的界面时，先用 `docs_search` 查目标版本的「客户端控件和客户端脚本」。按容器重建和信号方向设计状态恢复，再用节点图或 Lua 实现。只问 Lua 用法时，用 `api_lookup` 查正式符号；已知目标版本时传 `version`，优先用 `official_rule` 解释该成员已核对的行为。中文整句未命中，可按「按钮点击」「隐藏控件」等动作重查。报告中的 `unresolved` 表示类型或挂载尚待确认，`derived` 类型只作检索线索。检查工程声明的变量、模板和协议引用时再提供绑定正文的 `contract`。 [Lua 运行规则](../../references/editor/lua/runtime-rules.md) · [中文查询](../../references/platform/knowledge-reliability.md#中文查询)

交付文件时写明变更、保存位置、用法和本次检查。 [交付反馈](../../references/workflows/validation.md#交付反馈)
