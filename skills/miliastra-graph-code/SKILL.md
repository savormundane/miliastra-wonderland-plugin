---
name: miliastra-graph-code
description: "为原神千星奇域（UGC）实现和修复关卡规则，编写、编译与核对服务端和客户端节点图。"
---

- 节点签名只说明编译器接受什么；涉及游戏内行为时，用 docs_search 查目标版本的官方说明。
- 修改已有图时，先读回关卡（game read，或把 miliastra-game-read/v1 任务交给 produce），改 source/graphs 里的代码，再写回（game update 或 miliastra-game-update/v1）；没改到的节点原样保留，不要重写整张图。
- 改「局内存档」先自行找到旧版制作清单，用 native_diff 的 scope=storage 比对两版，再带 storage.previous 制作副本。可能读档重置或证据不全时保留原版，只报告哪些进度有风险。离线演练不能证明真实重进。
- 图写进关卡后用 game play（MCP 是把 GIL 交给 simulate）自动试玩一遍，看节点有没有失败、事件有没有来、判断走没走到。
- 交付时分别记录编译、写入后的读回、自动试玩、指定场景验证、编辑器导入和游戏内运行，只写本次实际做到的。
