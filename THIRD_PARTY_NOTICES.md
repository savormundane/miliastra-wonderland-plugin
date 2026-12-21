# 第三方声明

本项目自有代码采用 GPL-3.0-only。第三方代码、资料和素材适用各自声明的权利和许可。

## 随包代码

| 内容 | 来源与许可 | 本项目中的使用 |
| --- | --- | --- |
| Ayaya | [上游](https://github.com/AyayaXiaowang/Ayaya_Miliastra_Editor)，[GPLv3](vendor/ayaya/LICENSE) | 选定的无界面子集；修改和文件摘要见 [NOTICE](vendor/ayaya/NOTICE.md)与 [VENDORED](vendor/ayaya/VENDORED.json) |
| Beyond | [上游](https://github.com/1475505/miliastra-beyond-simulator)，[GPL-3.0-only](vendor/beyond/LICENSE) | 无界面预览源码。上游提交见[修订锁](scripts/beyond-revision.json)，随包文件及其校验值见[bundle](vendor/beyond/bundle.json) |
| luaparse | Oskar Schöldström，[MIT](vendor/luaparse/LICENSE) | Lua 语法解析器 |
| miliastra-lua-api | haminpants，[上游](https://github.com/haminpants/miliastra-lua-api)，[MIT](vendor/miliastra-lua-api/LICENSE) | 客户端 Lua API 类型注解，供可选的 LuaLS 类型检查使用；上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-lua-api/SOURCE.json) |
| Miliastra-toolbox-primitive-shape | LiuL，[上游](https://github.com/duduk233/Miliastra-toolbox-primitive-shape)，[MIT](vendor/miliastra-primitive-shape/LICENSE) | 经典与超限两种 GIA 模式互转的脚本，原样随包；上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-primitive-shape/SOURCE.json) |
| Miliastra-image-editor-webui | LiuL，[上游](https://github.com/duduk233/Miliastra-image-editor-webui)，[GPL-3.0](LICENSE) | 界面素材组 GIA 的生成脚本（图片模式）及其模板，原样随包；上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-image-editor/SOURCE.json) |
| miliastra-2d-lua-skill | HarukaTea，[上游](https://github.com/HarukaTea/miliastra-2d-lua-skill)，[MIT](vendor/miliastra-2d-lua-skill/LICENSE) | 界面图片和音效索引（两份压缩表），原样随包，供资源搜索使用；上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-2d-lua-skill/SOURCE.json) |
| qianxing-pintu-algorithm | 幻萌，[上游](https://github.com/333zzz33364/qianxing-pintu-algorithm)，[MIT](vendor/qianxing-pintu-algorithm/LICENSE) | 圆角矩形、胶囊和多边形拆分成基础图形的几何脚本，原样随包；未打包其图标模板和配方。上游提交及文件校验值见 [SOURCE.json](vendor/qianxing-pintu-algorithm/SOURCE.json) |
| genshin-ugc-webui | zmy15，[上游](https://github.com/zmy15/genshin-ugc-webui)，[MIT](vendor/genshin-ugc-webui/LICENSE) | HTML/CSS 风格的客户端 Lua 界面库、示例页面和说明，原样随包；上游提交及文件校验值见 [SOURCE.json](vendor/genshin-ugc-webui/SOURCE.json) |
| miliastra-gil-toolkit | azkbzxf，[上游](https://github.com/azkbzxf/miliastra-gil-toolkit)，[MIT](vendor/miliastra-gil-toolkit/LICENSE) | GIL 解析脚本，原样随包，用于读取节点图布局；上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-gil-toolkit/SOURCE.json) |
| UGC-File-Generate-Utils | luern0313，[上游](https://github.com/luern0313/UGC-File-Generate-Utils)，[Apache-2.0](vendor/ugc-file-generate-utils/LICENSE) | 方块颜色表和颜色匹配脚本，原样随包，用于图片转像素方块；上游提交及文件校验值见 [SOURCE.json](vendor/ugc-file-generate-utils/SOURCE.json) |
| genshin-miliastra-mcp 物件目录 | 8itlab，[上游](https://github.com/8itlab/genshin-miliastra-mcp)，[MIT](vendor/genshin-miliastra-mcp-models/LICENSE)；基础目录来自 qianxing-format-docs，CC BY 4.0 | 物件模板 ID、名称、分类和尺寸记录，原样随包，用于查找布景模型；上游提交及文件校验值见 [SOURCE.json](vendor/genshin-miliastra-mcp-models/SOURCE.json)，游戏素材权利归米哈游 |
| miliastra-crazyworld-3d-modeling | FurinaWai77，[上游](https://github.com/FurinaWai77/miliastra-crazyworld-3d-modeling)，[GPL-3.0](vendor/miliastra-crazyworld/LICENSE)；内含 geometrize 的 [MIT 声明](vendor/miliastra-crazyworld/licenses) | 白盒建模技能：建模方法、设计指南、实测尺寸和不依赖 Blender 的场景搭建脚本，原样随包；未打包 README、测试和大部分展示图。上游提交及文件校验值见 [SOURCE.json](vendor/miliastra-crazyworld/SOURCE.json) |
| Genshin-Impact-UGC-File-Converter | にゃが，[MIT](vendor/ayaya/LICENSES/Genshin-Impact-UGC-File-Converter.MIT.txt) | Ayaya 保留的转换器版权声明 |
| genshin-ts | josStorer，[MIT](vendor/ayaya/LICENSES/genshin-ts.MIT.txt) | Ayaya 定义与报告相关来源 |
| NodeEditorPack | Wu-Yijun，[MIT](vendor/ayaya/LICENSES/NodeEditorPack.MIT.txt) | Ayaya 节点定义相关来源 |
| perfectPixel | theAmusing，[MIT](vendor/ayaya/LICENSES/perfectPixel.MIT.txt) | Ayaya 保留的图像处理相关声明 |

第三方模块的版权、许可证文本及原始头注释保留。GPL 代码使用和分发应遵循其源码及通知义务；参考过一个项目不表示它的所有实现都被打包。Beyond 随包保留无界面预览的 Lua 执行、控件布局、场景和信号、GIA 读写及 Canvas 绘制源码。Lua 执行使用上游的 Lua 5.3.6 WebAssembly 构建，模块静态链接的第三方代码及其许可全文见 [NOTICE](vendor/beyond/client/lua-runtime/wasm/NOTICE.txt)，构建源码随包保留在同一目录。依赖版本和原始文件摘要见 [PUBLIC_SOURCES.json](PUBLIC_SOURCES.json)。

## GEIMG 资料

没空放肆授权以 MIT 许可分发随包的 GEIMG 手册、知识快照及拟 L2D 案例中由作者提供的正文、脚本和模板。授权由插件维护者取得，适用文件以 [PUBLIC_SOURCES.json](PUBLIC_SOURCES.json) 的 `licensed_files` 为准。拟 L2D 的文件名与章节对应上游案例，随包文件以本地摘要标识。 [GEIMG Wiki](https://docs.lumkfs.cn/GEIMG-WIKI/) · [拟 L2D 案例](https://docs.lumkfs.cn/GEIMG-WIKI/EG-L2D/) · [MIT 许可全文](references/assets/geimg/LICENSE.txt)

## 平台资料来源

| 内容 | 已知来源 | 当前状态 |
| --- | --- | --- |
| 客户端控件 API | [相关官方页面](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhtakr07vej4) | 随包索引记录接口签名、权限和枚举。原整理稿的再分发许可待核，已从新版移出。 |
| 奇匠学院平台资料 | 米哈游；[Miliastra-knowledge](https://github.com/1475505/Miliastra-knowledge) | 随包记录版本、原始链接、校验值、常用规则说明与必要的结构化数据。原文和版本镜像已从新版移出。 |

移出的文件和原校验值见 `excluded_unverified_files`。对第三方资料的许可声明以对应来源为准。 [来源清单](PUBLIC_SOURCES.json)

## 参考研究

内置的[音效与特效图鉴](references/platform/resource-catalogue.md#查询音效特效和界面图片)筛选并归一化了 8itlab 和贡献者采集的面板名称、编号、类别及标示时长。目录保留固定提交、来源与版本依据。随包内容为文字观察，米哈游保留音频、图像和游戏素材的权利。 [上游第三方声明](https://github.com/8itlab/genshin-miliastra-mcp/blob/70470757d6fcb319c5afec13b178c87f2d8d54b3/THIRD_PARTY_NOTICES.md) · [上游 MIT 许可](references/platform/8itlab-MIT.txt)

`native_audit` 的交叉引用提示和编辑器上限沿用 [miliastra-search](https://github.com/klee-windtrace/miliastra-search/tree/d264ea5695ae508ed67434a97e761a2f40a8099d) 的规则名称、判定方式和游戏 7.1.0 上限数值，在本插件的原生模型上重新实现，未打包其代码。miliastra-search 采用 0BSD 许可。 [上游许可](https://github.com/klee-windtrace/miliastra-search/blob/d264ea5695ae508ed67434a97e761a2f40a8099d/LICENSE) · [本插件实现](scripts/miliastra/native/lint.py)

预览里官方物件的轮廓和颜色（`scripts/scene-model-looks.json`）由 `scripts/model_looks.py` 从 genshin-miliastra-mcp 在编辑器里实拍的物件缩略图量得（[上游目录](https://github.com/8itlab/genshin-miliastra-mcp/tree/70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene/thumbs)，MIT）。随包的只有每种物件八段宽度和颜色的数值，不含缩略图本身；缩略图和游戏素材的权利归米哈游。

白盒元件 GIA（`scene model`）的记录结构对照了 [miliastra-3d-model-to-gia](https://github.com/Interverse/miliastra-3d-model-to-gia/tree/29932424a31e69104a109a94509f330e74866f01/reference-samples) 公开的编辑器导出样本，以及 [miliastra-crazyworld-3d-modeling](https://github.com/FurinaWai77/miliastra-crazyworld-3d-modeling/tree/98f0f7709376951dde9bfc4ba67ee86de717d7b6) 离线导出器的字段说明（二者均为 GPL-3.0；疯狂世界的建模技能另行随包，见上表）。自定义颜色记录和白盒形状尺寸参考 genshin-miliastra-mcp 的 `shapes.mjs` 与 `shape-render.mjs`（MIT）。插件的写入、回读和软件草图为独立实现，未随包上述代码。

感谢 [genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp)与 [genshin-miliastra-file-format](https://github.com/script-1024/genshin-miliastra-file-format)。本节仅表示研究参考，不声称打包了它们完整的代码或获得额外许可。

## 随包 Node 依赖

| 包 | 版本 | 包声明的许可证 | 随包许可文件 |
| --- | --- | --- | --- |
| @napi-rs/canvas | 0.1.100 | MIT | [LICENSE](vendor/beyond/node_modules/@napi-rs/canvas/LICENSE) |
| @napi-rs/canvas-win32-x64-msvc | 0.1.100 | MIT | 参见包元数据及所属上游许可 |
| long | 5.3.2 | Apache-2.0 | [LICENSE](vendor/beyond/node_modules/long/LICENSE) |
| protobufjs | 8.7.2 | BSD-3-Clause | [LICENSE](vendor/beyond/node_modules/protobufjs/LICENSE) |

Python 依赖按安装器的锁文件安装，适用各自的许可。 [依赖锁](scripts/runtime-requirements.lock)

分发变更、移出条目的原 SHA-256、随包 Node 版本与许可文件路径由来源清单登记。 [PUBLIC_SOURCES.json](PUBLIC_SOURCES.json) · [上游维护与发行](docs/contributing/maintenance.md)

如需更正署名、来源或许可记录，请通过仓库 Issue 提供对应文件和依据。
