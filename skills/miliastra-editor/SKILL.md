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
- 创作者要一个能玩的完整游戏时，写一份[游戏描述](../../references/workflows/game.md)交给 produce：场景、物件的触发区和规则、玩家变量、信号和界面写在一起，按名字互相引用，一次出一个 GIL。常见规则用 on_enter 动作写，规则写不出的逻辑再手写 Graph Code 挂上。
- 游戏生成后要改，先改上次交付里的 source/game.json：关卡还没在编辑器里动过就重新 produce；已经导入并改过，就用 miliastra-game-update/v1 任务把改动写进创作者导出的关卡，不要推倒重来覆盖他们在编辑器里的修改。
- 要改进创作者已有的关卡（编辑器做的、别人做的都算）时，先用 miliastra-game-read/v1 任务把关卡读回成游戏描述，改其中的 existing 物件和新增内容，再用 miliastra-game-update/v1 写回；已有节点图、信号和界面保持原样。
- 用白盒零件建模或摆布景时，交付前先看 preview.png 四视图核对比例和穿插；物件目录里的模型尺寸来自第三方记录，导入后以编辑器为准。
- 建模或布景的结果要给创作者看时，把 preview.html 交给他们：浏览器里能转动缩放，手机也能打开，不用先导入编辑器。
- 风车、门、转台这类要动的部件，单独做成元件并把转轴放在原点，在布局里给它的摆放加 motion（spin、swing、move 或 path），用 produce 写进关卡；交付前在 preview.html 里看动作。
- 要高地、水塘、道路这类地形时，在布局里写 environment.terrain，让 produce 一起写进关卡；摆在抬高地面上的物件按 top_m 调高，交付前在 preview.html 里核对物件有没有悬空或埋进地里。
- 创作者想改自己在编辑器里拼好的元件时，先用 scene unpack 从关卡 GIL 或元件 GIA 读回 model.json，在上面改零件，再交给 scene model；不要从头重拼。
- 做界面、场景或模型前，创作者没说风格时不要套用默认风格：先问游戏的风格（色调、题材、参考作品），或先出两三套差别明显的预览让创作者挑，确认后再生成整套。
- 创作者说导入后画面闪烁时，先查同一平面上重叠的面和与高度 0 地面齐平的地板；scene model 和 scene build 已自动错开白盒面，官方模型叠放需要手动错开几毫米。
- 搭整片场景或庭院时，用布局的 builder 引用建模脚本：内容和风格按创作者的要求定，构图方法可参考随包疯狂世界技能的 scenic-composition；用到的官方模型配 fit() 按实测包围盒落地，再从入口视角检查草图。
- 做机甲、载具、雕塑等复杂模型时，写建模脚本交给 scene model：造型按创作者的要求定，拼法可参考随包疯狂世界技能的 hero-props 和 shape-language，对称的部分拼一侧再镜像，每轮看 hero.png 和四视图改到成品程度再交付；不要依赖 Blender，它只是可选加强。
- 交付时写明变更、保存位置、用法和本次实际做过的检查。
