"""Read-only adapter for Ayaya's strict Graph Code parser and validation rules."""
import argparse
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


def check(source, bindings_path=None, job_path=None):
    from ayaya_bridge import prepare_workspace
    from node_build import graph_folder, metadata
    from miliastra.native.bindings import Bindings, expand_graph, read_bindings

    source = Path(source).resolve()
    inputs = ProductionInputs()
    digest = binding_digest = None
    pending_bindings = False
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
