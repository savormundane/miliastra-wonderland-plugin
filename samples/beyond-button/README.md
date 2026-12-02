# 按钮点击预览

把 [preview.json](preview.json)、[project.json](project.json) 和 [button.lua](button.lua) 复制到已授权的工程目录，准备新的输出位置，然后发送下面的请求。 [工程绑定](../../docs/runtime-environment.md#连接-mcp-或切换工程)

> 请用当前工程的 preview.json 预览这个按钮，模拟点击 Action，把画面、点击断言和 Lua 日志给我看。

助手计算配置文件的 SHA-256，调用 `simulate` 并设 `preview=true`。配置把 Lua 挂到根容器，模拟点击 `Action`。正常时断言通过，日志记录 `Button clicked`。

| 文件 | 用途 |
| --- | --- |
| `preview.png` | 查看软件渲染画面，客户端支持时会随 MCP 响应附上。 |
| `render.json` | 核对控件和渲染几何数据。 |
| `external-simulation.json` | 核对断言、Lua 执行结果和事件日志。 |

## 命令行复现

从插件根目录用[已配置的 Python](../../docs/runtime-environment.md#只用-cli)执行。内置预览使用 Node 运行界面脚本。[运行要求](../../docs/compatibility.md#运行要求)

```text
python scripts/qianxing.py simulate preview samples/beyond-button/preview.json --out NEW_PREVIEW
```

修改 Lua 后更新 `scripts[].sha256`，每次预览选择新的输出位置。可将预期日志改成其他文字来练习检查失败诊断。MCP 将失败结果保存在名称带 `.diagnostics` 的目录。 [诊断产物](../../references/workflows/beyond-backend.md)

## 按钮隐藏后，脚本还会更新吗？

在样例副本的 `button.lua` 中，给 `OnStart` 添加一行 `script:EnableUpdate(true)`，保留原有的点击监听。在函数末尾的 `end` 之后追加：

```lua
local frames = 0

function OnUpdate(dt)
    frames = frames + 1
    if frames == 1 then
        script.object:SetVisible(false)
    elseif frames == 2 then
        assert(script.object.active and not script.object.visible)
        print("Hidden update")
        script.object:SetActive(false)
    else
        error("Disabled control still updating")
    end
end
```

让助手更新 `preview.json` 中的脚本 SHA-256，并在 `case.asserts` 中追加 `{"kind":"log","contains":"Hidden update","at":0.1}`。用新的输出目录再预览。第一个断言验证点击，第二个验证隐藏后下一帧仍能执行。本次软件预览在 0 秒记录 `Button clicked`，约 0.067 秒记录一次 `Hidden update`。第二帧停用控件后，到 0.1 秒断言结束时没有新的更新回调。最终按钮消失，`render.json` 中 `Root.active` 为 `false`。 [客户端控件 API「层级与可见性」](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhtakr07vej4)

这里操作的是脚本挂载的客户端 `Root`。在编辑器里隐藏或销毁它外层的**客户端控件容器**会销毁里面的客户端控件。玩家传送或断线重连时，客户端控件同样会销毁并回到初态。要恢复背包页或回合面板，保存页码、选中项等数据，在界面重建时重新取得控件、绑定事件并恢复显示。这段生命周期取自官方说明，样例只演示普通客户端控件的隐藏和停用。 [奇匠学院「客户端控件关联功能」](https://act.mihoyo.com/ys/ugc/tutorial/detail/mhbgxf0nynww)
