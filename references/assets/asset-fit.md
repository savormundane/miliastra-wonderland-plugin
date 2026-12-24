# 分层图片和挂载脚本

`assets fit` 把一张图片或一组图层拆成界面控件，生成可直接挂到客户端容器的 Lua，图层还能各自平移。只想在界面上放一张图时，在游戏描述里写 [`picture`](../workflows/game-systems.md#图片) 更直接。

```text
python scripts/qianxing.py assets fit icon.png --spec fit.json --out NEW_DIRECTORY
python scripts/qianxing.py assets fit layers.json --spec fit.json --preview --out NEW_DIRECTORY
```

```json
{"schema": 2, "max_controls": 48, "mount": {"template_index": 1073744001, "width": 144, "height": 144}}
```

| 字段 | 作用 |
| --- | --- |
| `max_controls` | 整张素材最多新增多少个控件，默认 120。先扣除同屏已有控件和交互预留。[预算与计数范围](image-to-primitives.md#界面还容得下多少个控件) |
| `max_total_controls` | 同时填写时，`max_controls` 限制每层，它限制整张素材。 |
| `mount` | 挂载用的图片模板、容器和显示宽高，见[下文](#生成可挂载的-lua-和软件预览)。 |
| `motion` | 图层的平移轨道。[写法](animation.md#图层平移关键帧) |
| `gia`、`gia_mode` | `gia` 为 `true` 时每层另存一份界面素材组 GIA，`gia_mode` 可选 `classic`。 |

图片先看能否在预算内用像素矩形完整还原，不能时用旋转的矩形、椭圆和三角形拼出来，拼法和 [`shapes-N` 候选](image-to-primitives.md#单张素材的命令行)相同。同一张图和同一份配置每次结果一致。`catalog.json` 列出每层的控件数和 `error`，后者是归一化预乘 RGBA 均方误差，值越小越接近原图。对画面不满意时提高预算或把细节拆成单独一层。

## 图层

```json
{"schema": 1, "layers": [
  {"name": "base", "source": "base.png"},
  {"name": "badge", "source": "badge.json"},
  {"name": "glint", "source": "glint.json", "canvas": [32, 32]}]}
```

先写的在下层。文件相对清单所在目录，且不能越出该目录。每层是下面之一：

- **图片**：和单张图一样拆成图元。
- **图形 JSON**：[图形文件](image-to-primitives.md#图形文件)或[基础图形](image-to-primitives.md#无需位图的基础图形)，每个图形原样变成控件，不含文字和 `mask`。
- **GEIMG 图元**：顶层写 `"format":"geimg-shapes"`、`"format_version":1`、`"space":"source_image_pixels"` 和最多 10,000 项的 `shapes`，可另写与项数一致的 `count`。每项的 `t` 为 `circle`（`x`、`y`、`r`）、`ellipse` 或 `line`（`x`、`y`、`rx`、`ry`、`a`），`rgba` 是四个 0 到 255 的整数，角度 `a` 用弧度。清单里的 `canvas` 写导出时的源图宽高。[分层动画样例](../../samples/creator-demos/png/beacon-motion/layers.json)
- **彩色文本行**：图片或基础图形加 `"render":"rgba-rows"`，用文本框按行绘制，需要在 `mount.textbox_template_index` 填文本框模板索引。底图按显示尺寸编码，其他图层和轨道仍用原图坐标。`mount.max_bytes` 限制每个文本框的 UTF-8 字节数。字形以挂载截图为准。[翠鸟分层清单](../../samples/creator-demos/png/kingfisher-layers.json)

挂载时各层画布大小相同。图形、文本行和运动容器的控件数先从预算里扣除，余下的由图片图层均分；完全透明的图层不占控件。预算放不下时会说明至少需要多少个。两层以上的叠放效果看顶层 `preview.png`。

## 生成可挂载的 Lua 和软件预览

用当前关卡已有的客户端容器和可着色的白色实心图片模板。脚本创建控件后把图片换成平台自带的矩形、椭圆、三角形等图案，模板本身只需要一个图片根控件。

```json
{"mount":{"gil":"level.gil","sha256":"工程检查返回的关卡摘要","template":"MarkerRect","control":"CheckpointMarker","width":144,"height":144}}
```

关卡路径相对配置文件，`sha256` 来自工程检查，`template` 和 `control` 用准确名称或整数标识。工具从 GIL 回读模板索引和容器，遇到同名目标或无法回读的关联时请求准确标识。宽高是显示框的设计单位，画面等比居中。没有关卡文件时可写 `mount: {template_index, width, height}`。

配置了 `mount` 时生成 `mounted.lua`。设置 `preview=true`（CLI 用 `--preview`）可看到该脚本在软件环境中绘制的成品，动画取一个时刻的画面，截图位置在 `asset_preview.screenshot`。需写入 GIL 时，把 `catalog.json` 和 Lua 交给 [GIL 挂载计划](../gil/native-authoring.md#将生成的-lua-挂到现有关卡)，审阅后另存。软件预览和回读不能代替关卡里的实际画面，挂载后核对位置、颜色和帧率。

制作任务可在 `assets` 中添加 `{"name":"icon","kind":"fit","source":"icon.png","spec":"fit.json"}`，结果保存到 `fitted-assets/icon`，控件数和各层误差写在 `evidence.fitted_software_preview`。便携交付会收集分层清单和图片，重建按 [执行确认](../workflows/portable-delivery.md) 操作。
