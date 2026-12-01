# 排查一处 Lua 语法错误

将下面两行代码保存为已授权工程中的 `button.lua`。本例只需读取工程的权限。

```lua
local function on_click()
    print("clicked")
```

> 请查出 button.lua 为什么报错，给我原始行号和修复代码，另外保存并复检。保留我的源文件。

调用 `client_check` 后应看到 `lua_syntax`。编译器在第 3 行读到文件结束，提示缺少关闭第 1 行函数的 `end`。将修复版保存为 `button-fixed.lua`。

```lua
local function on_click()
    print("clicked")
end
```

若只授权读取，可在对话中取得修复代码；要将修复版写入工程需授权写入。用相同的 `client_check` 检查修复版，预期 `checks.syntax=passed`。还可以问“帮我运行一次启动检查”，用返回的 `startup_arguments` 加上新的输出目录调 `simulate`。此例只声明了局部函数，启动日志中不会出现 `clicked`。要观察实际点击，请使用下面带事件的按钮样例。

## 语法通过，调用是否正确

例如脚本里写了 `script:EnableUpdate("false")`。让助手“核对这个调用的参数，保留用法依据，修完再查一次”。`client_check` 设 `check_api=true` 即可检查。该行语法通过，第一个参数实际为字符串，随包签名要求布尔值。改成 `script:EnableUpdate(false)` 后，同一检查的 `syntax`、`api` 均为 `passed`。要确认界面是否能响应点击，可接着运行带挂载与点击事件的公开样例。 [客户端 Lua 接入](../../../references/editor/lua/client-assembly.md) · [软件模拟按钮点击](../../beyond-button/README.md)
