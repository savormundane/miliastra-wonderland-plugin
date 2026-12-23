"""Build node graphs from Graph Code: into a level, and as files the editor imports on their own."""
from functools import cached_property
from pathlib import Path
import ast
import json
import re

from authoring_io import ProductionInputs, output_directory, sha, sha_file, write_json
from graph_project import declare
from graph_validation import GraphBuildError, check_timer_calls, rows_of
from level_authoring import msg, pack
from level_inventory import container, fields, graph_summary, vals
from miliastra.native.bindings import Bindings, bindings_for_gil, expand_graph, read_bindings
from miliastra.native.components import Problem
from miliastra.native.core import apply, audit, get, model, ref, require_mounts
from miliastra.native.graph_package import package
from miliastra.native.graph_source import SourceError
from miliastra.native.graph_words import COMPOSITE, Words
from miliastra.native.new_graph import add_graph
from node_contracts import node_contracts, port_evidence

PLUGIN = Path(__file__).resolve().parents[1]
JOB = {'schema', 'graphs', 'formats', 'base_gil', 'project_resources', 'bindings', 'mounts', 'required_mounts', 'replace_graphs',
       'graph_ids', 'max_stored_nodes'}
# Keys of earlier versions that say nothing any more: a build only ever writes what its graphs need.
RETIRED = {'allowed_top_level_fields', 'include_sections', 'struct_bindings', 'export_epoch', 'strict_audit'}
# Graphs live in these parts of a level: templates, placed objects, the library and the graphs themselves.
TOUCHED = {4, 5, 6, 10}
EMPTY = pack(msg(10, b''))


def metadata(path, code=None, *, inputs=None, allow_composite=False):
    try:
        tree=ast.parse(path.read_text(encoding='utf-8-sig') if code is None else code,filename=str(path))
    except SyntaxError as exc:
        raise GraphBuildError(str(exc),[{'code':'graph_syntax','severity':'error','message':exc.msg,
                                        'source':str(path),'line':exc.lineno}]) from exc
    text=ast.get_docstring(tree) or ''
    result = dict(re.findall(r'^[ \t]*(graph_id|graph_name|graph_type|graph_category|composite_id|node_name|scope):[ \t]*(\S[^\n]*)$',text,re.M))
    result = {key: value.strip() for key, value in result.items()}
    composite = 'composite_id' in result and 'graph_id' not in result
    if composite:
        if not allow_composite:
            message='复合节点随引用它的图编译。请将它放入 project_resources 的复合节点库，再编译调用图。'
            raise GraphBuildError(message,[{'code':'graph.composite_requires_caller','severity':'error','message':message,'source':str(path)}])
        if not result.get('node_name') or result.get('scope') not in ('server','client'):
            message='复合节点须声明 composite_id、node_name 和 scope（server 或 client）。'
            raise GraphBuildError(message,[{'code':'graph_metadata','severity':'error','message':message,'source':str(path)}])
        scope = result['scope']
    else:
        scope = result.get('graph_type')
    if not composite and not all(result.get(k) for k in ('graph_id','graph_name','graph_type')):
        message='请在文件开头的文档字符串中声明 graph_id、graph_name 和 graph_type。'
        raise GraphBuildError(message+': '+str(path),[{'code':'graph_metadata','severity':'error','message':message,'source':str(path)}])
    if scope not in ('server','client'):
        message='graph_type 应为 server（服务端）或 client（客户端）。'
        raise GraphBuildError(message+': '+str(path),[{'code':'graph_scope','severity':'error','message':message,'source':str(path)}])
    result.update(check_node_calls(tree, path, scope, inputs))
    return result


def check_node_calls(tree, path, scope, inputs):
    result = {}
    if scope == 'server':
        timer_checks = check_timer_calls(tree, path, inputs)
        if timer_checks:
            result['timer_sequences'] = timer_checks
    contracts = node_contracts()
    verified = {}
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    for item in ast.walk(tree):
        if isinstance(item, ast.Call) and isinstance(item.func, ast.Name):
            name = item.func.id
        elif isinstance(item, ast.FunctionDef) and item.name.startswith('on_') and isinstance(parents.get(item), ast.ClassDef):
            name = item.name.removeprefix('on_')
        else:
            continue
        key = scope, name
        contract = contracts.get(key)
        if contract is None or isinstance(item, ast.FunctionDef) and not contract.get('event_handler'):
            continue
        if key not in verified:
            evidence = verified[key] = port_evidence(*key)
            if inputs is not None:
                inputs.bind(PLUGIN / evidence['path'], evidence['sha256'], 'graph_node_contract')
                source = evidence['contract']
                inputs.bind(PLUGIN / source['path'], source['sha256'], 'graph_node_contract')
        else:
            evidence = verified[key]
        if not isinstance(item, ast.Call) or evidence['documented_outputs'] or isinstance(parents.get(item), ast.Expr):
            continue
        message = f"奇匠学院 {evidence['source_version']} 记载「{name}」没有值输出。请单独调用该节点。"
        raise GraphBuildError(f'{message}: {path}:{item.lineno}', [{
            'code': contract.get('value_output_diagnostic', 'graph.no_value_output'),
            'severity': 'error',
            'message': message,
            'source': str(path),
            'line': item.lineno,
            'port_evidence': evidence,
        }])
    if verified:
        result['official_node_references'] = [
            {'call': key[1], **{field: evidence[field] for field in (
                'source_version', 'official_url', 'source_section', 'source_line', 'source_sha256', 'usage',
            )}}
            for key, evidence in verified.items()
        ]
    return result


def resolve_input(value, base):
    path = Path(value).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def read_job(path):
    """The build description. One Graph Code file stands for a job of its own."""
    path = Path(path).resolve()
    raw = path.read_bytes()
    job = {'schema': 1, 'graphs': [{'source': path.name}]} if path.suffix.lower() == '.py' else json.loads(raw.decode('utf-8-sig'))
    if not isinstance(job, dict) or type(job.get('schema')) is not int or job['schema'] not in (1, 2):
        raise ValueError('构建配置要写 "schema": 1。')
    unknown = set(job) - JOB - RETIRED
    if unknown:
        raise ValueError(f"构建配置里有不认识的项：{'、'.join(sorted(unknown))}。可写 {'、'.join(sorted(JOB))}。")
    if not isinstance(job.get('graphs'), list) or not job['graphs']:
        raise ValueError('构建配置的 graphs 至少写一张图。')
    for row in job['graphs']:
        if not isinstance(row, dict) or 'source' not in row or set(row) - {'source', 'scope', 'category'}:
            raise ValueError('graphs 的每一项写 source，可加 scope 和 category。')
    formats = job.setdefault('formats', ['gia', 'gil'] if job.get('base_gil') else ['gia'])
    if not isinstance(formats, list) or not formats or set(formats) - {'gia', 'gil'}:
        raise ValueError('formats 写 gia、gil 或两者都写。')
    if 'gil' in formats and not job.get('base_gil'):
        raise ValueError('要写进关卡，请用 base_gil 指明关卡文件。')
    for key in ('mounts', 'required_mounts', 'replace_graphs'):
        if key in job and (not isinstance(job[key], list) or 'gil' not in formats):
            raise ValueError(f'{key} 写成列表，并且只用在写进关卡的构建里。')
    return path, sha(raw), job


class Build:
    """One job, read and written into a level in memory. Nothing is saved here."""

    def __init__(self, path, digest, job, resolved_bindings=None):
        self.path, self.base, self.job = path, path.parent, job
        self.inputs = ProductionInputs({str(path): digest})
        self.original = EMPTY
        if job.get('base_gil'):
            baseline = resolve_input(job['base_gil'], self.base)
            if not baseline.is_file():
                raise ValueError(f'没有找到关卡文件 {baseline}。')
            self.original = baseline.read_bytes()
            self.inputs[str(baseline)] = sha(self.original)
        self.bindings = resolved_bindings or Bindings()
        if job.get('bindings'):
            found = resolve_input(job['bindings'], self.base)
            self.bindings, self.inputs[str(found)] = read_bindings(found, self.original if job.get('base_gil') else None)
        self.data, self.graphs, self.problems, self.checks, self.references, self.timers = self.original, [], [], {}, {}, {}

    def declare(self, root=None):
        """The signals, structures and composites of the project."""
        if root is None and self.job.get('project_resources'):
            from graph_resources import merge_resources
            root = resolve_input(self.job['project_resources'], self.base)
            self.inputs.merge(merge_resources([root]), 'graph_resources')
        self.data, self.names, composites = declare(self.data, root, [code for _, _, code, _, _ in self.sources],
                                                    lambda code, path: expand_graph(code, path, self.bindings))
        for ident, path in composites.items():
            head = metadata(path, path.read_text(encoding='utf-8-sig'), inputs=self.inputs, allow_composite=True)
            place = path.relative_to(Path(root)).as_posix()
            self.problems += [{**row, 'source': place} for row in head.get('timer_sequences', {}).get('diagnostics', ())]
            self.checks[ident] = {'resource': place, 'scope': 'server', 'coverage': 'graph_code_source_calls',
                                  **{key: head[key] for key in ('official_node_references', 'timer_sequences') if key in head}}

    @cached_property
    def sources(self):
        """(file, its content, code to read, first lines, category) of each graph."""
        seen, result = set(), []
        for row in self.job['graphs']:
            source = resolve_input(row['source'], self.base)
            if source.is_symlink() or not source.is_file():
                raise ValueError(f'没有找到节点图文件 {source}。')
            raw = source.read_bytes()
            self.inputs[str(source)] = sha(raw)
            code = raw.decode('utf-8-sig')
            head = metadata(source, code, inputs=self.inputs)
            if row.get('scope', head['graph_type']) != head['graph_type']:
                raise ValueError(f'{source.name}：构建配置的 scope 与文件开头的 graph_type 不一致。')
            if seen & {('id', head['graph_id']), ('name', head['graph_name'])}:
                raise ValueError(f"有两张图的 graph_id 或 graph_name 相同：{head['graph_name']}。")
            seen |= {('id', head['graph_id']), ('name', head['graph_name'])}
            self.timers.update({head['graph_id']: head['timer_sequences']} if 'timer_sequences' in head else {})
            self.references.update({head['graph_id']: head['official_node_references']} if 'official_node_references' in head else {})
            result.append((source, raw, code, head, row.get('category')))
        return result

    def add(self, source, code, head, category=None):
        replaced = {row['graph_name']: row['graph_id'] for row in self.job.get('replace_graphs', ())}
        name = head['graph_name']
        try:
            self.data, made = add_graph(self.data, expand_graph(code, source, self.bindings), replaced.get(name), self.names, category, self.job.get('graph_ids', {}).get(name))
        except SourceError as exc:
            raise GraphBuildError(f'{source.name} {exc}', rows_of(exc, source)) from exc
        except Problem as exc:
            raise GraphBuildError(f'{source.name}：{exc}', [{'code': 'graph.metadata', 'severity': 'error', 'message': str(exc),
                                                            'source': str(source)}]) from exc
        self.graphs.append(made)
        return made

    def add_all(self):
        for source, _, code, head, category in self.sources:
            self.add(source, code, head, category)
            self.problems += head.get('timer_sequences', {}).get('diagnostics', ())
        if self.problems:
            raise GraphBuildError(self.problems[0]['message'], self.problems)

    def mount(self):
        """Put graphs on templates or placed objects. The editor lists a template's graphs on each of its placements too."""
        mounts = self.job.get('mounts', [])
        if not mounts:
            return
        graphs = {graph['name']: graph for graph in self.graphs}
        placed, operations = placements(self.data), []
        for item in mounts:
            if set(item) != {'graph_name', 'entity_id', 'section'} or item['section'] not in (4, 5) or type(item['entity_id']) is not int:
                raise ValueError('mounts 的每一项写 graph_name、entity_id 和 section（4 是元件，5 是摆好的实体）。')
            graph = graphs.get(item['graph_name'])
            if graph is None or graph['client']:
                raise ValueError(f"要挂的节点图「{item['graph_name']}」不在本次构建里，或者不是服务端图。")
            targets = [(item['section'], item['entity_id'])]
            if item['section'] == 4:
                targets += [(5, ident) for ident, template in placed if template == item['entity_id']]
            operations += [{'op': 'mount', 'section': section, 'entity_id': ident, 'graph_id': graph['graph_id']} for section, ident in targets]
        self.data, _ = apply(self.data, {'schema': 2, 'base_sha256': sha(self.data), 'operations': operations, 'existing_issues': 'keep',
                                         'allowed_top_level_fields': sorted(TOUCHED)}, self.base)

    def verify(self):
        """Nothing but graphs changed, and the result reads back clean."""
        kept = lambda data: [raw for number, _, _, raw in container(data)[1] if number not in TOUCHED]
        if kept(self.original) != kept(self.data):
            raise ValueError('写入节点图时改动了关卡的其他部分，未保存结果。')
        before, after = ({graph['id']: graph['raw'] for graph in model(data)['graphs']} for data in (self.original, self.data))
        made = {graph['graph_id'] for graph in self.graphs}
        if any(after.get(ident) != raw for ident, raw in before.items() if ident not in made):
            raise ValueError('写入节点图时改动了关卡里原有的节点图，未保存结果。')
        checked = audit(self.data)
        if checked['status'] != 'passed':
            old = audit(self.original)
            known = [json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) for row in (*old['issues'], *old['unresolved'])]
            fresh = [row for row in (*checked['issues'], *checked['unresolved'])
                     if json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) not in known]
            if fresh:
                raise ValueError('写好的节点图没有通过审计：' + json.dumps(fresh[:20], ensure_ascii=False, default=str))
        return checked


def placements(data):
    """(object, its template) for each placed object that can hold graphs."""
    result = []
    for entity in vals(fields(get(data[20:-4], 5, default=b'')), 1):
        if sum(get(part, 1, 0) == 3 for part in vals(fields(entity), 6)) == 1:
            result.append((get(entity, 1, 0), get(get(entity, 2, default=b''), 1, 0)))
    return result


def build(spec_path, out_dir, *, resolved_bindings=None, gia_only=False):
    path, digest, job = read_job(spec_path)
    if gia_only and job['formats'] != ['gia']:
        raise ValueError('编译节点图接受节点图 .py 或构建配置，只输出 GIA（formats 为 ["gia"]）。要写进 GIL，把同一份配置交给 produce 的 graphs.spec。')
    output = Path(out_dir).resolve()
    if output.exists():
        raise ValueError('输出目录已存在，请指定新目录，避免覆盖已有产物')
    if output.is_relative_to(PLUGIN):
        raise ValueError('输出目录不能放在插件里面。')
    work = Build(path, digest, job, resolved_bindings)
    work.declare()
    work.add_all()
    work.mount()
    checked = work.verify()
    contents = model(work.data)
    required = [*job.get('required_mounts', ()), *job.get('mounts', ())]
    require_mounts(contents, required)
    words, stored = Words(contents), {graph['id']: graph for graph in contents['graphs']}
    # The graph inside a composite has no name of its own.
    titles = {ref(get(get(raw, 4), 4)): get(raw, 200, default=b'').decode('utf-8') for ident, raw in words.definitions.items()
              if words.declaration_kind(ident) == COMPOSITE}
    with output_directory(output) as stage:
        (stage / 'sources').mkdir()
        for index, (source, raw, *_) in enumerate(work.sources):
            (stage / 'sources' / f'{index}_{source.name}').write_bytes(raw)
        artifacts, composites = [], {}
        for index, graph in enumerate(work.graphs if 'gia' in job['formats'] else ()):
            data, inside = package(contents, words, graph['graph_id'])
            result = audit(data)
            if result['status'] != 'passed':
                raise ValueError('导出的节点图没有通过审计：' + json.dumps((result['issues'] + result['unresolved'])[:20], ensure_ascii=False, default=str))
            file = stage / 'gia' / f"{index}_{file_title(graph['name'])}.gia"
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(data)
            brief = lambda record: {'id': record['id'], 'name': record['name'] or titles.get(record['id'], ''), 'stored_nodes': len(record['nodes'])}
            artifacts.append({'path': file.relative_to(stage).as_posix(), 'graphs': [brief(stored[graph['graph_id']])],
                              'composite_graphs': [brief(one) for one in inside]})
            composites.update({one['id']: one for one in inside})
        summaries = [graph_summary(stored[graph['graph_id']]['raw']) for graph in work.graphs]
        total = sum(row['stored_nodes'] for row in summaries) + sum(len(one['nodes']) for one in composites.values())
        if total > job.get('max_stored_nodes', total):
            raise ValueError(f"共 {total} 个节点，超过构建配置的上限 {job['max_stored_nodes']}。")
        if 'gil' in job['formats']:
            (stage / 'level.gil').write_bytes(work.data)
            if work.bindings.ids:
                write_json(stage / 'bindings.json', bindings_for_gil(work.data, work.bindings))
        work.inputs.verify()
        report = {
            'schema': 1, 'inputs_sha256': work.inputs, 'formats': job['formats'], 'graphs': summaries, 'stored_nodes': total,
            'composite_graphs': [{**graph_summary(one['raw']), 'name': titles[one['id']]} for one in composites.values()], 'final_audit': checked,
            'mount_contract_checked': bool(required), 'editor_imported': False, 'host_tested': False,
            'gil': {'required_mounts_verified': len(required)} if 'gil' in job['formats'] else None,
            **({'binding_identity': 'passed' if job.get('base_gil') else 'not_checked'} if work.bindings.ids or job.get('bindings') else {}),
            **{key: value for key, value in (('official_node_references', work.references), ('timer_sequences', work.timers),
                                             ('composite_source_checks', work.checks)) if value},
            'files_sha256': {file.relative_to(stage).as_posix(): sha_file(file) for file in sorted(stage.rglob('*')) if file.is_file()},
        }
        for artifact in artifacts:
            artifact['sha256'] = report['files_sha256'][artifact['path']]
        report['graph_artifacts'] = artifacts
        write_json(stage / 'build-report.json', report)
    return {'output': str(output), 'graphs': len(summaries), 'stored_nodes': total, 'formats': job['formats'],
            'graph_artifacts': artifacts, 'report': str(output / 'build-report.json')}


def file_title(name):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', name)
