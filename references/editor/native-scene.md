# 原生 3D 场景

## 查找模型并搭建静态场景

使用专用 Python 运行命令。场景以千星奇域 7.2 超限模式为生成目标。源文件来自同版本、同模式的编辑器导出。选取小型布景中实际用到的原生物件并导出 GIA，或提供含这些静态物件的 GIL 副本。目录生成会核对物件、定位器和原生模板 ID；版本和模式由提供样本的人确认。

```text
python scripts/qianxing.py scene catalogue scene-sample.gia --version 7.2 --mode beyond --out models.json
python scripts/qianxing.py resources search 围墙 --type model --version 7.2 --mode beyond --catalogue models.json
```

在 MCP 中先用 `scene_catalogue` 提供原生样本、摘要、版本和模式，生成 `models.json`。文件会记录采样原文件的摘要和路径。样本与目录文件在同一驱动器上时，记录相对路径。移动目录文件时保留它与样本的相对位置。接着调用 `resources_lookup`，传入 `version`，按需给 `query`、`mode` 和 `catalogue`。结果中的 `selection` 用于选择资源。

| 值 | 用法 |
| --- | --- |
| `native_verified` | 在关联的原生样本中读到了静态物件与平台模板的绑定。保存样本和目录供重建。 |
| `preview_only` | 用作搜索线索。先在目标编辑器查找并导出带该物件的样本。 |
| `whitebox_recipe` | 可用白盒形状组合出所需外观。 |

选择查询结果的模板 ID 后建立 `layout.json`。下面用石台演示格式，使用时以自身目录里已核对的 ID 为准。

```json
{
  "schema": 1,
  "version": "7.2",
  "mode": "beyond",
  "catalogues": ["models.json"],
  "offset_m": [0, 0, 0],
  "objects": [
    {
      "key": "terrace-west",
      "name": "遗迹 · 西侧石台",
      "template_id": 20001038,
      "position_m": [-2.5, 0, 3],
      "rotation_deg": [0, 35, 0],
      "scale": [1.5, 1, 0.8]
    }
  ]
}
```

- `key` 在布局内唯一。调整物件时保留它，以便对照输出映射。
- `position_m` 和 `offset_m` 采用原生世界 XYZ，Y 向上。位置加整体偏移后写入；`rotation_deg` 按编辑器原生 XYZ 角度写入。
- `scale` 可省略，默认 `[1,1,1]`。按记录中的实测尺寸摆放时，提供 `size_m` 并省略 `scale`。模型目录须包含 `dimensions` 和 `dimensions_source`。后者用 `path` 和 `sha256` 绑定 JSON 记录，内含 `template_id`、三轴正值 `dimensions_m`、原生样本摘要 `sample_sha256`、相同 `version` 和 `mode`，以及说明测量环境及方法的 `method`。只有模板 ID 和尺寸的旧记录仍可查看，使用此类记录布置时请直接指定 `scale`。导入时在目标编辑器中复核实际尺寸。

```text
python scripts/qianxing.py scene preview layout.json --out scene-draft
python scripts/qianxing.py scene build layout.json --out scene-output
python scripts/qianxing.py inspect scene-output/scene.gia
```

同一份布局 JSON 可直接交给 MCP `scene_preview`。在 `top.png`、`side.png` 看建议点位，在 `layout.json` 查看世界变换。报告的 `pending_native_evidence` 列出仍需要原生样本的对象键，预览图只显示点位。确认布局后，若该清单为空，用 `scene_build` 提供原布局、摘要和新目录。导出会重新校验模型证据，并按相同的世界坐标数据回读 GIA。

`scene.gia` 按独立静态单位组织。`scene.json` 可继续编辑，`scene-resources.json` 将布局键关联到包内记录、模板 ID 和回读变换。保留原布局位置及目录引用，或移动布局时按新目录调整 `catalogues`。`manifest.json` 绑定输入样本、目录和输出摘要。按 `IMPORT.md` 在编辑器的资产导入导出管理中加载并转存，存档后取用编辑器实际分配的身份。

制作链 schema 2 中用 `"scene": {"spec": "layout.json"}` 执行同一生成器，输出位于 `scene/`。在同一任务的修改补丁中使用 `place_static_scene` 和 `"source":"@scene"` 可以把布局写入 GIL 基底。在补丁的 `prototypes` 中，将平台模型 ID 映射到基底中使用同一模型的静态实例。使用 portable 时，目录、GIA/GIL 样本和尺寸记录须位于声明的输入根内。

### 随包物件目录

不提供样本时，`resources search` 和 `resources_lookup` 也会查随包的物件目录。目录取自 [genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp/blob/70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene/asset-catalog.json)，基础数据来自 qianxing-format-docs（CC BY 4.0），收录建筑装饰、自然景观、建筑构件和白盒几何体共 2,232 个模板的 ID、名称和分类，其中 2,123 个附有尺寸。

```text
python scripts/qianxing.py resources search 围墙 --type model --version 7.2
```

这些条目的 `selection` 为 `catalogue_listed`，`scene build` 可以直接使用，结果的 `catalogue_listed_templates` 列出用到的目录模型。尺寸为第三方记录，`dimensions_verified` 保持 `false`，`size_m` 按记录尺寸换算缩放。版本与模式未经样本核对，导入后在编辑器中确认外观、尺寸和朝向。

布局中的物件也可以用 `shape` 指定白盒形状（`cube`、`sphere`、`plane`、`prism`、`pentagonal_prism`、`pyramid`、`pentagonal_pyramid`、`cylinder`、`cone`，或对应中文名），代替 `template_id`。每个物件可加 `color`（`#RRGGBB` 或 `[R,G,B]`）、`opacity`（0–100）、`blend`（`cover` 覆盖或 `multiply` 正片叠底）和 `solid`（原生碰撞开关）。颜色写在「颜色与材质」的自定义颜色组件中。构建另出 `preview.png`，用斜视、正面、侧面和俯视四张软件草图展示布局；白盒按实际形状绘制；官方模型画在它的真实尺寸里，轮廓和颜色量自编辑器实拍的缩略图（genshin-miliastra-mcp 拍摄），从下到上分八段，各段宽度和颜色取自图中，形状是近似的；没有缩略图的模型只画成真实尺寸的灰色方块，不按名字猜样子。

构建和 `scene model` 还会输出 `preview.html`：单个网页文件，内嵌模型和随包的 Three.js 运行库，断网也能打开，电脑和手机浏览器都能用鼠标或手指转动、缩放和平移，并切换斜视、正面、侧面、俯视、平视五种视角和白天、阴天、傍晚、夜晚四种光照。网页里的颜色和形状与草图一致，官方模型的画法相同，角落里会注明有几个只画了大小的灰色方块；游戏的左手坐标在网页里按镜像换算，左右朝向与游戏一致。

### 图片转像素方块

```text
python scripts/qianxing.py scene pixel-art picture.png --out pixel-output --width 32
python scripts/qianxing.py scene pixel-art picture.png --out floor-output --width 48 --plane floor --scale 0.2
```

把图片缩到 `--width`（默认取图片宽度，最多 64）格，按颜色为每格选最接近的纯色方块模板，生成 `pixel-art.gia`。高度默认按原图比例，可用 `--height` 指定，单边最多 512 格。`--plane wall` 竖立在 XY 平面，`floor` 平铺在 XZ 平面；`--scale` 是每格边长缩放，默认 0.1；`--origin X Y Z` 设左下角世界坐标；透明度低于 `--alpha-threshold`（默认 128）的像素跳过。

方块模板、代表色和尺寸表来自 [UGC-File-Generate-Utils](https://github.com/luern0313/UGC-File-Generate-Utils)，随包在 `scripts/pixel-blocks.json`，按 HSV 色锥中的距离选最接近的方块。这些方块模板不在场景模型目录里，因此不经过 `scene build` 的模型证据检查。`blocks.json` 列出每格的模板 ID 和坐标，`IMPORT.md` 说明导入步骤。方块数量就是物件数量，大图会占用较多物件额度，导入前先按 `blocks.json` 核对总数。导入和游戏内显示需在编辑器中复核。

加 `--blocks whitebox` 改用白盒长方体拼画。每格的颜色原样写入自定义颜色，不再受方块颜色表限制；相邻的同色像素合并成尽量大的矩形长方体，以减少物件数。`--colors N` 先把图片减到 N 种颜色（2–256），色块更大、物件更少。输出同样是 `pixel-art.gia` 和 `blocks.json`，另附 `preview.png`；竖墙画面朝向 -Z，草图从这一侧看。

描边细、色彩层次多的插画，格数和颜色都不要压得太低，否则描边断开、羽毛糊成一片。192×192 的翠鸟插画用 128 格宽、64 色约 3,400 个方块，描边和羽毛都能看清；64 格宽、32 色只需约 900 个方块，但细节明显丢失。

```text
python scripts/qianxing.py scene pixel-art picture.png --out pixel-output --width 128 --blocks whitebox --colors 64
```

## 用白盒零件建模

编辑器不能导入外部三维模型，物件的外观只能由官方模型和白盒拼出。`scene model` 把零件清单写成元件 GIA：每个元件以空模型（10005018）为主体，零件作为装饰物挂在上面，一个元件最多 999 个零件。导入后元件进入元件库，可反复摆放。

```json
{
  "schema": 1,
  "name": "长凳",
  "parts": [
    {"name": "座板", "shape": "cube", "position_m": [0, 0.42, 0], "scale": [1.8, 0.08, 0.48], "color": "#AD7146"},
    {"name": "左腿", "shape": "cube", "position_m": [-0.64, 0.19, 0], "scale": [0.14, 0.38, 0.42], "color": "#425650"},
    {"name": "右腿", "shape": "cube", "position_m": [0.64, 0.19, 0], "scale": [0.14, 0.38, 0.42], "color": "#425650"}
  ]
}
```

```text
python scripts/qianxing.py scene model bench.json --out bench-output
```

- 零件用 `shape` 选白盒，或用 `template_id` 选官方模型。`position_m`、`rotation_deg` 和 `scale` 是相对元件原点的局部变换，Y 向上；白盒在缩放 1 时约 1 米，枢轴在形状中心。三棱柱和三棱锥的截面是三角形，不旋转时尖角朝 -Z，枢轴在三角形的重心，沿 Z 从 -0.5 米到 0.25 米。
- `color`、`opacity`、`blend`、`solid` 的写法同布局物件。省略 `color` 时保留模型原色。
- 多个元件写在 `elements` 中，每项给 `key`、`name` 和 `parts`，输出到同一个 GIA。

输出 `model.gia`、`preview.png`（四视图软件草图）、`hero.png`（大图主视角）和 `IMPORT.md`。草图按游戏的左手坐标绘制，带深度和轮廓线，用来核对比例、穿插和左右朝向。

另附 `preview.html`，可在浏览器里转动查看，说明见[随包物件目录](#随包物件目录)一节末尾。

两个零件朝同一方向的面落在同一平面上并互相重叠时（贴面的饰条、与底座齐平的盖板、同高的两片水面），游戏分不清先画哪个，画面会闪烁。`scene model` 和 `scene build` 写出前会找出这类白盒面（长方体的六个面、圆柱和圆锥的底面），把后放的零件的那个面向外挪 6 毫米，结果的 `coplanar_faces_separated` 记录挪了几处。编辑器自带的地面在高度 0，顶面正好在 0 的地板也会被抬高 6 毫米。官方模型的网格未知，不在检查范围内。生成后按原配置回读元件、零件、变换、颜色和碰撞，不一致时不写出。记录结构与编辑器导出的元件 GIA 相同（主体组件、装饰物依赖和归属链接），对照样本见 [miliastra-3d-model-to-gia](https://github.com/Interverse/miliastra-3d-model-to-gia/tree/29932424a31e69104a109a94509f330e74866f01/reference-samples)。导入、外观和碰撞以编辑器为准。

### 读回现成的元件再改

`scene unpack` 把已有的元件读回成 `scene model` 能用的零件清单，改完再生成新的元件 GIA：

```text
python scripts/qianxing.py scene unpack LEVEL.gil --out unpacked [--template-id ID]
python scripts/qianxing.py scene unpack model.gia --out unpacked
```

输入可以是关卡 GIL，也可以是元件 GIA。GIL 里所有以空模型为主体、挂着装饰物的元件都会读出来，`--template-id` 只读其中一个。输出的 `model.json` 每个零件写成白盒形状名或官方模型 ID，带位置、旋转、缩放、颜色、透明度、叠加方式和碰撞开关，改完交给 `scene model` 就行。`rebuilt/` 是按原样重新生成的元件和草图（含 `preview.html`），用来核对读回是否完整。以官方模型为主体的元件、带节点图或其他组件的元件不在读回范围，组件只读回零件外形，元件上的运动器和节点图不会带过来。编辑器自己导出的元件 GIA 还没有拿真实文件核对过，读不了时改从保存后的关卡 GIL 读。

### 用建模脚本拼复杂模型

几十个零件以上的模型（机甲、载具、雕塑、整栋建筑），手写零件清单很难把控比例和对称。`scene model` 也接受 Python 建模脚本：脚本定义 `build()`，返回随包的 [miliastra-crazyworld-3d-modeling](https://github.com/FurinaWai77/miliastra-crazyworld-3d-modeling)（`vendor/miliastra-crazyworld/`）中的 `MiliastraSceneBuilder`。脚本里可以用 `Assembly` 先拼好一侧的腿、手臂或翼，再用 `place_assembly(..., mirror_x=True)` 镜像到另一侧。

```python
from scene_builder import Assembly, MiliastraSceneBuilder, P_BOX

def build():
    b = MiliastraSceneBuilder('哨塔')
    b.box('base', '塔基', -1, 1, -1, 1, 0, 0.6, color=(0.5, 0.5, 0.5, 1))
    b.cyl('body', '塔身', 0, 0, 0.6, 5, 1.2, color=(0.85, 0.85, 0.82, 1))
    return b
```

```text
python scripts/qianxing.py scene model tower.py --out tower-output
```

建模脚本用 Blender 的坐标：X 向右，Y 向前，Z 向上，颜色写 0–1 的 RGBA；生成时自动换算成编辑器坐标（Y 向上），并写出换算后的 `model.json`。超过 999 个零件时自动拆成多个元件，原点相同。布局的 `models` 也可以直接引用建模脚本，元件 key 取脚本文件名。

斜面、梯形和任意凸多边形的板没有现成白盒，可以拆成长方体和等腰三棱柱：任意三角形都能分成直角三角形，每个直角三角形再分成两个等腰三角形。[守望者机甲](../../samples/creator-demos/mech/README.md)的建模脚本里有自动拆板、按两圈轮廓围装甲和按关节摆姿势的写法，可以照着改。

建模方法看随包技能的说明：[道具和载具](../../vendor/miliastra-crazyworld/references/hero-props.md)先定轮廓和两三处辨识特征，[造型语言](../../vendor/miliastra-crazyworld/references/shape-language.md)从用途推形体，[白盒拼装和细节](../../vendor/miliastra-crazyworld/references/primitive-building-and-dressing.md)先拼一组代表件、核对后再重复。实测尺寸在 `vendor/miliastra-crazyworld/data/measured_bounds_seed.json`。

整片场景也可以写成建模脚本。布局里写 `"builder": "garden.py"`，脚本生成的每个零件都成为独立的静态物件，`objects` 可以省略，写了就追加在脚本物件之后。官方模型用 `fit(...)` 放置：它按 `measured_bounds_seed.json` 里的实测包围盒把模型底面落到地面，不必自己换算枢轴。

```json
{"schema": 1, "version": "7.2", "mode": "beyond", "builder": "garden.py"}
```

场景先定主视角和路线，再放体块，最后才补植物和小物件，做法见随包技能的[场景构图](../../vendor/miliastra-crazyworld/references/scenic-composition.md)和[原生模型搭配](../../vendor/miliastra-crazyworld/references/scenic-prefab-recipes.md)。

整个流程不需要 Blender。装了 Blender 的创作者可以按随包技能的[入门说明](../../vendor/miliastra-crazyworld/references/getting-started.md)额外得到可编辑的 `.blend` 和带光照的渲染图，那是可选的加强，插件的生成、回读和草图都不依赖它。

## 一次做成完整关卡

`produce` 同时声明 `level` 和 `scene` 时，布景直接写进新生成的关卡，交付目录里的 `level.gil` 就是包含布景的完整关卡，不必先导入 GIA 再搭场景。`scene/` 下仍保留单独的 `scene.gia` 和 `model.gia`，需要时可单独导入。

```json
{"schema": 2, "level": {"spec": "level.json"}, "scene": {"spec": "scene.json"}}
```

```json
{"schema": "miliastra-level-spec/v1", "id": "tea-garden", "templates": []}
```

布局可加 `"models": "models.json"` 引用一份元件配置，物件写 `"model": "元件 key"` 摆放元件实例，只需 `key`、`name`、`position_m` 和可选 `rotation_deg`：

```json
{
  "schema": 1, "version": "7.2", "mode": "beyond", "models": "models.json",
  "objects": [
    {"key": "ground", "name": "地面", "shape": "cube", "position_m": [0, -0.25, 0], "scale": [24, 0.5, 24], "color": "#6E9B5B"},
    {"key": "wall", "name": "石质围墙", "template_id": 20001117, "position_m": [9, 0, 0]},
    {"key": "tea", "name": "茶亭", "model": "pavilion", "position_m": [0, 0, 0]}
  ]
}
```

普通物件按编辑器保存静态布景时的组件写入摆放区，元件写入元件库并附带零件，实例的零件另存为实例装饰物。`scene/level-placement.json` 列出写入的实体 ID 和元件模板 ID，最终 GIL 仍经过原生审计。只要单独的 GIA 时，在 `scene` 中写 `"into_level": false`。`level.json` 的 `templates` 可以为空列表，需要界面时再声明控件模板。

玩家默认在原点出生。布局可加 `"spawn": {"position_m": [0, 0.1, 12], "rotation_deg": [0, 180, 0]}` 指定位置和朝向，朝向 0 度面向 +Z。大件常摆在原点，容易和出生点重叠，玩家一进关卡就走不动。遇到这种情况 `produce` 在结果的 `native_static_scene.spawn_notices` 里说明和哪些物件重叠，并给一个空位置作参考；关卡照常按描述生成，换不换由创作者决定。这项检查只看白盒，官方模型看不出中间是不是空的。

### 让元件动起来

元件实例可加 `motion`，写进关卡时在元件上挂一个开局就启动的路径运动器。四种写法：

| 写法 | 效果 | 参数 |
| --- | --- | --- |
| `{"spin": {"axis": "z", "seconds": 8}}` | 绕自身轴匀速转一圈 | `axis`（`x`、`y`、`z`）、`seconds`（转一圈的秒数）、可选 `reverse` |
| `{"swing": {"axis": "x", "angle_deg": 30, "seconds": 4}}` | 来回摆动 | `angle_deg`（单侧最大角度，0–170）、`seconds`（一个来回） |
| `{"move": {"offset_m": [0, 2, 0], "seconds": 6}}` | 来回平移，比如升降门 | `offset_m`（离开起点的位移）、`seconds`（一个来回） |
| `{"path": {"waypoints": [...], "loop": "restart"}}` | 自定路线 | 1–20 个路点，每个给相对起点的 `position_m`、`rotation_deg` 和到达用的 `seconds`；`loop` 为 `once`、`bounce` 或 `restart` |

转动围绕元件的原点，建模时把转轴放在原点上。运动器挂在元件上，同一个元件的所有摆放要么都不动，要么动法相同；需要不同动法时，把元件复制一份换个 key。网页预览 `preview.html` 按同样的路点播放动作，可以暂停。路点的旋转在游戏里按元件自身轴向叠加还是按世界轴向叠加尚未在编辑器核对，带初始旋转的元件导入后先看一遍动作。

### 地形一起写进关卡

布局可加 `environment.terrain`，`produce` 写关卡时按区域改关卡自带的地形格。新关卡的地形是 20×20 格，每格 5 米，覆盖原点周围 ±50 米，格子边线落在 5 的整数倍上，默认是顶面高 0 米的一层草地。

```json
"environment": {"terrain": [
  {"from_m": [-25, -30], "to_m": [25, -20], "top_m": 5},
  {"from_m": [16, -6], "to_m": [26, 10], "top_m": -2.5, "water_top_m": 0},
  {"from_m": [-1, 16], "to_m": [1, 32], "path": true, "material": "tile"}
]}
```

`from_m` 和 `to_m` 是地面上的 `[x, z]` 米，区域内格心落在范围里的格子都会改；区域窄到盖不住格心时，改它中间那一格。`top_m` 是地面顶部高度，`water_top_m` 是水面高度，都取 2.5 米的整数倍，水面要高于地面。`material` 可选 `grass`、`tile`、`sand`、`stone_wall`、`snow`，`path` 铺路，`slope` 设直线斜坡（`+x`、`-x`、`+z`、`-z` 或 `flat`，方向是下降的一侧）。后写的区域覆盖先写的。草图和 `preview.html` 画出整块地形，改过的格子按材质和水面上色，网页预览的初始视角对准布景而不是整块地形。物件的高度要和改过的地面对齐，比如地面抬到 5 米，摆在上面的物件 `position_m` 的 y 也从 5 开始。

天空和灯光写在游戏描述的 `scene.environment` 里：`sky` 设几点、星空、银河和云，`lights` 摆点光源。[写法](../workflows/game-systems.md#天空和灯光)

## 修改已有 GIL

先用 `inspect LEVEL.gil` 的 `scene` 部分查看场景、触发器和关卡配置，或用 `project inspect LEVEL.gil --scope scene` 查询原生物件、自定义元件实例与已知挂载。为 `native plan` 编写 schema 2 补丁，填入原始 GIL 的 `base_sha256` 和表中所需的 `allowed_top_level_fields`。审阅计划后，用 `native apply --plan` 写出新的 GIL。步骤和保护范围见[原生修改](../gil/native-changes.md)。

| 操作 | 对象与参数 | 可写章节 |
| --- | --- | --- |
| `place_static_scene` | 以 `source` 选择已生成的静态 GIA，按 `prototypes` 复用同模型实例，指定 `version:"7.2"`、`mode:"beyond"` 和可选整体 `offset_m`。 | 5、6 |
| `duplicate_entities` | `copies` 逐项给 `key`、`name`、`source_entity_id` 和可选变换。保留原模板与已有图挂载。适用于已校准的普通实例。 | 5、6 |
| `arrange_instances` | 以布局键创建和更新同一批实例。支持显式物件和等距直线阵列。见[重复布设](#重复布设)。 | 5、新建时加 6 |
| `place_model_instances` | 从同版本模式的 `source` GIL 中选择普通原生平台模型实例。每个 `instances` 条目填写 `key`、`name`、`model_entity_id`、`position_m`。 | 5、6 |
| `create_object_templates` | 从 `source` 绑定纯动态原生模型样本，给 `version`、`mode`。 `templates` 每项为 `key`、`name`、`model_entity_id`，可选 `scale` 和支持的白盒 `parts`。 | 4、6、27 |
| `instantiate_object_templates` | `instances` 项逐个设置 `template_id` 或同一补丁前序的 `template_key`，再给 `key`、`name`、`position_m` 及可选变换。实例装饰物使用独立 ID 并保留模板来源。 | 5、6、27 |
| `set_object_transform` | `section:5` 与 `entity_id` 选择一个已放置的普通静态对象，给 `position_m`、`rotation_deg`、`scale` 中要改的值。 | 5 |
| `set_entity_transform` | `section:5` 和 `entity_id` 选择已有实例，支持已识别的平台物件与本地元件实例。提供要改的 `position_m`、`rotation_deg` 或 `scale`。基底和结果均须通过严格原生审计与工程引用检查。 | 5 |
| `append_decorations` | `section:4` 与 `entity_id` 选择已有装饰列表的动态白盒或空模型元件。`parts` 每项给 `shape_id`、`name`、局部 `position_m`，可选 `rotation_deg`、`scale`、`color_rgb`、`solid`。 | 4、27 |
| `set_decoration` | `section`、`entity_id`、`decoration_id` 唯一定位现有零件，再给要改的局部变换或 `color_rgb`。 | 27 |
| `add_box_trigger` | `entity_id` 选择已有图组件、尚无触发器的普通动态场景对象。可传 `section:4` 编辑模板。设置 `size_m` 和可选 `offset_m`。触发器 ID 为 1，匹配进入的角色实体。 | 4 或 5 |
| `add_native_movers` | `entity_id` 与 `version:"7.2"`、`mode:"beyond"`。 `motions` 填有名称的直线运动或路径，路径项可给 `waypoints:[{position_m,rotation_deg,seconds}]` 和 `loop`。 `position_m` 为初始物件的相对偏移。跟随组件用 `native_components` 的 `follow`，由节点图指定跟随谁。 | 4 或 5 |
| `set_linear_motion` | `entity_id`、`motion_id` 选择已有的直线运动器，显式给 `version`、`mode`、`seconds` 与 `displacement_m`。保留运动器身份和启动设置。 | 5 |
| `set_native_preset_state` | `section`、`entity_id` 与 `state_id` 选择模型已有的状态记录，写入对应模型的 `value`。取值以该模型预设为准。运行时可用实体创建图设置初始模型显示，并用同一组节点切换可见性。 | 4 或 5 |
| `set_scene_camera` | `camera_id` 选择已有模板，给 `distance_m` 或 `fov_deg`。更新已校准的关联距离，保留镜头类型和安装关系。 | 18 |
| `set_scene_point` | `point_id` 选择已有预设点或被出生点引用的预设点，给 `position_m` 或 `rotation_deg`。 | 11 |
| `add_scene_points` | 为 `points` 的每项填写 `name`、`position_m`、可选 `rotation_deg` 和 `point_id`。添加后可绑定为复苏检查点。 | 11 |
| `set_terrain_cells` | `terrain_id`、`version:"7.2"`、`mode:"beyond"`。`cells` 每项提供 `index:[x,z]` 和可选矩形另一角 `to:[x,z]`，以及要改的层数、材质、水体、路径或直线斜坡。 | 7 |
| `native_sky` | 改关卡的天空，或用 `environment_id` 改指定的一个；写 `name` 时新建一个。可设 `hour`、`follow_clock`、`stars`、`milky_way`、`clouds`。 | 6、15 |
| `set_point_light` | `light_id`，提供 `position_m`、`radius_m`、`range_m`、`intensity` 中要改的值。环境与光源的既有链接保留。 | 15 |
| `add_point_light` | `name`、`position_m` 创建点光源，登记到关卡的天空或 `environment_id` 指定的环境。可设 `radius_m`、`range_m`、`intensity`。 | 6、15 |
| `set_object_look` | `section`、`entity_id` 选择元件或摆放的物件，设 `color`、`opacity`、`blend` 和 `material`（`ice`、`stone`），盖住整个物件和它的装饰物。都不写时恢复原来的颜色。 | 4 或 5 |

`set_entity_transform` 使用场景查询返回的 `spatial.transform`。向量均按原生 XYZ 顺序，Y 向上。位置单位为米，旋转为原生角度，缩放各轴为正数。只改指定向量，保留目标的其余组件。用 `native diff --allow-fields 5` 检查输出，`spatial_objects` 给出已识别的空间差异。动态物件写入的是初始布设，运行中节点图仍可更新它。

### 重复布设

在已有 7.2 超限 GIL 中选择可复制的普通静态实例或机关作为原型。使用 `inspect` 的 `scene` 部分或 `project inspect --scope scene` 取得 `source_entity_id`。在 schema 2 原生补丁中加入 `{"op":"arrange_instances","source":"layout.json"}`，并按需允许字段 5 和 6。路径相对补丁文件，MCP 内联补丁的路径相对工程根。

```json
{
  "schema": 1,
  "version": "7.2",
  "mode": "beyond",
  "offset_m": [2, 0, 0],
  "objects": [
    {"key": "gate", "source_entity_id": 1077936130, "name": "Gate", "position_m": [4, 0, 1]}
  ],
  "arrays": [
    {"key_prefix": "posts", "source_entity_id": 1077936129, "start_m": [0, 0, 0], "step_m": [0, 0, 2], "count": 3}
  ]
}
```

`objects` 和 `arrays` 可以同时使用。阵列按步进向量生成 `posts/0001`、`posts/0002` 等键。`count: 0` 代表本轮阵列没有布设项。整体偏移叠加到显式位置和阵列位置。`rotation_deg`、`scale` 可按物件或阵列填写。新建时未指定的变换沿用原型，`name` 默认使用布局键。已有键只更新声明的变换，保留名称、模板、组件及图挂载。原型应与已有实例的模板、模型和静态类型一致。

计划中的 `arrangements` 列出创建、变换更新、无变化和保留项，以及对应的实例 ID 和操作前后变换。应用后保留输出 GIL 和 `layout-bindings.json`。MCP 与 `produce` 将映射写入交付目录。CLI `native apply` 在 JSON 报告的 `layout_bindings` 中返回同格式映射，可将该对象另存为 JSON。

下一轮使用上轮输出 GIL 作为基底，更新补丁的 `base_sha256`，并在操作中填入 `"previous_bindings":"layout-bindings.json"`。调整已有实例时保留其布局键，新增实例使用新键。布局中省略的旧键显示为 `retained`，实例及映射仍可供后续使用。每轮使用新的计划和输出路径。`produce` 的后续挂图可用 `{"ref":"entity:gate"}`，详见[制作链](../workflows/produce.md#按名称连接制作阶段)。

白盒形状 ID 支持长方体 `10009001`、球体 `10009002`、圆柱 `10009008` 和圆锥 `10009009`。颜色为 `#RRGGBB`。新增装饰写到元件，场景已有实例的装饰列表独立保留。单个元件的零件外形用 `scene unpack LEVEL.gil --template-id ID --out DIR` 读回后在 `rebuilt/preview.html` 里看。

`scene preview LEVEL.gil --out PREVIEW` 预览 GIL 中读到的实体世界坐标。运行 `scene preview LEVEL.gil --before OLD.gil --out PREVIEW` 或 MCP `scene_preview` 可按原生对象键对照新增、移动、旋转和移除。`top.png` 和 `side.png` 使用同一比例，并在各实体的原点处绘制标记，符合条件的白盒另绘按缩放计算的单位包围盒近似。`layout.json` 与返回摘要的 `coverage` 分别统计当前和对照文件中的索引实体、有世界坐标的实体、仅有原点而无法绘制轮廓的实体、缺少世界坐标的实体与未解析记录。模型尺寸、编辑器导入和游戏运行需另行核对。触发路线可按[联合模拟](../workflows/joint-simulation.md#盒形触发路线)检查离线模型。

`scene export-whitebox LEVEL.gil --template-id ID --out OUTPUT` 将原点空模型元件的白盒零件另存为独立 `whitebox.gia`。它随包记录形状、局部变换、颜色和依赖索引。使用 `"scene":{"whitebox":{"source":"@level","template_id":ID}}` 可在制作任务最终 GIL 上执行相同导出。交互、组件和每个实例的修改由 GIL 版本承载。 [原生玩法制作](native-gameplay.md)

### 核对零件组和枢轴

把门板和把手画在同一草案坐标系中，再按各轴包围盒的相对比例定枢轴。下面用 `[0, 0.5, 0.25]` 把枢轴放到门的左侧中高点。零件按轴对齐包围盒计算，`scale` 是草案中单位白盒的三轴尺寸。

```json
{
  "schema": 1,
  "kind": "whitebox-pivot",
  "version": "7.2",
  "mode": "beyond",
  "groups": [
    {
      "key": "door",
      "pivot_relative": [0, 0.5, 0.25],
      "parts": [
        {"name": "门板", "shape_id": 10009001, "position_m": [5, 1, 0], "scale": [2, 2, 0.25]},
        {"name": "把手", "shape_id": 10009002, "position_m": [5.75, 1, 0.25], "scale": [0.25, 0.25, 0.25]}
      ]
    }
  ]
}
```

将 JSON 交给 `scene_preview` 或 `scene preview`，在俯视及侧视图里看十字标记。`layout.json` 的 `pivot_groups` 给出建议枢轴位置、原零件位置和相对枢轴的新位置。把新位置加回枢轴坐标可复原初始摆放。该配置只用于软件草案，原生枢轴写入需要同版本、同模式的实物对照样本。 [上游白盒枢轴参考](https://github.com/Ayn1631/Miliastra-Tools/blob/44db6abd01ac80d135ad3c06b3ea388e879b5b69/docs/gpt2gia.md)

查看地形栅格时用 `inspect LEVEL.gil --terrain-id ID`。每格 5 米，每层 2.5 米，可读取格心、顶部高度、水面、路径及斜坡。平格用顶部高度定位布景，斜坡的落点高度需要按落点复核。写入只改已有格。材质使用 `grass`、`tile`、`sand`、`stone_wall`、`snow`。地块 `layers` 加上 `water_layers` 的合计从 1 到 20。道路用 `path:true`，水体用 `water_layers`，直线斜坡用 `slope` 的 `+z`、`+x`、`-z`、`-x` 或 `flat`，方向对应下降的一侧。水体和道路、直线斜坡分格布设。先保存关卡副本，再按需要烘焙寻路。

交互的图和 Lua 通过已有[制作链](../workflows/produce.md)装配。用 `nodes_lookup` 查看“进入碰撞触发器时”和“获取角色归属的玩家实体”的编译器端口声明，再与目标版本资料或已有工程证据核对。将节点图挂载到触发器所属实体。需要只提示进入者时，声明 `server_to_client` 信号，以业务参数中的玩家实体做定向目标。用已有 HUD 控件的 Lua 映射注册和注销信号处理，参见[复杂类型协议](../workflows/protocol-v2.md)与[客户端装配](lua/client-assembly.md)。

### 房间入口示例

选一个尺寸明确的触发区，先用已有组件，或按本页生成盒形触发器。下面的服务端图应挂在触发器所属实体上。

```python
"""
graph_id: qianxing_scene_entrance
graph_name: SceneEntrance
graph_type: server
"""
from app.runtime.engine.graph_prelude_server import *

class SceneEntrance:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_进入碰撞触发器时(self, 进入者实体, 进入者实体GUID, 触发器实体, 触发器实体GUID, 触发器序号):
        观察玩家 = 获取角色归属的玩家实体(self.game, 进入者实体)
        发送信号(self.game, 信号名="room_entered", session_key="room", round_id=1, sequence_id=1, viewer=观察玩家, entered=True)

    def register_handlers(self):
        return
```

在 `produce` 中启用 `protocol_native:true`，用 schema 2 声明下面的信号。`graphs.spec` 指向该服务端图的构建配置。先用回读得到的图 ID 和触发器所属实体 ID 建立 `mount` 计划，再核对最终存档中的图、信号和挂载。

```json
{
  "schema": 2,
  "signals": [
    {
      "name": "room_entered",
      "direction": "server_to_client",
      "policy": "ordered",
      "target": "field:viewer",
      "fields": [
        {"name": "viewer", "type": "entity"},
        {"name": "entered", "type": "boolean"}
      ],
      "phases": ["ready"]
    }
  ]
}
```

在关卡的既有 HUD 准备名为 `RoomEntryHint` 的根控件。用实际 Lua 映射把脚本装配到对应 GIL 中，进入触发区后此控件应显示。第五个参数是 `entered`，前三个是现有协议的信封字段。

```lua
local hint
local signal = "room_entered"

function OnInit()
    hint = game.FindClientUIRoot("RoomEntryHint")
    if hint then
        hint:SetVisible(false)
    end
    script:RegisterServerSignalHandler(signal, function(_, params)
        if hint and params[5] == true then
            hint:SetVisible(true)
        end
    end)
end

function OnDestroy()
    script:UnregisterServerSignalHandler(signal)
end
```

## 原生范围与检查

GIA 构建回读对象、模型定位器、静态标记及 float32 变换。GIL 修改的范围由计划绑定，已知配置逐项回读。平台编辑器中的摆放、保存和游戏内交互各自记录。组合的子零件、地形曲面及光照预览以游戏为准。原生场景生成模板、动态元件组、带曲线天空和转角斜坡需要各自的格式对照。

文件字段与模式的依据见[官方实体摆放](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhnffmieeqbg)、[官方模型配置](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhrutdio6904)、[8itlab 物件封装](https://github.com/8itlab/genshin-miliastra-mcp/blob/70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene/blocks.mjs)、[8itlab 场景记录](https://github.com/8itlab/genshin-miliastra-mcp/blob/70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene-save.mjs)和 [XingGou 静态 GIA](https://github.com/Crazyfourrrrrrrrrrr/XingGou/blob/5e05593e1c392c2a65885317111a1fa8425f7854/core/static_gia.py)。
