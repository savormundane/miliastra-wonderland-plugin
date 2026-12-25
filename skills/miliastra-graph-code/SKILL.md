---
name: miliastra-graph-code
description: "查询原神千星奇域（UGC）节点签名、端口与事件，检查或编译服务端和客户端 Graph Code、复合节点与 GIA。"
---

- 节点签名只说明编译器接受什么；涉及游戏内行为时，用 docs_search 查目标版本的官方说明。
- 修改已有图时，先读回关卡（game read，或把 miliastra-game-read/v1 任务交给 produce），改 source/graphs 里的代码，再写回（game update 或 miliastra-game-update/v1）；没改到的节点原样保留，不要重写整张图。
- 节点图要读写玩家存档或改动其使用的结构体时，用 docs_search 查目标版本的「局内存档」，与已发布版本逐项比较。改动可能让老玩家读档重置时，先向创作者说明受影响的字段，再决定是否写入。
- 图写进关卡后用 game play（MCP 是把 GIL 交给 simulate）自动试玩一遍，看节点有没有失败、事件有没有来、判断走没走到。
- 交付时分别记录编译、写入后的读回、自动试玩、编辑器导入和游戏内运行，只写本次实际做到的。
