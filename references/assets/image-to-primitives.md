# 图片转图元

一张 PNG 可以由实心图片框拼成，也可以用彩色文本框按行绘制。先指定界面中的显示宽高与剩余控件数，用同一份报告比较两种模板，再生成能直接挂到客户端容器的 Lua。 [翠鸟实物对照](../../samples/creator-demos/png/README.md#翠鸟胸针)

## 界面还容得下多少个控件

奇匠学院《编辑项范围限制》列出三项上限。单次玩家屏幕内可显示的界面控件最多 10,000 个，单个界面控件组内的界面控件最多 1,000 个，自定义控件模板最多 2,000 个。同一模板可创建多个实例，每个可见的图片框或文本框都占用同屏额度，模板定义只占一项。向编辑器控件组添加内容时还需计算组内余量。客户端 Lua 动态创建的实例按同屏数量核算。 [官方《编辑项范围限制》](https://act.mihoyo.com/ys/ugc/tutorial/detail/mh74ae9fsg8i)

从关卡最繁忙的画面数起，将挂载容器和其他同时显示的界面计入 `screen_used`。用 `screen_budget` 给整个界面设定低于官方上限的目标，`reserve` 给弹窗和动画峰值留出空间。工具把剩余额度除以同屏份数 `instances` 并向下取整。涉及向编辑器控件组添加内容时再填 `group_used`，组内和屏幕两种余量取较小值。这些字段放入 `control_context`。也可直接传 `max_controls` 指定或进一步限制每份额度。 [两档余量的翠鸟样例](../../samples/creator-demos/png/README.md#翠鸟胸针)

缺少关卡计数时可先按 96 个控件以内离线试算。挂载前用目标关卡的实际余量选定方案，再在预计的同屏数量下试玩，检查画面和帧率。

## 单张 PNG 试算与生成

1. 在已授权的工程目录准备 PNG，给 `asset_preview` 传入 `input`、新的 `output`、`display: [宽, 高]` 和可新增控件数。`target="compare"` 在同一份报告里试算图片框和文本框。如果只准备了一种模板，使用 `rectangles` 或 `text`。
2. 按界面中的实际大小查看原图和候选。**图片框**适合大色块、轮廓和需要逐块控制的元素。**彩色文本行**能用一个框保留一行中的多个颜色，适合细线、渐变与纹理。报告的 `by_template.image` 和 `by_template.textbox` 分别给出该预算下可用的首选，超出约束的类型不列入。留意控件数和文本大小。打开候选的 `display_preview` 看目标尺寸，`difference` 看哪些像素会变。文本候选的这两张图反映编码的颜色，字形的实际表现要看挂载截图。
3. 给 `asset_generate` 传同一 `input`、试算返回的 `inputs_sha256.input`（作为 `sha256`）、`report.json` 的绝对路径及其 `outputs_sha256["report.json"]`（作为 `report_sha256`）。从报告复制确切的 `candidate`，选一个新的输出目录。生成时会核对源图、选定候选的控件数与预览图。原图或报告有修改时重新试算。
4. 希望直接挂载时，另传实际关卡的 `template_index`。矩形候选使用可着色的白色实心图片模板，`rgba-rows` 使用文本框模板。加 `preview=true` 可在对话里查看这份脚本画出的成品，再将 `mounted.lua` 挂在客户端容器上。最终的模板外观、字体及同屏帧率由游戏环境确认。 [图片模板设置](../../samples/creator-demos/png/README.md#准备一个挂载节点和图片模板) · [文本模板与字体校准](rich-text-assets.md)

## 单张素材的命令行

从插件根目录运行。下面以显示尺寸 96 × 96、每份最多新增 120 个控件为例，`NAME` 取自本次报告。要同时取得挂载脚本与成品截图，在生成命令末尾加 `--template-index 模板索引 --preview`。

```text
python scripts/qianxing.py assets preview SOURCE.png --target compare --display 96 96 --max-controls 120 --out NEW_PREVIEW
python scripts/qianxing.py assets generate --from-preview NEW_PREVIEW/report.json --candidate NAME --out NEW_DIRECTORY
```

| 候选 | 什么时候值得看 |
| --- | --- |
| `grid-…` | 规则点阵或需要调色板的图标。按不同网格和色数试算，同色连续像素合并为矩形。 |
| `adaptive-rects` | 给轮廓、细节和透明边缘较多的地方多分配矩形，大块近色区域共用控件。工作网格长边最多 256 像素。 |
| `contour-rects` | 透明底的小图标。用相互独立的矩形逼近可见轮廓，同时衡量补画的空白和舍去的半透明边缘。 |
| `lossless-rgba` | 同色面积较大时，原色和透明度可能在预算内完整保留。按显示尺寸计算，目标画布最多 65,536 像素。 |
| `rgba-rows`、`rgba-rows-1-…` | 一行有多种颜色、图片框难以保住细节时。报告给出文本框数和 UTF-8 字节数；游戏字体影响最终观感。 |

`report.json` 的误差是目标显示尺寸上的归一化预乘 RGBA 均方误差，透明像素的隐藏 RGB 不参与比较。用 `--min-grid 宽 高` 限制最低采样网格，或用 `--max-error 值` 筛选误差。若报告没有满足预算和画质要求的方案，调整显示尺寸、额度或模板类型再试。原图有可见内容而候选已丢失全部前景时，工具会在写入前提示。

已定参数的工程可继续运行 `assets generate SOURCE.png --target rectangles` 或 `--target text`。转换使用 Python 与 Pillow。多帧图需先拆帧；单帧原图最多 16,777,216 像素，输出网格最多 1,048,576 像素。用 `--width`、`--height` 成对指定网格时，`--step` 保持默认。 [旧式文本数据与 CLI](rich-text-assets.md#已有工程的方块字数据)

## 多素材共用控件预算

```text
python scripts/qianxing.py assets batch preview BATCH.json --out REVIEW
python scripts/qianxing.py assets batch generate REVIEW/report.json --out GENERATED
```

```json
{
  "schema": 1,
  "max_controls": 96,
  "assets": [
    {"key": "frame", "source": "frame.png", "weight": 1, "min_grid": [8, 8]},
    {"key": "action", "source": "action.png", "weight": 4, "max_error": 0.04}
  ]
}
```

每项可指定 `display`、`min_grid`、`max_error` 和生成选项 `options`。预览先为每项选择满足约束且控件最少的候选，再比较每增加一个控件能让加权误差降低多少，据此分配剩余预算。预算不足时查看 `minimum_controls`。找不到可用候选时，按报告中的素材键调整输入或约束。

生成时核对源摘要、实际控件数和参考图摘要。`catalog.json` 给出各项资源，`data.json` 汇集 Lua 可用的数据。已有试算报告也可通过 MCP `produce` 生成，在配置的 `assets` 中加 `{"name":"hud","kind":"batch","source":"REVIEW/report.json"}`。已有 GIL 的 Lua 脚本可通过 [`append_client_ui`](../gil/native-authoring.md#追加客户端界面模块) 使用这份数据。

## 分层拟合与续算

需要让高光或部件单独运动时，用 [`assets fit`](asset-fit.md) 保留底图，叠加图元并为活动图层设置轨道。按底图、全部图元和运动容器合计控件数。导入已有图元时使用原画布尺寸。矩形拟合可按误差和透明轮廓局部细化，或从检查点续算。[翠鸟翼缘动画](../../samples/creator-demos/png/README.md#让翼缘的金线动起来) · [图元动画接入](animation.md)

## 共同处理与输出

生成目录包含 `asset.json`（源图校验值、坐标与图元数据）、`data.lua`（可加载的数据）、`preview.png`（网格参考图）、`report.json`（参数、控件数与预算）和 `manifest.json`（文件校验值）。参数化输入还会保留 `source.json`。传入模板索引时另有 `mounted.lua`，请求素材预览时从 `asset_preview.screenshot` 取得脚本实绘的截图。矩形数据保留 `w/h/maxRects/palette/rects`，彩色文本行返回 `tiles`，两者均从左上角计算网格坐标。 [已有工程的方块字坐标](rich-text-assets.md#已有工程的方块字数据)

复核已生成的文件时，用 `verify` 传入生成目录下的 `manifest.json`，沿用 `outputs_sha256["manifest.json"]` 并设置 `artifacts_only=true`。终端对应命令为 `qianxing.py verify 生成目录 --artifacts-only`。

## 无需位图的基础图形

用 `schema=1` 的 JSON 描述矩形、椭圆和线条。各形状按列表顺序叠加 RGBA 颜色。将这份 JSON 直接交给 `asset_preview` 试算图标、背景块或高光，再用 `asset_generate` 生成所选方案。需要叠到其他素材上时，在分层清单中引用同一源文件。

```json
{
  "schema": 1,
  "size": [32, 32],
  "shapes": [
    {"kind": "rect", "box": [0, 0, 31, 31], "color": [20, 35, 61, 255]},
    {"kind": "ellipse", "box": [4, 4, 27, 27], "color": [210, 180, 90, 255]},
    {"kind": "line", "points": [8, 16, 23, 16], "width": 2, "color": [255, 255, 255, 255]}
  ]
}
```

以整数指定坐标和颜色通道，`box` 含两个端点，形状按像素网格绘制。画布每边最多 4,096 像素、总计最多 1,048,576 像素，每份输入最多 10,000 个形状。字段或坐标超出范围时按诊断修改参数。

## 界面素材组 GIA

`assets ui-gia` 把图形写成界面素材组 GIA，每个图形对应一个界面图片控件，可导入编辑器的界面控件组使用。生成脚本和模板原样取自 Miliastra-image-editor-webui 的图片模式，本插件只校验输入并回读结果。

```text
python scripts/qianxing.py assets ui-gia SHAPES.json --out NEW_DIRECTORY [--name 名称] [--mode classic]
```

输入可以是上一节的 `schema=1` 基础图形，矩形和椭圆按包围盒换算，线条换成旋转后的矩形，并附带 `preview.png`。也可以直接写界面图形：

```json
{
  "elements": [
    {"type": "five_point_star", "size": {"width": 40, "height": 40}, "color": "#FFCC00"},
    {"type": "ring", "center": {"x": 10, "y": -5}, "size": {"width": 30, "height": 30}, "rotation": 15, "color": "#3366FF", "alpha": 0.8},
    {"type": "textbox", "size": {"width": 120, "height": 40}, "textbox": {"text": "千星奇域", "font_size": 24}}
  ],
  "mask": {"shape": "ellipse", "size": {"width": 200, "height": 100}}
}
```

坐标以控件组中心为原点，Y 轴向上，`rotation` 为角度。`type` 可选 `rectangle`、`ellipse`、`triangle`、`four_point_star`、`five_point_star`、`ring` 和 `textbox`，分别对应界面图片资源 100001 至 100006 和文本框。椭圆的 `size` 写 `rx`、`ry` 半径，其余写 `width`、`height`。`color` 为 `#RRGGBB` 或 `[R,G,B(,A)]`，`alpha` 可写 0–255 整数或 0–1 小数，缺省为不透明。`image_asset_ref` 可换成其他图片资源 ID，`image_type` 为 0（基础）或 1（拉伸）。`mask` 可选矩形或椭圆遮罩。

另有三种组合图形，由 [qianxing-pintu-algorithm](https://github.com/333zzz33364/qianxing-pintu-algorithm) 的几何算法拆成上面的基础控件：`rounded_rect`（圆角矩形，`size` 加 `radius`，半径不超过短边一半）拆成两个矩形和四个圆；`capsule`（胶囊，`size` 写外框宽高）拆成一个矩形和两个圆；`polygon`（简单多边形，`points` 写 3–128 个 `[x, y]` 或 `{"x", "y"}`，凹凸均可，不支持孔洞和自交）按最少控件数剖分成等腰三角形。圆角矩形和胶囊的部件互相重叠，只接受不透明颜色；多边形的三角片互不重叠，可以半透明，但拼缝处在游戏内可能露出细线。拆出的控件计入 1,000 个上限。

两种输入都附带 `preview.png` 软件预览，文本框用本机的中文字体绘制。单个界面控件组最多 1,000 个控件，超出时拒绝输出，需拆成多份。`--mode` 缺省为超限模式，`classic` 输出经典模式。清单记录控件数和生成器来源。编辑器导入和游戏内效果尚未验证，Beyond 目前也无法读取这类 GIA，导入后需在编辑器核对位置、颜色和层级。

## 界面套件

`assets ui-kit` 按一套主题生成风格统一的界面：每个组件和每个整屏界面各写成一个界面控件组 GIA，并附带同名预览图和汇总组件的 `sheet.png`。

```text
python scripts/qianxing.py assets ui-kit kit.json --out NEW_DIRECTORY [--backdrop scene.png] [--mode classic]
```

```json
{
  "schema": 1,
  "theme": {"accent": "#D8B46A", "surface": "#1B2433", "radius": 10, "stroke": 3},
  "components": [
    {"key": "start", "name": "主按钮", "type": "button", "label": "开始游戏"},
    {"key": "hp", "name": "生命条", "type": "bar", "value": 0.7, "label": "1250 / 1800"}
  ],
  "screens": [
    {"key": "title", "name": "开始界面", "canvas": [1920, 1080], "items": [
      {"type": "veil", "w": 1100, "h": 1080, "at": [550, 540]},
      {"type": "title", "text": "星落之庭", "subtitle": "一段千星奇域的冒险", "at": [520, 300]},
      {"type": "button", "label": "开始游戏", "at": [520, 560], "w": 380, "h": 84}
    ]}
  ]
}
```

`theme` 统一配色、圆角和描边，可写 `surface`、`surface_hi`、`line`、`accent`、`accent_dark`、`accent_light`、`text`、`text_dim`、`text_on_accent`、`health`、`energy`、`success`（`#RRGGBB`）以及 `radius`、`stroke`（0–60），没写的取默认的深蓝底金色描边。默认主题只是兜底：创作者没说风格时，先问游戏的风格，或用不同 `theme` 各出一版预览让创作者挑，再生成整套。组件 `type` 可选：

| type | 用途 | 主要参数 |
| --- | --- | --- |
| `button` | 按钮 | `label`、`w`、`h`、`variant`（`primary` 实心、`secondary` 描边、`quiet` 弱化） |
| `panel` | 带标题栏和角饰的面板 | `w`、`h`、`title` |
| `bar` | 生命、能量、进度条 | `w`、`h`、`value`（0–1）、`color`（主题色名或 `#RRGGBB`）、`label`、`ticks` |
| `slot` | 技能格 | `size`、`hotkey`、`icon`（`star` 或 `diamond`）、`cooldown`（0–1） |
| `icon_frame` | 圆形头像框 | `size`、`label` |
| `tag` | 胶囊标签 | `label`、`w`、`h`、`color` |
| `title` | 大标题、装饰线和副标题 | `text`、`subtitle`、`w`、`size` |
| `dialog` | 确认弹窗 | `w`、`h`、`title`、`body`、`confirm`、`cancel` |
| `minimap` | 小地图圆框 | `size` |
| `veil` | 从屏幕一侧渐隐的暗色衬底 | `w`、`h`、`side`（`left`、`right`）、`strength` |
| `text` | 文字 | `text`、`size`、`color`、`w`、`h`、`plate`（加实底名牌） |

整屏界面的 `items` 用 `at` 写组件中心在画布上的位置，原点在左上角、Y 向下，与常见排版工具一致；生成时换算成控件组的中心原点、Y 向上坐标。`--backdrop` 把整屏界面的预览垫在一张图上（例如场景截图），看文字在亮背景上是否清楚，只影响预览图。圆角矩形和胶囊由互相重叠的图形拼成，只用不透明颜色；需要半透明的衬底用 `veil` 或矩形。字体、描边粗细和最终显示以编辑器为准。

## 接入与兼容

已有项目可以继续使用 `pixel_to_lua.py` 和 `assets text/info/layouts` 的参数与产物。需要将数据或脚本写入已有 GIL 时，先确认实际布局和挂载位置，再按已有样本另存并读回。播放多帧素材见动画接入指南。 [客户端界面挂载](../gil/native-authoring.md#追加客户端界面模块) · [点阵帧动画](animation.md#点阵帧)
