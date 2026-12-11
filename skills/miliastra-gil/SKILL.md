---
name: miliastra-gil
description: 查原神千星奇域（UGC）关卡 GIL 或资源 GIA 的对象、变量和引用，比较两个文件，审阅并另存关卡修改，把节点图、布景、客户端界面或 Lua 接入已有工程。
---

# Miliastra GIL

| 创作者要做什么 | 怎样完成 |
| --- | --- |
| “这个变量在哪，改了会影响谁？” | 用 `project_inspect` 查名称，再用对象键读取所属模板、继承实例和已识别引用。已识别的整数、布尔、浮点和字符串默认值可直接从 `target.default_value` 读取。遇到同名对象时列出候选。 |
| “我的关卡用了哪些存档槽或信号？” | 用同一索引查看 `storage_template`、`storage_slot` 和 `signal` 对象，追查它们与结构体或节点定义的引用。生成读写逻辑和两端信号时，沿用项目已有字段、方向和类型。 [存储制作](../../references/workflows/storage-authoring.md) · [信号协议](../../references/workflows/protocol-v2.md) |
| “这份文件能读吗？两版改了哪里？” | `native_inspect` 看 GIL 或 GIA 的容器和字段，`native_audit` 检查已识别的类型与引用，并列出图变量、信号和复合节点的可疑引用及编辑器上限余量。用 `native_diff` 比较两份同格式的文件；有明确的允许修改字段时，一并核对范围外字节。 |
| “把这个值改好，给我一个副本。” | 用 `native_plan` 预演，说明对象、原值、预期值和受影响的引用。等用户确认后，用返回的 `result.apply_arguments` 加新的 `output` 调用 `native_apply`。报告中的 `operations` 和 `readback` 可直接用于交付。 [公开样例](../../samples/creator-demos/gil/README.md) |
| “把这张图或这套布景放进我的关卡。” | [Graph Code](../miliastra-graph-code/SKILL.md) 提供编译后的 GIA 与图标识，按实际目标替换或追加图，需要时挂到模板或实例。布景用同版本、同模式的原生样本建立目录，按已生成的布景 GIA 和基底的实例原型审阅放置计划。 [图挂载](../../references/gil/native-maintenance.md) · [原生布景](../../references/editor/native-scene.md) |
| “把界面和素材挂上，在现有关卡里用。” | [Editor](../miliastra-editor/SKILL.md) 提供待挂载的 Lua 或界面要求，[Assets](../miliastra-assets/SKILL.md) 提供素材数据或针对这个 GIL 拟合的 Lua。核对实际容器、模板和映射名，按需用 `append_client_ui` 追加界面或 `bind_client_lua` 挂脚本，给出另存文件里的实际挂载位置。 [界面与挂载](../../references/gil/native-authoring.md#追加客户端界面模块) |

修改已发布关卡的玩家存档前，用 `docs_search` 查目标版本的「局内存档」，将旧模板和结构体与目标逐项比较。若改动可能让老玩家读档重置，先向创作者说明受影响的字段，再决定是否写入。只读任务在找到对象或给出比较结果时结束。写入现有关卡须使用样本已校准的 GIL；把只读定位返回的原文件校验值带入计划，保留未知字段和保护范围。样本或目标不明确时，请创作者指定文件或对象。 [审阅并另存](../../references/gil/native-changes.md#审阅并另存已有工程) · [容器诊断](../../references/gil/gil-format-diagnostics.md)

已有来源文件的单次挂载可直接审阅并另存。编译、挂载和模拟需在同一次制作中共用最终 GIL 时，使用 [produce](../../references/workflows/produce.md)。

创作者说「把刚才试玩的玩法放进这个关卡」时，沿用制作结果里的 `integration_report`，从目标 GIL 定位要接入的客户端容器，再用 `native_plan` 的 `patch.prototype` 准备计划。确认后，从另存结果的 `play_arguments` 回放原来的操作，同时核对目标原有界面。

复核已交付的文件时，用 `verify` 读取清单。拿到便携交付后先静态核对包内来源，需要重建时再审阅源码并确认本次允许执行的输入集。 [校验与重建](../../references/workflows/portable-delivery.md#验证与边界)

交付文件时写明变更、保存位置、使用方法和实际核对结果。编辑器导入及游戏运行按本次证据分别记录。 [交付反馈](../../references/workflows/validation.md#交付反馈)
