在 DeepSeek Harness 里用中文开发原神「千星奇域」关卡：查规则和节点端口，排查 Lua 报错，编译节点图，审阅并另存关卡，按控件预算制作界面素材。

## 三种用法

- **当知识库问。** 直接问节点、Lua API 或平台规则，不用准备工程文件。
- **从一句话做原型。** 选一个空文件夹作为工程，说清玩法和操作，做出能试玩的第一版，之后接着改。
- **检查和修改已有关卡。** 选择放着关卡文件的工程目录，说清想弄明白什么、打算改什么。AI 先给出修改计划，你同意后另存副本，原文件不动。

写节点图、修 Lua 报错、做界面素材也一样：说出想要的效果或贴出报错，AI 检查后交给你能导入编辑器的文件。需要读写文件时，在会话里选择并授权工程目录。

## 装好了却用不了

在支持斜杠命令的 DSH 对话框输入 `/miliastra-check`，查看插件自检结果。不用发起模型对话，MCP 启动失败时也能用。

支持 Windows x64 和 Linux x86_64（glibc），第一次准备依赖时要联网。 [新手网站](https://savormundane.github.io/miliastra-wonderland-plugin/) · [教程](https://savormundane.github.io/miliastra-wonderland-plugin/tutorials/) · [运行要求](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/installation.md#运行要求) · [常见报错](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/troubleshooting.md)
