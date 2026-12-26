# 运行环境

插件的本地工具要用到三样东西：一个工程目录和一个输出目录，一个装好依赖的 Python，做界面预览时还要 Canvas 组件。插件 MCP 和命令行（CLI）用的是同一套本地工具和同一套查找规则。

[安装指南](installation.md) · [运行要求](installation.md#运行要求) · [本地 MCP 服务](mcp.md)

## 连接 MCP 或切换工程

查随包的节点、API、平台文档和资源不需要工程目录。读写本机文件的工具会按下面的顺序决定用哪个工程目录、结果存到哪里。手动连接 MCP 见[启动与客户端配置](mcp.md#依赖与启动)。

| 目录 | 选择顺序 |
| --- | --- |
| 工程 | CLI 参数或 `MILIASTRA_WONDERLAND_PROJECT_ROOT` → 会话通过 MCP Roots 提供的已授权目录 → [运行绑定](#运行绑定文件-runtimejson)的 `project_root`。多个已授权目录时，用输入的绝对路径选定其中一个。 |
| 输出 | CLI 参数或 `MILIASTRA_WONDERLAND_OUTPUT_ROOT` → 适用于该工程的 `output_root` → 插件数据目录下按工程生成的 `outputs` 子目录。只读任务可省略。 |

插件数据目录优先使用客户端提供的插件数据目录，其次使用安装根目录。调用 `doctor` 可查看选中的目录、配置来源及缺失项。 [文件路径约定](mcp.md#文件路径和校验值)

Codex 只把固定的几项系统变量传给插件，终端里设的变量到不了插件。用 Codex 时把工程和输出目录写进下面的 `runtime.json`，再用 `doctor` 核对选中的工程和输出目录。

### 运行绑定文件 runtime.json

客户端不提供 MCP Roots，或者想固定解释器和工程目录时，用 UTF-8 保存下列 JSON 并替换绝对路径。手动指定的输出根目录需预先创建，并与工程目录和插件源码互不包含。用不到的字段可以省略。

```json
{
  "schema": 1,
  "python": "C:\\千星环境\\Scripts\\python.exe",
  "project_root": "C:\\千星工程",
  "output_root": "C:\\千星输出"
}
```

客户端不把终端里的环境变量传给插件时（例如 Codex），代理和其他插件设置写进 `environment`。启动器只补上客户端没传来的那几项，可填 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY`、`MILIASTRA_WONDERLAND_INSTALL_ROOT`、`MILIASTRA_WONDERLAND_LUALS`、`MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT`、`MILIASTRA_WONDERLAND_MCP_TIMEOUT_SECONDS` 和 `MILIASTRA_WONDERLAND_MCP_BUILD_TIMEOUT_SECONDS`。解释器和两个目录用上面的字段。

```json
{
  "schema": 1,
  "project_root": "C:\\千星工程",
  "environment": {"HTTPS_PROXY": "http://127.0.0.1:7890"}
}
```

将文件保存到客户端分配的插件数据目录，或用 `MILIASTRA_WONDERLAND_RUNTIME_CONFIG` 指明绝对路径。无客户端数据目录时，工具可从安装根目录读取 `runtime.json` 的工程设置。要让启动器也读取该文件的解释器设置，显式指定该配置文件。

修改 `project_root` 或 `output_root` 后，下一次工具调用读取新值。修改解释器或启动环境变量后需重新启动客户端。用 `doctor` 核对 `python_executable` 和 `project_context`，再挑一个工程文件做只读检查。

### 从终端启动客户端

从工程目录启动客户端。会话支持 MCP Roots 时可直接选择并授权当前目录，否则配置上面的 `runtime.json`。终端中的环境变量需由客户端传给 MCP 子进程，可参考 [Codex 手动配置示例](mcp.md#调整客户端超时)。

## 启动时选择 Python

客户端用 Node 运行 `scripts/mcp_launcher.cjs`。设了 `MILIASTRA_WONDERLAND_PYTHON` 时，启动器只检查该绝对路径。否则按以下顺序检查解释器的版本、架构和依赖。

1. 运行绑定中的 `python`。
2. `VIRTUAL_ENV` 指向的虚拟环境。
3. Windows 安装根目录内各版本保留的 Python。跳过无法读取或不是目录的版本位置。
4. 由 `--setup` 或上一次自动准备的环境。Windows 使用安装根目录下的 `env\<uv.lock 摘要>`，Linux 使用 `env/linux-x64/<uv.lock 摘要>`。
5. Windows 查找 PATH 上的 `python.exe` 和 `py.exe`。Linux 依次查找 `python3` 和 `python`。

启动器给直接指定或在运行绑定中填写的 Python 最多 15 秒检查版本和导入依赖，自动查找时每次探测最多 5 秒。如果自检报告 `ETIMEDOUT`，可在系统负载降低后重跑自检。如果自检报告具体的依赖版本或导入错误，请核对指定的解释器和依赖。

以上都不可用时，启动器通过 PATH 上的 uv 在安装根目录内准备锁定环境。Windows 默认根目录为 `%LOCALAPPDATA%\Miliastra Wonderland`。Linux 使用 `$XDG_DATA_HOME/miliastra-wonderland`，未指定绝对路径时使用 `~/.local/share/miliastra-wonderland`。可通过 `MILIASTRA_WONDERLAND_INSTALL_ROOT` 改为其他绝对路径。本地没有依赖缓存时需要联网。 [安装自检](installation.md#安装自检) · [uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)

## 提前准备 Python 环境

第一次启动容易因为准备依赖而超时。可以先在插件目录运行下面的命令，把 Python 环境准备好，再打开客户端。如果改过安装根目录，准备环境和启动客户端时要用同一个路径。

```powershell
node scripts/mcp_launcher.cjs --setup
```

### 使用 PyPI 镜像

国内网络下载慢时可以用镜像。uv 的锁文件里记着依赖来源，换了下载源后 `--locked` 可能报告锁文件需要更新。这时可以改用随包的依赖清单，从镜像安装同版本的 wheel 并校验 SHA-256。下面以清华镜像和已安装的 CPython 3.12 x64 为例。 [uv 锁定规则](https://docs.astral.sh/uv/concepts/projects/sync/#checking-the-lockfile) · [pip 哈希校验](https://pip.pypa.io/en/stable/topics/secure-installs/) · [清华 PyPI 镜像](https://mirrors.tuna.tsinghua.edu.cn/help/pypi/)

```powershell
$miliastraVenv = Join-Path $env:LOCALAPPDATA 'Miliastra Python'
py -3.12 -m venv $miliastraVenv
$miliastraPython = Join-Path $miliastraVenv 'Scripts\python.exe'
& $miliastraPython -m pip install --require-hashes --only-binary=:all: `
  -r .\scripts\runtime-requirements.lock -i https://pypi.tuna.tsinghua.edu.cn/simple
```

安装成功后，将 `$miliastraPython` 的实际路径填入[运行绑定](#运行绑定文件-runtimejson)的 `python`，或在客户端给 MCP 启动器设置 `MILIASTRA_WONDERLAND_PYTHON`。镜像须提供锁定的版本和当前平台的 wheel。Linux 虚拟环境使用 `bin/python`，可以用同一份依赖清单安装。

<a id="beyond-首次下载代理"></a>

## 预览组件首次下载

Windows x64 从项目发布页获取 Canvas ZIP，Linux x86_64（glibc）从 npm 获取对应的原生包。两者都验证归档和解包后的文件摘要，按归档摘要分开缓存。Linux 预览另从 Noto CJK 项目获取固定版本的思源黑体（Noto Sans SC），同样校验后缓存；已用 `QXQY_FONT_PATH` 或 Beyond 字体设置指定字体时不下载。已缓存的组件可离线使用。云端无桌面时用 `simulate preview` 生成软件预览。

首次运行挂载脚本的预览时，插件会查找本地 Canvas 组件，缺少时按版本下载。可在启动客户端前设置 `HTTPS_PROXY`、`HTTP_PROXY` 或 `NO_PROXY`，由客户端传给 MCP；客户端不传时写进 [`runtime.json`](#运行绑定文件-runtimejson) 的 `environment`。如果主机与容器的代理地址不同，请检查进程收到的大小写两组代理变量。若已解包对应版本的 Canvas 文件，可将 `MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT` 设为其绝对路径。目录内的相对路径和 SHA-256 以[锁定清单](../vendor/beyond/native-canvas.json)为准。

## 只用 CLI

在包含 `pyproject.toml` 与 `uv.lock` 的插件目录执行。uv 按锁文件准备依赖，已有具备依赖的 Python 可以直接运行 `scripts/qianxing.py`。

```powershell
uv run --locked --no-build python -B .\scripts\qianxing.py --help
```

### 复用 PowerShell 安装器配置的环境

默认版本目录为 `%LOCALAPPDATA%\Miliastra Wonderland\versions\<Agent>\<版本>`。安装时使用过 `-Root` 的话，以当时指定的位置为准。

| 版本目录内的路径 | 用途 |
| --- | --- |
| `miliastra-wonderland\scripts\qianxing.py` | 统一命令行入口。 |
| `runtime\Scripts\python.exe` | 安装器已配置的专用 Python。 |
| `runtime.json` | 记录 Python、项目目录和输出目录的绑定。 |

下面的命令从 Codex 的安装记录读取 Python 和 CLI 路径。Claude 将 `codex.json` 改为 `claude-code.json`。使用过 `-Root` 时，将 `$miliastraInstallRoot` 改为实际安装根目录。

```powershell
$miliastraInstallRoot = Join-Path $env:LOCALAPPDATA 'Miliastra Wonderland'
$miliastraState = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $miliastraInstallRoot 'codex.json') | ConvertFrom-Json
$miliastraPython = $miliastraState.current.python
$miliastraCli = Join-Path $miliastraState.current.home 'miliastra-wonderland\scripts\qianxing.py'
& $miliastraPython $miliastraCli --help
```
