<div align="center">

<img src="assets/icon.svg" width="96" height="96" alt="">

# 千星奇域开发插件

**面向原神「千星奇域」创作者的 AI 辅助开发插件工具** · [新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/)

语言：**简体中文** | [English](README.en.md)

[![最新版本](https://img.shields.io/github/v/release/savormundane/miliastra-wonderland-plugin?label=版本)](https://github.com/savormundane/miliastra-wonderland-plugin/releases/latest) [![npm](https://img.shields.io/npm/v/dsh-miliastra-wonderland?label=DSH%20包)](https://www.npmjs.com/package/dsh-miliastra-wonderland) [![许可证](https://img.shields.io/badge/许可证-GPL--3.0-blue)](LICENSE) [![平台](https://img.shields.io/badge/平台-Windows%20x64-lightgrey)](docs/installation.md#运行要求)

</div>

Miliastra Wonderland 是面向原神「千星奇域」创作者的非官方 AI 开发插件工具，开源免费，可在 ChatGPT/Codex、Claude、DeepSeek Harness（DSH）及其他兼容 Agent Plugins 的客户端中使用。告诉 AI 玩家要做什么，后续直接说你想改的地方。AI 在已授权的工程里制作、检查并另存副本。

> [!TIP]
> **第一次接触？** [新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/)有一步一步的安装说明、跟做教程、[名词解释](https://savormundane.github.io/miliastra-wonderland-plugin/glossary.html)和[常见问题](https://savormundane.github.io/miliastra-wonderland-plugin/faq.html)，不需要编程基础。
>
> **做好了作品？** 希望帮助插件改进和帮助其他创作者开发，欢迎分享你的关卡、资产和节点图（GIL、GIA文件）到[资产中心](https://savormundane.github.io/miliastra-wonderland-hub/share.html)。

[安装](#安装) · [快速开始](#快速开始) · [更多文档](#更多文档) · [新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/)

## 可以做什么

| 你可以这样说 | AI 接手的工作 |
| --- | --- |
| 做个小朋友也能玩的花园邮局，送错不扣分。 | 设计一局投信玩法，制作界面，检查误投、连点和重开。 |
| 踩亮岸灯，桥落下来，过河算赢。 | 搭渡口、放置机关，把点灯和通关规则写进同一关卡。 |
| 只有出发点旁那块踏板要改成金色。 | 从位置和效果辨认目标，比较改动前后，保留原件。 |

| 二维：图片拼成界面图标 | 三维：白盒拼成机甲 |
| --- | --- |
| [![同一枚翠鸟胸针的三种做法。左为 3350 个矩形逐像素还原，中为 240 个旋转图元拟合，右为 115 个文本框运行挂载脚本的素材预览。下排放大同一处羽翼。](samples/creator-demos/png/kingfisher-comparison.png)](samples/creator-demos/png/README.md#翠鸟胸针) | [![同一台原创机甲的三张插件三维预览。左为按部件拆开的 994 个白盒零件，中为拼成一个元件的整机，拄灯戟、举盾，右为头胸近景，斜面装甲由三棱柱和长方体拼出。](samples/creator-demos/mech/preview.png)](samples/creator-demos/mech/README.md) |

[从翠鸟原图做到翼缘动画](samples/creator-demos/png/README.md#翠鸟胸针) · [用白盒拼一台机甲](samples/creator-demos/mech/README.md) · [审阅并另存 GIL](samples/creator-demos/gil/README.md#审阅并另存) · [排查 Lua 报错](samples/creator-demos/lua/README.md)

## 安装

插件支持 **Agent Plugins、Claude、DSH** 三种协议。 [协议与客户端](docs/installation.md#安装协议与客户端)

| 客户端 | 市场安装 |
| --- | --- |
| ChatGPT/Codex/Claude | 在「插件 → 添加市场」输入 `savormundane/miliastra-wonderland-plugin` |
| DeepSeek Harness | 在「插件 → 添加插件」输入 `dsh-miliastra-wonderland` |
| Agent Plugins | 在支持 GitHub 市场的客户端添加 `savormundane/miliastra-wonderland-plugin`，或导入 [ZIP](https://github.com/savormundane/miliastra-wonderland-plugin/releases/latest) 安装 |

**其他安装方式**。[本地安装](docs/installation.md#本地安装) · [CLI 安装](docs/installation.md#cli-安装)

需要 Windows x64。 [运行要求](docs/installation.md#运行要求) · [安装自检](docs/installation.md#安装自检)

**当前版本 `1.7.1`**。 [发行与下载](https://github.com/savormundane/miliastra-wonderland-plugin/releases/tag/v1.7.1) · [版本记录](CHANGELOG.md)

## 快速开始

打开一个空文件夹或已有作品所在的文件夹，允许当前对话访问它。把玩法或你遇到的现象告诉 AI，不用选技能或找物件编号。

> 做一座傍晚的渡口。踩亮岸灯，桥放下来，过河算赢。

试过以后，接着说「桥落得太快了，再慢两秒」。如果已有作品出了问题，也可以说「我和朋友一起跑，他没动也得分了，帮我修好，原来的路线留着」。

AI 会检查本次能用的工程和工具。可以亲手操作时，先给你试玩入口。只能离线检查时，交付副本和实际检查结果。官方编辑器导入、联机和真机手感要分别验证。

有试玩页时，直接打开 AI 给出的链接。界面小游戏可以点「看一遍」，支持步行的关卡可以点地面、踩机关，双人局可以分屏同玩，也能独自换人体验。想改哪里就说一句，也可以在页面上保存反馈，默认不记录操作。[试玩与反馈](references/workflows/playtest-recording.md)

[试做一局，再改一处](samples/creator-demos/README.md) · [从自己的玩法开始](references/workflows/staged-production.md#从一句话到可试玩的客户端原型) · [试玩月亮棋并改规则](samples/creator-demos/moon/README.md)

## 参与项目

插件想做什么、不做什么，见[构想](VISION.md)。

- 分享做法、交流项目经验或提出新想法。[交流与建议](https://github.com/savormundane/miliastra-wonderland-plugin/discussions)
- 遇到报错、结果不符或资料有误，附上插件版本和能复现问题的步骤。[反馈问题](https://github.com/savormundane/miliastra-wonderland-plugin/issues/new/choose)
- 欢迎补充平台资料、制作公开样例、纠正文档或提交代码。[参与贡献](.github/CONTRIBUTING.md)
- 发现安全问题，可以通过私密渠道报告。[安全问题报告](.github/SECURITY.md)

## 更多文档

- **新手入门**。一步一步的安装说明、跟做教程、名词解释和常见问题。[新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/) · [常见问题](https://savormundane.github.io/miliastra-wonderland-plugin/faq.html)
- **使用文档**。安装、排错、工程绑定、MCP 和终端工具。[文档目录](docs/README.md)
- **工作原理**。插件由哪几部分组成，改关卡时怎样避免写坏原文件，工具能验证到哪一层，MCP 工具一览。[工作原理](docs/how-it-works.md)
- **教程与样例**。跟做月亮棋、关卡审阅、Lua 排错或图片转图元。[教程目录](samples/creator-demos/README.md)
- **技术参考**。平台资料来源、文件格式、工具流程和验证范围。[参考目录](references/README.md)

## 致谢

**节点图与模拟**

- 感谢 miliastra-search 整理节点的编号、端口和枚举资料。[miliastra-search](https://github.com/klee-windtrace/miliastra-search)
- 感谢 miliastra-lua-api 整理客户端 Lua 的 API 类型注解，界面运行时的接口表由它生成。[miliastra-lua-api](https://github.com/haminpants/miliastra-lua-api)

**平台资料与素材**

- 感谢 Miliastra-knowledge 整理平台资料。[Miliastra-knowledge](https://github.com/1475505/Miliastra-knowledge)
- 感谢 genshin-miliastra-mcp 整理音效、特效资料和场景样例。[genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp)
- 感谢 miliastra-2d-lua-skill 整理界面图片和音效索引。[miliastra-2d-lua-skill](https://github.com/HarukaTea/miliastra-2d-lua-skill)

**文件格式与生成**

- 感谢 UGC-File-Generate-Utils 分享用代码生成 GIA、GIL 文件的工具。[UGC-File-Generate-Utils](https://github.com/luern0313/UGC-File-Generate-Utils)
- 感谢 miliastra-crazyworld-3d-modeling 提供白盒建模方法、设计指南和实测尺寸，并公开白盒元件 GIA 的字段说明。[miliastra-crazyworld-3d-modeling](https://github.com/FurinaWai77/miliastra-crazyworld-3d-modeling)

<details>
<summary>历史参考&灵感来源</summary>

**节点图与模拟**

- 感谢 Ayaya_Miliastra_Editor 为节点图工具链打下基础，Graph Code 的写法参考了它。[Ayaya_Miliastra_Editor](https://github.com/AyayaXiaowang/Ayaya_Miliastra_Editor)
- 感谢 miliastra-beyond-simulator 曾为插件提供离线模拟和界面预览，现在的界面运行时参考了它的做法和真机观察记录。[miliastra-beyond-simulator](https://github.com/1475505/miliastra-beyond-simulator)

**平台资料与素材**

- 感谢没空放肆分享 GEIMG 的图元处理资料和拟 L2D 案例，插件可以直接导入 GEIMG 导出的图元。[GEIMG Wiki](https://docs.lumkfs.cn/GEIMG-WIKI/)

**文件格式与生成**

- 感谢 genshin-miliastra-file-format 整理千星奇域导出文件的二进制格式。[genshin-miliastra-file-format](https://github.com/script-1024/genshin-miliastra-file-format)
- 感谢 miliastra-gil-toolkit 公开 GIL 内嵌脚本和节点图的读法。[miliastra-gil-toolkit](https://github.com/azkbzxf/miliastra-gil-toolkit)
- 感谢 Miliastra-image-editor-webui 公开界面素材组 GIA 的写法。[Miliastra-image-editor-webui](https://github.com/duduk233/Miliastra-image-editor-webui)
- 感谢 qianxing-pintu-algorithm 分享把圆角矩形、胶囊和多边形拆成基础图形的思路。[qianxing-pintu-algorithm](https://github.com/333zzz33364/qianxing-pintu-algorithm)
- 感谢 Miliastra-toolbox-primitive-shape 分享经典与超限模式 GIA 的转换方法。[Miliastra-toolbox-primitive-shape](https://github.com/duduk233/Miliastra-toolbox-primitive-shape)
- 感谢 XingGou 分享静态 GIA 和坐标转换的研究。[XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou)
- 感谢 Miliastra-Tools 分享白盒枢轴的做法。[Miliastra-Tools](https://github.com/Ayn1631/Miliastra-Tools)
- 感谢 miliastra-3d-model-to-gia 公开编辑器导出的元件 GIA 样本。[miliastra-3d-model-to-gia](https://github.com/Interverse/miliastra-3d-model-to-gia)

</details>

## 许可证

本项目是社区维护的非官方插件，插件本身免费。自有代码采用 GPL-3.0-only。随包的第三方代码、资料和素材保留各自的权利与许可。

[许可证](LICENSE) · [来源清单](PUBLIC_SOURCES.json) · [第三方声明](THIRD_PARTY_NOTICES.md)
