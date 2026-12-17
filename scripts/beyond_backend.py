"""Run the maintained preview backend with explicit project and final-source bindings."""
from pathlib import Path
import argparse,json,re,subprocess,tempfile,shutil
from authoring_io import read_json,sha,sha_file,schema,resolve,output_directory,write_json,finish
from beyond_native import LOCK_NAME, native_canvas_environment, native_library_path, read_native_lock
PIN='d2f0f4612f983043e466f99753d04bb03c493c38'
BUNDLED=Path(__file__).resolve().parent.parent/'vendor/beyond'
REVISION_PIN = Path(__file__).with_name('beyond-revision.json')
# npm-compatible Git installations omit these upstream ignore rules.
NON_RUNTIME_GITIGNORE = {'client/lua-runtime/.gitignore'}


def read_bundle_revision(backend, pin_path=REVISION_PIN):
    pin = read_json(pin_path)
    fields = ('schema', 'upstream_commit', 'bundle_sha256')
    schema(pin, fields, fields, version=1)
    raw = (backend / 'bundle.json').read_bytes()
    if not re.fullmatch('[0-9a-f]{40}', pin['upstream_commit']) or sha(raw) != pin['bundle_sha256']:
        raise ValueError('Beyond bundle differs from the plugin revision pin')
    manifest = json.loads(raw)
    if manifest['commit'] != pin['upstream_commit']:
        raise ValueError('Beyond bundle upstream basis differs from the plugin revision pin')
    return pin, manifest


def verify_bundle_files(backend, manifest, native_lock, *, allowed_changes=frozenset()):
    backend = backend.resolve()
    changes = {}
    for name, digest in manifest['files'].items():
        if native_lock and name in native_lock['files']:
            continue
        target = (backend / name).resolve()
        if name in NON_RUNTIME_GITIGNORE and not target.exists():
            continue
        if not target.is_relative_to(backend) or not target.is_file():
            raise ValueError('Bundled backend integrity failure: ' + name)
        actual = sha_file(target)
        if actual != digest:
            if name not in allowed_changes:
                raise ValueError('Bundled backend integrity failure: ' + name)
            changes[name] = actual
    return changes


def run(path,backend,out,*,final_gil=None,preview=False,interactive=False,record=None,recording=None,compare=False,
        component_map=None):
    if ((record is not None and not interactive) or (compare and recording is None)
            or recording is not None and (interactive or out is None or not preview)):
        raise ValueError('请分别使用 play 记录、review 复盘，跨版本对照需要提供记录。')
    path=Path(path).resolve();backend=Path(backend or BUNDLED).resolve()
    spec_bytes=path.read_bytes()
    spec=json.loads(spec_bytes.decode('utf-8-sig'))
    schema(spec,('schema','project','gil','scripts','case','regressions','render','render_checks','component_map'),('scripts','case'))
    if ('project'in spec)==('gil'in spec):raise ValueError('Choose project or gil')
    if not isinstance(spec['scripts'],list)or not spec['scripts']:raise ValueError('Explicit scripts required')
    bound=[]
    uses_final_ui = 'gil' in spec and spec['gil'].get('source') == '@level'
    for item in ([spec['gil']] if 'gil'in spec else [])+spec['scripts']:
        if item.get('source')=='@level':
            if final_gil is None or not Path(final_gil).is_file():raise ValueError('@level requires the current production final GIL')
            final_gil=Path(final_gil).resolve();digest=sha(final_gil.read_bytes())
            if item.get('sha256') not in ('@level',digest):raise ValueError('Final GIL digest differs from declared binding')
            item['source']=str(final_gil);item['sha256']=digest
            bound.append({'source':'level.gil','sha256':digest,'mapping':item.get('mapping'),'control_guid':item.get('control_guid',item.get('root_guid'))})
        elif item.get('sha256')=='@level':raise ValueError('@level digest requires @level source')
    if type(spec.get('render',False)) is not bool:raise ValueError('render must be boolean')
    if preview:spec['render']=True
    if 'render_checks'in spec:
        if not spec.get('render') or not isinstance(spec['render_checks'],list) or not spec['render_checks']:raise ValueError('Render checks require rendering and a nonempty list')
        for check in spec['render_checks']:
            schema(check,('name','width','height','text'),('name',))
            if not isinstance(check['name'],str) or not check['name'] or len(check)==1:raise ValueError('Named render expectation required')
    if out is not None and Path(out).exists():raise ValueError('Output exists; use a new directory')
    bundle=backend/'bundle.json';native_lock=None
    bundle_sha256 = None
    if bundle.is_file():
        pin, manifest = read_bundle_revision(backend)
        revision = pin['upstream_commit']
        bundle_sha256 = pin['bundle_sha256']
        native_lock=read_native_lock(backend)
        verify_bundle_files(backend, manifest, native_lock)
    else:
        revision=subprocess.run(['git','-C',str(backend),'rev-parse','HEAD'],capture_output=True,text=True,check=True).stdout.strip()
        dirty=subprocess.run(['git','-C',str(backend),'status','--porcelain','--untracked-files=no'],capture_output=True,text=True,check=True).stdout
        if dirty:raise ValueError('Modified backend source refused')
        if revision!=PIN:raise ValueError('Unsupported backend commit')
    if not isinstance(spec['case'],dict):raise ValueError('Beyond case must be an object')
    if (interactive or recording is not None) and spec['case'].get('playerCount', 1) != 1:
        raise ValueError('本地鼠标试玩使用单人会话。多人场景请用 simulate preview 执行。')
    if not preview and not spec['case'].get('asserts'):raise ValueError('Nonempty assertions required')
    inputs={str(path):sha(spec_bytes)};scripts=[]
    gil=None;gil_binding=None;project_data=None
    if 'gil'in spec:
        from beyond_gil import convert
        source=resolve(path.parent,spec['gil']['source']);raw=source.read_bytes();inputs[str(source)]=sha(raw)
        gil=convert(raw,spec['gil'])
        gil_binding={'source':'level.gil' if uses_final_ui else str(source),'sha256':inputs[str(source)],'root_guid':spec['gil']['root_guid']}
        if 'template_indices' in gil:
            gil_binding['template_indices'] = gil['template_indices']
    else:
        project=resolve(path.parent,spec['project']);raw=project.read_bytes();inputs[str(project)]=sha(raw)
        project_data=json.loads(raw.decode('utf-8-sig'))
    mounted=set()
    for item in spec['scripts']:
        schema(item,('source','sha256','mapping','controlId','controlAsset','control_guid','path'),('source','sha256','path'))
        source=resolve(path.parent,item['source']);raw=source.read_bytes()
        if sha(raw)!=item['sha256']:raise ValueError('Final source digest mismatch')
        inputs[str(source)]=sha(raw)
        if source.suffix.lower()=='.gil':
            from joint_simulator import script_from_gil
            if not item.get('mapping'):raise ValueError('Exact GIL mapping required')
            code,_=script_from_gil(raw,item['mapping'])
        else:code=raw.decode('utf-8-sig')
        if gil:
            if source!=resolve(path.parent,spec['gil']['source']):raise ValueError('GIL UI and scripts must share final source')
            matches=[s for s in gil['scripts'] if s['name']==item.get('mapping')]
            pair=(item.get('control_guid'),matches[0]['id'] if len(matches)==1 else None)
            if pair in mounted or not any((b['control_guid'],b['script_guid'])==pair for b in gil['bindings']):raise ValueError('Script mount differs from GIL')
            mounted.add(pair);scripts.append({'control_guid':pair[0],'path':item['path'],'source':code})
        else:scripts.append({k:item[k]for k in ('controlId','controlAsset','path')}|{'source':code})
    if gil and mounted!={(b['control_guid'],b['script_guid']) for b in gil['bindings']}:raise ValueError('Every selected native script mount must be supplied')
    observed = []
    if (uses_final_ui and component_map is None and 'component_map' not in spec
            and path.name == 'play.json' and path.with_name('job.json').is_file()
            and path.with_name('compiled.lua').is_file()):
        # A source play.json uses @level and has no embedded map. Only attach its
        # bindings if the current project reproduces the supplied artifact exactly.
        from production_core import component_project
        from level_authoring import compile_spec
        contents, level, mapping = component_project(path.with_name('job.json'))
        if contents['play.json'] != spec_bytes:
            raise ValueError('读取期间 play.json 已修改，请重新选择工程。')
        _, built = compile_spec(level, path.parent)
        if built['sha256'] != gil_binding['sha256']:
            raise ValueError('源工程与 --level 指定的关卡不一致，请重新制作或使用对应成品的 play.json。')
        inputs.update({str(path.parent / name): sha(data) for name, data in contents.items()})
        spec['component_map'] = {**mapping, 'artifact_sha256': built['sha256']}
    if 'component_map' in spec:
        from miliastra.client.component_review import verify_map
        if not gil or len(scripts) != 1:
            raise ValueError('组件复盘需要当前单脚本 GIL。')
        observed = verify_map(spec['component_map'], gil_binding['sha256'], scripts[0]['source'])
        component_map = spec['component_map']
    if bundle_sha256:
        inputs[str(bundle)] = bundle_sha256
        inputs[str(REVISION_PIN)] = sha_file(REVISION_PIN)
    if native_lock:inputs[str(backend/LOCK_NAME)]=sha((backend/LOCK_NAME).read_bytes())
    # Refuse hidden embedded scripts: every executed source must be digest-bound.
    def embedded(v):
        if isinstance(v,dict):
            if v.get('scripts'):raise ValueError('Project must not contain unbound scripts')
            for x in v.values():embedded(x)
        elif isinstance(v,list):
            for x in v:embedded(x)
    embedded(project_data)
    node=shutil.which('node')
    if not node:raise ValueError('Node 22+ required')
    if int(subprocess.check_output([node,'--version'],text=True).strip().lstrip('v').split('.')[0])<22:raise ValueError('Node 22+ required')
    native_binding=native_library_path(backend,lock=native_lock) if native_lock else None
    with tempfile.TemporaryDirectory(prefix='ugc-beyond-')as td:
        td = Path(td)
        job = {
            'project': project_data, 'gil': gil, 'scripts': scripts, 'case': spec['case'],
            'render': spec.get('render', False), 'render_checks': spec.get('render_checks', []),
        }
        if backend != BUNDLED:
            job['entry'] = str(backend / 'studio/index.js')
        command = [node, str(Path(__file__).with_name('beyond_worker.mjs')), str(td/'job.json'), str(td/'result.json')]
        env = native_canvas_environment(native_binding)
        if component_map:
            from miliastra.client.interfaces import startup_controls
            if controls := startup_controls(component_map['instances']):
                job['startupControls'] = controls
        if 'regressions' in spec:
            from miliastra.client.regressions import resolve_regressions
            job['regressions'] = resolve_regressions(spec['regressions'], component_map)
        if interactive or recording is not None:
            from playtest_session import run_session
            binding = {
                'kind': 'gil' if gil else 'project', 'spec_sha256': inputs[str(path)],
                'backend_sha256': bundle_sha256,
                'artifact_sha256': gil_binding['sha256'] if gil else inputs[str(project)],
                'mounts': [{k: v for k, v in item.items() if k != 'source'} for item in spec['scripts']],
            }
            if 'component_map' in spec:
                binding['component_map'] = spec['component_map']
                job['observedControls'] = observed
                job['traceActions'] = spec['component_map'].get('wiring', {}).get('trace', False)
            session = run_session(command, env, job, inputs, binding, out,
                                  record=record, recording=recording, compare=compare)
            return session or {'status': 'closed', 'layer': 'interactive_software_preview', 'gil_binding': gil_binding}
        write_json(td / 'job.json', job)
        proc=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',timeout=45,env=env)
        if proc.returncode:raise ValueError('External simulator failed: '+proc.stderr[-3000:])
        result=read_json(td/'result.json')
        passed=result.get('passed') is True
        if not preview and result['checks'].get('startup', {}).get('status') == 'failed':
            from authoring_io import DiagnosticError
            problems = [d for d in result['diagnostics'] if d['code'] in ('startup_control', 'startup_failed')]
            raise DiagnosticError('startup_failed', '请检查入口接线。' + '、'.join(d['message'] for d in problems),
                                  phase='beyond', details=problems)
        if 'regressions' in job:
            summary = result['checks']['regressions']
            if not preview and summary['status'] != 'passed':
                from authoring_io import DiagnosticError
                failures = [r for r in summary['cases'] if r['status'] != 'passed']
                raise DiagnosticError('regression_failed', '回归用例未通过。' + '、'.join(r['id'] for r in failures),
                                      phase='beyond', cases=summary['cases'], details=result['diagnostics'])
        if not preview and (not passed or result['checks']['assertions']['executed']==0):
            raise ValueError('Beyond scenario checks failed: '+json.dumps(result,ensure_ascii=False))
        status='passed' if passed else 'failed'
        destination=Path(out).resolve()
        if not passed:destination=destination.with_name(destination.name+'.diagnostics')
        report={'status':status,'backend_commit':revision,'final_gil_bindings':bound,'gil_binding':gil_binding,'layer':'external_lua_model',
                'backend_bundle_sha256':bundle_sha256,
                'report':result,'checks':result['checks'],'diagnostics':result['diagnostics'],'logs':result['logs'],
                'editor':'not_checked','host':'not_checked',
                'rendering':result['checks']['render_assertions']['status'],
                'preview_generated':result['checks']['preview']['generated'],'render_layer':'software_preview',
                'native_graph_model':'not_applicable',
                'template_identity':'selected_native_guid_bindings' if gil else 'explicit_project_binding_not_native_equivalence'}
        if not passed and destination.exists():
            report['diagnostics'].append({'code':'diagnostics_output_exists',
                                          'message':'Diagnostics path already exists. Choose a new --out path.',
                                          'path':str(destination)})
            return {**report,'inputs':inputs,'output':None,'diagnostics_output':None}
        with output_directory(destination)as stage:
            report['artifacts']={kind:name for kind,name in (('screenshot','preview.png'),('render','render.json'))
                                 if (td/name).is_file()}
            for name in ('preview.png','render.json','converted-project.json'):
                if (td/name).is_file():shutil.copy2(td/name,stage/name)
            write_json(stage/'external-simulation.json',report)
            manifest=finish(stage,inputs,kind='external-simulation',status=status,backend_commit=revision,
                            backend_bundle_sha256=bundle_sha256)
        if preview:
            return {**report,'inputs':inputs,'output':str(destination) if passed else None,
                    'diagnostics_output':str(destination) if not passed else None}
        return manifest
def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('spec');p.add_argument('--backend');p.add_argument('--out',required=True);a=p.parse_args(argv)
    print(json.dumps(run(a.spec,a.backend,a.out),ensure_ascii=False));return 0
