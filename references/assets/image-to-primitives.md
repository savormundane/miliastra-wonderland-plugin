# 图片转图元

一张 PNG 可以由旋转的矩形、椭圆和三角形图片框拼成，也可以用彩色文本框按行绘制。做游戏时直接在游戏描述里写 [`picture`](../workflows/game-systems.md#图片)，图片会随关卡一起生成。需要比较画法、控制预算或自己挂脚本时用本页的流程：先指定显示宽高与剩余控件数，用同一份报告比较两种模板，再生成能直接挂到客户端容器的 Lua。 [翠鸟实物对照](../../samples/creator-demos/png/README.md#翠鸟胸针)

## 界面还容得下多少个控件

奇匠学院《编辑项范围限制》列出三项上限。单次玩家屏幕内可显示的界面控件最多 10,000 个，单个界面控件组内的界面控件最多 1,000 个，自定义控件模板最多 2,000 个。同一模板可创建多个实例，每个可见的图片框或文本框都占用同屏额度，模板定义只占一项。向编辑器控件组添加内容时还需计算组内余量。客户端 Lua 动态创建的实例按同屏数量核算。 [官方《编辑项范围限制》](https://act.mihoyo.com/ys/ugc/tutorial/detail/mh74ae9fsg8i)

从关卡最繁忙的画面数起，将挂载容器和其他同时显示的界面计入 `screen_used`。用 `screen_budget` 给整个界面设定低于官方上限的目标，`reserve` 给弹窗和动画峰值留出空间。工具把剩余额度除以同屏份数 `instances` 并向下取整。涉及向编辑器控件组添加内容时再填 `group_used`，组内和屏幕两种余量取较小值。这些字段放入 `control_context`。也可直接传 `max_controls` 指定或进一步限制每份额度。 [两档余量的翠鸟样例](../../samples/creator-demos/png/README.md#翠鸟胸针)

缺少关卡计数时可先按 96 个控件以内离线试算。挂载前用目标关卡的实际余量选定方案，再在预计的同屏数量下试玩，检查画面和帧率。

## 单张 PNG 试算与生成

1. 在已授权的工程目录准备 PNG，给 `asset_preview` 传入 `input`、新的 `output`、`display: [宽, 高]` 和可新增控件数。`target="compare"` 在同一份报告里试算图片框和文本框。如果只准备了一种模板，图片框用 `rectangles`，文本框用 `text`。
2. 按界面中的实际大小查看原图和候选。**图片框**用旋转图元贴合轮廓和线条，适合图标、人物和需要逐块控制的元素。**彩色文本行**能用一个框保留一行中的多个颜色，适合细线、渐变与纹理。报告的 `by_template.image` 和 `by_template.textbox` 分别给出该预算下可用的首选，超出约束的类型不列入。留意控件数和文本大小。打开候选的 `display_preview` 看目标尺寸，`difference` 看哪些像素会变。文本候选的这两张图反映编码的颜色，字形的实际表现要看挂载截图。
3. 给 `asset_generate` 传同一 `input`、试算返回的 `inputs_sha256.input`（作为 `sha256`）、`report.json` 的绝对路径及其 `outputs_sha256["report.json"]`（作为 `report_sha256`）。从报告复制确切的 `candidate`，选一个新的输出目录。生成时会核对源图、选定候选的控件数与预览图。原图或报告有修改时重新试算。
4. 希望直接挂载时，另传实际关卡的 `template_index`。图片框候选使用可着色的白色实心图片模板，`rgba-rows` 使用文本框模板。加 `preview=true` 可在对话里查看这份脚本画出的成品，再将 `mounted.lua` 挂在客户端容器上。最终的模板外观、字体及同屏帧率由游戏环境确认。 [图片模板设置](../../samples/creator-demos/png/README.md#小图标的挂载脚本) · [文本模板与字体校准](rich-text-assets.md)

## 单张素材的命令行

从插件根目录运行。下面以显示尺寸 96 × 96、每份最多新增 120 个控件为例，`NAME` 取自本次报告。要同时取得挂载脚本与成品截图，在生成命令末尾加 `--template-index 模板索引 --preview`。

```text
python scripts/qianxing.py assets preview SOURCE.png --target compare --display 96 96 --max-controls 120 --out NEW_PREVIEW
python scripts/qianxing.py assets generate --from-preview NEW_PREVIEW/report.json --candidate NAME --out NEW_DIRECTORY
```

| 候选 | 什么时候值得看 |
| --- | --- |
| `grid-…` | 规则点阵或需要调色板的图标。按不同网格和色数试算，同色连续像素合并为矩形。 |
| `shapes-N` | 绝大多数图片。用最多 N 个可旋转的矩形、椭圆和三角形拼图，先放大块再补细节，反复调整位置、大小、角度、颜色和透明度。N 是每份预算，最多 1,000。 |
| `lossless-rgba` | 同色面积较大时，原色和透明度可能在预算内完整保留。按显示尺寸计算，目标画布最多 65,536 像素。 |
| `rgba-rows`、`rgba-rows-1-…` | 一行有多种颜色、图片框难以保住细节时。报告给出文本框数和 UTF-8 字节数；游戏字体影响最终观感。 |

`report.json` 的误差是目标显示尺寸上的归一化预乘 RGBA 均方误差，透明像素的隐藏 RGB 不参与比较。用 `--min-grid 宽 高` 限制最低采样网格，或用 `--max-error 值` 筛选误差。若报告没有满足预算和画质要求的方案，调整显示尺寸、额度或模板类型再试。原图有可见内容而候选已丢失全部前景时，工具会在写入前提示。

已定参数的工程可继续运行 `assets generate SOURCE.png --target shapes --max-controls N`，或 `--target rectangles`、`--target text`。旋转图元的拼图在 Node 里计算，控件越多越久，240 个约二十秒，同一张图每次结果相同。其余转换使用 Python 与 Pillow。多帧图需先拆帧；单帧原图最多 16,777,216 像素，输出网格最多 1,048,576 像素。用 `--width`、`--height` 成对指定网格时，`--step` 保持默认。 [旧式文本数据与 CLI](rich-text-assets.md#已有工程的方块字数据)

## 多素材共用控件预算

```text
python scripts/qianxing.py assets preview BATCH.json --out REVIEW
python scripts/qianxing.py assets generate --from-preview REVIEW/report.json --out GENERATED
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

`assets preview` 读到带 `assets` 列表的清单时按多素材处理，参数写在清单里；`assets generate` 读到多素材试算报告时不需要 `--candidate`。每项可指定 `display`、`min_grid`、`max_error` 和生成选项 `options`。预览先为每项选择满足约束且控件最少的候选，再比较每增加一个控件能让加权误差降低多少，据此分配剩余预算。预算不足时查看 `minimum_controls`。找不到可用候选时，按报告中的素材键调整输入或约束。

生成时核对源摘要、实际控件数和参考图摘要。`catalog.json` 给出各项资源，`data.json` 汇集 Lua 可用的数据。已有试算报告也可通过 MCP `produce` 生成，在配置的 `assets` 中加 `{"name":"hud","kind":"batch","source":"REVIEW/report.json"}`。已有 GIL 的 Lua 脚本可通过 [`append_client_ui`](../gil/native-authoring.md#追加客户端界面模块) 使用这份数据。

## 分层与动画

需要让高光或部件单独运动时，用 [`assets fit`](asset-fit.md) 保留底图，叠加图元并为活动图层设置轨道。按底图、全部图元和运动容器合计控件数。导入已有图元时使用原画布尺寸。[翠鸟翼缘动画](../../samples/creator-demos/png/README.md#让翼缘的金线动起来) · [图元动画接入](animation.md)

## 共同处理与输出

生成目录包含 `asset.json`（源图校验值、坐标与图元数据）、`data.lua`（可加载的数据）、`preview.png`（网格参考图）、`report.json`（参数、控件数与预算）和 `manifest.json`（文件校验值）。参数化输入还会保留 `source.json`。传入模板索引时另有 `mounted.lua`，请求素材预览时从 `asset_preview.screenshot` 取得脚本实绘的截图。像素矩形的数据是 `w/h/maxRects/palette/rects`，旋转图元是 `w/h/palette/shapes`，每个图元依次为图片编号、中心 x、中心 y、宽、高、逆时针角度和调色板编号，彩色文本行返回 `tiles`。坐标都从左上角算起。 [已有工程的方块字坐标](rich-text-assets.md#已有工程的方块字数据)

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

想把图片单独带进编辑器时，用 `assets ui-gia` 写成界面素材组 GIA，每个图元是一个界面图片控件，可导入编辑器的界面控件组使用。

```text
python scripts/qianxing.py assets ui-gia PICTURE.png --size 240 240 --shapes 120 --out NEW_DIRECTORY [--name 名称] [--mode classic]
python scripts/qianxing.py assets ui-gia DRAWING.json --out NEW_DIRECTORY
```

`--shapes` 是图片最多拆成多少个图元，默认 120；`--size` 不写时用图片大小。输出附带 `preview.png`。`--mode` 缺省为超限模式，`classic` 输出经典模式。单个界面控件组最多 1,000 个控件，超出时拒绝输出。导入编辑器后核对位置、颜色和层级。

## 图形文件

要精确控制每个图形时，写一份图形 JSON。它和图片一样能用在 `ui-gia`、`assets fit` 的图层和游戏描述的 [`picture`](../workflows/game-systems.md#图片) 里；上一节的 `schema=1` 基础图形也可以用在这些地方。

```json
{
  "canvas": [240, 100],
  "elements": [
    {"type": "rounded_rect", "size": [240, 80], "radius": 16, "color": "#204060"},
    {"type": "five_point_star", "center": [-90, 0], "size": [40, 40], "color": "#FFCC00"},
    {"type": "ring", "center": [90, 0], "size": [30, 30], "rotation": 15, "color": "#3366FF", "alpha": 0.8},
    {"type": "text", "size": [120, 40], "text": "千星奇域", "font_size": 24}
  ]
}
```

坐标以画面中心为原点，Y 轴向上，`rotation` 为逆时针角度，先写的在下层。`canvas` 是画面大小，不写时刚好包住所有图形。

| `type` | 字段 |
| --- | --- |
| `rectangle`、`ellipse`、`triangle`、`four_point_star`、`five_point_star`、`ring` | `size` 宽高，`center`、`rotation`、`color`、`alpha`（0–1）。`image` 换成别的平台图片编号，`stretch` 让图片按九宫格拉伸。 |
| `text` | `text`、`size`，可选 `font_size`、`color`。 |
| `rounded_rect` | `size` 加 `radius`，拆成两个矩形和四个圆，只能不透明。 |
| `capsule` | `size` 写外框宽高，拆成一个矩形和两个圆，只能不透明。 |
| `polygon` | `points` 写 3–128 个 `[x, y]`，凹凸均可，不支持孔洞和自交，按尽量少的矩形和等腰三角形拆开。 |

拆出的控件都计入 1,000 个上限。`mask` 写 `shape`（`rectangle` 或 `ellipse`）、`center` 和 `size`，只用于素材组文件和按钮外观。

## 接入与兼容

已有项目可以继续使用 `pixel_to_lua.py` 和 `assets text/info/layouts` 的参数与产物。需要将数据或脚本写入已有 GIL 时，先确认实际布局和挂载位置，再按已有样本另存并读回。播放多帧素材见动画接入指南。 [客户端界面挂载](../gil/native-authoring.md#追加客户端界面模块) · [点阵帧动画](animation.md#点阵帧)
