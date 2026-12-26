"""Resolve verified Windows and Linux Canvas payloads for Beyond."""

from pathlib import Path
import os
import re
import shutil
import sys
import tarfile
import tempfile
from urllib.request import Request, urlopen
import zipfile

from authoring_io import PLUGIN, read_json, sha_file
from miliastra.mcp.workspace import data_directory
from runtime_policy import supported_platform


LOCK_NAME = 'native-canvas.json'
WINDOWS_PACKAGE = 'node_modules/@napi-rs/canvas-win32-x64-msvc/'
WINDOWS_BINARY = WINDOWS_PACKAGE + 'skia.win32-x64-msvc.node'
WINDOWS_FILES = {WINDOWS_BINARY, WINDOWS_PACKAGE + 'icudtl.dat'}
LINUX_BINARY = 'node_modules/@napi-rs/canvas-linux-x64-gnu/skia.linux-x64-gnu.node'
NATIVE_BINARY = LINUX_BINARY if sys.platform == 'linux' else WINDOWS_BINARY
NATIVE_FILES = {LINUX_BINARY} if sys.platform == 'linux' else WINDOWS_FILES
MAX_PAYLOAD_BYTES = 64 * 1024 * 1024
# Linux has no game font to find. Previews use one pinned CJK font so that text
# renders the same on every host, with or without system fonts.
FONT_NAME = 'NotoSansSC-Regular.otf'
FONT_URL = ('https://raw.githubusercontent.com/notofonts/noto-cjk/523d033d6cb47f4a80c58a35753646f5c3608a78/'
            'Sans/SubsetOTF/SC/' + FONT_NAME)
FONT_SHA256 = 'faa6c9df652116dde789d351359f3d7e5d2285a2b2a1f04a2d7244df706d5ea9'
RELEASE_URL = (
    r'https://github\.com/savormundane/miliastra-wonderland-plugin/releases/download/'
    r'beyond-canvas-v(\d+\.\d+\.\d+)/miliastra-beyond-canvas-\1-windows-x64\.zip'
)


def native_canvas_supported():
    return supported_platform()


def read_native_lock(backend, *, platform=None):
    """Validate the delivery identity against the Beyond file manifest."""
    path = backend / LOCK_NAME
    if not path.exists():
        return None
    if platform is None:
        if not native_canvas_supported():
            raise ValueError('Beyond 画布需要 Windows x64 或 Linux x86_64 (glibc)。')
        platform = sys.platform
    lock = read_json(path)
    if (not isinstance(lock, dict) or type(lock.get('schema')) is not int
            or lock['schema'] not in (1, 2) or platform not in ('linux', 'win32')):
        raise ValueError('Invalid Beyond native Canvas lock')
    manifest = read_json(backend / 'bundle.json')
    linux = lock.pop('linux', None)
    if set(lock) != {'schema', 'url', 'sha256', 'files'} or not isinstance(lock['url'], str):
        raise ValueError('Invalid Beyond native Canvas lock')
    release = re.fullmatch(RELEASE_URL, lock['url'])
    if not release:
        raise ValueError('Invalid Beyond native Canvas lock')
    entries = [(lock, WINDOWS_FILES, manifest['files'])]
    if lock['schema'] == 2:
        version = release[1]
        url = f'https://registry.npmjs.org/@napi-rs/canvas-linux-x64-gnu/-/canvas-linux-x64-gnu-{version}.tgz'
        if (not isinstance(linux, dict) or set(linux) != {'url', 'files', 'sha256'}
                or linux['url'] != url or manifest['packages']['@napi-rs/canvas'] != version):
            raise ValueError('Invalid Linux Canvas lock')
        entries.append((linux, {LINUX_BINARY}, manifest['linux_native_files']))
    elif linux is not None or platform == 'linux' or 'linux_native_files' in manifest:
        raise ValueError('Missing or unexpected Linux Canvas lock')
    for entry, files, bundled in entries:
        if (not isinstance(entry['files'], dict) or set(entry['files']) != files
                or any(not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value)
                       for value in (entry['sha256'], *entry['files'].values()))):
            raise ValueError('Invalid Beyond native Canvas lock')
        if any(bundled.get(name) != digest for name, digest in entry['files'].items()):
            raise ValueError('Beyond native Canvas lock differs from the bundled file manifest')
    if platform == 'linux':
        return {'schema': 2, **linux}
    return lock


def verify_native_files(root, lock):
    """Verify the whole payload. Return false only when no files are present."""
    root = root.resolve()
    paths = {root / name: digest for name, digest in lock['files'].items()}
    if any(path.resolve() != path for path in paths):
        raise ValueError('Linked Beyond native Canvas payload refused')
    present = [path for path in paths if path.exists()]
    if not present:
        return False
    if len(present) != len(paths):
        raise ValueError('Incomplete Beyond native Canvas payload')
    for path, digest in paths.items():
        if not path.is_file() or sha_file(path) != digest:
            raise ValueError(f'Beyond native Canvas file SHA-256 mismatch: {path.name}')
    return True


def download_native_archive(lock, path):
    """Download the versioned release asset to a caller-owned staging path."""
    req = Request(lock['url'], headers={'User-Agent': 'Miliastra-Wonderland'})
    try:
        with urlopen(req, timeout=45) as response, path.open('xb') as output:
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_PAYLOAD_BYTES:
                    raise ValueError('Beyond native Canvas download exceeds size limit')
                output.write(chunk)
    except OSError as error:
        raise ValueError(
            f'Beyond 原生渲染依赖下载失败。请检查 {req.host} 的网络访问或配置 HTTPS_PROXY。{error}'
        ) from error


def _extract_linux(archive, stage):
    # Never extract arbitrary npm members or run package scripts.
    binary = 'package/' + Path(LINUX_BINARY).name
    expected = {'package/package.json', 'package/README.md', binary}
    total = 0
    with tarfile.open(archive, 'r:gz') as source:
        for member in source:
            total += member.size
            if (member.name not in expected or not member.isfile() or member.size < 0
                    or total > MAX_PAYLOAD_BYTES):
                raise ValueError('Unexpected Beyond native Canvas archive entries')
            expected.remove(member.name)
            if member.name == binary:
                path = stage / LINUX_BINARY
                path.parent.mkdir(parents=True)
                with source.extractfile(member) as stream, path.open('xb') as output:
                    shutil.copyfileobj(stream, output)
    if expected:
        raise ValueError('Incomplete Beyond native Canvas archive')


def extract_native_archive(lock, archive, destination):
    """Verify archive and payload before publishing a new directory."""
    if archive.stat().st_size > MAX_PAYLOAD_BYTES or sha_file(archive) != lock['sha256']:
        raise ValueError('Beyond native Canvas archive SHA-256 mismatch')
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(prefix='native-', dir=destination.parent) as temporary:
        stage = Path(temporary) / 'payload'
        stage.mkdir()
        try:
            if LINUX_BINARY in lock['files']:
                _extract_linux(archive, stage)
            else:
                _extract_windows(lock, archive, stage)
        except (zipfile.BadZipFile, tarfile.TarError, EOFError) as error:
            raise ValueError(f'Invalid Beyond native Canvas archive: {error}') from error
        if not verify_native_files(stage, lock):
            raise ValueError('Beyond native Canvas archive is empty')
        stage.rename(destination)


def _extract_windows(lock, archive, stage):
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if (len(members) != len(lock['files'])
                or {member.filename for member in members} != lock['files'].keys()
                or sum(member.file_size for member in members) > MAX_PAYLOAD_BYTES):
            raise ValueError('Unexpected Beyond native Canvas archive entries')
        for member in members:
            path = stage / member.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as stream, path.open('xb') as output:
                shutil.copyfileobj(stream, output)


def native_cache_root():
    data = data_directory()
    return data.resolve() / 'beyond-native' if data is not None else None


def native_library_path(backend, *, lock=None):
    """Return a verified bundled or lazily hydrated binding."""
    if lock is None:
        lock = read_native_lock(backend)
    if lock is None:
        return None
    binary = LINUX_BINARY if LINUX_BINARY in lock['files'] else WINDOWS_BINARY
    if verify_native_files(backend, lock):
        return backend / binary
    staged = os.environ.get('MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT')
    if staged:
        path = Path(staged)
        if not path.is_absolute() or not verify_native_files(path, lock):
            raise ValueError('Invalid staged Beyond native Canvas payload')
        return path / binary
    root = native_cache_root()
    if root is None:
        raise ValueError('请设置绝对路径 MILIASTRA_WONDERLAND_PLUGIN_DATA 或 LOCALAPPDATA，以缓存 Beyond 原生渲染依赖。')
    cache = root / lock['sha256']
    if (cache.resolve() != cache or cache.is_relative_to(PLUGIN.resolve())
            or cache.is_relative_to(backend.resolve())):
        raise ValueError('Beyond native Canvas cache must be outside the plugin source')
    if cache.exists():
        if not verify_native_files(cache, lock):
            raise ValueError(f'Beyond native Canvas cache is incomplete: {cache}')
        return cache / binary
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='download-', dir=cache.parent) as temporary:
        archive = Path(temporary) / ('canvas.tgz' if binary == LINUX_BINARY else 'canvas.zip')
        download_native_archive(lock, archive)
        try:
            extract_native_archive(lock, archive, cache)
        except OSError:
            if not verify_native_files(cache, lock):
                raise
    return cache / binary


def native_font_path():
    """Return the verified preview font, downloading it once into the cache."""
    root = native_cache_root()
    if root is None:
        raise ValueError('请设置绝对路径 MILIASTRA_WONDERLAND_PLUGIN_DATA，以缓存 Beyond 预览字体。')
    cache = root / FONT_SHA256
    font = cache / FONT_NAME
    if cache.exists():
        if font.resolve() != font or not font.is_file() or sha_file(font) != FONT_SHA256:
            raise ValueError(f'Beyond preview font cache is invalid: {cache}')
        return font
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='download-', dir=cache.parent) as temporary:
        stage = Path(temporary) / 'font'
        stage.mkdir()
        download_native_archive({'url': FONT_URL}, stage / FONT_NAME)
        if sha_file(stage / FONT_NAME) != FONT_SHA256:
            raise ValueError('Beyond preview font SHA-256 mismatch')
        try:
            stage.rename(cache)
        except OSError:
            if not (font.is_file() and sha_file(font) == FONT_SHA256):
                raise
    return font


def _font_configured(env):
    # A font chosen through QXQY_FONT_PATH or Beyond's saved settings wins.
    if env.get('QXQY_FONT_PATH'):
        return True
    config = env.get('QXQY_FONT_CONFIG_PATH')
    if not config:
        base = env.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')
        config = str(Path(base) / 'beyond-simulator' / 'font.json')
    return Path(config).exists()


def native_canvas_environment(binding):
    env = os.environ.copy()
    if binding is not None:
        env.pop('NAPI_RS_FORCE_WASI', None)
        env['NAPI_RS_NATIVE_LIBRARY_PATH'] = str(binding)
        if sys.platform == 'linux' and not _font_configured(env):
            env['QXQY_FONT_PATH'] = str(native_font_path())
    return env
