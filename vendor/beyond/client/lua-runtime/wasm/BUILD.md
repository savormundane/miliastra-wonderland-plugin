# 重建 Lua 5.3.6 WASM

日常开发和用户安装直接使用 `lua53.wasm`。`scripts/build.mjs` 把 `index.js` 打入各端 Node 入口和 Worker，再把 `lua53.wasm` 与 `NOTICE.txt` 复制到各自的 `dist/`，许可文件在包中名为 `LUA-NOTICE.txt`。

## 校验与更新

在模拟器仓库根目录使用支持 `tarfile` 安全解压的 Python 3.12 或更高版本。校验命令会重新编译并逐字节比对，差异会使命令失败。

```sh
python client/lua-runtime/wasm/build.py --check
```

脚本使用 Zig 0.14.1。可通过 `--zig` 指定本地可执行文件。若缓存和 PATH 中均没有该版本，脚本会用 pip 把 `ziglang==0.14.1` 安装到临时目录。`--scratch` 可指定工具和源码压缩包缓存目录。

修改 C 接口、编译选项或上游版本时，运行下列命令更新内核。核对许可与文件摘要，再按[分发设计](../../../DISTRIBUTION.md)验证三个安装包。

```sh
python client/lua-runtime/wasm/build.py
pnpm test
```

| 文件 | SHA-256 |
|---|---|
| [官方 Lua 5.3.6 源码](https://www.lua.org/ftp/lua-5.3.6.tar.gz) | `fc5fd69bb8736323f026672b1b7235da613d7177e72558893a0bdcd320466d60` |
| `lua53.wasm`（249,783 字节） | `1df3f57ff4fe91e401174b2cdad13871debd5565c6052699e7909da23f57301b` |

## C 接口和运行边界

`build.py` 每次从校验过的压缩包解压 Lua，使用 `wasm32-wasi`、`-O2` 和 reactor 模式编译。每个实例的 C 栈为 256 KiB，线性内存上限为 256 MiB。`adapter.c` 在编译时检查 `lua_Integer` 和 `lua_Number` 均为 8 字节。

- `setjmp.h` 通过 `LUAI_TRY` 和 `LUAI_THROW` 接入 `qx.guard` 与 `qx.raise`。JS 捕获匹配的错误帧后恢复 `__stack_pointer`。
- `qx.callback` 把 Lua 调用分派到当前状态注册的 JS 函数。控件和临时函数通过私有 userdata 的 `__gc` 调用 `qx.drop`。`qx_hostid` 检查记录大小、标记、宿主编号和私有元表。
- `os.c` 只注册四个时间函数。`os.clock` 使用 WASI 单调时钟，`src/stdlib.js` 接管本地时间和随机数。WASI 不提供预打开目录。完整沙箱规则见[运行时契约](../docs/observed-contract.md#沙箱与值类型)。
