# 安装、更新与卸载

按你用的客户端选一种方式：[市场安装](#市场安装)、[CLI 安装](#cli-安装)或[本地安装](#本地安装)。装好后做一次[首次工具验证](#首次工具验证)，确认工具能用。

[返回首页](../README.md) · [常见问题与报错](troubleshooting.md)

## 运行要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | 完整的本地工具需要 Windows x64。macOS、Linux 和 ARM 版 Windows 只能读 Skill 里的资料。 |
| Python | CPython x64 3.11–3.14。MCP 启动器会复用已装好依赖的 Python，没有时用 PATH 上的 uv 自动准备。PowerShell 安装器需要本机已有兼容的 Python。 |
| Node.js | MCP 启动器和内置界面预览需要 x64 Node.js 22 或以上。DeepSeek Harness 需要 24.9 或以上，并满足所用 DSH 版本自己的 Node.js 要求。 |
| DeepSeek Harness | 支持的版本见 [`engines.dsh`](../package.json)。DSH 0.3 需要插件 1.4.5 或更新版本。 |
| 客户端 | 要调用工具，客户端得能启动本地 stdio MCP，或者直接在终端运行 CLI。只能载入 Skill 的客户端可以用随包资料辅助创作，但调用不了工具。 |

Python 版本和依赖以 [`pyproject.toml`](../pyproject.toml) 和 [`uv.lock`](../uv.lock) 为准。发行 ZIP 已带界面预览用的 Windows 画布组件。通过 Git 或 Cordis 安装时，第一次运行预览会检查本地组件，缺少就下载并校验。首次准备依赖和下载组件可能需要联网。 [启动配置](runtime-environment.md) · [画布组件下载与代理](runtime-environment.md#预览组件首次下载)

## 安装协议与客户端

| 协议 | 客户端与安装入口 |
| --- | --- |
| Agent Plugins | [ChatGPT/Codex](#chatgptcodex)、[Codex CLI](#codex-cli)及[其他 Agent Plugins 客户端](#agent-plugins)。 |
| Claude | [Claude](#claude) 和 [Claude Code](#claude-code)。 |
| DSH | 在 [DeepSeek Harness 插件页](#deepseek-harness)按 npm 包名安装，通过 Cordis Bundle 接入。 |

不装插件、只在终端用工具，见[独立 CLI](runtime-environment.md#只用-cli)。

## 在哪里能调用本机工具

- **DeepSeek**。普通网页对话只能根据公开资料介绍插件。在 [DeepSeek Harness](#deepseek-harness) 里安装并启用插件后，才能调用工具查询随包资料、编译节点图和处理本机文件。
- **Claude**。Claude 网页对话能用 Skill 的说明，但本地 MCP 工具只在能连接本机的 Cowork 或 [Claude Code](#claude-code) 里运行。 [Claude 插件说明](https://support.claude.com/en/articles/13837440-use-plugins-in-claude)
- **ChatGPT/Codex 和其他 Agent Plugins 客户端**。在支持本地 MCP 的会话里调用工具。

要处理本机的工程文件，还需要[授权工程目录](runtime-environment.md#连接-mcp-或切换工程)。

## 市场安装

### ChatGPT/Codex

在提供 Codex 插件目录的客户端中打开「插件」，选择 **Miliastra Wonderland** 市场并安装。如果目录里还没有这个市场，先运行 [Codex CLI](#codex-cli) 中的第一条命令登记，再重新打开插件目录。 [ChatGPT 插件说明](https://learn.chatgpt.com/docs/plugins)

### Claude

在「自定义 → 插件 → 添加市场」里选择从仓库添加，输入 `savormundane/miliastra-wonderland-plugin`，再安装 **Miliastra Wonderland**。组织账号如果限制了可添加的市场，需要管理员在插件设置里放开。 [能调用工具的会话](#在哪里能调用本机工具) · [Claude 插件能力范围](https://claude.com/docs/plugins/platform-support)

### DeepSeek Harness

在「插件 → 添加插件」的「包名或地址」里输入下面的 npm 包名，装好后点「立即启用」。

```text
dsh-miliastra-wonderland
```

[npm 包页](https://www.npmjs.com/package/dsh-miliastra-wonderland) · [更新方法](#更新回退与卸载)

### Agent Plugins

在支持 GitHub 市场的客户端里添加 `savormundane/miliastra-wonderland-plugin`，安装 `miliastra-wonderland`。也可以用[本地安装](#本地安装)。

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

### 从本地目录导入

在[本版发行页](https://github.com/savormundane/miliastra-wonderland-plugin/releases/tag/v1.4.5)下载 **Agent Plugins Windows x64 ZIP**。客户端能导入 ZIP 就直接上传；只能导入目录的话，解压到一个单独的文件夹，选择里面有 `plugin.json` 的那一层。 [Agent Plugins 规范](https://agent-plugins.org/specification)

### 用 PowerShell 安装本地 ZIP

本机已装好兼容的 Python 和要用的客户端时，可以在解压目录用 PowerShell 安装并登记。保留原来的 ZIP，填入它的绝对路径和发行页公布的 SHA-256。Claude Code 用户把参数换成 `-Agent claude-code`。安装器会为这个版本准备一个专用 Python 环境，第一次准备依赖可能需要联网。

```powershell
.\install.ps1 -Agent codex -Archive '<ZIP 的绝对路径>' -Sha256 '<SHA-256>'
```

按提示选择已有的工程目录和一个单独的输出目录。装好后开一个新会话，做[首次工具验证](#首次工具验证)。

## 首次工具验证

启用插件后，在能启动本地 MCP 的会话里发送下面这句话。查询随包资料不需要工程文件。

> 请使用千星奇域插件查询服务端「创建实体」节点，列出输入和输出端口，并说明它的用途和资料来源。

如果 `nodes_lookup` 找到了服务端节点，并列出下面这些端口，说明工具已经连通。

- 输入为「流程入」「目标GUID（GUID）」和「单位标签索引列表（整数列表）」。
- 输出为「流程出」。

这个节点按 GUID 创建场景中预先摆好的实体。`source` 指向随包的编译器定义，`port_evidence` 记录了插件按 7.1 版资料校准的两项输入。 [官方《执行节点》](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhw66orrrfkm)

接下来可以跟着[创作者教程](../samples/creator-demos/README.md)做。要处理关卡或素材时，先[授权工程目录](runtime-environment.md#连接-mcp-或切换工程)。工具没连上的话，先做[安装自检](#安装自检)。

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

其他客户端连不上工具时，在 Windows PowerShell 里进入要检查的插件目录：

- 客户端自己安装的副本：从 MCP 日志里找到 `scripts\mcp_launcher.cjs` 的路径，往上两级就是插件目录。
- 用 PowerShell 登记的插件：在[安装记录](runtime-environment.md#复用-powershell-安装器配置的环境)的 `current.home` 下找 `miliastra-wonderland` 子目录。

然后运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-install.ps1
```

能运行 Node 的话，也可以直接执行 `node .\scripts\mcp_launcher.cjs --check`。

自检会核对启动文件、Node.js、现有 Python 的版本和依赖，以及 PATH 上的 uv。如果只有 uv 可用，可以先[准备 Python 环境](runtime-environment.md#提前准备-python-环境)。按报告处理好问题后，重启客户端再[验证工具](#首次工具验证)。

自检用的是当前终端的 PATH 和环境变量。如果客户端单独配置了 Python 或运行绑定文件，自检的终端里也要设成同样的值。 [启动时怎么选 Python](runtime-environment.md#启动时选择-python)

还是不行的话，按现象或报错代码查[常见问题与报错](troubleshooting.md)。
