# 千星奇域阶段式制作

完整玩法、跨领域修改与交付可按以下顺序推进。接口查询或单项修改直接走[任务入口](../README.md)。工具负责读取、检查和构建已声明的内容，设计和实现仍由项目的开发者或协作者负责。

## 理解工程与验收目标

用真实操作复现首个故障。把需求写成可观察的结果，例如重复提交只结算一次，或重开后计时从零开始。需要多阶段或交接时，把验收条件保存在工程内。 [工程诊断](project-diagnosis.md)

## 分工与实现

明确谁拥有规则状态。客户端负责输入和界面，本地试玩可覆盖这些行为。服务端结算、多人同步和存档依赖项目实际定义与目标模式。用最新正文或经校准的样本判断可实现范围。 [信号约定](protocol-v2.md) · [平台依据](../platform/knowledge-reliability.md)

## 从一句话到可试玩的客户端原型

从空目录试一条完整流程，可先用 [Starter Kit](gameplay-components.md#starter-kit) 选择可复用组合、工程默认参数和控件绑定。`project_start(starter="kit")` 生成独立组件工程。随后用 `produce` 运行回归用例并制作关卡，用 `revision_arguments` 继续修改。

想在改规则前后重复相同操作，可先在桌面试玩时按 F8 标记问题，再用新成品对照原记录。[试玩记录与复盘](playtest-recording.md)

同一行为要用在多处时，用 `project_start(starter="components")` 定义实例和控件绑定。可对单个实例调参、恢复默认值，再按原记录检查修改范围。[从两个独立实例开始](gameplay-components.md)

例如，创作者说「做个反应游戏。灯变绿后点击得分，抢跑要提示，再点一次能重开」。助手可以当场编写变灯、判定点击和重开的 Lua，按需要定义灯、文字和点击区域。把提前点击、正常命中和重开写成可复现的操作，加上对应的结果断言。一次对话可以依次调用工具，创作者只需说明自己想玩的规则。

1. **做出第一版。** 用 `project_start(output, game)` 保存工程。`game.id` 是玩法标识，`lua` 是实际脚本，`templates` 定义用到的控件，脚本从 `TEMPLATES` 按名称取得索引。`case` 描述操作和断言，可附 `render_checks` 检查最终画面。拿返回的 `produce_arguments` 调用 `produce`。在带本地终端的 Windows 客户端中，通过制作结果里的配置和最终 GIL 打开鼠标试玩。仅能调用 MCP 的会话可直接看操作回放、判定和截图。
2. **改规则。** 创作者说「命中一次改为三分」时，沿用 `revision_arguments`，给新的 `output`，在 `game` 里只传要替换的字段。修改 Lua，并同步对应的得分断言，保留原来的抢跑、重复点击和重开检查。新对话可用 `project_inspect(input=工程的 job.json, scope="source")` 读回当前脚本、控件和回放；若有上次的 `expected_files`，一起传入即可检查期间的改动。再次制作后两版可分别试玩。
3. **接入已有工程。** 读取目标 GIL，定位创作者选定的客户端容器。从本轮制作结果取得报告和校验值，提交 `native_plan`。说明脚本挂在哪里、会追加哪些控件模板；确认后用 `native_apply` 另存。用随副本生成的 `play.json` 对新关卡重跑同一组操作，也检查目标原有界面。 [接入参数](../gil/native-authoring.md#追加客户端界面模块)

客户端试玩能观察这个界面的输入、画面和 Lua 状态。依赖场景实体、多人共享分数、服务端计时或持久存档的规则，须将相应的图、信号或存档阶段接进同一份制作配置，并在对应环境验收。 [制作阶段与配置](produce.md) · [井字棋跟做样例](../../samples/creator-demos/board/README.md)

## 组装、回读与交付

按目标玩家路径验收生成的关卡。使用 [游玩检查](playability-workflow.md) 记录出现分歧的操作与环境。 [交付记录](validation.md#交付反馈)

## 阶段与证据检查命令

```text
python scripts/qianxing.py workflow guide --kind feature
python scripts/qianxing.py workflow guide --kind fix
python scripts/qianxing.py workflow check PLAN.json
python scripts/qianxing.py workflow check PLAN.json --report OUTPUT/manifest.json
python scripts/qianxing.py verify OUTPUT
```

`guide` 提供 `feature`、`fix`、`ui`、`assets`、`delivery` 五类阶段。复杂任务需要恢复或交接时可保存计划。`check` 核对阶段顺序、需求覆盖、依赖、所有者和证据校验值。

添加 `--report` 后，同时核对登记产物的 SHA-256 校验值和制作阶段状态。普通制作和便携交付使用 `manifest.json`，旧版任务可传入含 `files_sha256` 的 `production-report.json`。原始输入与便携重建按需使用 [verify](portable-delivery.md#验证与边界)。

```json
{
  "schema": 1,
  "domain": "genshin-qianxing-ugc",
  "kind": "fix",
  "goal": "修复当前奇域重开后的输入状态",
  "requirements": [{"id": "R1", "acceptance": "重开后的首个输入能执行"}],
  "steps": [{"id": "S1", "phase": "inspect", "owner": "miliastra-editor", "requires": [], "requirements": ["R1"], "status": "pending"}]
}
```

`done` 步骤需提供 `evidence` 数组，每项含 `kind`（`source`、`static`、`simulation`、`editor`、`host`）、`path` 和 `sha256`。`blocked` 步骤用 `blocker` 说明缺少的输入。校验通过说明记录完整且文件匹配，行为结论仍以对应实测为准。
