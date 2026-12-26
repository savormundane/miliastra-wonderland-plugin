"""Shared deterministic I/O boundaries for the schema-2 authoring tools."""

from pathlib import Path
import hashlib
import json
import os
import stat
import tempfile
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

PLUGIN = Path(__file__).resolve().parents[1]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: str | Path) -> str:
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class DiagnosticError(ValueError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.diagnostics = [{'code': code, 'message': message, **details}]


def input_failure(exc: ValueError) -> dict:
    detail = str(exc)
    if isinstance(exc, DiagnosticError):
        return {'status': 'failed', 'error': detail, 'diagnostics': exc.diagnostics}
    message = f'工具未能处理本次输入。请核对文件、参数或所用的配置版本。{detail}'
    diagnostics = getattr(exc, 'diagnostics', None) or [
        {'code': 'mcp.invalid_input', 'message': message, 'detail': detail}
    ]
    return {'status': 'failed', 'error': message, 'diagnostics': diagnostics}


def missing_input(path: str | Path, detail: str = 'Input file missing') -> DiagnosticError:
    return DiagnosticError(
        'io.input_missing',
        f'找不到输入文件 {path}。请核对文件名、扩展名和所在目录后重试。',
        source=str(path),
        detail=detail,
    )


def require_new_output(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise DiagnosticError(
            'io.output_exists',
            f'输出目录 {path} 已存在。请换用尚不存在的输出目录后重试。',
            source=str(path),
            detail='Output exists; use a new path: ' + str(path),
        )


class ProductionInputs(dict):
    """Keep the digest first observed by production, including child receipts."""

    def bind(self, path: str | Path, digest: str, phase: str) -> None:
        source = str(Path(path).resolve())
        expected = self.setdefault(source, digest)
        if expected != digest:
            raise DiagnosticError(
                'production.input_changed',
                f'Input changed during {phase}: {source}',
                phase=phase,
                source=source,
                expected=expected,
                actual=digest,
            )

    def track(self, path: str | Path, phase: str) -> Path:
        path = Path(path).resolve()
        self.bind(path, sha_file(path), phase)
        return path

    def merge(self, receipt: Mapping[str, str], phase: str) -> None:
        for path, digest in receipt.items():
            self.bind(path, digest, phase)

    def verify(self) -> None:
        for source, expected in self.items():
            path = Path(source)
            actual = sha_file(path) if path.is_file() else None
            if expected != actual:
                raise DiagnosticError(
                    'production.input_changed',
                    f'Input changed before delivery: {source}',
                    phase='delivery',
                    source=source,
                    expected=expected,
                    actual=actual,
                )


def require_active_baseline(explicit, active, phase, source, active_source):
    if active is None:
        return
    expected, actual = sha(active), sha(explicit)
    if expected != actual:
        raise DiagnosticError(
            'production.baseline_conflict',
            f'{phase} baseline {source} differs from the active GIL from {active_source}',
            phase=phase,
            source=str(source),
            active_source=str(active_source),
            expected=expected,
            actual=actual,
        )


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False
    )


def write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(canonical(value) + '\n', encoding='utf-8')


def field_problems(value: object, allowed: Collection[str], required: Collection[str] = ()) -> str | None:
    """Name the unknown and missing keys, so whoever wrote the object can fix it in one go."""
    if not isinstance(value, dict):
        return '须是 JSON 对象'
    unknown = sorted(set(value) - set(allowed))
    missing = sorted(set(required) - set(value))
    if not unknown and not missing:
        return None
    parts = ([f"不认识的字段 {'、'.join(unknown)}"] if unknown else []) + ([f"缺少 {'、'.join(missing)}"] if missing else [])
    return '；'.join(parts) + f"。可写的字段：{'、'.join(allowed)}"


def require_fields(
    value: object, allowed: Collection[str], required: Collection[str] = (),
) -> None:
    problem = field_problems(value, allowed, required)
    if problem:
        raise ValueError('配置' + problem)


def schema(
    value: object, allowed: Collection[str], required: Collection[str] = (), version: int = 2
) -> None:
    problem = field_problems(value, allowed, required)
    if problem:
        name = value.get('op') if isinstance(value, dict) and isinstance(value.get('op'), str) else None
        raise ValueError((f'操作 {name}：' if name else '配置') + problem)
    if 'schema' in allowed and (type(value.get('schema')) != int or value['schema'] != version):
        raise ValueError(f"schema 须是 {version}（现在是 {value.get('schema')!r}）")


def resolve(base: str | Path, path: str | Path) -> Path:
    return (Path(base) / path).resolve()


def inventory(root: str | Path, *, cache=None) -> dict[str, str]:
    def fail(error):
        raise error

    root = Path(root)
    result = {}
    excluded = {'.git', '__pycache__'}
    for directory, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = [name for name in dirs if name not in excluded]
        for entry in dirs + [name for name in files if name not in excluded]:
            p = Path(directory) / entry
            item = p.lstat()
            if (
                stat.S_ISLNK(item.st_mode)
                or getattr(item, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise ValueError('Linked inputs are unsupported: ' + str(p))
            if not stat.S_ISREG(item.st_mode) or p.suffix in ('.pyc', '.pyo'):
                continue
            name = p.relative_to(root).as_posix()
            if cache is None:
                result[name] = sha_file(p)
                continue
            signature = (item.st_size, item.st_mtime_ns, item.st_ctime_ns, item.st_ino)
            previous = cache.get(name)
            digest = (
                previous[1] if previous is not None and previous[0] == signature else sha_file(p)
            )
            cache[name] = (signature, digest)
            result[name] = digest
    return dict(sorted(result.items()))


def commit_output(stage: Path, out: Path) -> None:
    """Publish on the requested volume without transferring a Windows temp directory's private ACL."""
    stage, out = Path(stage), Path(out)
    require_new_output(out)
    if os.name != 'nt':
        os.rename(stage, out)
        return
    _inherit_and_commit(stage, out)


def _inherit_and_commit(stage: Path, out: Path) -> None:
    # A worker and the creator's desktop may use different Windows accounts. os.rename
    # preserves the owner-only ACL of TemporaryDirectory even after the job is done.
    # Keep the build private. Only the finished tree inherits the chosen destination's
    # permissions. Never edit ACLs, copy worker requests, or write into an existing path.
    import shutil
    import uuid

    pending = out.with_name('.mw-' + uuid.uuid4().hex[:16])
    pending.mkdir()
    owned = pending.stat(follow_symlinks=False)
    published = False

    def still_owned():
        try:
            current = pending.lstat()
        except FileNotFoundError:
            return False
        return (stat.S_ISDIR(current.st_mode) and os.path.samestat(owned, current)
                and not getattr(current, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)

    try:
        for path in stage.rglob('*'):
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('交付目录不能包含链接：' + str(path))
            target = pending / path.relative_to(stage)
            if stat.S_ISDIR(info.st_mode):
                target.mkdir()
            elif stat.S_ISREG(info.st_mode):
                with path.open('rb') as source, target.open('xb') as destination:
                    shutil.copyfileobj(source, destination)
            else:
                raise ValueError('不能交付特殊文件：' + str(path))
        if not still_owned() or inventory(stage) != inventory(pending):
            raise ValueError('交付副本已变化，请保留原件并重试')
        require_new_output(out)
        os.rename(pending, out)
        published = True
    finally:
        if not published and still_owned():
            shutil.rmtree(pending)


@contextmanager
def output_directory(out: str | Path) -> Iterator[Path]:
    out = Path(out).absolute()
    require_new_output(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='qianxing-stage-', dir=out.parent) as td:
        stage = Path(td) / 'result'
        stage.mkdir()
        yield stage
        commit_output(stage, out)


def finish(stage, inputs, *, files=None, **details):
    if isinstance(inputs, ProductionInputs):
        inputs.verify()
    else:
        for p, digest in inputs.items():
            if sha_file(p) != digest:
                raise ValueError('Input changed: ' + p)
    report = {
        'schema': 2,
        'inputs': inputs,
        'files': inventory(stage) if files is None else files,
        'editor_tested': False,
        'host_tested': False,
        **details,
    }
    write_json(stage / 'manifest.json', report)
    return report
