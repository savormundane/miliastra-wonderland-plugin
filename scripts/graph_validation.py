"""Read-only adapter for Ayaya's strict Graph Code parser and validation rules."""
import argparse
import ast
from contextlib import redirect_stdout
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from authoring_io import DiagnosticError, ProductionInputs, read_json, sha
from ayaya_bridge import RUNTIME, compiler_process, validate_rules


class GraphBuildError(ValueError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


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


def check(source, bindings_path=None, job_path=None):
    from ayaya_bridge import prepare_workspace
    from node_build import graph_folder, metadata
    from miliastra.native.bindings import Bindings, expand_graph, read_bindings

    source = Path(source).resolve()
    inputs = ProductionInputs()
    digest = binding_digest = None
    pending_bindings = False
    meta = {}
    binding_identity = 'not_checked'
    try:
        if source.suffix.lower()!='.py' or not source.is_file():
            raise ValueError('Graph check requires a Graph Code .py file')
        original = source.read_bytes()
        digest = sha(original)
        inputs.bind(source,digest,'graph_check')
        code = original.decode('utf-8-sig')
        meta = metadata(source,code,inputs=inputs,allow_composite=True)
        with tempfile.TemporaryDirectory(prefix='gc-') as cache:
            cache = Path(cache)
            workspace = cache/'w'
            graphs = {}
            baseline_path = None
            if job_path is not None:
                from graph_resources import prepare_check_context

                project, graphs, job_bindings, baseline_path, pending_bindings = prepare_check_context(
                    Path(job_path).resolve(),workspace,inputs)
                if bindings_path is None:
                    bindings_path = job_bindings
            else:
                project = prepare_workspace(workspace)
            if 'graph_id' in meta:
                compiled = project / graph_folder(meta, graphs.get(source, {})) / source.name
            else:
                library = next((parent for parent in source.parents if parent.name == '复合节点库'), source.parent)
                relative = source.relative_to(library)
                compiled = project / '复合节点库' / relative
                if compiled.exists() and compiled.read_bytes() != original:
                    raise ValueError(f'复合节点与工程声明中的同路径文件不同：{relative}')
            compiled.parent.mkdir(parents=True, exist_ok=True)
            bindings = Bindings()
            if bindings_path is not None:
                bindings_path = Path(bindings_path).resolve()
                baseline=None
                if baseline_path is not None:
                    baseline=baseline_path.read_bytes()
                    inputs.bind(baseline_path,sha(baseline),'graph_bindings')
                bindings, binding_digest = read_bindings(bindings_path,baseline)
                inputs.bind(bindings_path,binding_digest,'graph_bindings')
                if baseline is not None:binding_identity='passed'
            expanded = expand_graph(code,source,bindings)
            compiled.write_bytes(expanded.encode('utf-8'))
            proc = compiler_process(__file__, '--worker', compiled, RUNTIME, cache,
                                    workspace, cwd=RUNTIME)
            if not proc.stdout.strip():
                raise ValueError(proc.stderr.strip()[-3000:].replace(str(compiled),str(source)) or
                                 'Graph validator did not return a report')
            report = json.loads(proc.stdout)
            for diagnostic in report['diagnostics']:
                diagnostic['source'] = str(source)
                diagnostic['message'] = diagnostic['message'].replace(str(compiled),str(source))
                if job_path is None and diagnostic['code'] in ('CODE_SIGNAL_UNKNOWN_ID','CODE_ON_METHOD_NAME_UNKNOWN'):
                    diagnostic.update(severity='info',status='not_checked')
            if job_path is None:
                report['status'] = ('failed' if any(d['severity']=='error' for d in report['diagnostics']) else
                                    'not_checked' if any(d.get('status')=='not_checked' for d in report['diagnostics']) else 'passed')
        timer_checks = meta.get('timer_sequences', {})
        if timer_checks.get('status') == 'failed':
            report['status'] = 'failed'
            report['diagnostics'].extend(timer_checks['diagnostics'])
        inputs.verify()
    except (GraphBuildError, DiagnosticError) as exc:
        diagnostics = exc.diagnostics
        waiting = pending_bindings and diagnostics[0]['code']=='native.binding_missing'
        if waiting:
            name=diagnostics[0]['object']
            diagnostics[0].update(code='graph.binding_pending',severity='info',status='not_checked',
                                  message=f'Binding {name!r} is pending until the job produces its GIL baseline.')
        report = {'status':'not_checked' if waiting else 'failed','diagnostics':diagnostics}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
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
    parser = argparse.ArgumentParser(prog='qianxing.py graph',description=__doc__)
    sub = parser.add_subparsers(dest='operation',required=True)
    action=sub.add_parser('check',help='检查单个节点图或复合节点定义')
    action.add_argument('source')
    action.add_argument('--bindings',help='Use the typed names from a bindings.json file')
    action.add_argument('--job',help='读取图构建配置或制作任务中的工程声明')
    bind=sub.add_parser('bind',help='Bind typed names to exact GIL object keys')
    bind.add_argument('baseline')
    bind.add_argument('--spec',help='JSON map from typed names to project object keys')
    bind.add_argument('--from',dest='old_gil',help='Rebase names from this prior GIL')
    bind.add_argument('--bindings',help='Schema 2 bindings for --from')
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
    if sys.argv[1:2]==['--worker']:
        with redirect_stdout(sys.stderr):
            report = validate_rules(*map(Path,sys.argv[2:]))
        print(json.dumps(report,ensure_ascii=False))
        raise SystemExit(0 if report['status']=='passed' else 2)
    raise SystemExit(main())
