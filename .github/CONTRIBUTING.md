# 参与贡献

欢迎报告问题、补充资料和样例、纠正文档或提交代码。使用问题和创作交流可以直接去[讨论区](https://github.com/savormundane/miliastra-wonderland-plugin/discussions)。请遵守[社区行为准则](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/.github/CODE_OF_CONDUCT.md)。提议新功能前，先看看[构想](../VISION.md)。

- **报告问题**。先搜已有条目，再附上插件版本、客户端和安装方式、预期结果、实际报错和最小复现。工具连不上时，附上[安装自检](../docs/installation.md#安装自检)里失败的那一项。上传日志、截图和工程前，去掉账号、令牌和私人数据。 [Issues](https://github.com/savormundane/miliastra-wonderland-plugin/issues) · [私密安全报告](SECURITY.md)
- **补充资料或样例**。指出条目和适用范围，附官方页面和适用版本，或者可以公开复查的原生样本。写明复现步骤和实际完成的检查。 [平台资料维护](../docs/contributing/platform-maintenance.md) · [公开样例](../samples/creator-demos/README.md)
- **提交改动**。没有写入权限时先 Fork。从最新的 `dev` 建分支，向本仓库的 `dev` 提交 PR。`main` 只在发版时更新。PR 说明行为或文档的改动，列出实际执行的检查和结果。平台规则、写入范围或上游依赖有变化时，附上来源和版本。 [工作原理](../docs/how-it-works.md) · [源码索引](../scripts/README.md) · [本地开发与检查](../docs/contributing/development.md)

## 提交前

在仓库根运行下面两条检查，再按[改动范围](../docs/contributing/development.md#按改动选检查)补跑对应测试。

```powershell
python -B scripts/check_repository.py
python -B scripts/check_public_scope.py --index
```

- **公开范围**。新文件按用途和许可逐项审查后，才加入[公开文件清单](../public-files.txt)，清单按路径排序。个人协作规则、真实配置、原始日志和私有工程放在源码目录之外。提交前再看一遍暂存差异和提交身份。 [分发内容核对](../docs/contributing/maintenance.md#分发内容核对)
- **变更记录**。面向创作者的行为变化写进 [CHANGELOG](../CHANGELOG.md) 的 `Unreleased`，不影响创作者的内部改动不用写。
