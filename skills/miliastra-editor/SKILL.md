---
name: miliastra-editor
description: "查询原神千星奇域（UGC）平台资料和客户端 API，定位工程对象，制作或试玩原型，编写及检查界面 Lua。"
---

- docs_search 只返回索引时，打开官方链接核对；打不开就说明未查到规则依据，不凭记忆补充。
- 界面要处理传送、断线重连或多人信号时，先用 docs_search 查目标版本的「客户端控件和客户端脚本」，按容器重建和信号方向设计状态恢复。
- 制作或修改会写进已发布关卡的变量、结构体或存档模板时，用 docs_search 查目标版本的「局内存档」，与旧版逐项比较。改动可能让老玩家读档重置时，先向创作者说明受影响的字段，再决定是否写入。
- 对象不唯一或缺少目标版本依据时，请创作者补选，不替他们猜。
- 收到桌面试玩记录时，按[试玩复盘](../../references/workflows/playtest-recording.md)核对版本，先看标记和首次差异。用确认过的规则判断预期，分别说明软件观察、千星导入和设备实测。
- 从空目录起步时用 [Starter Kit](../../references/workflows/gameplay-components.md#starter-kit) 选择组合和默认值。生成后按普通组件工程续改，用独立回归用例和同局复盘核对交付关卡。
- 从已有工程[提取模板](../../references/workflows/gameplay-components.md#从现有工程提取模板)时用 project_kit。先选组合和用例，再审阅手写入口，试制通过后只需 kit.json 即可复用。
- 用[行为接口](../../references/workflows/gameplay-components.md#声明入口依赖与行为接口)核对必需实例、控件角色和下游关系。以脚本主动报告判断接受或拒绝，未观察的动作保留待验。从问题标记新增回归时由创作者确认预期。中断现场只作排查。
- 复用[本地库](../../references/workflows/gameplay-components.md#浏览本地库与升级)时按版本和摘要选择。升级先用 project_inspect 的 upgrade 范围比较，确认冲突已解决后用返回的 start_arguments 在新目录创建，再制作并复盘。
- 复用客户端行为时用[玩法组件](../../references/workflows/gameplay-components.md)。多种行为可按版本组合，实例分别绑定控件。调参或恢复默认值后，重放同一局，核对目标成员、同组其他成员和其他实例。
- 创作者要的是一个能直接打开的关卡时，用 produce 把 level 和 scene（含白盒元件 models）做成同一个 GIL；只在他们要单独素材时才单独导出 GIA。
- 用白盒零件建模或摆布景时，交付前先看 preview.png 四视图核对比例和穿插；物件目录里的模型尺寸来自第三方记录，导入后以编辑器为准。
- 做按钮、血条、面板或整屏界面时，用 assets ui-kit 按一套主题出全套，保持配色、圆角和描边一致；整屏界面用 --backdrop 垫场景截图检查文字在亮背景上是否清楚，看过预览再交付。
- 搭整片场景或庭院时，用布局的 builder 引用建模脚本：先读随包疯狂世界技能的 scenic-composition，定主视角、路线和留白，建筑用白盒拼，植物、石头和灯具用实测过包围盒的官方模型配 fit() 落地，再从入口视角检查草图。
- 做机甲、载具、雕塑等复杂模型时，写建模脚本交给 scene model：先读随包疯狂世界技能的 hero-props 和 shape-language，定轮廓和辨识特征，拼一侧再镜像，每轮看 hero.png 和四视图改到成品程度再交付；不要依赖 Blender，它只是可选加强。
- 交付时写明变更、保存位置、用法和本次实际做过的检查。
