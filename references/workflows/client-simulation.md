# 客户端离线模型与环境自检

## 启动检查、预览与场景

```text
python scripts/qianxing.py simulate check client.lua
python scripts/qianxing.py simulate check LEVEL.gil --mapping main.lua
python scripts/qianxing.py simulate preview samples/screen-button/preview.json --out NEW_PREVIEW
python scripts/qianxing.py simulate run SCENE.json --out NEW_REPORT.json
```

`check` 在 Lua 运行时中挂载脚本，按 `OnInit`、`OnEnable`、`OnStart` 的顺序调用已定义的回调。报告返回脚本身份、日志和可定位的首条错误行。通过 MCP 调 `simulate` 时，将 Lua 或 GIL 文件传给 `spec`，同时提供其 SHA-256 校验值和一个新的输出目录。若刚做过 `client_check`，可复用 `startup_arguments` 并补上 `output`。查 GIL 里的脚本时写 `mapping`；GIL 不写 `mapping` 时改为[自动试玩](level-play.md)整个关卡。通过后可在 `simulation.json` 查看日志，失败时诊断随调用返回。

想看画面、点击或动画效果时，传入[界面预览配置](screen-preview.md)并设 `preview=true`。想知道关卡能不能从头玩到尾，用[自动试玩](level-play.md)。按固定步骤检查几个客户端和关卡时，使用[联合场景](joint-simulation.md)，断言为空时报告 `not_checked`。

## 运行时

`check`、`run` 和 `replay` 都用随包的 qxqy-lua-runtime：官方 Lua 5.3.6 源码编译的 WASM 内核，加上客户端宿主接口（控件、模板实例化、输入、Tween、自定义变量和服务端信号）。它在 Node 22 中运行，所有平台都能跑，不需要渲染。单个客户端的步骤和断言写成只有一个客户端的[联合场景](joint-simulation.md)。

运行时按观察到的宿主行为处理控件：`GetChildren` 按从前到后列出，新实例排在最前；颜色是 AARRGGBB 打包整数；`OnInit` 里实例化返回 nil。每次运行在独立进程中，默认 10 秒超时，可用 `--timeout` 设置。它不证明排版、裁剪或颜色视觉正确，也不替代编辑器或实机验收；画面用 `simulate preview` 看。

## 游戏内环境自检

将scripts/client_diagnostics.lua的模块按当前内联方式接入开发脚本，调用 `Diagnostics.run({Rect=实际模板GUID})`。输出画布、运行时根控件及其脚本映射/状态，探测给定模板并尝试销毁探测实例，最后打印控件树；只用于开发诊断，不插入玩家文案。

API没有枚举整个编辑器模板库的方法，因此完整候选来自离线 `inspect` 的 `client_bindings`；不能编造运行时“所有模板已枚举”。模板探测会创建/销毁临时控件，应在开发试玩中调用；脚本可读到的挂载与状态不等于服务器或编辑器全部配置。必要时只读取画布和控件树，不运行探测。

## 开启客户端脚本日志

在千星沙箱的日志窗口中勾选“客户端脚本”，确认选择后发起试玩；脚本错误可双击对应日志条目查看。用print记录阶段和ID，printerr不会抛异常，debug.traceback只生成文本。卡死/循环而普通日志不能报告时，检查客户端脚本储存目录中的ErrorLog.txt；它只在相应错误出现时创建，不保证每次都有。

客户端脚本和客户端节点图的日志分别启用。排障时记录当前交付文件的校验值、日志、触发步骤和设备。 [官方《客户端控件和客户端脚本》第 8 节](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhbgxf0nynww)

## 读取编辑器调试日志

用日志诊断查看编辑器打印，也可用同一工具关联工程自己的 JSONL 日志。 [读取编辑器调试日志](log-diagnostics.md#读取编辑器调试日志)
