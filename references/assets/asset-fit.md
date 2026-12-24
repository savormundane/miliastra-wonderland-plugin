# 通用图片拟合

`assets fit` 可接收单张图片、[基础图形 JSON](image-to-primitives.md#无需位图的基础图形)或分层清单，每层画布最多 262,144 像素。基础图形按源文件中矩形、椭圆与线条的顺序绘制，再用同一套拟合和控件预算生成。也可把这份 JSON 当作清单里的一层，与 PNG 或导入的图元一起挂载。

```text
python scripts/qianxing.py assets fit icon.png --spec fit.json --out NEW_DIRECTORY
python scripts/qianxing.py assets fit icon.png --spec fit.json --steps 500 --out PARTIAL
python scripts/qianxing.py assets fit icon.png --spec fit.json --resume PARTIAL/state.json --out CONTINUED
```

下面的配置给单张图预留了 48 个矩形控件。实际项目先扣除同屏已有控件和交互预留，再给每份素材分配额度。 [预算与计数范围](image-to-primitives.md#界面还容得下多少个控件)

```json
{"schema":2,"shapes":["circle","ellipse","line","rect"],"budget":32,"max_controls":48,"alpha_min":1,"work":4000,"seed":7,"target_error":0.001,"anchor":[0,0],"gia":true}
```

从像素搜索出的圆和椭圆与坐标轴对齐，直线为水平或垂直的一像素线。坐标以图像左上角为原点，`box` 不包含右边界和下边界，`anchor` 为像素锚点。`budget` 限制拟合图元数，`max_controls` 限制实际新增控件数。`work` 限制候选评估总数，`steps` 只控制本次运行的评估次数。

目标是降低预乘 RGBA 的归一化均方误差。输入、参数、种子与 Pillow 版本固定时，工具从粗到细尝试候选，并局部调整已选图元，只接受误差降低的结果。候选不得覆盖 Alpha 低于阈值的像素。报告列出误差变化、评估次数、图元数和矩形控件数。是否达到目标应以实际拟合报告为准，与其他工具的质量比较需用同一输入实测。

`regions` 使用 `[[left,top,right,bottom],...]`，限制新增或调整图元的范围。用 `--initial PREVIOUS/state.json` 在已有图元上继续优化，可明确调整预算、区域或配置。`--resume` 要求输入和配置摘要与检查点一致。每次只能选择一种方式，输出必须写入新目录。超限或失败时不提交结果。

分层清单示例为 `{"schema":1,"layers":[{"name":"base","source":"base.png"},{"name":"detail","source":"detail.png"}]}`。列表顺序决定绘制顺序。图片路径相对于清单所在目录，且不能越出该目录。各层共用参数和锚点，分别记录预算、误差和检查点。

已经选定富文本画法的 PNG 层可加 `"render":"rgba-rows"`，在 `mount.textbox_template_index` 填当前关卡的文本框模板索引。图片、文本框和运动容器各用自己的模板。底图按挂载框的显示尺寸等比编码，GE 图层和运动轨道仍使用原图坐标。所有文本框、图片和新增容器合计受 `max_total_controls` 限制，已有的挂载根和其他控件需先从同屏额度里扣除。可用 `mount.max_bytes` 限制每个文本框的 UTF-8 字节数，颜色标签也计入。报告列出实际文本字节数和控件数，字形效果以挂载截图为准。[翠鸟分层清单](../../samples/creator-demos/png/kingfisher-layers.json) · [翼缘高光轨道](../../samples/creator-demos/png/kingfisher-motion/fit.json)

已有 GEIMG 图元时，图层可以写成 `{"name":"glint","source":"glint.json","canvas":[32,32]}`。画布取导出时的源图像素宽高。文件顶层写 `"format":"geimg-shapes"`、`"format_version":1`、`"space":"source_image_pixels"` 和最多 10,000 项的 `shapes`，可另写与项数一致的 `count`。每项的 `t` 为 `circle`（`x`、`y`、`r`）、`ellipse` 或 `line`（`x`、`y`、`rx`、`ry`、`a`），`rgba` 是四个 0 到 255 的整数，按数组顺序绘制。坐标是源图像素，角度字段 `a` 使用弧度。PNG 与 GEIMG 可以混合在同一清单。报告的 `source_shapes` 是输入图元数，`controls` 是该层实际使用的图片数。[分层动画样例](../../samples/creator-demos/png/beacon-motion/layers.json)

关卡有可着色的实心圆形图片时，可将其资源 ID 填入 `mount.circle_image_id`。每个可见圆、旋转椭圆或细线使用一个图片控件，保留中心、半轴、旋转、颜色和叠放顺序。图层报告标为 `native-ellipses`；`preview.png` 以四倍子像素采样展示源几何。实际模板、抗锯齿和混色效果以运行画面为准。已知软件圆形资源 ID 见[信标样例](animation.md#图层平移关键帧)。

未绑定圆形图片、图元需要在画布边界裁切、要求 GIA、区域细化或分步搜索时，工具将该层合成为像素后按预算拟合为矩形。原生几何直接交付的图层无需搜索，报告保留原始几何，整次任务不生成拟合检查点。若需要以像素误差验收或续算，可省略圆形图片绑定并使用下列矩形产物。

矩形拟合每层输出 `primitives.json`、`preview.png`、`asset.json` 和 `data.lua`，顶层输出 `catalog.json`、`state.json` 和摘要清单。Lua 沿用矩形数据格式，可按 [点阵帧动画](animation.md#点阵帧) 接入控件模板。工具先把拟合曲线栅格化，再把结果无损合并成矩形。

Schema 2 的 `refinement` 报告标出拟合丢失的前景像素数、透明区域外溢像素数和误差最高的五块区域。先看 `preview.png`，再按 `worst_regions[].box` 选择要细化的区域。把该框写入 `regions`，用上一次的 `state.json` 作为 `initial` 另存。框坐标仍是源图像素。

## 生成可挂载的 Lua 和软件预览

用当前关卡已有的客户端容器和可着色的白色实心图片模板。在 schema 2 的拟合配置中补入 `mount`。关卡路径相对该配置文件，`sha256` 来自工程检查，`template` 和 `control` 用准确名称或整数标识。

```json
{"mount":{"gil":"level.gil","sha256":"工程检查返回的关卡摘要","template":"MarkerRect","control":"CheckpointMarker","width":144,"height":144}}
```

工具从 GIL 回读实际图片模板索引和容器，遇到同名目标或无法回读的关联时请求准确标识。宽高是显示框的设计单位，图元等比居中。分层输入使用同尺寸画布，按由底到顶的顺序装入一份 Lua。已有独立拟合流程仍可传入 `mount: {template_index, width, height}`。

需要让某一层运动时，在同一份配置的顶层加入 `motion`。拟合、挂载、软件预览都沿用上面的入口。 [图层平移关键帧和运行示例](animation.md#图层平移关键帧)

`asset_fit` 在配置了 `mount` 时生成 `mounted.lua`。在同一次调用设置 `preview=true`（CLI 用 `assets fit ... --preview`），即可看到该脚本在软件环境中绘制的成品。动画配置取一个时刻的画面。报告的 `asset_preview.screenshot` 给出截图位置。需写入 GIL 时，把 `catalog.json` 和 Lua 交给 [GIL 挂载计划](../gil/native-authoring.md#将生成的-lua-挂到现有关卡)，审阅后另存。

预览按模板索引创建软件控件，核对校验值后执行 Lua。随包圆形图片的资源 ID 是 100002。项目使用其他圆图时，挂载脚本保留实际 ID，`preview_binding` 标记为 `unmapped_circle_image`，贴图需在关卡查看。回读 GIL 可核对原生模板引用及挂载，字体和游戏画面按实际关卡验证。[检查点样例](../../samples/creator-demos/png/README.md#拟合并预览可挂载的-lua)

`catalog.json` 和交付清单汇总各层的误差、矩形数、`stop_reason` 与 `target_reached`。顶层 `quality` 列出未达目标的层。制作链在 `evidence.asset_fit_quality` 引用同一结论和各素材报告。预算内的近似结果可按检查点继续迭代。制作任务的拟合条目可声明 `"require_target": true`。任一图层未达到误差目标时，制作返回该层的实际误差与停止原因，并取消交付。

设为 `gia=true` 时，工具将同一份矩形数据按经过校准的 XY 平面结构封装。空图无法生成 GIA。默认输出超限模式；schema 2 的配置可加 `"gia_mode": "classic"` 改为经典模式，需同时设 `gia=true`。产物保留来源、颜色、坐标和锚点，并通过导入器回读。编辑器和设备仍待验证。导入空工程后核对颜色、边缘、大小和锚点，再在目标设备检查控件预算、实际画面和帧率。

schema 2 的制作配置可在 `assets` 中添加 `{"name":"icon","kind":"fit","source":"icon.png","spec":"fit.json"}`，结果保存到 `fitted-assets/icon`。便携交付会收集分层清单和图片，重建按 [执行确认](../workflows/portable-delivery.md) 操作。分层动画见[图元动画接入](animation.md#分层图元与拟l2d)。

## Schema 2：交付预算与残差搜索

拟合配置只接受 schema 2。旧检查点可用 `--initial` 将已有图元作为 schema 2 搜索的起点。

```json
{"schema":2,"shapes":["rect","ellipse","circle","line"],"budget":32,"max_controls":48,"max_total_controls":96,"work":4000,"seed":7,"target_error":0.001,"gia":true}
```

整张素材共用一份预算。只填 `max_controls` 时，这个数就是整图额度。同时填写 `max_total_controls` 时，前者限制每层，后者限制整图。工具先扣除运动层的父容器与原生几何所需图片，再将余额均分给有可见像素的拟合层，余数按输入顺序分配。完全透明的图层占零个控件。若每个可见层连一个控件都分不到，请先合并图层。生成挂载 Lua 前须明确给出整图可新增的额度。

搜索75%按预乘RGBA残差加权采样，25%均匀采样；每三次候选安排一次局部优化，图元预算用尽后持续局部优化。轮换早期及后期图元，保持透明层序。只接受预算内误差降低，或误差相同但矩形更少的候选；不以模糊容差降低画质。透明轮廓与regions仍保护不可修改区域。初始结果超预算直接拒绝，导出前再次核对；未知旋转仍拒绝。

`primitives.json` 记录误差和成本的变化、图元数、矩形数，以及 `palette_size`、`lua_utf8_bytes`、`control_budget`、`stats` 和 `stop_reason`。`catalog.json` 记录各层配额、`total_controls` 和 `total_lua_utf8_bytes`。`target_reached=false` 表示误差未达目标，可按任务要求交付预算内的近似结果，并注明未达标。`work_done` 是候选尝试数，`stats` 分别统计候选渲染、成本计算、因超预算而拒绝的候选，以及局部调整尝试，不计初始化或从检查点恢复的重建。实际耗时只用于开发对照。

schema 2 检查点绑定算法、Pillow 版本、配置、输入和初始数据，并保存随机状态、轮换位置和历史。任何一项不匹配都会拒绝恢复。旧检查点不能直接恢复，可明确指定 `--initial`，将已有结果作为新算法的起点。用 `--initial` 启动的任务可直接用新检查点 `--resume`。旧检查点仅能恢复其中保存的初始来源。

GIA 使用已校准的矩形表达。挂载 Lua 可用显式圆形图片资源重建 GEIMG 曲线，编辑器和设备表现需在目标工程中检查。

## 拟合算法和检查点

schema 2 新任务使用 `residual-budget-3`。允许矩形且区域和两项预算都满足时，优先尝试用同色矩形精确覆盖原图。这样可以保留规则图标中的一像素线条和半透明边缘。复杂图像继续按残差搜索，不透明矩形和直线按覆盖区域的像素均值试色。

两层及以上同尺寸素材按清单顺序进行 Alpha 合成，`catalog.json` 的 `composite_preview` 指向整张 `preview.png`。各层仍有独立预览。恢复 `residual-budget-1` 或 `residual-budget-2` 检查点会继续使用对应算法和随机序列；用 `--initial` 可在保留已有图元的基础上启用新算法。
