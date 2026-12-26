"""Resolve the file boundary once for each MCP request."""

import os
from pathlib import Path
import stat
from urllib.parse import urlsplit
from urllib.request import url2pathname

from authoring_io import DiagnosticError, PLUGIN, read_json, sha


def linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def linked_path_error(path: Path, detail: str) -> DiagnosticError:
    return DiagnosticError(
        'io.linked_path',
        f'路径经过目录联接（junction）、符号链接或其他重解析点。触发位置为 {path}。'
        '请在客户端选择文件夹的实际位置，或使用实际位置重新配置工程和输出目录后重试。',
        source=str(path),
        detail=detail,
    )


def directory(value: str | Path, *, create: bool = False) -> Path:
    path = Path(os.path.abspath(value))
    for part in (path, *path.parents):
        if linked(part):
            raise linked_path_error(part, 'Linked workspace or output directory refused')
    if not path.is_dir() and (not create or path.exists()):
        raise DiagnosticError(
            'io.directory_unavailable',
            f'无法打开目录 {path}。请确认该路径指向已有文件夹后重新选择。',
            source=str(path),
            detail='Directory does not exist or is not a directory: ' + str(path),
        )
    return path.resolve()


def mounted_path(path: Path, roots, *, detail: str) -> Path | None:
    """Resolve a file path after checking links, then test its canonical owner."""
    owner = next((root for root in roots if path != root and path.is_relative_to(root)), None)
    for part in (path, *path.parents):
        if linked(part):
            if owner is None:
                return None
            raise linked_path_error(part, detail)
        if part == owner:
            break
    resolved = path.resolve()
    if any(resolved != root and resolved.is_relative_to(root) for root in roots):
        return resolved
    return None


def data_directory() -> Path | None:
    value = os.environ.get('MILIASTRA_WONDERLAND_PLUGIN_DATA')
    if value and Path(value).is_absolute():
        return Path(value)
    root = os.environ.get('MILIASTRA_WONDERLAND_INSTALL_ROOT')
    if root and Path(root).is_absolute():
        return Path(root)
    local = os.environ.get('LOCALAPPDATA')
    return Path(local) / 'Miliastra Wonderland' if local and Path(local).is_absolute() else None


def runtime_workspace(data):
    configured = os.environ.get('MILIASTRA_WONDERLAND_RUNTIME_CONFIG')
    path = Path(configured) if configured else data / 'runtime.json' if data else None
    if path is None or not configured and not path.exists():
        return {}
    if not path.is_absolute():
        raise ValueError('MILIASTRA_WONDERLAND_RUNTIME_CONFIG must be an absolute path')
    record = read_json(path)
    if (
        not isinstance(record, dict)
        or type(record.get('schema')) is not int
        or record['schema'] != 1
    ):
        raise ValueError('Invalid runtime binding')
    for field in ('project_root', 'output_root'):
        value = record.get(field)
        if value is not None and (not isinstance(value, str) or not Path(value).is_absolute()):
            raise ValueError('Runtime binding needs an absolute ' + field)
    return record


def _output_directory(value, owners, *, create=False):
    target = directory(value, create=create)
    if any(target.is_relative_to(owner) or owner.is_relative_to(target) for owner in owners):
        raise DiagnosticError(
            'io.output_root_overlap',
            f'输出根目录 {target} 与工程目录或插件目录重叠。请在两者之外选择单独的文件夹后重试。',
            source=str(target),
            detail='Output directory must be separate from workspace and plugin source',
        )
    return target


def _project_outputs(candidates, data, output, runtime_project, runtime_output):
    """Only per-project destinations can identify an owner. A shared root cannot."""
    if output or (runtime_output and runtime_project is None):
        return {}
    destinations = {}
    for project in candidates:
        configured = runtime_output if project == runtime_project else None
        if not configured and data is None:
            continue
        try:
            destinations[project] = _output_directory(
                configured or workspace_outputs(data, project), [PLUGIN, *candidates], create=not configured,
            )
        except (OSError, ValueError, RuntimeError):
            # A broken binding for one project must not block the other roots.
            continue
    return destinations


def workspace(project, output, roots=(), arguments=None):
    data = data_directory()
    record = {}
    runtime_project = None
    config_error = None
    try:
        if not output or not project and not roots:
            record = runtime_workspace(data)
            if record.get('project_root'):
                runtime_project = directory(record['project_root'])
    except (OSError, ValueError, RuntimeError) as exc:
        config_error = exc
    runtime_output = record.get('output_root')
    context = {
        'status': 'unconfigured',
        'project_root': None,
        'output_root': None,
        'source': None,
        'output_source': None,
        'candidates': [],
        'missing': ['project_root', 'output_root'],
    }
    try:
        candidates = []
        if project:
            selected = directory(project)
            source = 'explicit'
        elif roots:
            rejected_directory = None
            for uri in roots:
                try:
                    location = urlsplit(uri)
                    if (
                        location.scheme != 'file'
                        or location.netloc
                        or location.query
                        or location.fragment
                    ):
                        continue
                    path = Path(url2pathname(location.path))
                    if not path.is_absolute():
                        continue
                    mounted = directory(path)
                    if mounted != Path(mounted.anchor) and mounted not in candidates:
                        candidates.append(mounted)
                except DiagnosticError as exc:
                    if rejected_directory is None:
                        rejected_directory = exc
                except (OSError, ValueError, RuntimeError):
                    continue
            context['candidates'] = [str(path) for path in candidates]
            if not candidates:
                if rejected_directory is not None:
                    raise rejected_directory
                raise ValueError('MCP client supplied no usable local workspace directory')
            if len(candidates) > 1:
                arguments = arguments or {}
                inputs = ('input', 'spec', 'other', 'before', 'catalogue', 'recording')
                new_project = 'output' in arguments and not any(key in arguments for key in inputs)
                value = next(
                    (
                        arguments[key]
                        for key in (('output',) if new_project else inputs)
                        if isinstance(arguments.get(key), str)
                        and Path(arguments[key]).is_absolute()
                    ),
                    None,
                )
                candidate_outputs = _project_outputs(candidates, data, output, runtime_project, runtime_output)
                owners = list(candidate_outputs.values())
                if not new_project:
                    owners.extend(candidates)
                path = mounted_path(
                    Path(os.path.abspath(value)), owners,
                    detail='Linked tool path refused',
                ) if value and owners else None
                # A previous output may itself be the primary input of the next request.
                matches = [
                    candidate
                    for candidate in candidates
                    if path
                    and (
                        (not new_project and path.is_relative_to(candidate))
                        or candidate in candidate_outputs
                        and path.is_relative_to(candidate_outputs[candidate])
                    )
                ]
                if len(matches) != 1:
                    if new_project or not arguments:
                        hint = ('请在 output_roots 中选择目标工程的输出根目录，给 output 填写其下新目录的绝对路径。'
                                if candidate_outputs else '没有可区分工程的独立输出根目录。请只打开目标工程或显式绑定工程目录。')
                    else:
                        hint = '请提供能定位到其中一个已授权工程的输入文件绝对路径后重试。'
                    return {
                        **context,
                        'status': 'ambiguous',
                        'source': 'mcp_roots',
                        'output_roots': {str(key): str(value) for key, value in candidate_outputs.items()},
                        'message': '会话中有多个工程目录。' + hint,
                        'detail': 'Choose a single authorized workspace',
                    }
                (selected,) = matches
            else:
                (selected,) = candidates
            source = 'mcp_roots'
        elif runtime_project is not None:
            selected = runtime_project
            source = 'runtime_config'
        else:
            if config_error:
                raise config_error
            return {
                **context,
                'message': '尚未绑定工程目录。请在客户端打开并授权工程目录，或在启动客户端的终端将 MILIASTRA_WONDERLAND_PROJECT_ROOT 设为工程的绝对路径。已有 runtime.json 时可填写 project_root 后重试。',
                'detail': 'Open a workspace in an MCP client that provides Roots, or set a project in runtime.json or MILIASTRA_WONDERLAND_PROJECT_ROOT',
            }
        if selected == Path(selected.anchor):
            raise ValueError('Project root must be a specific directory')
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, DiagnosticError):
            problem, = exc.diagnostics
            return {
                **context,
                'status': 'invalid',
                'message': problem['message'],
                'detail': problem['detail'],
                'directory_problem': {'code': problem['code'], 'source': problem['source']},
            }
        return {
            **context,
            'status': 'invalid',
            'message': '无法使用当前工程目录。请确认目录存在并已在客户端授权，或检查 MILIASTRA_WONDERLAND_PROJECT_ROOT 与 runtime.json 中的 project_root。修正后重试。',
            'detail': str(exc),
        }

    context.update(
        status='ready', project_root=str(selected), source=source, missing=['output_root']
    )
    configured = output or (
        runtime_output
        if not record.get('project_root') or runtime_project == selected
        else None
    )
    if not configured and data is None:
        context['output_message'] = (
            '缺少输出根目录。请在启动客户端的终端设置 MILIASTRA_WONDERLAND_OUTPUT_ROOT，'
            '或为插件配置本地数据目录后重试。'
        )
        context['output_detail'] = 'Set MILIASTRA_WONDERLAND_OUTPUT_ROOT or use a local plugin data directory'
        return context
    try:
        target = _output_directory(
            configured or workspace_outputs(data, selected), [selected, PLUGIN, *candidates],
            create=not configured,
        )
    except DiagnosticError as exc:
        problem, = exc.diagnostics
        context.update(
            output_message=problem['message'],
            output_detail=problem['detail'],
            directory_problem={'code': problem['code'], 'source': problem['source']},
        )
        return context
    except (OSError, ValueError, RuntimeError) as exc:
        context.update(
            output_message='无法使用输出根目录。请检查文件夹位置与访问权限，再重新选择输出目录。',
            output_detail=str(exc),
        )
        return context
    context.update(
        output_root=str(target),
        missing=[],
        output_source='explicit' if output else 'runtime_config' if configured else 'plugin_data',
    )
    return context


def creation_route(runtime, context, *, file_tools=None, interactive=None):
    """Separate host declarations, workspace binding and what has actually run."""
    if any(value is not None and type(value) is not bool for value in (file_tools, interactive)):
        raise ValueError('file_tools and interactive must be booleans when known')
    bound = context.get('status') == 'ready' and bool(context.get('project_root'))
    output = bound and bool(context.get('output_root'))
    studio = runtime.get('beyond', {}).get('studio') is True
    if runtime.get('status') != 'passed' or not runtime.get('lua_runtime'):
        route, action = 'runtime_required', '当前依赖检查未通过，先解决运行环境问题。'
    elif not bound:
        route, action = 'workspace_required', '还不能制作。请在当前会话打开并授权目标作品文件夹，新建作品可用空文件夹。'
    elif not output:
        route, action = 'inspect_only', '可以检查现有作品。另存前需要可用的独立输出目录。'
    elif file_tools is None:
        route, action = 'check_host', 'AI 核对当前会话能否创建和编辑工程文件，再按实际能力传 file_tools。'
    elif not file_tools:
        route, action = 'inline_game', '可用 create_game 直接提交自包含描述与界面脚本。需要外部文件的任务仍需已有工程。'
    else:
        route, action = 'workspace_copy', '在隔离副本中制作和自测。仅在实际打开交互窗口后提供试玩。'
    return {
        'route': route, 'action': action, 'workspace_bound': bound, 'output_bound': output,
        'host_report': {'file_tools': file_tools, 'interactive': interactive},
        'candidate_delivery': ('local_window' if studio and interactive else
                               'replay' if studio else 'files') if output and route != 'runtime_required' else None,
        'trial': 'test_creation' if output and route != 'runtime_required' and studio else None,
        'verified': {k: 'not_checked' for k in ('write', 'startup', 'interaction', 'window', 'editor')},
    }


def workspace_outputs(data, project):
    name = sha(os.path.normcase(str(project)).encode())[:20]
    return data / 'outputs' / name
