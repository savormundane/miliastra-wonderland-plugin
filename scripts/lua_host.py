"""Run client Lua of a level in the plugin's own runtime (official Lua 5.3.6 in WebAssembly) through Node, step by step."""
import base64
import functools
import json
import re
import shutil
import subprocess
import threading
import time
import weakref
from pathlib import Path

HOST = Path(__file__).with_name('lua_host.mjs')


class LuaHostError(ValueError):
    """A Lua error raised by the script, with the source line when the runtime reports one."""

    def __init__(self, message):
        super().__init__(message)
        match = re.search(r'(?:^|[\s:])[\w./-]+:(\d+):', message)
        self.line = int(match[1]) if match else None


@functools.lru_cache(maxsize=None)
def node_command():
    node = shutil.which('node')
    if not node:
        raise ValueError('客户端 Lua 运行需要 Node 22 或更新版本，请先安装 Node。')
    with subprocess.Popen([node, '--version'], stdout=subprocess.PIPE, text=True) as probe:
        version = probe.communicate()[0]
    major = int(version.strip().lstrip('v').split('.')[0])
    if major < 22:
        raise ValueError('客户端 Lua 运行需要 Node 22 或更新版本。')
    return node


def compile_errors(sources, timeout=30):
    """Compile Lua texts without running them; one error message or None per text."""
    host = LuaHost(None, timeout=timeout)
    try:
        texts = [s.decode('utf-8-sig') if isinstance(s, bytes) else s for s in sources]
        return host.request('compile', sources=texts)['errors']
    finally:
        host.close()


def lua_value(chunk, expression=None, timeout=30):
    """Run a Lua chunk in the shared runtime and return its result, or EXPRESSION over it named value, as data.

    Lua arrays come back as lists counted from 0 and tables as dicts with string keys.
    """
    chunk = chunk.decode('utf-8-sig') if isinstance(chunk, bytes) else chunk
    code = chunk if expression is None else f'local value = (function()\n{chunk}\nend)()\nreturn {expression}'
    with LuaHost('', timeout=timeout) as host:
        return host.evaluate(code)


def lua_literal(value):
    if isinstance(value, LuaRef):
        return value._path
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    raise TypeError('不能作为 Lua 参数：' + repr(value))


class LuaRef:
    """A live table or function in a running chunk, read from Python with Lua's own indexing (from 1)."""
    _MARK = '__miliastra_lua_ref__'

    def __init__(self, host, path):
        self._host = host
        self._path = path

    def _read(self, path):
        value = self._host.evaluate(f"local v={path} if type(v)=='table' or type(v)=='function' then return "
                                    f"{json.dumps(self._MARK)} end return v")
        return LuaRef(self._host, path) if value == self._MARK else value

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        return self._read(f'{self._path}.{name}')

    def __getitem__(self, key):
        return self._read(f'{self._path}[{lua_literal(key)}]')

    def __len__(self):
        return self._host.evaluate(f'return #{self._path}')

    def __call__(self, *args):
        self._host.serial += 1
        slot = f'__miliastra_result{self._host.serial}'
        self._host.evaluate(f"{slot}=table.pack({self._path}({', '.join(map(lua_literal, args))}))")
        count = self._host.evaluate(f'return {slot}.n')
        values = [self._read(f'{slot}[{i}]') for i in range(1, count + 1)]
        return values[0] if count == 1 else None if count == 0 else tuple(values)


def lua_execute(chunk, timeout=30):
    """Run a Lua chunk that returns a table and keep it alive for reading from Python."""
    chunk = chunk.decode('utf-8-sig') if isinstance(chunk, bytes) else chunk
    host = LuaHost('__miliastra_chunk=(function()\n' + chunk + '\nend)()', timeout=timeout)
    return LuaRef(host, '__miliastra_chunk')


def watch(host, process):
    """End a script that does not come back. One look every tenth of a second costs nothing beside a thread for each question."""
    while process.poll() is None:
        held = host()
        if held is None:
            return
        until = held.until
        del held
        if until is not None and time.monotonic() >= until:
            process.kill()
            return
        time.sleep(.1)


class LuaHost:
    def __init__(self, source, *, mapping='main.lua', canvas=(1600, 900), templates=None, params=None,
                 variables=None, timeout=10, pointer=None):
        self.timeout = timeout
        self.serial, self.until = 0, None
        self.process = subprocess.Popen([node_command(), str(HOST)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, encoding='utf-8')
        threading.Thread(target=watch, args=(weakref.ref(self), self.process), daemon=True).start()
        if source is None:
            return
        try:
            screen = {'project': pointer['project'], 'root_guid': pointer['root_guid']} if pointer else {}
            self.request('setup', width=canvas[0], height=canvas[1], mapping=mapping, source=source, **screen,
                         templates={str(k): v for k, v in (templates or {}).items()}, params=params or {},
                         variables=variables or {})
        except BaseException:
            self.close()
            raise

    def request(self, op, **fields):
        line = json.dumps({'op': op, **fields}, ensure_ascii=False) + '\n'
        answer, self.until = '', time.monotonic() + self.timeout
        try:
            self.process.stdin.write(line)
            self.process.stdin.flush()
            answer = self.process.stdout.readline()
        except (OSError, ValueError):
            pass
        finally:
            late, self.until = time.monotonic() >= self.until, None
        if late and not answer:
            self.close()
            raise ValueError(f'客户端 Lua 运行超过 {self.timeout} 秒，可能有死循环。')
        if not answer:
            detail = self.process.stderr.read()[-1200:] if self.process.poll() is not None else ''
            raise ValueError('客户端 Lua 运行时意外退出：' + detail)
        reply = json.loads(answer)
        if not reply.pop('ok'):
            raise LuaHostError(reply['error'])
        return reply

    def tick(self, dt):
        self.request('tick', dt=dt)

    def lifecycle(self, name):
        self.request('lifecycle', name=name)

    def invoke(self, name, args=()):
        return self.request('invoke', name=name, args=list(args)).get('value')

    def screen(self, capture=False):
        """The words on the screen and, with capture, its picture as base64 PNG."""
        view = self.request('screen')
        image = None
        if capture:
            from miliastra.client.draw import render
            image = base64.b64encode(render(view['paint'], view['width'], view['height'])[0]).decode('ascii')
        return {'text': view['text'], 'image': image, 'width': view['width'], 'height': view['height']}

    def inspect_text(self, name, expected, *, capture=False):
        """Whether the screen shows every line of a text; the picture with capture."""
        from miliastra.client.draw import check_drawing, render
        view = self.request('screen')
        snap = {'paint': view['paint'], 'canvasWidth': view['width'], 'canvasHeight': view['height']}
        key = json.dumps(view['paint'], sort_keys=True)
        if getattr(self, '_drawn', (None,))[0] != key:
            self._drawn = (key, *render(view['paint'], view['width'], view['height']))
        _, png, layouts = self._drawn
        if issue := check_drawing(snap, [{'name': name, 'visible_text': expected}], png, layouts):
            return {'issue': issue}
        return {'width': view['width'], 'height': view['height'], 'image': base64.b64encode(png).decode('ascii') if capture else None}

    def tap(self, x, y):
        """Dispatch through the runtime's layout and pointer hit test."""
        return self.request('tap', x=x, y=y)['target']

    def fire(self, path, family, event, data=None):
        self.request('fire', path=path, family=family, event=event, data=data or {})

    def receive(self, name, params):
        self.request('receive', name=name, params=params)

    def sync_variables(self, rows, notify):
        self.request('variables', rows=rows, notify=notify)

    def value(self, path):
        return self.request('value', path=path)['value']

    def evaluate(self, code):
        """Run Lua in the script's globals and return its result as plain data."""
        return self.request('evaluate', code=code)['value']

    def packets(self):
        return self.request('packets')['packets']

    def labels(self):
        """Text of active visible controls. A semantic check, not a pixel or occlusion test."""
        return self.request('labels')['labels']

    def state(self):
        return self.request('state')

    def close(self):
        if self.process.stdin.closed:
            return
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            stream.close()

    def __del__(self):
        try:
            self.close()
        except (AttributeError, OSError, ValueError):
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
