---
name: miliastra-graph-code
description: 查原神千星奇域（UGC）节点图的节点签名、端口和事件，编写、检查与编译客户端或服务端 Graph Code 和复合节点。
---

# Miliastra Graph Code

按玩法需要选择节点。例如创作者要在指定位置刷出一个对象并立刻操作它时，先查「创建元件」的实体输出；要按已布设对象的 GUID 创建时，查「创建实体」。用工程中实际的元件或对象确认身份。创作者只需要选择会影响玩法的方案。 [节点签名与官方依据](../../references/graph-code/node-graph-workflow.md)

| 任务 | 入口 |
| --- | --- |
| 查节点、作用域和端口 | `nodes_lookup`，例如按服务端作用域查「创建实体」或「启动定时器」。 |
| 查出图中哪一行、哪个端口有问题 | `graph_check` 直接读取节点图或复合节点定义。涉及工程信号、结构体、复合节点库时，`job` 传已有图构建配置或制作任务，`bindings` 可提供具名绑定。 |
| 把这张图编成 GIA | `graph_build` 的 `spec` 可直接使用同一个节点图 .py。多图或引用工程资源时用构建配置。根据 `graph_artifacts` 告诉用户每个文件里有哪些图、节点数和保存位置。 [构建参数](../../references/graph-code/node-graph-workflow.md) |
| 查试玩中的节点图打印 | 用 `logs_diagnose` 读取编辑器调试日志，按图 ID 和已知输入定位。 [导出日志读取](../../references/workflows/log-diagnostics.md#读取编辑器调试日志) |

可以直接问「服务端的创建实体节点有哪些输入」。整句匹配不到时，工具会识别其中已有的中文节点名或别名，返回命中名称。仍无结果时改查短词，再核对作用域。有 `port_evidence` 时按其中的官方版本、章节和值端口编写。确定实体销毁事件的监听位置、定时器的时间序列时一起核对官方用法。其余节点的签名用于编译；涉及游戏行为时用 `docs_search` 查目标版本。 [中文查询](../../references/platform/knowledge-reliability.md#中文查询)

编写时按实际类型、端口和事件连接，检查图变量、结构体与复合引脚。 [编写规则](../../references/graph-code/graph-authoring.md) · [语法与完整文件示例](../../references/graph-code/graph-code-syntax.md#完整文件示例) · [编译错误](../../references/graph-code/validation-fixes.md)

例如「做一张实体创建时把计数设为 2 的服务端图，编译给我」。查所需事件、加法和变量节点的正式端口，写好 .py，交给 `graph_build` 完成严格检查、导出与回读；编辑中定位错误可单独用 `graph_check`。复合节点定义可以单独检查，交付时随调用图编译。使用可信的工程源码，信号与结构体由顶层常量声明。

独立交付图或只检查源码时走上表。需要引用本轮新建对象并与 Lua、GIL 一起交付时，按 [produce 的具名绑定](../../references/workflows/produce.md#按名称连接制作阶段) 协作。文件挂载交给 [Miliastra GIL](../miliastra-gil/SKILL.md)，客户端控件和脚本交给 [Miliastra Editor](../miliastra-editor/SKILL.md#client-lua)。

修改已有图时，从目标工程核对图 ID、作用域和引用。编译后把 GIA 路径交给 `native_plan`，沿用原 GIL 的 SHA-256 校验值，审阅后另存，再重新读取并校验结果。 [修改计划](../../references/gil/native-changes.md#审阅并另存已有工程)

把已试玩的界面玩法接入多人关卡时，先找出由服务端决定的事件、共享状态和结算。用目标工程实际声明的信号连接界面和节点图；按同一次玩家操作分别核对界面反馈、图执行及共享结果。 [玩法分工与验证](../../references/workflows/staged-production.md#分工与实现)

交付文件时写明变更、保存位置、用法和本次检查。分别记录编译、写入后的读取校验、模型测试、编辑器导入与游戏内运行。 [验证与交付](../../references/workflows/validation.md#交付反馈)
