# 常见问题与报错

先按[现象](#按现象查)找，日志里有方括号报错代码的话，直接[按代码查](#按报错代码查)。查之前最好先跑一次[安装自检](installation.md#安装自检)。

[返回首页](../README.md) · [安装指南](installation.md)

## 按现象查

| 现象 | 适用安装方式 | 怎么办 |
| --- | --- | --- |
| 市场里找不到插件 | ChatGPT/Codex 或 Claude | 核对仓库名和插件 ID，确认市场已经导入。 [市场安装](installation.md#市场安装) |
| Claude 市场验证失败 | Claude | 查看市场的「同步错误详情」。可以先用 [Claude Code](installation.md#claude-code) 安装并调用本地工具。 |
| 添加 DeepSeek Harness 插件时报错 | DeepSeek Harness | 核对 [npm 包名](installation.md#deepseek-harness)和 DSH 版本。 |
| DeepSeek Harness 提示插件与当前版本不兼容 | DeepSeek Harness | 在插件详情里看已安装的版本。DSH 安装和启动时都会检查插件包的 `engines.dsh`。插件 1.4.4 及更早版本无法在 DSH 0.3 加载，请升级到 1.4.5 或更新版本。 [运行要求](installation.md#运行要求) |
| Claude 网页对话里有 Skill，但调用不到节点查询 | Claude | 网页对话不能启动本地工具。在 Cowork 新建任务并允许本地工具，或改用 Claude Code，再做[首次工具验证](installation.md#首次工具验证)。 |
| 能看到 Skill，但工具没连上 | 所有安装方式 | 确认插件已启用并允许本地 MCP，再运行[安装自检](installation.md#安装自检)。 |
| MCP 第一次启动超时，或缺少 Python 依赖 | 所有安装方式 | 第一次启动要准备 Python 环境，可能超过客户端的等待时间。先在终端[准备 Python 环境](runtime-environment.md#提前准备-python-环境)，再打开客户端。仍然超时就[调长客户端时限](mcp.md#调整客户端超时)。 |
| 安装器找不到 Python，或提示工程与输出路径冲突 | [PowerShell 安装](installation.md#用-powershell-安装本地-zip) | 缺少 Python 时，在原安装命令后加 `-Python '<Python 的绝对路径>'`。目录冲突时，给 `-Project` 和 `-Outputs` 选两个互不包含的目录。 |
| 准备或登记中途断了 | [PowerShell 安装](installation.md#用-powershell-安装本地-zip) | 保留安装目录和原 ZIP。排除报错原因后，在原命令末尾加 `-Resume` 再运行。Claude Code 提示同名登记冲突时，先用 `claude plugin marketplace list --json` 和 `claude plugin list --json` 核对来源目录、版本和安装范围。 |
| 工程目录没有绑定，或找不到输入文件 | 所有安装方式 | 打开包含输入文件的本地工程并授权，或按[工程绑定说明](runtime-environment.md#连接-mcp-或切换工程)配置目录。再核对文件路径和扩展名。 |
| 输出目录已存在 | 所有安装方式 | 在单独的输出根目录下，给这次输出换一个没用过的目录名。 |
| 无法识别千星奇域版本 | 所有安装方式 | 核对游戏内版本和报错里列出的已收录版本。目标版本还没收录时，可以附上版本号和资料来源反馈。 |
| 终端里 CLI 正常，客户端调用不了工具 | 所有安装方式 | 确认插件已启用，并核对 MCP 配置指向的是自检通过的插件目录。 [连接 MCP](runtime-environment.md#连接-mcp-或切换工程) |

## 按报错代码查

工具连不上或启动失败时，客户端日志里会有一行以 `Miliastra Wonderland: [代码]` 开头的报错，下面跟着「下一步」和「详细原因」。按方括号里的代码查下表。

| 代码 | 报错 | 原因与处理 |
| --- | --- | --- |
| `install.files` | 插件缺少启动所需文件 | 安装不完整，常见于只解压了 ZIP 的一部分。「详细原因」列出缺少的文件。通过原安装入口重装，或把原 ZIP 完整解压后再运行自检。 |
| `install.files` | 无法识别 pyproject.toml 中的 Python 版本范围 | 插件目录里的 `pyproject.toml` 被改动或损坏。重新安装插件后再运行自检。 |
| `runtime.platform` | 完整工具需要 Windows x64 和 x64 版 Node.js | 当前系统或 Node.js 不是 Windows x64。macOS、Linux 或 ARM 版 Windows 只能读 Skill 资料，本机工具无法启动。请在 Windows x64 上用 x64 版 Node.js 运行。 [运行要求](installation.md#运行要求) |
| `runtime.node` | 当前 Node.js 版本过低 | 需要 Node.js 22 或更高版本，DeepSeek Harness 需要 24.9 或更高版本。升级后重新打开终端和客户端，旧窗口还会用旧的 PATH。 |
| `runtime.binding` | 无法读取插件运行配置 | 运行绑定文件读不了，或 `MILIASTRA_WONDERLAND_RUNTIME_CONFIG`、`MILIASTRA_WONDERLAND_INSTALL_ROOT` 不是绝对路径。改成绝对路径，或清除这些变量后重试。 [运行环境](runtime-environment.md#连接-mcp-或切换工程) |
| `runtime.python` | 指定的 Python 路径无效 | `MILIASTRA_WONDERLAND_PYTHON` 必须是绝对路径。改成绝对路径，或清除它，让启动器自己找 Python。 |
| `runtime.python` | 指定的 Python 环境未通过启动检查 | 指定的 Python 版本不在支持范围内，或缺少插件依赖。「详细原因」列出没通过的项。换成已装好依赖的 Python，或清除变量后重试。 [启动时选择 Python](runtime-environment.md#启动时选择-python) |
| `runtime.python` | 未找到可用的 Python 运行环境，PATH 上也没有可用的 uv | 本机既没有可用的 Python，也没有 uv。安装 uv 并确认 `uv --version` 能运行，或用 `MILIASTRA_WONDERLAND_PYTHON` 指定已装好依赖的 Python。 [提前准备 Python 环境](runtime-environment.md#提前准备-python-环境) |
| `runtime.uv` | uv 准备环境或启动 MCP 失败 | 第一次启动时 uv 要下载依赖，网络慢或镜像和锁文件对不上都会失败。先在终端运行 `node .\scripts\mcp_launcher.cjs --setup` 准备好环境，网络不好时改用镜像。 [使用 PyPI 镜像](runtime-environment.md#使用-pypi-镜像) |
| `runtime.mcp` | MCP 进程启动或运行失败 | Python 能启动，但 MCP 服务中途退出。「详细原因」给出退出码，上方日志里通常有 Python 的报错。运行自检，按报告修好后重新打开客户端。 |
| `runtime.play` | 本地试玩未能启动或运行 | 只在本地试玩时出现。查看报错上方的试玩诊断，核对配置文件和关卡路径后重试。 |
| `runtime.env.deprecated` | 某个环境变量已停用 | 只是提醒，启动不会因此失败，但旧变量的值会被忽略。按提示把旧变量名换成新的。 |

## 还是解决不了

附上自检里失败的那一项和完整的原始报错来反馈。 [提交 Bug 反馈](https://github.com/savormundane/miliastra-wonderland-plugin/issues/new?template=bug_report.yml) · [报告问题指引](../CONTRIBUTING.md)
