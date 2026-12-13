在 DeepSeek Harness 里用中文开发原神「千星奇域」关卡：查询节点和 Lua API，检查关卡文件，制作节点图和图元素材。

## 先查一个节点

启用插件，打开能运行本地工具的会话，发送这句话。

> 使用千星奇域插件查一下服务端「创建实体」节点。列出输入和输出端口，并说明版本依据。

`nodes_lookup` 的结果应包含「目标 GUID」输入和「流程出」输出。查询随包资料时可以直接提问。需要检查或生成文件时，在会话里选择并授权工程目录。

## 处理自己的项目

- **改关卡。** 提供 GIL 和要改的对象，先查看原值、引用和预计差异。确认后另存副本，查看写后读回的结果。
- **做节点图。** 提供 Graph Code 源码，可先检查端口与参数，再编译出独立的 GIA。要挂到已有对象时，继续审阅关卡修改计划。
- **调界面。** 指出 Lua 文件或 GIL 中的脚本名，按报错行和 API 说明改好后复检。也可以从 PNG 和控件预算做出图标或分层动画，在对话里看挂载脚本绘出的效果。

## 本地运行

在支持斜杠命令的 DSH 对话框输入 `/miliastra-check`，查看插件安装自检。无需发起模型对话，MCP 启动失败时也可使用。

完整工具面向 Windows x64。首次准备依赖可能需要联网。 [支持版本和运行要求](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/installation.md#运行要求) · [安装自检](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/installation.md#安装自检) · [制作教程](https://github.com/savormundane/miliastra-wonderland-plugin/tree/main/samples/creator-demos)
