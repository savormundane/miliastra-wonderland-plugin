"""Checks one Graph Code file the way a build reads it, without writing anything."""
import argparse
import ast
import json
import re
from pathlib import Path
import tempfile

from authoring_io import DiagnosticError, ProductionInputs, read_json, sha
from miliastra.native.core import model


class GraphBuildError(ValueError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


def rows_of(exc, source):
    """Everything that is wrong with one source, for a report."""
    return [{'code': one.code, 'severity': 'error', 'message': one.text, 'source': str(source), **({'line': one.line} if one.line else {})}
            for one in (exc, *exc.more)]


def check_timer_calls(tree, path, inputs):
    """Check literal sequences only where the supported document profiles agree."""
    from platform_profiles import CATALOGUE, DOCUMENTS, _profile, timer_number, timer_sequence_checks

    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == '启动定时器']
    if not calls:
        return None
    # An explicit Python binding can shadow the node imported from the Graph Code prelude.
    if any((isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id == '启动定时器')
           or (isinstance(n, ast.arg) and n.arg == '启动定时器')
           or (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == '启动定时器')
           or (isinstance(n, ast.alias) and n.asname == '启动定时器')
           or (isinstance(n, ast.ImportFrom) and any(a.name == '启动定时器' for a in n.names)
               and n.module not in ('app.runtime.engine.graph_prelude_server', 'plugins.nodes.server.执行节点.启动定时器'))
           for n in ast.walk(tree)):
        return {'status': 'not_checked', 'message': '文件中有同名定义，无法将调用确定为服务端「启动定时器」节点。'}
    limits = set()
    sources = []
    for version in read_json(CATALOGUE)['profiles']:
        # A plain Graph Code file has no declared target mode or platform version.
        for mode in ('classic', 'beyond'):
            context, rules, _, _, docs = _profile(version, mode)
            if inputs is not None:
                inputs.bind(CATALOGUE, context['source_catalogue_sha256'], 'graph_timer_rules')
            if rules.get('timer') != 'enabled':
                return {'status': 'not_checked', 'message': '部分资料版本尚未确认定时器规则，请按目标版本核对。'}
            limits.add((context['limits']['timer_sequence'], context['limits']['timer_interval_seconds']))
        for ident in (DOCUMENTS['timer'], DOCUMENTS['creature']):
            document = docs[ident]
            sources.append({k: document[k] for k in (
                'id', 'requested_version', 'source_version', 'inherited', 'official_url', 'source_sha256',
            )})
    if len(limits) != 1:
        return {'status': 'not_checked', 'message': '各版本或模式的定时器限制不同，请按目标版本核对。'}
    maximum, minimum = limits.pop()
    rows, diagnostics = [], []
    for call in calls:
        value = next((kw.value for kw in call.keywords if kw.arg == '定时器序列'), None)
        if value is None and len(call.args) == 5:
            value = call.args[4]
        row = {'line': call.lineno}
        rows.append(row)
        if isinstance(value, ast.List):
            try:
                sequence = ast.literal_eval(value)
            except (TypeError, ValueError):
                sequence = None
        else:
            sequence = None
        if sequence is None:
            row.update(status='not_checked', message='未取得数字时间点列表，需在运行时核对序列长度和相邻间隔。')
            continue
        if not sequence or any(not timer_number(v) or v > 3.4028234663852886e38 for v in sequence):
            checks = [{'rule': 'timer.input', 'status': 'failed', 'source_ids': [],
                       'message': '此节点的序列需要至少一个可写入 GIA 的有限非负浮点数。',
                       'detail': {'basis': 'plugin_input_contract'}}]
        else:
            checks = timer_sequence_checks(sequence, {'timer_sequence': maximum, 'timer_interval_seconds': minimum})
        row.update(status='failed' if any(c['status'] == 'failed' for c in checks) else 'passed', checks=checks)
        if row['status'] == 'passed' and sequence[-1] == 0:
            loop = next((kw.value for kw in call.keywords if kw.arg == '是否循环'), None)
            if loop is None and len(call.args) >= 4:
                loop = call.args[3]
            if not (isinstance(loop, ast.Constant) and loop.value is False):
                row.update(status='not_checked', message='循环会在最后一个时间点从零重新计时。'
                           '资料未说明零时长循环的行为，请为循环填写大于零的结束时间。')
        for check in checks:
            if check['status'] == 'failed':
                diagnostics.append({'code': 'graph.' + check['rule'], 'severity': 'error', 'line': call.lineno,
                                    'source': str(path), 'port': '定时器序列', 'message': check['message'],
                                    'detail': check['detail'],
                                    'sources': [doc for doc in sources if doc['id'] in check['source_ids']]})
    status = 'failed' if diagnostics else 'not_checked' if any(r['status'] == 'not_checked' for r in rows) else 'passed'
    return {'status': status, 'scope': 'literal_start_timer_sequences',
            'calls': rows, 'sources': sources, 'diagnostics': diagnostics}


# Without the project, these only say that something is declared elsewhere.
NEEDS_PROJECT = {'graph.declaration', 'graph.event'}


def check(source, bindings_path=None, job_path=None):
    from graph_project import declare, declare_composites
    from miliastra.native.bindings import Bindings, expand_graph, read_bindings
    from miliastra.native.components import Problem
    from miliastra.native.graph_source import SourceError
    from miliastra.native.new_graph import add_graph
    from node_build import EMPTY, metadata

    source = Path(source).resolve()
    inputs = ProductionInputs()
    digest = binding_digest = None
    pending_bindings = False
    meta = {}
    binding_identity = 'not_checked'
    try:
        if source.suffix.lower() != '.py' or not source.is_file():
            raise ValueError('要检查的节点图是一个 .py 文件。')
        original = source.read_bytes()
        digest = sha(original)
        inputs.bind(source, digest, 'graph_check')
        code = original.decode('utf-8-sig')
        meta = metadata(source, code, inputs=inputs, allow_composite=True)
        data, root, graphs = EMPTY, None, {}
        with tempfile.TemporaryDirectory(prefix='gc-') as cache:
            if job_path is not None:
                from graph_resources import prepare_check_context

                root, graphs, job_bindings, baseline_path, pending_bindings = prepare_check_context(
                    Path(job_path).resolve(), Path(cache), inputs)
                bindings_path = bindings_path or job_bindings
                if baseline_path is not None:
                    data = baseline_path.read_bytes()
                    inputs.bind(baseline_path, sha(data), 'graph_bindings')
            bindings = Bindings()
            if bindings_path is not None:
                bindings_path = Path(bindings_path).resolve()
                bindings, binding_digest = read_bindings(bindings_path, None if data is EMPTY else data)
                inputs.bind(bindings_path, binding_digest, 'graph_bindings')
                binding_identity = 'not_checked' if data is EMPTY else 'passed'
            change = lambda text, path: expand_graph(text, path, bindings)
            data, names, composites = declare(data, root, [code], change)
            diagnostics = []
            try:
                if 'graph_id' not in meta:
                    if source.read_bytes() not in [path.read_bytes() for path in composites.values()]:
                        declare_composites(data, [source], names, change)
                else:
                    contents = {graph['name'] for graph in model(data)['graphs']}
                    if meta['graph_name'] in contents:      # The level already has an earlier version of this graph.
                        code = re.sub(r'(graph_name:[ \t]*)\S[^\n]*', r'\1' + '检查中', code, count=1)
                    add_graph(data, change(code, source), names=names, category=graphs.get(source, {}).get('category'))
            except SourceError as exc:
                diagnostics = rows_of(exc, source)
            except Problem as exc:
                diagnostics = [{'code': 'graph.metadata', 'severity': 'error', 'message': str(exc), 'source': str(source)}]
        if job_path is None:
            for row in diagnostics:
                if row['code'] in NEEDS_PROJECT:
                    row.update(severity='info', status='not_checked')
        timer_checks = meta.get('timer_sequences', {})
        diagnostics += timer_checks.get('diagnostics', ())
        report = {'status': 'failed' if any(row['severity'] == 'error' for row in diagnostics) else 'not_checked' if diagnostics else 'passed',
                  'diagnostics': diagnostics}
        inputs.verify()
    except (GraphBuildError, DiagnosticError) as exc:
        diagnostics = exc.diagnostics
        waiting = pending_bindings and diagnostics[0]['code']=='native.binding_missing'
        if waiting:
            name=diagnostics[0]['object']
            diagnostics[0].update(code='graph.binding_pending',severity='info',status='not_checked',
                                  message=f'Binding {name!r} is pending until the job produces its GIL baseline.')
        report = {'status':'not_checked' if waiting else 'failed','diagnostics':diagnostics}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        report = {'status':'failed','diagnostics':[{
            'code':'graph_check_failed','severity':'error','message':str(exc),'source':str(source),
        }]}
    report.update(schema=1,scope='single_file' if job_path is None else 'declared_project',source=str(source),
                  source_sha256=digest,inputs=inputs,checks={
        'single_file':{'status':report['status']},
        'project_resources':{'status':'not_checked' if job_path is None else report['status']},
    })
    if 'official_node_references' in meta:
        report['official_node_references'] = meta['official_node_references']
    if 'timer_sequences' in meta:
        report['checks']['timer_sequences'] = meta['timer_sequences']
    if binding_digest is not None:
        report['bindings_sha256'] = binding_digest
        report['checks']['binding_identity']={'status':binding_identity}
    return report

def main(argv=None):
    parser = argparse.ArgumentParser(prog='qianxing.py graph',description='编译前检查一份 Graph Code 节点图')
    sub = parser.add_subparsers(dest='operation',required=True)
    action=sub.add_parser('check',help='检查单个节点图或复合节点定义')
    action.add_argument('source')
    action.add_argument('--bindings',help='使用 bindings.json 里的名字')
    action.add_argument('--job',help='读取图构建配置或制作任务中的工程声明')
    bind=sub.add_parser('bind',help='把名字绑定到 GIL 里确切的对象')
    bind.add_argument('baseline')
    bind.add_argument('--spec',help='名字到工程对象键的 JSON 对照')
    bind.add_argument('--from',dest='old_gil',help='从这份旧 GIL 迁移名字')
    bind.add_argument('--bindings',help='--from 对应的 schema 2 绑定文件')
    bind.add_argument('--out',required=True)
    args = parser.parse_args(argv)
    if args.operation=='bind':
        from miliastra.native.bindings import bind_selectors, rebase_bindings

        if bool(args.old_gil)!=bool(args.bindings) or not (args.old_gil or args.spec):
            bind.error('Provide --spec, or --from and --bindings with optional --spec selections')
        baseline=Path(args.baseline).read_bytes()
        selections=read_json(args.spec) if args.spec else None
        if args.old_gil:
            report,result=rebase_bindings(Path(args.old_gil).read_bytes(),args.bindings,baseline,selections)
            if result is None:
                print(json.dumps(report,ensure_ascii=False,indent=2))
                return 2
        else:
            result=report=bind_selectors(baseline,selections)
        with Path(args.out).open('x',encoding='utf-8') as stream:
            json.dump(result,stream,ensure_ascii=False,indent=2)
            stream.write('\n')
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return 0
    report = check(args.source,args.bindings,args.job)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['status']=='passed' else 2


if __name__=='__main__':
    raise SystemExit(main())
