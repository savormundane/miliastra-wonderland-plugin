# 界面脚本预览

检查已有界面的布局、Lua 行为或断言时，用插件的界面运行时执行脚本，读取画面和日志。运行时用官方 Lua 5.3.6 编成的 WebAssembly 执行脚本，控件、补间、信号和按键按真机观察实现，画面用本地字体绘制，Windows、macOS 和 Linux 都能预览、试玩和复盘。回执里的 `client_runtime` 和 `software_preview` 分别记录行为与画面。[运行环境](../../docs/runtime-environment.md) · [架构](../../docs/how-it-works.md)

```text
python scripts/qianxing.py simulate preview samples/screen-button/preview.json --out NEW_PREVIEW
python scripts/qianxing.py simulate play samples/screen-button/preview.json
```

[按钮示例](../../samples/screen-button/README.md)可用来检查 PNG、控件树和点击日志。`simulate preview` 始终请求画面，可只观察结果。`produce` 的 `screen` 阶段要求非空的 `case.asserts`，用来做场景检查。断言或 Lua 执行失败时，预览命令返回非零退出码，已生成的画面、控件树和日志会保存到 `NEW_PREVIEW.diagnostics`。Lua 挂载和运行错误记录在 `checks.lua`。

在 MCP 中预览已有界面，用 `simulate(preview=true)`。制作新素材时，直接向 `asset_generate` 或 `asset_fit` 请求 `preview=true`，可在本次交付中看到挂载脚本实际绘出的素材。[MCP 工具参数](../../docs/mcp.md) · [翠鸟素材预览](../../samples/creator-demos/png/README.md#让翼缘的金线动起来)

`simulate play` 在本地桌面从初始状态运行同一份界面和 Lua，响应鼠标输入。配置使用 `@level` 时加 `--level PATH_TO_LEVEL.gil`。该命令需要 Python 的 Tcl/Tk 和插件运行环境，关窗即结束。回放预设操作和检查断言用 `simulate preview` 或制作配置。多人、触摸及设备表现须在相应环境中检查。

市场安装的用户可让助手运行 `node scripts/mcp_launcher.cjs --play SPEC.json`，启动器会查找插件已配置的 Python。传入的文件路径相对启动命令所在目录。

普通试玩默认不保存。点「从头录一局…」或加 `--record 新目录` 可记录操作、用 F8 标记问题。用 `--review` 在原版重放，加 `--compare` 可在同一画布上对照新版。 [记录与复盘](playtest-recording.md)

## 从 GIL 读界面

配置使用 schema 2，在 `gil` 和 `project` 中选择一项，`scripts` 至少声明一个脚本。读 GIL 时声明文件校验值、唯一的根控件 GUID 和画布预设。预览从根控件读出整棵控件树，保留 GUID、名称、父子关系、按设备的变换、文字、图片、按钮状态和脚本挂载，并带上关卡里全部动态模板，脚本按模板创建控件时不用另外声明。

```json
{
  "schema": 2,
  "gil": {"source": "level.gil", "sha256": "实际 SHA-256 校验值", "root_guid": 1073742081, "canvas": "pc-16-9"},
  "scripts": [{"source": "level.gil", "sha256": "同一 GIL 的 SHA-256 校验值", "mapping": "main.lua", "control_guid": 1073742081, "path": "main"}],
  "case": {"format": "qxqy-autotest", "version": 1, "name": "neutral", "duration": 0.1, "events": [], "asserts": [{"kind": "log", "contains": "ready"}]},
  "render": true,
  "render_checks": [{"name": "Label", "width": 180, "height": 60, "text": "READY"}]
}
```

用内置预览制作且界面和脚本都来自最终关卡时，成品目录中的 `play.json` 已绑定相邻的 `level.gil` 和它的 SHA-256。保留这两个文件即可在安装了插件的电脑上用 `node scripts/mcp_launcher.cjs --play 成品目录/play.json` 试玩。修改玩法时改交付目录里的 `source/game.json`，旧成品仍可单独回放。

`case.duration` 是可选的最短运行时间，单位为秒，须为非负有限数字。预览按固定步长推进到 `duration`、最后一个事件时间和最后一个断言时间中最晚的一项。没有事件和断言时，也可仅凭 `duration` 观察逐帧变化。断言在 `at` 指定的秒数到达后的首个时间步执行，省略 `at` 时在启动时检查。断言失败会提前结束。

`canvas` 支持 `pc-16-9` 和 `mobile-16-9`。`scripts` 须精确覆盖选中树下的全部挂载，按映射名从同一份 GIL 提取脚本。`project.json` 是读出的界面，编辑器交付仍用原生文件流程。

`render:true` 输出 `preview.png` 和 `render.json`。`render_checks` 按唯一名称比较 `width`、`height`、`text`，`visible_text` 检查文字是否完整排下，省略时即使有图片，绘制断言仍为 `not_checked`。官方形状图片按形状和颜色绘制，其他官方图片画成带颜色的色块。容器和交互区域可在控件树查看。软件画面使用本地字体和布局，游戏内显示按[相应验证](validation.md)记录。

## 手写界面工程及制作链

也可以用 `project:"controls.json"` 给出手写的界面工程：`canvas`、`root` 控件树，可选 `templates`（按实例化编号）、`files`、`variables` 和 `device`。控件用 Lua 接口里的字段名，例如 `sizeDeltaX`、`anchorMinX`、`text`、`imageId`。`scripts` 每项声明 `source`、`sha256`、`control`（控件名）和 `path`。脚本可用独立 Lua，或给出唯一 `mapping` 从 GIL 读取。路径相对该配置目录。[按钮示例的工程](../../samples/screen-button/project.json)

组合任务以 `screen.spec` 指定配置。在其中将 `gil.source` 和各脚本的 `source` 设为 `@level`，把校验值设为 `@level` 或精确匹配的 SHA-256，即可绑定本轮最终 GIL。GUID 与映射仍须明确。结果见 `screen/screen.json` 的 `final_gil_bindings`。必需断言失败时制作链拒绝提交。 [组合制作](produce.md)

报告的 `runtime_sha256` 标识本次使用的运行时文件，回放记录绑定同一个值。要检查插件自己的 Lua 及原生图模型，可用[联合模拟](joint-simulation.md)。

## 运行时维护

运行时在 [`scripts/miliastra/client/runtime`](../../scripts/miliastra/client/runtime)。`lua/build.py` 从 Lua 官方仓库的 v5.3.6 标签编出 `lua.wasm`，`--check` 核对随包文件；`api.py` 从 [Lua API 类型库](../../vendor/miliastra-lua-api) 生成 `api.json`。
