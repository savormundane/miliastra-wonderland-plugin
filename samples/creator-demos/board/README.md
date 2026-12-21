# 从一局井字棋开始

## 做出来给我玩

> 帮我做一个同屏双人井字棋。X 先手，两个人用鼠标轮流落子。三子连线获胜，下满还没连线就平局。我要能再来一局，也要能接着改规则。

在支持本地工具的会话中打开一个空工程。助手写一份只有界面的[游戏描述](game.json)和棋盘脚本，交给 `produce`，生成 `level.gil`。如果客户端能执行终端命令，可以让助手打开本地试玩窗口。点格子就会落子；已经占用的格子不能再下。胜方连成的三个格子会变色，点击「再来一局」清空棋盘。

![X 在第一行获胜，棋盘下方有「再来一局」按钮。](preview.png)

这张图来自首版 GIL 的一次软件回放。手动试玩从空棋盘开始。能调用 MCP 的客户端可直接在对话中看到回放截图；本地试玩窗口需要 Windows 桌面和带 Tcl/Tk 的插件 Python 环境。

## 改一下，其他照旧

> 把先手换成 O。保留棋盘外观、配色、胜负规则和重开按钮。第一版留着，我想用同样的走法比较。

助手在上次交付目录的 `source/ui/` 里只改 [board.lua](board.lua) 的 `FIRST_PLAYER`，用 `game update` 写进上次的关卡，另存第二版。不要改写已经嵌入 GIL 的正文。两版都按「左上、左中、上中、正中、右上」落子，首版显示「X 获胜」，第二版显示「O 获胜」。两版的 13 个绘制对象位置、尺寸和类型相同。

只开放插件 MCP 工具的客户端，把 `{"schema": "miliastra-game-update/v1", "description": "上次的输出目录/source/game.json", "previous": "上次的输出目录"}` 交给 `produce`，指定新目录。两版可分别试玩。 [自定义玩法与续改](../../../references/workflows/staged-production.md#从一句话到可试玩的客户端原型)

## 接进另一个关卡

> 把刚才 O 先手的棋盘接到这个大厅，保留大厅原来的标题和脚本。先告诉我准备挂在哪，等我确认再另存。

提供目标 GIL，并让会话可以读取第二版工程源。助手从目标关卡定位实际客户端容器，将同一份 Lua 及[具名模板](game.json)列入修改计划。确认后取得新的关卡副本。模板索引按新关卡分配。目标缺少已支持的控件库或挂载位置有歧义时，助手应指出具体缺口，保留原关卡。

本例用带文字标题和脚本的另一份大厅 GIL 验证。另存后两者都保留，从新 GIL 注册棋盘模板并运行，画面同时出现「大厅」和「O 获胜」。要在游戏内确认显示与输入，将这个副本导入编辑器，进入大厅，走完一局再重开。 [审阅并追加界面](../../../references/gil/native-authoring.md#追加客户端界面模块)

## 在终端复现

在插件根目录执行以下命令。两条命令分别制作首版，并使用其实际挂载的脚本打开试玩窗口。

```powershell
python scripts/qianxing.py produce samples/creator-demos/board/game.json --out my-board
node scripts/mcp_launcher.cjs --play my-board/level/play.json
```

关窗后，编辑 `my-board/source/ui/board.lua`，再写进同一个关卡：

```powershell
python scripts/qianxing.py game update my-board/source/game.json --from my-board --out my-board-revised
node scripts/mcp_launcher.cjs --play my-board-revised/level/play.json
```

自动回放先走成平局、重开，再走出三连线，检查重复点击和结算后落子。回放操作及断言写在[游戏描述](game.json)的 `ui.case` 里。
