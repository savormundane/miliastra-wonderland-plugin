# 技术领域与共享能力

| Skill | 工作对象 |
| --- | --- |
| [Miliastra Editor](../../skills/miliastra-editor/SKILL.md) | 工程对象、平台规则、界面和客户端 Lua |
| [Miliastra Graph Code](../../skills/miliastra-graph-code/SKILL.md) | 客户端／服务端节点图、复合节点、端口和编译 |
| [Miliastra GIL](../../skills/miliastra-gil/SKILL.md) | 容器、修改计划、挂载、保护字段和写后读回校验 |
| [Miliastra Assets](../../skills/miliastra-assets/SKILL.md) | 图像、图元、转换、预算和预览 |

在对话中调用 `capabilities`，从 `task_labels` 找到要做的事，再从同名的 `tasks` 项选工具。终端用 `plan --kind scene` 等命令查看该任务可用的 CLI、MCP 工具和操作顺序。两种入口读取[同一份任务索引](../../scripts/capability_index.py)。查资料、定位对象、检查脚本到拿到答案即可结束。批量素材、Lua 装配等终端操作见[任务参考](../README.md)。

`plan --kind diagnosis --target-domain editor|graph|client|gil|assets` 可给出已知诊断对象的工具入口。位置未明时先运行共享的 [diagnose](project-diagnosis.md)，随后按结果选择领域。读取 `diagnosis.entrypoint`、`diagnosis.target_domain` 时注意旧计划 schema 2 的顶层 `primary` 在对象未定时仍保留历史值。旧工作流所有者见源码的 `LEGACY_OWNERS`。

已有独立文件就从对应工具继续。只有多个制作阶段要共用本轮产物和最终关卡时，才编排到同一份 [produce 配置](produce.md)。项目玩法、协议编号、数据和文案留在所属工程。 [各领域交付给下一步的文件](capability-contract.md)
