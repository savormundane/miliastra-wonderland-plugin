# 复用一段行为，只调整一个实例

插件在制作时把组件和工程手写逻辑装配成普通客户端 Lua。每个实例各自创建状态。控件、输入、反馈、重开时机都由工程指定。千星编辑器负责原生对象、场景接线、导入与运行调试。

可以[从空目录开始试玩](#starter-kit)，也可以[从现有工程提取模板](#从现有工程提取模板)或[只复用组合](#组合与成员)，再[用同一局验证修改范围](playtest-recording.md#检查实例的修改范围)。

## Starter Kit

在已配置开发环境的插件根目录打开 PowerShell。`progress@1` 提供推进、暂停、继续和重开。`confirm@1` 复用同一份 `track@1`，再加入 `confirmation@1` 管理选择、取消和确认。两者都只用客户端控件，无需其他项目的文件。用 `project kits` 查看每个实例的参数范围、初始值和实际控件名称。

```powershell
$tool = (Resolve-Path scripts/qianxing.py).Path
$launcher = (Resolve-Path scripts/mcp_launcher.cjs).Path
$trial = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("starter-" + [guid]::NewGuid()))
Set-Location -LiteralPath $trial.FullName
python $tool project kits
'{"id":"Trial","defaults":{"track@1":{"goal":7}},"edits":{"Track":{"bind":{"advance":"Tap"}}}}' |
  Set-Content -Encoding utf8 options.json
python $tool project start kit --kit confirm@1 --game options.json --out v1
python $tool produce v1/job.json --out build
node $launcher --play build/play.json --record take
```

点一次推进，暂停后再点一次推进并标记。继续后再推进三次，选择并确认，最后重开。保存记录，检查暂停时被拒绝的理由。`goal` 为目标值，范围 2 到 8，`amount` 为每次推进量，范围 1 到 8。下面只把本实例推进量改为 2。同样四次有效推进，原版停在 4，新版达到 7，确认行为也会改变。

```powershell
python $tool project inspect v1/job.json --scope source --summary --out first.json
'{"edits":{"Track":{"set":{"amount":2}}}}' | Set-Content -Encoding utf8 edit.json
python $tool project start components --from-project first.json --game edit.json --out v2
python $tool produce v2/job.json --out updated
node $launcher --review updated/play.json --recording take/recording.json --compare --out review
```

打开 `review/review.html`。也可以从复盘页导出修改文件代替 `edit.json`。恢复时读取 `v2` 的新收据，用 `{"edits":{"Track":{"reset":["amount"]}}}` 另存下一版。若目标值改变导致另一组提前完成，复盘会标出联动，请按实际设计核对。

`v1` 只保留五个文件。`job.json` 存放选中的组合、行为定义、工程默认值和实例，`game.lua` 处理输入与反馈，`level.json` 声明控件模板和挂载，`play.json` 存放画布、启动断言和回归用例，`compiled.lua` 由前述源码生成。将这五个文件放到新目录后，重新读取 `job.json` 即可续改。需要更改手写逻辑时通过 `game.lua` 字段提交正文，保持生成脚本与工程一致。使用制作目录中的 `play.json` 试玩。

若直接修改了 `job.json`、`game.lua`、`level.json` 或 `play.json`，请用 `python $tool project assemble v1/job.json --out rebuilt` 在新目录重建。这个命令只读取上述四份源码，允许缺少旧的 `compiled.lua`。常规制作仍会检查脚本和源码是否一致。确认新版本后再用 `produce rebuilt/job.json --out rebuilt-build` 制作。

### 从现有工程提取模板

在上面的工作目录继续。输入是可编辑组件工程的 `job.json`。普通组件工程和用模板创建的工程都可以提取。手动改过源文件时先用 `project assemble` 重建，保留旧目录。

```powershell
python $tool project kit v1/job.json --out draft
```

打开 `draft/creator.html`。这份离线页面含源工程的手写入口，请留在本地。也可以直接编辑 `draft/selection.json`。按下列顺序检查自己的选择。

1. **组合实例**。按实例名选择要复用的组合。同类型可选多份，定义只提取一次。单独的基础实例不会自动变成组合。
2. **默认参数**。在「工程默认值」勾选要保留的项。取消勾选会恢复定义默认值。在「实例参数」中，点「设为工程默认」可将当前覆盖用于同类型实例，同时清除这一项局部覆盖。其他实例或成员的覆盖仍然优先。
3. **控件绑定**。展开「控件绑定」改名或取消覆盖。取消后名称回到 `实例名/角色`。每个实际控件名只能对应一个角色。主脚本需通过 `COMPONENTS` 使用这些名称。
4. **回归用例**。实例下方预告移除后会排除的用例。去掉组合时，直接依赖其角色、参数或判定的原有用例会自动排除。在「补充用例」可载入本版[从标记追加的用例](playtest-recording.md#从标记追加用例)，也可以手写。保留至少一条有明确预期的用例。检查「入口接线」内哪些生效参数还没有被预期直接引用。
5. **手写入口**。沿用入口会整体复制 `game.lua`、控件模板、画布、启动用例、绘制检查和 `wiring`。必需实例和明确连接不能缺失。移除尚未声明为可选的实例时，先核对依赖，选择「编辑入口或从 JSON 载入」。可用另一份模板或 `project inspect --scope source` 的完整结果，只取入口字段。请核对自己的 Lua、文案和用例中是否仍有原工程专用内容。
6. **新模板**。填名称、类型版本、新工程标识及在千星编辑器中要检查的事项。点「导出选择清单」，把下载的清单保存到工作目录，如 `choice.json`。清单含五份源码的校验值，只适用于该版本。

例如从 `confirm@1` 创建的工程只保留进度时，取消 `Confirm`，保留 `Track` 与推进、暂停、重开用例。原入口仍依赖确认组合，页面会提示缺少 `Confirm`。运行 `python $tool project kits progress@1 --out entry.json`，载入 `entry.json` 的入口。上次模板留下的千星待验事项也可以逐项更新。

还在修改入口时，打开「保存与验证」里的「暂存或恢复草稿」。草稿可保存尚未解决的依赖和未完成的 JSON，只能在来源一致的创作页恢复。草稿和选择清单都保留在本地，只有通过试制的 `kit.json` 用于新建工程。

保存前请审阅要执行的代码。以下第一步从清单试制，第二步在空目录中只使用产出的 `kit.json`。

```powershell
python $tool project kit v1/job.json --selection choice.json --out library
$kit = (Resolve-Path library/kit.json).Path
$fresh = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("independent-" + [guid]::NewGuid()))
Set-Location -LiteralPath $fresh.FullName
python $tool project start kit --kit-file $kit --out source
python $tool produce source/job.json --out build
node $launcher --play build/play.json --record original
```

模板保存时会先在临时目录从序列化的文件重新建工程，用 `produce` 检查本次 GIL 的挂载、启动和已选用例。失败时不会写出模板目录。`library/preview.png` 与 `library/validation.json` 供核对，后者记录文件摘要、试制关卡摘要及每条用例结果。复制 `kit.json` 即可复用。生成后按普通组件工程维护，修改参数、重新制作并[对照同一局](playtest-recording.md#重放与对照)。

试制只能覆盖已执行的操作，无法证明所有分支都已脱离原工程。需要场景对象、服务端接线或设备操作的内容仍由千星编辑器和实际工程负责。

### 直接编辑模板文件

```powershell
python $tool project kits progress@1 --out template.json
python $tool project inspect v1/job.json --scope source --composition track@1 --out track.json
python $tool project start kit --kit-file template.json --out independent
```

导出的模板是完整 JSON。可把提取的 `track.json` 对象放进 `recipes` 数组，按下表调整其他字段。模板和组合都包含 Lua，使用前请审阅。用新版本保存修改，既有工程不会自动跟随模板升级。

| 字段 | 用途 |
| --- | --- |
| `schema`、`type`、`title`、`id` | 格式版本 1、带版本的模板标识、显示名、工程标识。可加 `description`。 |
| `recipes` | 组合对象数组。每份含 `compositions` 和可选的 `definitions`。同版本同内容会去重，内容冲突会报错。 |
| `instances` | 用稳定实例名选择组合的确切版本。`controls` 绑定实际控件名，`overrides` 和 `member_overrides` 写局部覆盖。 |
| `defaults` | 按类型与版本给定工程默认参数。创建时可用 `game.defaults` 逐项替换，`game.edits` 调整指定实例的参数和绑定。 |
| `lua`、`templates` | 手写的客户端逻辑和控件声明。创建控件时使用 `COMPONENTS` 提供的控件名和 `TEMPLATES` 分配的索引。可指定 `canvas`。 |
| `case`、`regressions` | 启动画面用例和[独立回归用例](playtest-recording.md#回归用例)。可用 `render_checks` 补充控件检查。 |
| `wiring` | 可选的[入口依赖与动作观察](#声明入口依赖与行为接口)。缺少声明的实例列入待核对项。 |
| `editor_checks` | 千星编辑器待验清单。模板类型、标题、内容摘要和清单存入 `job.json` 的 `components.kit_origin`。再次提取时可以核对和修改。导入、挂载和设备体验需另行验证。 |

MCP 通过 `capabilities` 的 `starter_kits` 查看模板，调用 `project_start(starter="kit", game={"kit":"progress@1"}, output="v1")`。`game.kit` 也接受完整模板对象。后续沿用 `revision_arguments` 里的 `components` 类型和五份摘要。`produce` 执行用例，`simulate` 传入 `play_arguments` 可再次运行。传入录制文件时执行同局复盘。

### 浏览本地库与升级

在同一工作目录准备 `kits` 文件夹。将每个版本放在独立子目录的 `kit.json` 或 `名称.kit.json`。单独提取的组合使用 `recipe.json` 或 `名称.recipe.json`。先按目录检索，再选择同一模板的两个版本。下面假设 `v1` 的创建来源是 `kits/first/kit.json`，修订版是 `kits/next/kit.json`。

```powershell
python $tool project library kits --out catalog
python $tool project library kits --query "每次增加"
python $tool project compare kits/first/kit.json kits/next/kit.json
python $tool project upgrade v1/job.json --before kits/first/kit.json --other kits/next/kit.json --save-plan preview.json
```

打开 `catalog/library.html`，按动作、成员、参数、类型或用例筛选。索引列出同版本内容冲突、不可读文件、组合关系、版本差异和待验事项。检索和比较不运行 Lua。`metadata_only` 只说明已读取配置。

升级要求源工程留有与旧模板内容一致的来源摘要，新模板同名且版本更高。预览里的 `local_changes` 是本地编辑，`proposed_changes` 是准备应用的差异。相同字段被双方改成不同值时查看 `conflicts`。入口 Lua 和操作数组按整体比较。保留本地修改后无法装配时看 `validation_error`。只有 `ready=true` 才能使用这份预览。

```powershell
python $tool project upgrade v1/job.json --from-plan preview.json --out upgraded
python $tool produce upgraded/job.json --out upgraded-build
node $launcher --review upgraded-build/play.json --recording take/recording.json --compare --out upgraded-review
```

应用前重新核对两份模板文件和工程摘要。预览文件包含本地路径，请留在本地。升级会在新目录修订原工程，保留工程标识、地图尺寸、入口脚本名、模板别名、试玩挂载路径和不冲突的本地修改。新工程可以离开组件库独立维护。升级完成仍要试制、复盘和核对千星待验事项。

## 从两个独立计数器开始

在已配置开发环境的插件根目录打开 PowerShell。先查看可用类型，再切换到一个新目录。下面使用同一脚本和两份绑定，方便检查两个实例能否独立变化。

```powershell
$tool = (Resolve-Path scripts/qianxing.py).Path
$launcher = (Resolve-Path scripts/mcp_launcher.cjs).Path
python $tool project components
$trial = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("components-" + [guid]::NewGuid()))
Set-Location -LiteralPath $trial.FullName
```

这里用一块点击区域和一个文字控件显示每个实例的状态。`controls` 保存工程给控件起的唯一名称。脚本负责实际创建控件并使用这些名称。

```powershell
$hostLua = @'
local function bind(item, x)
    local function create(template, name)
        local c = game.InstantiateClientUIControl(template, script.object)
        c.name = name
        c:SetAnchorMin(0.5, 0.5)
        c:SetAnchorMax(0.5, 0.5)
        c:SetPivot(0.5, 0.5)
        c:SetSizeDelta(180, 100)
        c:SetAnchoredPosition(x, 0)
        c:SetActive(true)
        c:SetVisible(true)
        return c
    end
    local label = create(TEMPLATES.Label, item.controls.value)
    label.text = tostring(item.get())
    local area = create(TEMPLATES.Area, item.controls.input)
    area.raycastTarget = true
    area:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
        label.text = tostring(item.trigger())
    end)
end
function OnStart()
    script.object.showCursor = true
    bind(COMPONENTS.Left, -200)
    bind(COMPONENTS.Right, 200)
end
'@
@{
  id = "IndependentInputs"
  lua = $hostLua
  templates = @(@{kind="text"; name="Label"}, @{kind="area"; name="Area"})
  components = @{ instances = @{
    Left  = @{ type="counter@1"; controls=@{input="LeftInput"; value="LeftValue"} }
    Right = @{ type="counter@1"; controls=@{input="RightInput"; value="RightValue"} }
  }}
  case = @{ events=@(); asserts=@(
    @{at=0.1; kind="control"; name="LeftValue"; field="text"; equals="0"},
    @{at=0.1; kind="control"; name="RightValue"; field="text"; equals="0"}
  )}
} | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath blueprint.json -Encoding utf8
python $tool project start components --game blueprint.json --out v1
python $tool project inspect v1/job.json --scope source --summary --out first.json
python $tool produce v1/job.json --out build1
node $launcher --play build1/play.json --record take
```

两边各点两次，点「保存并复盘」。两边应分别显示 2。使用制作后的 `build1/play.json` 录制，里面有这次 GIL 对应的实例和控件映射。源工程的 `play.json` 仍引用待制作的 `@level`。

## 改一次，再恢复一次

在复盘页点「调整参数」，将 Right 的 `step` 改为 3，点「导出参数修改」，把文件保存到当前工作目录。页面只导出修改，旧关卡、历史画面和原工程保持原样。导出的 `base_script_sha256` 会阻止把修改套在另一份组件脚本上。

```powershell
python $tool project start components --from-project first.json --game component-edits.json --out v2
python $tool project inspect v2/job.json --scope source --summary --out second.json
python $tool produce v2/job.json --out build2
node $launcher --review build2/play.json --recording take/recording.json --compare --out changed
```

打开 `changed/review.html`，点 Right 的「定位差异」。第一次点右边时应看到 1 变为 3，最后左边仍为 2，右边为 6。切换到新版，点「调整参数」，在 Right 的 `step` 旁点「恢复默认」，导出为 `reset.json`。切换版本会改变面板的修改依据。

```powershell
python $tool project start components --from-project second.json --game reset.json --out v3
python $tool produce v3/job.json --out build3
node $launcher --review build3/play.json --recording take/recording.json --compare --out restored
```

打开 `restored/review.html` 核对原版和恢复版。若还有差异，先检查[实例对照与逐帧观察](playtest-recording.md#检查实例的修改范围)。不要把未操作的区域判为通过。

## 工程如何复用

| 层次 | 写在哪里 | 修改的效果 |
| --- | --- | --- |
| 定义 | 内置库或 `components.definitions` | 版本固定，定义参数类型、约束、默认值和创建实例的 Lua。 |
| 工程默认 | `components.defaults` | 按类型调整同一工程的继承值，例如 `{"counter@1":{"step":2}}`。 |
| 实例 | `components.instances` | 用稳定名称指定 `type`、可选局部 `overrides` 和可选 `controls`。 |
| 手写逻辑 | `game.lua` | 用 `COMPONENTS["实例名"]` 访问实例，调用方法并连接工程自己的事件。 |

- `counter@1` 的 `initial` 为整数，默认 0。`step` 为正整数，默认 1。`toggle@1` 的 `initial` 为布尔值，默认 `false`。两个类型都提供 `get()`、`trigger()` 和 `reset()`，分别读取、推进、重置本局状态，返回操作后的值。
- `core.capacity@1` 用正整数 `limit` 指定容量。`trigger()` 尝试占用一次，`release()` 尝试归还，返回是否接受。`get()` 查看剩余量。`core.once@1` 的 `trigger(allowed)` 仅在条件为真且本轮尚未触发时接受，`get()` 查看是否已触发。两者都可以在无控件的逻辑中调用，何时 `reset()` 由工程决定。
- 修改时用 `edits` 指定实例。`{"edits":{"Right":{"set":{"step":3}}}}` 只写入 Right 的步长。`{"edits":{"Right":{"reset":["step"]}}}` 删除这项覆盖，恢复当前工程默认值，工程未指定时回到定义默认值。其他参数保持原样。显式设置与默认值相同的数仍是一项覆盖。
- `{"edits":{"Extra":{"add":{"type":"toggle@1"}}}}` 创建新实例。按需同时传 `lua` 接入事件。新增实例不会自动生成界面。修订时传完整 `components` 会替换整份组件配置，不能同时传 `edits`。
- `project inspect --scope source` 返回手写逻辑和配置。加 `--summary` 仍能查看 `instances` 和 `revision_arguments`。每项参数的 `value` 和 `source` 给出当前值和来源。`default` 和 `default_source` 给出恢复后的值和来源，`definition_default` 保留原定义值。
- 续改要保留 `job.json`、`level.json`、`play.json`、`game.lua` 和生成的 `compiled.lua`。通过 `--from-project` 在新目录另存。手改源码后用 `project assemble` 在新目录重建。插件会拒绝继续使用与源码不匹配的生成脚本。

## 组合与成员

将两个或更多行为声明在 `components.compositions` 中。下面是一份可放入 `game.components` 的配置。`pair@1` 把计数和开关接成一个整体。`advance()` 先读开关，再决定是否推进计数。工程可以多次使用同一个类型。

```json
{
  "compositions": {
    "pair@1": {
      "parameters": {
        "amount": {"label": "增量", "type": "integer", "default": 1}
      },
      "members": {
        "meter": {
          "type": "counter@1",
          "parameters": {"step": "amount"},
          "controls": {"input": "press", "value": "display"}
        },
        "gate": {
          "type": "toggle@1",
          "defaults": {"initial": true},
          "controls": {"input": "switch", "value": "status"}
        }
      },
      "lua": "return {advance = function() if members.gate.get() then return members.meter.trigger() end return members.meter.get() end}"
    }
  },
  "instances": {
    "Left": {"type": "pair@1"},
    "Right": {"type": "pair@1", "controls": {"display": "LocalReadout"}}
  }
}
```

组件作者在成员的 `parameters` 中用「成员参数」指向「组合公开参数」。多个成员可共用一个公开参数，类型需一致，数值范围取各约束的交集。未公开的参数可以在该成员的 `defaults` 里指定。组合的可选 `lua` 接收 `members` 和 `controls`，返回本组的操作方法表。每份组合分别创建这张表和全部成员。当前每个成员可引用一个内置或工程自定义行为，支持一层组合。

成员的 `controls` 将局部角色指向组合角色。每个角色由一个成员持有。组合自动给出 `实例名/角色` 作为工程创建控件时可用的名字。例如 `Left/press`，也可像 Right 一样在实例中指定实际名字。请在手写 Lua 中创建对应控件并设置名称。插件不会根据名字自动挂接千星场景对象。

### 接入手写脚本

沿用上面的 `bind` 函数时，将它的签名改为 `bind(item, x, action)`，将点击回调内的赋值改为 `label.text = tostring((action or item.trigger)())`。用下面的入口挂两组控件。将新配置的 `case.asserts` 换成 `[{"kind":"log","contains":"mounted"}]` 可先检查装配。另行检查启用、暂停和重开时的反馈。

```lua
function OnStart()
    script.object.showCursor = true
    local a, b = COMPONENTS.Left, COMPONENTS.Right
    bind(a.members.gate, -500)
    bind(a.members.meter, -200, a.advance)
    bind(b.members.meter, 200, b.advance)
    bind(b.members.gate, 500)
    print("mounted")
end
```

### 只改目标位置

沿用原工程收据。将所需行的 JSON 作为这次修订的 `game`，逐次另存。也可以在复盘页的「调整参数」中展开成员和控件绑定，导出带版本校验的修改。

| 目的 | 本次输入 |
| --- | --- |
| 整体新增一组，另在工程接入事件 | `{"edits":{"Extra":{"add":{"type":"pair@1"}}}}` |
| 右组的公开增量改成 3 | `{"edits":{"Right":{"set":{"amount":3}}}}` |
| 右组计数成员单独改用 5 | `{"edits":{"Right":{"members":{"meter":{"set":{"step":5}}}}}}` |
| 仅撤销成员覆盖，步长回到 3 | `{"edits":{"Right":{"members":{"meter":{"reset":["step"]}}}}}` |
| 撤销组合覆盖，增量回到 1 | `{"edits":{"Right":{"reset":["amount"]}}}` |
| 给右组的显示控件换名 | `{"edits":{"Right":{"bind":{"display":"NewReadout"}}}}` |
| 删除显示角色上的自定义名，回到 `Right/display` | `{"edits":{"Right":{"unbind":["display"]}}}` |

公开参数依次采用组合实例覆盖、工程中该组合的默认值、组合定义值。成员局部覆盖 `member_overrides` 优先。清除后，有公开连接的成员重新跟随该参数，其他成员依次采用成员默认值、工程中该行为的默认值、行为定义值。手写代码仍决定何时调用运行中的 `reset()`。

复盘时先按两组的计数按钮，再分别切换两边的开关。只调整右组增量时，确认 `Right/meter` 的反馈变化，同时检查 `Right/gate` 和左组。任一成员未按到或缺少可唯一定位的控件，都要补测。

### 带到另一个工程

```powershell
python $tool project inspect v1/job.json --scope source --summary
python $tool project inspect v1/job.json --scope source --composition pair@1 --out pair.json
```

这里的 `v1` 指包含该组合的源工程。先从 `composition_types` 选择版本。第二条命令把组合和直接使用的自定义行为写入新文件。MCP 用 `project_inspect(scope="source", composition="pair@1")` 取得相同的 `recipe`。将它作为目标工程的 `game.components` 基础，再提供目标工程自己的 `instances`。有同名类型时先核对版本和内容。工程默认值、界面、控件名覆盖、手写脚本和历史记录留在原工程。组合方法和自定义行为包含 Lua，复用前请审阅其中的工程依赖。

## 添加自定义类型

在 `components.definitions` 里声明版本，例如下面这个按比例换算的行为。定义和实例标识以英文字母开头，可使用英文字母、数字、下划线、点和连字符，类型另加 `@` 和正整数版本。更新行为时换版本号，保留仍有实例在用的旧定义。

```json
{
  "scale@1": {
    "parameters": {
      "factor": {"label": "倍率", "type": "number", "default": 1, "min": 0}
    },
    "lua": "return { apply = function(value) return value * params.factor end }"
  }
}
```

每次创建都会传入新的 `params` 和 `controls` 表。函数体应返回独立的实例表，`controls` 字段留给工程绑定。参数支持 `integer`、`number`、`boolean`、`string`，数值可带 `min` 和 `max`。自定义 Lua 属于工程源码，使用前应审阅。录制文件仅提供输入和观察。

## 声明入口依赖与行为接口

在创建选项、模板或续改输入中写 `wiring`。以下是两个纯逻辑实例的接线。它们可以来自按钮、计时回调或上层行为，不要求特定界面。`wiring` 与 `components` 并列，装配后保存在 `job.json` 的 `components` 中。

```json
{
  "components":{"instances":{"Budget":{"type":"core.capacity@1"},"First":{"type":"core.once@1"}}},
  "wiring":{
    "required":["Budget","First"], "optional":[], "trace":true,
    "links":[{"from":"Budget","to":"First","reason":"仅在本次占用成功后允许首次触发"}]
  }
}
```

在工程回调中显式调用 `local accepted = COMPONENTS.Budget.trigger()` 和 `COMPONENTS.First.trigger(accepted)`。连接只描述依赖，事件顺序与状态更新由手写 Lua 控制。`optional` 列出入口能安全处理缺席的实例。`links` 两端必须存在，可指向基础实例、`组合/成员` 或独立持有动作状态的组合。未纳入必需或可选列表的实例会出现在 `wiring.undeclared`。

自定义定义或组合可用 `interface` 说明方法及反馈。下面是组合定义中的一个字段。`store` 是已有成员，`apply`、`amount` 是该组合公开的控件角色。

```json
{
  "interface":{
    "startup":["apply","amount"],
    "actions":{
      "take":{"label":"占用","owner":"store","input":"apply","feedback":["amount"]},
      "reset":{"label":"重置","owner":"store","feedback":["amount"]}
    },
    "reset":"reset"
  }
}
```

- `actions` 对应返回表中可调用的方法。`owner` 指向组合的状态成员，省略时归动作自身。`input` 和 `feedback` 是角色，基础行为使用自身角色。脚本直接调用时可省略输入。`reset` 指明重置方法，入口安排调用时机。
- `startup` 只列启动时就应存在的控件。试制在干净会话逐一查找，缺失或同名会报告实例和角色。按需创建的控件放在相应操作后的回归里验证。启动检查无法证明回调已经连好。
- 声明接口后，工厂可调用 `observe("take", accepted, reason, before, after)`。每次调用报告一次，`accepted` 用布尔值，`reason` 用文本或 `nil`，前后值可用有限数字、布尔值、文本或 `nil`。文本请控制在 512 字节内。`wiring.trace=true` 时，这些报告由生成的普通 Lua 使用 `print` 写出，避免包含私密内容。关闭观察时报告函数为空操作，判定用例需同时调整。
- 先试接受和拒绝，再重置并重复操作。用[试玩复盘](playtest-recording.md#从一次操作看规则反馈)核对脚本报告、控件和画面。千星编辑器的导入、场景接线、原生运行和设备表现仍需单独核对。

## 通过助手制作

在 [MCP](../../docs/mcp.md#组件工程) 中使用 `capabilities` 查看 `component_library`。把上面 `blueprint.json` 的内容作为 `game`，用 `project_start(starter="components")` 新建，交给 `produce` 制作。修订时沿用 `revision_arguments`，提供新 `output` 和修改文件的完整内容作为 `game`。`parameter_changes` 给出来源及数值变化。最后将新成品的 `play_arguments` 和原始记录交给 `simulate` 做对照。
