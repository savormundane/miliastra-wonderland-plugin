# 上游维护与发行

[工作原理](../how-it-works.md#随插件运行的上游组件)说明各上游组件的职责，本页负责上游修订、候选打包和正式发行。

## 更新上游

| 随包内容 | 基线和来源 | 回归入口 |
| --- | --- | --- |
| Ayaya 无界面工具链 | [VENDORED.json](../../vendor/ayaya/VENDORED.json) 记录选入文件和摘要，[NOTICE](../../vendor/ayaya/NOTICE.md) 记录裁剪与修改 | [图编译与 GIL 写回](development.md#按改动选检查) |
| Beyond 本地预览 | [修订锁](../../scripts/beyond-revision.json) 绑定上游提交和本地清单，[bundle.json](../../vendor/beyond/bundle.json) 记录运行文件和摘要 | [按钮预览和诊断](development.md#按改动选检查) |
| Canvas 原生资产 | [native-canvas.json](../../vendor/beyond/native-canvas.json) 绑定下载包和包内文件的 SHA-256 | [分发内容核对](#分发内容核对) |
| 平台资料及第三方参考 | [PUBLIC_SOURCES.json](../../PUBLIC_SOURCES.json) 记录来源、许可和当前分发差异 | [平台资料维护](platform-maintenance.md) |

1. 固定目标上游版本或提交，读取当前锁与本地改动记录，明确本次需要的模块和数据。
2. 在独立目录准备变更。核对保留的许可证和必要源码，比较已用的导入、格式样本和输出合同。不能确认用途的输入或依据应保留并注明。
3. 合并后登记新的文件摘要及变更依据。已有资料路径失效时，更新引用和来源清单。运行受影响的专项和真实产物对照，再做成品安装或解包核验。

Ayaya 更新保留节点定义和编译器所需的内置样本。重新准备无界面子集时，需要把既有的节点编译、声明读取、写回保护和输出范围逐项核对。Graph Code 的读取、单独 GIA、GIL 写回及实际 MCP 构建须分别复测。 [编译接入](../../scripts/ayaya_bridge.py)

### Beyond 源码修订

本地保留两项与素材有关的修订。定时预览以帧数乘固定步长计算观察时刻，覆盖 30 fps 下的半秒和整秒边界。富文本布局在相同字体下复用度量，仍测量整段文本以保留字距和换行。同步上游时可用翠鸟样例独立核对像素与测量次数：相同的 115 个文本框在这次 Windows 对照中由 7,164 次 `measureText` 降至 568 次，预览 PNG 和布局 JSON 字节一致。 [素材样例](../../samples/creator-demos/png/README.md#翠鸟胸针)

本地修订已有的 Beyond JavaScript 时，先编辑源码，再生成候选清单。将命令中的文件换成本次修改路径，待审目录使用源码外的新目录。

```text
python -B scripts/prepare_beyond_revision.py studio/play/session.js --reason "说明本次维护变更" --out ../beyond-review
```

核对生成的 `vendor/beyond/bundle.json`、`scripts/beyond-revision.json` 和 `PUBLIC_SOURCES.json`，审阅后与源码一并提交。新上游基线、文件增删或依赖变更时，先重新确定无界面运行文件，再登记摘要和来源。用按钮样例及专项测试核对渲染、Lua 失败诊断、控件树和连续交付。 [源码入口](../../scripts/beyond_worker.mjs) · [预览指南](../../references/workflows/beyond-backend.md)

## 分发内容核对

提交中的文件名必须与 [公开文件清单](../../public-files.txt)一致。清单只登记经审查的路径。检查器同时拦截凭据和本机路径的常见形态，人工负责核对用途、隐私与许可。仅用已验证的提交准备正式分发。 [提交前检查](../../CONTRIBUTING.md)

许可待核时，CI 仍在 Windows 运行器内构建候选并检查 ZIP。公开工件上传、依赖该工件的 DSH 验收，以及正式发布暂停。已移出新版的原文记录在 `excluded_unverified_files`，公开树和归档核对路径及校验值。

- **可移植 Windows ZIP 和 Cordis 包**。共有排除规则来自 [distribution.json](../../distribution.json)。规则变化后运行 `python -B scripts/marketplace_release.py` 同步生成的文件。Cordis 打包会把实际文件清单和字节与预期源文件逐项核对，漏收文件即报错。 [npm 收录规则](https://docs.npmjs.com/files/package.json/#files)
- **Windows ZIP**。从候选产出，核对完整性、根目录清单、四个 Skill、许可证及锁定的 Canvas 模块和 ICU 数据。在空目录解包，用成品做启动自检、MCP 节点查询和 Beyond 软件预览。用户的安装入口见安装指南。 [本地安装](../installation.md#本地安装)
- **Git 市场与 Cordis**。以对应提交的文件核对市场声明和依赖。DSH 验收从发行候选下载同一份 TGZ，核对提交、版本和 SHA-256 后安装并调用 MCP。变更 Canvas 或下载链路时，另测首次获取、校验与离线缓存复用。 [运行环境](../runtime-environment.md)
- **来源记录**。被移出的上游文件、保留的依赖及许可证以机器清单为准。发行材料核对实际分发内容。 [来源清单](../../PUBLIC_SOURCES.json) · [第三方声明](../../THIRD_PARTY_NOTICES.md)

## 定版与发行

先在本地汇总改动，再推送候选。草稿 PR 运行仓库、发布逻辑和工作流检查，转为可审阅时触发完整 CI。普通 PR 和 `main` 仍执行完整检查。每周额外覆盖旧版 DSH、最新 alpha 和节点图便携重建。修改导出器或重建逻辑时，可在本地设置 `MILIASTRA_TEST_GRAPH_REBUILD=1` 运行 `test_release_behaviors.py` 中的 `test_portable_graph_reuses_export_time_and_checks_exact_bytes`。

根目录 `plugin.json` 是发行版本的来源。确认目标版本和 `Unreleased` 内容后，在以远端 `main` 为基线的任务分支运行以下命令。它同步插件与 npm 清单、安装器、版本链接，并将待发行条目归入指定版本。

```powershell
python -B scripts/prepare_release.py --set-version 1.3.2
```

### 从已验证的提交发布

1. **合入版本变更。** 若最后一个功能 PR 合并前已确定要发布，可把定版文件放进同一个 PR。功能已合入时，单独提交定版差异。版本已经同步的提交可以直接进入下一步。
2. **核对 main 的 [CI](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/.github/workflows/ci.yml)。** Windows 回归与打包并行。成品检查通过后，DSH 在三个固定版本上安装同一份 TGZ 并调用工具。等整轮 CI 成功后，查看该提交的 `release-candidate` 工件和 `release-review.json`。PR 工件仅用于验收改动。
3. **运行 [Release](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/.github/workflows/release.yml)。** 选择 `main`，填写清单中的版本，勾选 `publish` 才会发布。工作流先按完整提交号查找同仓库、同版本的成功构建，锁定运行和工件 ID，核对 ZIP、TGZ、发行说明及 SHA-256。只需预检时，保持 `publish` 未勾选。两种方式都复用 CI 工件。
4. **核对公开结果。** 检查标签指向、GitHub 下载件、npm 版本与 `latest`。GitHub 先验证草稿附件再公开，npm 使用可信发布。客户端安装、软件预览、编辑器导入和游戏内运行分别记录。

### 中断与恢复

- **找不到工件。** 确认该提交的 CI 已成功且允许分发。工件保留 7 天。过期后可在同一提交仍为 `main` 时手动运行 CI，再运行 Release。工作流拒绝使用其他提交、PR、定时任务和未通过的构建。
- **发布中断。** 先核实已公开内容，再重跑失败的任务。标签必须指向原提交，附件必须与原候选一致。npm 版本、下载地址和 `latest` 可能先后可用。短暂的 404 会自动重查，校验值或发布来源不符则停止。
- **单独恢复 npm。** 仅在 GitHub 版本已公开时使用。运行 Release，开启 `publish`，在 `npm_candidate_run` 填原 **CI** 运行 ID。旧流程若由 Release 自行构建，则填原 Release 运行 ID。需保留该次工件，且当前清单版本仍与目标版本一致。工作流另核对标签和 GitHub 公开 ZIP 的摘要。

### 首次连接 npm 可信发布

使用 npm 包的维护者账号，在 `dsh-miliastra-wonderland` 的 **Settings → Trusted publishers** 新增 GitHub Actions 发布者。

| 设置 | 值 |
| --- | --- |
| Organization / user | `savormundane` |
| Repository | `miliastra-wonderland-plugin` |
| Workflow filename | `release.yml` |
| Environment | `npm` |
| Allowed action | `Allow npm publish` |

GitHub **Settings → Environments** 中的 `npm` 环境将部署分支限定为 `main`。工作流通过 OIDC 取短期授权，无需配置 npm token。npm 包已存在，首次绑定还需在两天内完成一次成功的正式发布，宜在下一版即将发布时配置。预检无需 npm 绑定。 [npm 可信发布](https://docs.npmjs.com/trusted-publishers/)

npm 会将账户邮箱写入公开 Registry 元数据。用专门供项目公开的地址维护 npm 账户。在 GitHub **Settings → Secrets and variables → Actions → Secrets** 中设置仓库级 Secret `NPM_PUBLIC_CONTACT_EMAIL`，填入维护者批准公开的邮箱。新版本公开后核对来源字段、可信发布证明和维护者联系信息。历史版本中同一维护者已公开的地址按继承处理，新增地址须与批准值一致。 [npm 账户资料](https://docs.npmjs.com/managing-your-profile-settings/) · [历史元数据说明](https://docs.npmjs.com/threats-and-mitigations/#by-registering-an-expired-email-domain)

更新依赖锁时，在仓库根运行以下命令。

```text
uv lock
uv export --locked --no-dev --no-emit-project --no-header --format requirements-txt --output-file scripts/runtime-requirements.lock
```
