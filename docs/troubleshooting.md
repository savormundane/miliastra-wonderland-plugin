# 常见报错

工具连不上或启动失败时，客户端日志里会有一行以 `Miliastra Wonderland: [代码]` 开头的报错，下面紧跟「下一步」和「详细原因」。按方括号里的代码查下表。按安装方式和现象查问题见[失败后续装](installation.md#失败后续装)。 [安装自检](installation.md#安装自检)

## 启动报错

| 代码 | 报错 | 原因与处理 |
| --- | --- | --- |
| `install.files` | 插件缺少启动所需文件 | 安装不完整，常见于只解压了 ZIP 的一部分。「详细原因」列出缺少的文件。通过原安装入口重装，或把原 ZIP 完整解压后再运行自检。 |
| `install.files` | 无法识别 pyproject.toml 中的 Python 版本范围 | 插件目录里的 `pyproject.toml` 被改动或损坏。重新安装插件后再运行自检。 |
| `runtime.platform` | 完整工具需要 Windows x64 和 x64 版 Node.js | 当前系统或 Node.js 不是 Windows x64。在 macOS、Linux 或 ARM 版 Windows 上只能读 Skill 资料，本机工具无法启动。在 Windows x64 上用 x64 版 Node.js 运行。 [兼容性](compatibility.md) |
| `runtime.node` | 当前 Node.js 版本过低 | 需要 Node.js 22 或更高版本，DeepSeek Harness 需要 24.9 或更高版本。升级后重新打开终端和客户端，旧窗口仍会用旧的 PATH。 |
| `runtime.binding` | 无法读取插件运行配置 | 运行绑定文件无法读取，或 `MILIASTRA_WONDERLAND_RUNTIME_CONFIG`、`MILIASTRA_WONDERLAND_INSTALL_ROOT` 不是绝对路径。改成绝对路径，或清除这些变量后重试。 [运行环境](runtime-environment.md#连接-mcp-或切换工程) |
| `runtime.python` | 指定的 Python 路径无效 | `MILIASTRA_WONDERLAND_PYTHON` 需要是绝对路径。改成绝对路径，或清除它让启动器自己找 Python。 |
| `runtime.python` | 指定的 Python 环境未通过启动检查 | 指定的 Python 版本不在支持范围内，或缺少插件依赖。「详细原因」列出没通过的项。换成已装好依赖的 Python，或清除变量后重试。 [启动时选择 Python](runtime-environment.md#启动时选择-python) |
| `runtime.python` | 未找到可用的 Python 运行环境，PATH 上也没有可用的 uv | 本机既没有可用的 Python，也没有 uv。安装 uv 并确认 `uv --version` 能运行，或用 `MILIASTRA_WONDERLAND_PYTHON` 指定已装好依赖的 Python。 [提前准备 Python 环境](runtime-environment.md#提前准备-python-环境) |
| `runtime.uv` | uv 准备环境或启动 MCP 失败 | 首次启动时 uv 要下载依赖，网络慢或镜像与锁文件冲突都会失败。先在终端运行 `node .\scripts\mcp_launcher.cjs --setup` 准备好环境，网络不好时改用镜像。 [使用 PyPI 镜像](runtime-environment.md#使用-pypi-镜像) |
| `runtime.mcp` | MCP 进程启动或运行失败 | Python 能启动，但 MCP 服务中途退出。「详细原因」给出退出码，上方日志里通常有 Python 的报错。运行自检，按报告修正后重新打开客户端。 |
| `runtime.play` | 本地试玩未能启动或运行 | 只出现在本地试玩。查看报错上方的试玩诊断，核对配置文件和关卡路径后重试。 |
| `runtime.env.deprecated` | 某个环境变量已停用 | 这是提醒，启动不会因此失败，但旧变量的值会被忽略。按提示把旧变量名换成新的。 |

## 启动成功后仍不能用

- **客户端首次启动超时**。首次启动要准备 Python 环境，可能超过客户端的等待时间。先在终端准备好环境，仍超时再调长客户端时限。 [调整客户端超时](mcp.md#调整客户端超时)
- **能看到 Skill，调用不到工具**。确认插件已启用并允许本地 MCP。Claude Chat 不能启动本地工具，需要在 Cowork 或 Claude Code 里使用。 [失败后续装](installation.md#失败后续装)
- **DeepSeek Harness 提示插件与当前版本不兼容**。先核对插件详情中的已安装版本。DSH 安装和启动时都会检查插件包的 `engines.dsh`。插件 1.4.4 及更早版本无法在 DSH 0.3 加载，请升级到插件 1.4.5 或更新版本。 [兼容性](compatibility.md)
- **工程目录未绑定，或找不到输入文件**。打开包含输入的本地工程并授权，核对文件路径和扩展名。 [连接 MCP 或切换工程](runtime-environment.md#连接-mcp-或切换工程)

仍无法解决时，附上自检结果和完整报错反馈。 [提交 Bug 反馈](https://github.com/savormundane/miliastra-wonderland-plugin/issues/new?template=bug_report.yml)
