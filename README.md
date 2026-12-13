# <img src="assets/icon.svg" width="38" height="38" align="absmiddle" alt=""> 千星奇域开发插件

Miliastra Wonderland 是面向原神「千星奇域」创作者的非官方 AI 开发插件，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）中使用。用中文和 AI 对话，就能查节点和 Lua API、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材，再把做好的文件导入千星奇域编辑器。

[安装](#安装) · [快速开始](#快速开始) · [常见问题](#常见问题) · [更多文档](#更多文档) · [网站](https://savormundane.github.io/miliastra-wonderland-plugin/)

## 可以做什么

| Skill | 适用任务 |
| --- | --- |
| [Miliastra Editor](skills/miliastra-editor/SKILL.md) | 查平台规则和 Lua API，定位关卡对象、制作布景、找出[界面脚本](references/editor/lua/runtime-rules.md#调试和交付)的报错行。 |
| [Miliastra Graph Code](skills/miliastra-graph-code/SKILL.md) | 查询节点端口，检查节点图或复合节点，直接把图源码编译成 GIA。 |
| [Miliastra GIL](skills/miliastra-gil/SKILL.md) | 查看关卡对象的原值和引用，审阅修改后另存副本，核对写入结果。 |
| [Miliastra Assets](skills/miliastra-assets/SKILL.md) | 按控件预算把 PNG 做成界面图标或分层动画，预览效果，生成可挂载的 Lua。 |

[![同一枚翠鸟胸针的三种做法。左为 3350 个矩形逐像素还原，中为 240 个矩形拟合，右为 115 个文本框运行挂载脚本的素材预览。下排放大同一处羽翼。](samples/creator-demos/png/kingfisher-comparison.png)](samples/creator-demos/png/README.md#翠鸟胸针)

[从翠鸟原图做到翼缘动画](samples/creator-demos/png/README.md#翠鸟胸针) · [审阅并另存 GIL](samples/creator-demos/gil/README.md#审阅并另存) · [排查 Lua 报错](samples/creator-demos/lua/README.md)

## 安装

插件支持 **Agent Plugins、Claude、DSH** 三种协议。 [协议与客户端](docs/installation.md#安装协议与客户端)

| 客户端 | 市场安装 |
| --- | --- |
| ChatGPT/Codex/Claude | 在「插件 → 添加市场」输入 `savormundane/miliastra-wonderland-plugin` |
| DeepSeek Harness | 在「插件 → 添加插件」输入 `dsh-miliastra-wonderland` |
| Agent Plugins | 在支持 GitHub 市场的客户端添加 `savormundane/miliastra-wonderland-plugin` |

**其他安装方式**。[本地安装](docs/installation.md#本地安装) · [CLI 安装](docs/installation.md#cli-安装)

完整本地工具需要 Windows x64。 [运行要求](docs/installation.md#运行要求) · [安装自检](docs/installation.md#安装自检)

**当前版本 `1.4.5`**。 [发行与下载](https://github.com/savormundane/miliastra-wonderland-plugin/releases/tag/v1.4.5) · [版本记录](CHANGELOG.md)

## 快速开始

启用插件后，在能调用本地工具的会话里，从下面三种用法中选一种开始。

### 作为知识库使用

直接问节点、Lua API 或平台规则，不用准备工程文件。
节点端口、Lua API 和随包的规则要点可以离线查询。部分平台资料只收录了索引和官方链接，细节需要点开原文查看。

> 千星奇域的服务端「创建实体」节点怎么用？请列出输入和输出端口，注明适用版本和资料来源。

### 从零开始做原型

打开一个空文件夹作为工程，用一句话说清要做什么玩法、玩家怎么操作，就能做出第一版。

> 做一个两个人在同一屏幕轮流下的井字棋。三子连线获胜，下满可平局，结束后能再来一局。给我试玩，并保留可编辑的工程。

[用自己的玩法开始](references/workflows/staged-production.md#从一句话到可试玩的客户端原型) · [试玩井字棋、改先手、接入大厅](samples/creator-demos/board/README.md)

### 审计、理解和修改已有项目

打开已有工程，给出关卡文件或源码，告诉助手你想弄清楚什么、打算改什么。

> 先只读检查这份 GIL，说明入口机关和节点图、脚本的关系，再为把入口机关的等待值改为 12 准备修改计划，等我确认后另存并核对差异。

## 常见问题

**能用 AI 开发千星奇域关卡吗？要先会写代码吗？**

可以。插件让 AI 助手调用本机工具查节点、写 Lua、编译节点图、检查和另存关卡。用中文说清玩法或要改的地方就能开始，代码由助手来写。导入编辑器、在游戏里试玩和最后的取舍仍由你来做。 [井字棋教程](samples/creator-demos/board/README.md)

**支持哪些 AI 客户端？**

ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH），以及支持 Agent Plugins 的其他客户端。Claude 网页对话只能读 Skill 说明，要调用本地工具需在 Cowork 或 Claude Code 里使用。 [安装指南](docs/installation.md)

**DSH 怎么安装千星奇域插件？**

在 DeepSeek Harness 的「插件 → 添加插件」中输入 `dsh-miliastra-wonderland`，安装后点「立即启用」。DSH 0.3 需要插件 1.4.5 或更新版本。 [DSH 安装](docs/installation.md#deepseek-harness)

**能用 AI 写千星奇域节点图吗？**

能。助手可以查节点端口和事件，检查节点图或复合节点，再把 Graph Code 源码编译成可导入的 GIA。要挂到已有关卡上时，会先给出修改计划等你确认。 [图制作与写回](references/graph-code/node-graph-workflow.md)

**千星奇域 Lua 报错怎么查？**

把脚本或关卡交给助手，它会指出出错的行号和原因，检查 API 参数类型，改好后再检查一遍。 [排查 Lua 报错](samples/creator-demos/lua/README.md)

**会不会改坏我的关卡？**

改 GIL 前，助手先给出修改计划和预计差异，你确认后才另存为新文件，原文件保持不变。另存后会核对 SHA-256 和前后差异。导入编辑器前，仍建议自己再看一遍。 [审阅并另存 GIL](samples/creator-demos/gil/README.md)

**支持 Mac 吗？需要联网吗？**

完整的本地工具只支持 Windows x64。在 macOS 或 Linux 上只能读 Skill 里的资料。首次启动准备依赖时可能需要联网，之后查询随包资料可以离线进行。 [运行要求](docs/installation.md#运行要求)

**能接入其他 MCP 客户端吗？**

能。插件自带本地 stdio MCP 服务，支持本地 MCP 的客户端都可以手动接入。 [本地 MCP 服务](docs/mcp.md)

**是官方插件吗？收费吗？**

不是官方插件。插件本身开源（GPL-3.0），不收费。所用的 AI 客户端按各自的方式计费。

## 参与项目

- 分享做法、交流项目经验或提出新想法。[交流与建议](https://github.com/savormundane/miliastra-wonderland-plugin/discussions)
- 遇到报错、结果不符或资料有误，附上插件版本和能复现问题的步骤。[反馈问题](https://github.com/savormundane/miliastra-wonderland-plugin/issues/new/choose)
- 欢迎补充平台资料、制作公开样例、纠正文档或提交代码。[参与贡献](CONTRIBUTING.md)
- 发现安全问题，可以通过私密渠道报告。[安全问题报告](SECURITY.md)

## 更多文档

- **使用文档**。安装、排错、工程绑定、MCP 和终端工具。[文档目录](docs/README.md)
- **教程与样例**。跟做井字棋、关卡审阅、Lua 排错或图片转图元。[教程目录](samples/creator-demos/README.md)
- **技术参考**。平台资料来源、文件格式、工具流程和验证范围。[参考目录](references/README.md)

## 致谢

- Ayaya 为节点图工具链提供了基础，内置软件预览沿用了 Beyond 的 Lua 执行与控件绘制机制。[Ayaya](https://github.com/AyayaXiaowang/Ayaya_Miliastra_Editor) · [Beyond](https://github.com/1475505/miliastra-beyond-simulator)
- 感谢 Miliastra-knowledge 整理平台资料。[Miliastra-knowledge](https://github.com/1475505/Miliastra-knowledge)
- 感谢没空放肆分享 GEIMG 的图元处理资料和拟 L2D 案例，并授权随插件分发。[GEIMG Wiki](https://docs.lumkfs.cn/GEIMG-WIKI/) · [拟 L2D 案例](https://docs.lumkfs.cn/GEIMG-WIKI/EG-L2D/)
- 感谢 8itlab 及贡献者整理音效、特效资料和场景样例。[genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp)
- 感谢 XingGou 分享静态 GIA 和坐标转换的研究，Miliastra-Tools 分享白盒枢轴的做法。[XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) · [Miliastra-Tools](https://github.com/Ayn1631/Miliastra-Tools)
- 感谢社区分享千星奇域文件格式和生成工具的研究。[genshin-miliastra-file-format](https://github.com/script-1024/genshin-miliastra-file-format) · [UGC-File-Generate-Utils](https://github.com/luern0313/UGC-File-Generate-Utils) 

## 许可证

本项目自有代码采用 GPL-3.0-only。随包的第三方代码、资料和素材保留各自的权利与许可。

[许可证](LICENSE) · [来源清单](PUBLIC_SOURCES.json) · [第三方声明](THIRD_PARTY_NOTICES.md)
