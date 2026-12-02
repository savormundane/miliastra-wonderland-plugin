---
name: miliastra-assets
description: 为原神千星奇域（UGC）制作界面图标、点阵图和拟 L2D 分层动画。可从 PNG 或已有 GEIMG 图元开始，比较画质与控件数，预览成品并取得挂载 Lua，也可查模型和模板 ID。
---

# Miliastra Assets

## 把图片做成界面素材

1. 从原 PNG、界面用途和同时显示的份数开始。用 `display` 传目标宽高。创作者已分配给每份素材的额度填 `max_controls`。有实测占用时用 `control_context` 扣除同屏已有控件和预留，再按同时显示份数分配。只有编辑器控件组确实受影响时才填 `group_used`。未知占用时可以先做离线对照，挂载前确认每份可新增的数量。 [预算与计数范围](../../references/assets/image-to-primitives.md#界面还容得下多少个控件)
2. 对细线、渐变和高色数图标，调用 `asset_preview(target="compare")`。一份报告会按实际显示尺寸和同一预算给出图片模板与文本框模板各自的候选。并排看喙、字形或金边等用户在意的细节，说明控件数。文本方案还要报富文本字节数，并标明画面来自编码数据还是字体渲染。工程只允许某种模板时直接指定 `rectangles` 或 `text`。
3. 用 `asset_generate` 生成选中的候选，沿用源图和报告的校验值。需要看成品时，传入相应类型的 `template_index` 和 `preview=true`。在对话里展示工具返回的素材预览，说明控件数并给出可挂载的 `mounted.lua`。预览运行这份脚本，可以检查文本字距和透明边缘。 [工具参数](../../references/assets/image-to-primitives.md#单张-png-试算与生成)
4. 让高光或部件动起来时，保留原画和已选的底图画法，将活动部件列为单独图层。在 `asset_fit` 配置中填写 `mount` 和 `motion.tracks`，按静态与运动图层合计新增控件，调用时设 `preview=true` 查看动画取样帧。说明哪些控件随时间更新，有连续测量时再报告逐帧写入数。 [翠鸟翼缘动画](../../samples/creator-demos/png/README.md#让翼缘的金线动起来) · [图层平移](../../references/assets/animation.md#图层平移关键帧) · [点阵帧动画](../../references/editor/lua/pixel-runtime.md)

[翠鸟胸针与检查点图标样例](../../samples/creator-demos/png/README.md)

如果预算内的候选都丢了关键笔画或轮廓，把丢失的细节指给创作者看。原创标记可优先保留剪影和主色，再用同一预算试算简化稿。用户接受替换图标，且目标关卡有合适的现成图片时，核对编辑器中的图片来源和 ID，改用一个图片控件显示。

## 其他素材任务

| 任务 | 工具 |
| --- | --- |
| 多张图共用控件预算 | 终端 `assets batch preview/generate`。 [预算分配](../../references/assets/image-to-primitives.md#多素材共用控件预算) |
| 分层拟合、局部细化或续算 | `asset_fit` 查看各层控件数和矩形拟合误差。已有图层或检查点时可沿用输入，按区域继续细化。 [拟合与挂载](../../references/assets/asset-fit.md) |
| 检查或对比素材文件 | 终端 `assets check/diff`。 [素材检查](../../references/assets/asset-inspection.md) |
| 查模型、音效、特效或白盒 | `resources_lookup` 查 ID 和来源，可传 `resource_type="sound"` 或 `"effect"`。用 `scene_preview` 看布局或枢轴草案。 [资源目录](../../references/platform/resource-catalogue.md) · [原生场景](../../references/editor/native-scene.md) |
| 把校准的 GIA 装饰转成图元数据 | 终端 `assets import-gia`，按已验证的几何投影和依赖范围转换。 [GIA 素材导入](../../references/assets/native-assets.md) |

素材能预览、进关却看不见时，先核对当前布局是否放置并显示了客户端控件容器，挂载对象是否在该容器的画布中。用 `docs_search` 查目标版本的「客户端控件容器」。玩家传送或重连后需从重建的控件恢复画面。图元交付附坐标、来源、预算、输出路径和重建预览。播放与动作接入 Editor 的 Client Lua，写入关卡时交给 GIL。素材和 Lua 或节点图需要绑定至同一份最终关卡时，通过已保存的制作配置调用 `produce`。 [动画接入](../../references/assets/animation.md) · [制作配置](../../references/workflows/produce.md)

已有 GIL 时，先定位实际容器和图片模板，再让 `asset_fit` 用 GIL 的 SHA-256 校验值绑定两者。调用 `native_plan` 时沿用同一 GIL 和校验值。用 schema 2 补丁，允许字段 `[9, 50]`，以拟合返回的 `result.mount.gil_binding.control_guid` 为目标，执行 `bind_client_lua`。操作里的 `source` 和 `fit_catalog` 分别指向拟合目录的 `mounted.lua` 和 `catalog.json`，`mapping` 使用用户确认的完整 Lua 文件名。检查保护字段后，再用计划文件及其校验值调用 `native_apply`。 [绑定拟合素材](../../references/assets/asset-fit.md#生成可挂载的-lua-和软件预览)

结果分别说明实际控件数、软件预览和已执行的检查。游戏内显示与设备性能以实测为准。
