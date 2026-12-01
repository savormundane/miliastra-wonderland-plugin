# 跨领域任务交接

按[四个 Skill 的职责](skill-map.md)选择负责的领域。跨领域任务传递实际对象、版本和输入校验值，继续使用同一份工程定义。

| 边界 | 交接内容 |
| --- | --- |
| 原生工程 → Graph Code / Client Lua | 对象键、目标平台版本和模式、变量及信号约定 |
| Graph Code → GIL | 从编译结果取实际 GIA、图 ID 和作用域，在目标 GIL 定位挂载对象，按允许改动的字段审阅计划 |
| Client Lua → GIL | 用检查过的 Lua、已选控件和脚本映射准备计划。装配过的脚本保留源码映射，方便从报错行找回原文件 |
| Assets → Client Lua / GIL | 使用与素材预览相同的 `mounted.lua`。涉及既有关卡时沿用实际模板、控件和拟合目录的 `catalog.json` |
| 已审阅的计划 → 关卡副本 | 确认后沿用 `native_plan` 返回的 `result.apply_arguments`，指定新的输出目录。`native_apply` 返回实际操作及副本读回结果 |
| 任一领域 → 诊断／交付 | 实际输入、产物校验值、检查结果与覆盖范围 |

依[平台接口与工程合同](implementation-policy.md)核对已有定义及新增内容。需要将阶段串到同一份关卡时，使用[组合制作](produce.md)。
