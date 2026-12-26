# 安装、更新与卸载

按你用的客户端选一种方式：[市场安装](#市场安装)、[CLI 安装](#cli-安装)或[本地安装](#本地安装)。装好后开一个新会话，就可以跟着[创作者教程](../samples/creator-demos/README.md)做。要处理关卡或素材时，先[授权工程目录](runtime-environment.md#连接-mcp-或切换工程)。工具连不上时，先做[安装自检](#安装自检)。

[返回首页](../README.md) · [常见问题与报错](troubleshooting.md)

## 运行要求

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows x64 或 Linux x86_64（glibc）。其他平台可指定已有 Python 环境试用核心工具，暂未纳入发布验收。 |
| Python | 推荐 CPython 3.12 x64，发布验收使用此版本。安装器仍接受 CPython x64 3.11–3.14。MCP 启动器会复用已装好依赖的 Python，没有时用 PATH 上的 uv 自动准备。PowerShell 安装器需要本机已有兼容的 Python。 |
| Node.js | MCP 启动器和内置界面预览需要 x64 Node.js 22 或以上。DeepSeek Harness 需要 24.9 或以上，并满足所用 DSH 版本自己的 Node.js 要求。 |
| DeepSeek Harness | 安装范围见 [`engines.dsh`](../package.json)。DSH 0.3 需要插件 1.4.5 或更高版本。正式发布前只验收 npm 的 `latest` 版本。旧版 DSH 运行正常时可继续使用，遇到兼容问题请先升级 DSH。 |
| 客户端 | 要调用工具，客户端得能启动本地 stdio MCP，或者直接在终端运行 CLI。只能载入 Skill 的会话可以用随包资料辅助创作，但调用不了工具，见下表最后一列。 |

Python 版本和依赖以 [`pyproject.toml`](../pyproject.toml) 和 [`uv.lock`](../uv.lock) 为准。发行 ZIP 已带界面预览用的 Windows 画布组件。通过 Git 或 Cordis 安装时，第一次运行预览会检查本地组件，缺少就下载并校验。首次准备依赖和下载组件可能需要联网。 [启动配置](runtime-environment.md) · [画布组件下载与代理](runtime-environment.md#预览组件首次下载)

## Linux 和云端环境

在能运行子进程的 Linux 主机上通过 Git、插件市场或 DSH 安装。使用源码时，在有 `plugin.json` 的目录下准备 Node.js 22+ 和 uv，执行以下命令。Windows 发行 ZIP 和 PowerShell 安装器只用于 Windows。

```sh
node scripts/mcp_launcher.cjs --setup
node scripts/mcp_launcher.cjs --check
```

客户端可通过标准输入输出启动 `node scripts/mcp_launcher.cjs`。在容器内配置[工程与输出目录](runtime-environment.md#连接-mcp-或切换工程)时，使用容器中实际可见的绝对路径。短生命周期环境可以把 `MILIASTRA_WONDERLAND_INSTALL_ROOT` 指向可持久化的独立目录。仅加载 Skill 的会话无法代替 MCP 进程。

节点查询、关卡制作和 Lua 执行无需图形桌面。第一次运行下面的示例会下载并校验 Linux 画布和预览字体。输出目录须尚未存在。中文固定用思源黑体（Noto Sans SC）显示，不依赖系统字体。鼠标试玩另需图形桌面和带 Tcl/Tk 的 Python。

```sh
UV_PROJECT_ENVIRONMENT="$HOME/.cache/miliastra-cli" uv run --locked --no-build python -B scripts/qianxing.py simulate preview samples/beyond-button/preview.json --out "$HOME/miliastra-preview"
```

## 安装协议与客户端

| 协议 | 客户端与安装入口 | 本机工具在哪里能用 |
| --- | --- | --- |
| Agent Plugins | [ChatGPT/Codex](#chatgptcodex)、[Codex CLI](#codex-cli)及其他[兼容 Agent Plugins 的客户端](#agent-plugins) | 支持本地 MCP 的会话 |
| Claude | [Claude](#claude) 和 [Claude Code](#claude-code) | 能连接本机的 Cowork 和 Claude Code。网页对话只能用 Skill 的说明。 [Claude 插件说明](https://support.claude.com/en/articles/13837440-use-plugins-in-claude) |
| DSH | 在 [DeepSeek Harness 插件页](#deepseek-harness)按 npm 包名安装，通过 Cordis Bundle 接入 | 安装并启用插件后的 DSH 会话。DeepSeek 普通网页对话调用不了工具。 |

不装插件、只在终端用工具，见[只用 CLI](runtime-environment.md#只用-cli)。要处理本机的工程文件，还需要[授权工程目录](runtime-environment.md#连接-mcp-或切换工程)。

## 市场安装

### ChatGPT/Codex

在提供 Codex 插件目录的客户端中打开「插件」，选择 **Miliastra Wonderland** 市场并安装。如果目录里还没有这个市场，先运行 [Codex CLI](#codex-cli) 中的第一条命令登记，再重新打开插件目录。 [ChatGPT 插件说明](https://learn.chatgpt.com/docs/plugins)

### Claude

在「自定义 → 插件 → 添加市场」里选择从仓库添加，输入 `savormundane/miliastra-wonderland-plugin`，再安装 **Miliastra Wonderland**。组织账号如果限制了可添加的市场，需要管理员在插件设置里放开。 [能调用工具的会话](#安装协议与客户端) · [Claude 插件能力范围](https://claude.com/docs/plugins/platform-support)

### DeepSeek Harness

在「插件 → 添加插件」的「包名或地址」里输入下面的 npm 包名，装好后点「立即启用」。

```text
dsh-miliastra-wonderland
```

[npm 包页](https://www.npmjs.com/package/dsh-miliastra-wonderland) · [更新方法](#更新回退与卸载)

### Agent Plugins

在支持 GitHub 市场的客户端里添加 `savormundane/miliastra-wonderland-plugin`，安装 `miliastra-wonderland`。客户端不支持 GitHub 市场时，改用[导入 ZIP](#本地安装)。

## CLI 安装

### Codex CLI

在终端登记市场并安装。

```powershell
codex plugin marketplace add savormundane/miliastra-wonderland-plugin
codex plugin add miliastra-wonderland@miliastra-wonderland
```

用 `codex plugin list` 确认插件已启用，再运行 `codex` 开始会话。 [Codex CLI 插件命令](https://learn.chatgpt.com/docs/developer-commands)

### Claude Code

在终端登记市场并安装。

```powershell
claude plugin marketplace add savormundane/miliastra-wonderland-plugin
claude plugin install miliastra-wonderland@miliastra-wonderland
```

也可以在 Claude Code 会话里运行下面两条命令。

```text
/plugin marketplace add savormundane/miliastra-wonderland-plugin
/plugin install miliastra-wonderland@miliastra-wonderland
```

用 `claude plugin list` 查看是否已启用，然后开一个新会话。 [Claude Code 插件说明](https://code.claude.com/docs/en/plugins/install)

## 本地安装

### 导入 ZIP 或目录

在[本版发行页](https://github.com/savormundane/miliastra-wonderland-plugin/releases/tag/v1.7.1)下载 **Agent Plugins Windows x64 ZIP**。客户端能导入 ZIP 就直接上传；只能导入目录的话，解压到一个单独的文件夹，选择里面有 `plugin.json` 的那一层。 [Agent Plugins 规范](https://agent-plugins.org/specification)

### 用 PowerShell 安装本地 ZIP

本机已装好兼容的 Python 和要用的客户端时，可以在解压目录用 PowerShell 安装并登记。保留原来的 ZIP，填入它的绝对路径和发行页公布的 SHA-256。Claude Code 用户把参数换成 `-Agent claude-code`。安装器会为这个版本准备一个专用 Python 环境，第一次准备依赖可能需要联网。

```powershell
.\install.ps1 -Agent codex -Archive '<ZIP 的绝对路径>' -Sha256 '<SHA-256>'
```

按提示选择已有的工程目录和一个单独的输出目录，装好后开一个新会话。

## 更新、回退与卸载

- **市场安装**在各客户端的插件页管理。市场跟随登记的来源同步更新，发行 ZIP 则固定在下载的那个版本。更新后开一个新会话，确认工具能正常调用。
- **DeepSeek Harness** 在支持更新的版本里打开插件详情，检查并安装新版。以前用 GitHub 地址安装的用户，先卸载旧条目，再用 [npm 包名](#deepseek-harness)重新安装并启用。 [DSH 更新说明](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/client/ui-plugin-manager/README.md#updating-a-registry-bundle)
- **CLI 安装**用同一客户端的插件命令管理。Codex CLI 可以用 `codex plugin marketplace upgrade miliastra-wonderland` 刷新已登记的市场。
- **同一版本重新发布后，客户端仍加载旧缓存**时，按原来的安装方式卸载再重装。保留现有运行配置，或用 `MILIASTRA_WONDERLAND_RUNTIME_CONFIG` 指向原配置文件，就能继续用原来的工程和 Python。
- **用 PowerShell 登记的 Codex 和 Claude**可以直接用新版安装器升级。回退或卸载用完整 ZIP 里的命令。操作 Claude 时改用 `-Agent claude-code`；安装时用过 `-Root` 的，传入同样的值。
- **本地目录导入**由客户端管理。升级时导入新目录，回退时重新指向保留的旧版本目录。

```powershell
# 回退到本机还保留的版本
.\install.ps1 -Agent codex -Action rollback -Version '<旧版本>'

# 卸载当前登记的安装
.\install.ps1 -Agent codex -Action uninstall
```

当前版本的 Python 启动不了时，回退会先试目标版本保留的 Python，再找系统里兼容的 Python。也可以在回退或卸载命令后加上 `-Python '<可用 Python 的绝对路径>'`。目标版本的运行环境通过自检后，回退才会切换登记。

PowerShell 卸载需要能运行对应客户端的命令和一个可用的 Python，Node.js 已经卸掉也没关系。卸载会保留你的工程、输出和各版本的运行环境。以后想重新启用同一版本，复制安装器提示里的回退命令即可。删除旧版本目录前，先确认其他客户端已经不用它，也不需要再回退。

## 安装自检

在支持斜杠命令的 DeepSeek Harness 对话框里输入 `/miliastra-check`，可以直接看到本地运行检查的结果。MCP 启动失败时也能用。

其他客户端连不上工具时，在终端进入插件目录。Linux 上运行 `node scripts/mcp_launcher.cjs --check`。Windows 上也可以按下面的步骤使用 PowerShell。

- 客户端自己安装的副本：从 MCP 日志里找到 `scripts\mcp_launcher.cjs` 的路径，往上两级就是插件目录。
- 用 PowerShell 登记的插件：在[安装记录](runtime-environment.md#复用-powershell-安装器配置的环境)的 `current.home` 下找 `miliastra-wonderland` 子目录。

然后运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-install.ps1
```

能运行 Node 的话，也可以直接执行 `node .\scripts\mcp_launcher.cjs --check`。

自检会核对启动文件、Node.js、现有 Python 的版本和依赖，以及 PATH 上的 uv。如果只有 uv 可用，可以先[准备 Python 环境](runtime-environment.md#提前准备-python-环境)。按报告处理好问题后，重启客户端再试。

自检用的是当前终端的 PATH 和环境变量。如果客户端单独配置了 Python 或运行绑定文件，自检的终端里也要设成同样的值。 [启动时怎么选 Python](runtime-environment.md#启动时选择-python)

还是不行的话，按现象或报错代码查[常见问题与报错](troubleshooting.md)。
