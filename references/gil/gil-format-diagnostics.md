# GIL 二进制结构诊断

## 跨 GIL 关联

UI 控件字段（在已观察的样本中包括字段 9、11、15）可能引用原 GIL 的模板和实体。复制字段会保留这些原引用。需要组合图、信号和 Lua 时，从当前项目基底开始，按[GIL 写回流程](native-authoring.md#将图信号和-lua-写入同一份-gil)处理关联并回读。

## GIL 文件格式

### 头部（20 字节）

头部由 5 个按大端序（big-endian）编码的 `uint32` 字段组成。

| 偏移 | 含义 |
|------|------|
| 0-3  | header[0] = payload_size + 20（文件总大小减去 trailer） |
| 4-7  | header[1]，已校准 GIL 为 1 |
| 8-11 | header[2]，已校准 GIL 为 806 |
| 12-15| header[3]，已校准 GIL 为 2 |
| 16-19| header[4] = payload_size |

当前写入校准以头部中间三个值 `(1, 806, 2)` 识别 GIL。显式支持静态 GIA 的入口可接受 `(1, 806, 3)`。这些值来自已验证的容器样本，其官方命名和更广的版本语义尚待确认。

### Payload（protobuf 编码）

头部之后是标准 protobuf 编码的字段序列。每个字段：

- tag = varint(field_number << 3 | wire_type)
- wire_type 0: varint
- wire_type 2: length-delimited（varint length + bytes）
- wire_type 5: fixed 32-bit
- wire_type 1: fixed 64-bit

### 尾部（4 字节）

主解析器要求 payload 之后恰好有 `00 00 06 79` 四个字节，同时核对文件长度与两个头部长字段。头部、长度、尾部和 protobuf 的基本检查通过后，仍需按入口确认写入所需的容器和字段布局。

## 读不了的文件

主解析器认不出的文件，加 `--raw` 只列头部、顶层字段和尾部，用来查字段长度和边界：

```bash
python scripts/qianxing.py inspect INPUT.gil --raw
```

`raw` 给出头部五个数、`payload_bytes`、每个顶层字段的编号、wire type 和长度，以及 `trailer_bytes`。`trailer_marker_ok` 和 `header_length_ok` 指出尾部标记和长度字段是否对得上，`status` 为 `failed` 时 `reason` 说明卡在哪里。它不判断能否写入或导入。能正常读的文件用 `python scripts/qianxing.py inspect INPUT.gil` 或 MCP `project_inspect` 查看对象。
