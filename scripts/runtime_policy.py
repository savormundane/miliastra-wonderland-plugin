"""Read the public Python runtime contract and probe an existing interpreter."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import json
import platform
import re
import sys
import tomllib


PROJECT = tomllib.loads((Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8'))['project']
PYTHON_RANGE = PROJECT['requires-python']
PYTHON_MIN, PYTHON_MAX = ((3, int(minor)) for minor in re.fullmatch(r'>=3\.(\d+),<3\.(\d+)', PYTHON_RANGE).groups())
REQUIREMENTS = dict((name.lower(), required) for name, required in
                    (dependency.split('==', 1) for dependency in PROJECT['dependencies']))


def supported_python(version_info):
    return PYTHON_MIN <= tuple(version_info[:2]) < PYTHON_MAX


def supported_platform():
    """Platforms covered by the dependency locks; not a gate on portable tools."""
    if sys.maxsize < 2**32:
        return False
    machine = platform.machine().lower()
    if sys.platform == 'win32':
        return machine in ('amd64', 'x86_64')
    return sys.platform == 'linux' and machine == 'x86_64' and platform.libc_ver()[0] == 'glibc'


def probe():
    if platform.python_implementation() != 'CPython' or not supported_python(sys.version_info):
        raise ValueError(f'请使用 CPython {PYTHON_RANGE}。')
    mismatches = []
    for name, expected in REQUIREMENTS.items():
        try:
            actual = version(name)
        except PackageNotFoundError:
            actual = '未安装'
        if actual != expected:
            mismatches.append(f'{name}=={expected}（当前 {actual}）')
    if mismatches:
        raise ValueError('Python 依赖版本需匹配锁定版本。\n' + '\n'.join(mismatches))
    import mcp.server
    import PIL.Image
    return sys.executable


if __name__ == '__main__':
    try:
        print(json.dumps(probe()))
    except (ImportError, OSError, ValueError) as error:
        sys.exit(str(error))
