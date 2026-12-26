# 文档目录

[插件首页](../README.md) · [创作者教程](../samples/creator-demos/README.md) · [技术参考](../references/README.md) · [新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/)

仓库文档默认读者熟悉命令行、JSON 和基本的编程概念。第一次接触 AI 插件，先看新手网站。

## 安装和使用

| 想做什么 | 入口 |
| --- | --- |
| 看运行要求，安装、升级、回退、卸载，或做安装自检 | [安装指南](installation.md) |
| 装不上、连不上工具，或日志里有 `[代码]` 形式的报错 | [常见问题与报错](troubleshooting.md) |
| 绑定工程和输出目录，指定 Python，或只用命令行 | [运行环境](runtime-environment.md) |
| 手动连接 MCP，查调用约定、文件路径、校验值和超时 | [本地 MCP 服务](mcp.md) |
| 跟着例子查节点、做小游戏、改关卡、排查 Lua、做图片素材 | [创作者教程](../samples/creator-demos/README.md) |

## 拿到产物以后

工具只把结果另存到输出目录，导入编辑器和进游戏核对要自己做。

| 产物 | 怎么接进编辑器 |
| --- | --- |
| 另存的 GIL | 导入后按修改摘要核对对象和引用。 [关卡复核](../references/gil/native-changes.md#人工再导出核对) |
| 独立 GIA（节点图） | 导入后挂到目标对象。 [图制作与写回](../references/graph-code/node-graph-workflow.md) |
| 挂载 Lua 和图元素材 | 按交付说明挂载脚本，核对控件、坐标和控件数，再对照预览检查效果。 [Lua 装配](../references/editor/lua/client-assembly.md) · [图片转图元](../references/assets/image-to-primitives.md) |

各项结果验证到了哪一层，见[验证等级](../references/workflows/validation.md)。

## 原理、开发与维护

| 想了解什么 | 入口 |
| --- | --- |
| 组件分工、设计边界、改 GIL 的四步、MCP 工具、上游组件 | [工作原理](how-it-works.md) · [创作验收](contributing/creator-journeys.md) |
| 源码目录和各模块负责什么 | [源码索引](../scripts/README.md) |
| 开发环境、按改动选检查、文档维护规则、旧配置退出计划 | [本地开发](contributing/development.md) |
| 扩展玩法组件和试玩复盘 | [玩法组件的设计边界](contributing/gameplay-components.md) |
| 更新平台资料、Lua API 合同和用例 | [平台资料维护](contributing/platform-maintenance.md) |
| 更新上游、核对分发内容、定版发行 | [维护与发行](contributing/maintenance.md) |
| 提交 Issue、样例或代码 | [参与贡献](../.github/CONTRIBUTING.md) |

当前实现以源码和配置为准。正式版本的记录见 [CHANGELOG](../CHANGELOG.md)，原文、版本和第三方资料的归属见[技术参考](../references/README.md)和[第三方声明](../THIRD_PARTY_NOTICES.md)。
