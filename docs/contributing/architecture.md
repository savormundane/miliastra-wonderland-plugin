# 工程架构

任务路由由 `qianxing.py plan --kind TASK` 和 MCP `capabilities` 共用，CLI 与 MCP 调用同一套领域实现。四个 Skill 的发现信息由任务索引生成。 [任务索引](../../scripts/capability_index.py) · [CLI](../../scripts/qianxing.py) · [MCP](../../scripts/miliastra/mcp)

## 设计边界

- 项目拥有玩法、变量、信号和资源配置。跨阶段需要消费同一份 GIL 或具名绑定时，由 [组合制作](../../references/workflows/produce.md) 调度。领域模块可单独调用。
- 平台事实用对应版本的官方正文核实。原生写入以已知对象和校准样本为依据。 [来源判断](../../references/platform/knowledge-reliability.md)
- 对同一产物分别登记编译、模型、编辑器与实机证据。 [验证等级](../../references/workflows/validation.md)

## 随插件运行的上游能力

Ayaya 提供固定版本的节点编译与样本。Beyond 执行本地脚本和控件回放，Canvas 输出软件图像。luaparse 用于 AST 检查。插件负责校准规则、选择和绑定工程输入，以及审核写入与交付。 [编译边界](../../scripts/ayaya_bridge.py) · [预览入口](../../scripts/beyond_backend.py) · [许可与修订](../../THIRD_PARTY_NOTICES.md)

[本地开发](development.md) · [更新上游与发行](maintenance.md)
