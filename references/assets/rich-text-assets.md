# 用文本框画彩色点阵

一行多色像素可以放进同一个文本框。对羽毛纹理、徽章和渐变等细节密集的素材，可以在相同显示尺寸、相同控件额度下，将彩色文本行与实心图片框比较。 [两种模板一起试算](image-to-primitives.md#单张-png-试算与生成) · [翠鸟示例](../../samples/creator-demos/png/README.md#翠鸟胸针)

## 从彩色文本行到可挂载的 Lua

在 `asset_preview` 中选择 `target="text"` 可单独试算文本框。候选 `rgba-rows` 用实心字形 `█` 表示一个颜色单元，相邻同色单元共用一个颜色标签。它跳过空白行和两端的透明边缘，行中的透明距离用透明色单元保留。过长的行按列数和含标签的 UTF-8 字节数拆开，每块占一个文本框。预算较小时可选 `rgba-rows-1-2` 等较小网格的候选。查看 `controls` 和 `text_utf8_bytes` 可以分别了解同屏占用与文本数据量。

彩色文本行默认保留半透明细节。在 `text` 或 `compare` 试算中设置 `alpha_min=128`，会先去掉原图中透明度通道小于 128 的像素，保留其余像素原有的透明度，再缩放到目标网格。生成时自动沿用这个阈值。若没有推荐的文本行，可调整显示尺寸或可用控件数后重试。

在 `asset_generate` 中选中这项，填入**当前关卡的文本框模板索引**。将输出的 `mounted.lua` 挂到可见、启用的客户端容器。脚本在容器中心按试算的宽高放置文本行，使用固定字号、左上对齐和透明背景，关闭描边及自动字号。已有绘制代码的工程也可加载 `data.lua`，读取每块的网格位置、宽高、`fontSize` 和 `text`。 [文本框 API](../platform/client-api.md#11clientuitextboxcontrol)

## 怎样判断显示效果

- **试算图**展示写入颜色标签的 RGBA 网格。这里的零误差表示目标尺寸上的可见颜色和透明度已完整编码。
- **素材预览**在生成时设 `preview=true`，由文本框执行同一份 `mounted.lua` 绘制。字宽、基线和抗锯齿会影响亮度或行间接缝。排版所用的字宽、墨迹高度和内边距来自 Windows 软件模板上的独立色卡测量，一像素高的行使用单独标定。
- **游戏显示**取决于当前客户端的字体、模板和屏幕缩放。官方界面布局指南给出了 `<color=#RRGGBB>` 的用法。插件的软件预览已绘制带透明度的 `#RRGGBBAA`。在关卡内可先用一行带透明间隙的红、半透明绿、蓝色条检查颜色和间距，再用同一模板核对整张图。 [官方《界面布局》文字参考](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhozt0r74ng6)

## 已有工程的方块字数据

需要沿用原有 `tiles.json` 接口时，从插件根目录运行以下命令。转换使用 Python 与 Pillow，输出目录须为新目录。

```text
python scripts/qianxing.py assets text SOURCE.png --out NEW_DIRECTORY --width 64 --height 64 --columns 32 --max-bytes 4096 --alpha-min 128 --cell 16 --fit auto
```

该命令按透明度阈值保留实心像素，以 `■` 逐行编排，在透明处断开。`cell` 指定设计单元和建议字号，`--fit auto` 按实际列数给出框宽，`--fit fixed` 预留指定列宽。`tiles.json` 和 `data.lua` 使用左上原点的设计单位，`preview.png`、`preview.html` 展示采样结果。继续由工程现有的文字绘制代码读取数据。直接运行 `assets generate SOURCE.png --target text` 也可生成原有的量化数据。要生成可挂载脚本，从试算报告选名字以 `rgba-rows` 开头的候选。

## 在已有布局中定位挂载点

```text
python scripts/qianxing.py assets info SOURCE.png
python scripts/qianxing.py assets layouts SOURCE.gil
```

`info` 读取图片基本信息，`layouts` 只读列出可识别的 UI 布局根 GUID 和名称，跳过已知控件库根。布局根和要实例化的文字模板各有自己的标识。需要写入关卡时，先用实际布局、模板和设备坐标确认目标，再按 GIL 流程另存并核对写后读回结果。 [客户端界面挂载](../gil/native-authoring.md#追加客户端界面模块)
