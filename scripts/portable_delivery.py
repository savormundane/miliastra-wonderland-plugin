"""Explicit input closure, immutable originals and isolated portable production."""
from pathlib import Path
from time import time
import importlib.util,json,os,re,shutil,stat,subprocess,sys,tempfile
from authoring_io import PLUGIN,ProductionInputs,read_json,sha,sha_file,inventory,write_json,output_directory,finish,schema
from validation_evidence import backend_inventory


def unbundled_canvas_lock(job, backend, base=None):
    if 'beyond' not in job:
        if 'simulation' not in job or base is None:
            return None
        scenario = read_json(base / job['simulation']['spec'])
        if not any(step.get('op') == 'tap' for step in scenario['steps']):
            return None
    from beyond_native import read_native_lock, verify_native_files
    lock = read_native_lock(backend)
    return lock if lock is not None and not verify_native_files(backend, lock) else None


def copy_canvas_payload(source, destination, lock):
    from beyond_native import verify_native_files
    if not verify_native_files(source, lock):
        raise ValueError('Portable Beyond Canvas input missing')
    for name in lock['files']:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    verify_native_files(destination, lock)


def directory_listing(root, graphs):
    if not graphs:
        return inventory(root)
    from graph_resources import merge_resources
    return {Path(path).relative_to(root).as_posix(): digest for path, digest in merge_resources([root]).items()}


def collect(path,options,*,snapshot_root=None,inputs=None):
    path=Path(path).resolve();base=path.parent
    schema(options,('roots','dependencies'))
    roots={'project':base,'toolchain':PLUGIN}
    if snapshot_root is not None:
        roots={p.name:p for p in Path(snapshot_root).resolve().iterdir() if p.is_dir() and p.name!='toolchain'}
    for name,value in options.get('roots',{}).items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*',name)or name in roots:raise ValueError('Unique portable root name required')
        roots[name]=(base/value).resolve()
    files={};configs={};bindings=[];directories={}
    def add(source,digest=None,*,graphs=False):
        source = Path(source).absolute()
        # Check the spelling supplied by the job before resolving aliases or links.
        for part in (source, *source.parents):
            try:
                info = part.lstat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError('Linked portable input: ' + str(part))
        source = source.resolve()
        owners=[(name,root)for name,root in roots.items()if source.is_relative_to(root)]
        if not owners:raise ValueError('Input outside declared portable roots: '+str(source))
        name,root=max(owners,key=lambda item:len(item[1].parts))
        if source.is_dir():
            listing = directory_listing(source, graphs)
            directories[source] = (name + '/' + source.relative_to(root).as_posix(), listing, graphs)
            for relative,bound_digest in listing.items():add(source/relative,bound_digest)
        elif source.is_file():
            files[source]=name+'/'+source.relative_to(root).as_posix()
            if inputs is not None:
                if digest is None:inputs.track(source,'portable_collection')
                else:inputs.bind(source,digest,'portable_collection')
        else:raise ValueError('Portable input missing: '+str(source))
        return source
    def reference(config,container,key,kind=None):
        value=container[key]
        if value=='@level'or value.startswith('@asset:'):return
        raw=config.parent/value
        target=add(raw,graphs=key=='project_resources');bindings.append((config,container,key,target))
        if kind:visit(target,kind)
    def visit(source,kind):
        source=add(source)
        if source in configs:
            if configs[source][0]!=kind:raise ValueError('Ambiguous configuration role: '+str(source))
            return
        raw=source.read_bytes()
        if inputs is not None:inputs.bind(source,sha(raw),'portable_configuration')
        value=json.loads(raw.decode('utf-8-sig'))
        if kind == 'fit_layers' and isinstance(value, dict) and 'layers' not in value:
            # A standalone shape drawing is input data. Preserve its exact bytes.
            return
        if kind == 'storage_baseline':
            from portable_records import storage_receipt
            value = storage_receipt(value)
        configs[source]=(kind,value)
        if kind=='job':
            if value.get('schema')!=2:raise ValueError('Portable job requires schema 2')
            value.pop('portable',None)
            if 'components' in value:
                reference(source,value['components'],'source')
            if 'client'in value:
                c=value['client'];reference(source,c,'assembly'if 'assembly'in c else'source','assembly'if 'assembly'in c else None)
            if 'backend'in value.get('beyond',{}):raise ValueError('Portable Beyond requires the bundled backend; omit backend')
            for key in('level','storage','graphs','simulation','experiment','platform','project','client_check','ui','resources','beyond'):
                if key in value:reference(source,value[key],'spec',key)
            if 'previous' in value.get('storage', {}):
                previous = source.parent / value['storage']['previous']
                if not previous.is_file():
                    raise ValueError('旧存档依据需要指向原版制作清单文件')
                reference(source, value['storage'], 'previous', 'storage_baseline')
                # Only the manifest-bound pair, never the old project folder.
                add(previous.parent / 'level.gil')
                add(previous.parent / 'storage/storage.json')
            if 'scene'in value:
                scene=value['scene']
                if 'spec'in scene:reference(source,scene,'spec','scene')
                if 'whitebox'in scene:reference(source,scene['whitebox'],'source')
            for key in('native','storage','gil'):
                if key in value:
                    for field in('base','source'):
                        if field in value[key]:reference(source,value[key],field)
            if 'native'in value:
                native=value['native'];reference(source,native,'plan'if 'plan'in native else'spec','native_plan'if 'plan'in native else'native')
                if 'after_graphs'in native:reference(source,native,'after_graphs','native')
            for item in value.get('assets',[]):
                source_kind='asset_batch' if item.get('kind')=='batch' else 'fit_layers' if item.get('kind')=='fit' and Path(item['source']).suffix.lower()=='.json' else None
                reference(source,item,'source',source_kind)
                if 'spec'in item:reference(source,item,'spec','fit_spec' if item.get('kind')=='fit' else None)
            for item in value.get('animation',{}).get('frames',[]):reference(source,item,'asset')
        elif kind in('assembly','level','graphs'):
            key={'assembly':'sources','level':'scripts','graphs':'graphs'}[kind]
            for item in value[key]:
                if 'source'in item:reference(source,item,'source')
            if kind=='graphs':
                for key in('base_gil','project_resources','bindings'):
                    if value.get(key):reference(source,value,key)
        elif kind=='fit_layers':
            for layer in value['layers']:reference(source,layer,'source')
        elif kind=='fit_spec':
            mount=value.get('mount')
            if isinstance(mount,dict) and 'gil'in mount:reference(source,mount,'gil')
        elif kind=='asset_batch':
            for item in value['assets']:reference(source,item,'source')
        elif kind=='native':
            from miliastra.native.changes import operation_sources
            for item in value['operations']:
                for field in operation_sources(item):
                    if field=='source' and item.get('op')=='place_static_scene' and item[field]=='@scene':continue
                    reference(source,item,field)
        elif kind=='native_plan':
            for item in value['inputs'].values():reference(source,item,'source')
        elif kind=='simulation':
            for item in value['clients']+([value['server']]if value.get('server')else[]):reference(source,item,'source')
        elif kind=='experiment':reference(source,value,'source')
        elif kind=='beyond':
            if 'project'in value:reference(source,value,'project')
            if 'gil'in value:reference(source,value['gil'],'source')
            for item in value['scripts']:reference(source,item,'source')
        elif kind=='project':
            for item in value['artifacts']:reference(source,item,'source')
        elif kind in ('resources', 'scene'):
            for i in range(len(value.get('catalogues',[]))):reference(source,value['catalogues'],i,'resource_catalogue')
        elif kind=='resource_catalogue':
            for item in value['resources']:
                reference(source,item['source'],'path')
                if 'dimensions_source' in item:reference(source,item['dimensions_source'],'path')
    visit(path,'job')
    for item in options.get('dependencies',[]):
        raw=base/item
        add(raw)
    if snapshot_root is None:
        from portable_trust import toolchain_inventory

        approved = toolchain_inventory(PLUGIN)
        for source, relative in files.items():
            if relative.startswith('toolchain/') and relative.removeprefix('toolchain/') not in approved:
                raise ValueError('Input outside the distributed toolchain: ' + str(source))
        for name, digest in approved.items():
            source = PLUGIN / name
            if source in files and not files[source].startswith('toolchain/'):
                raise ValueError('Project and toolchain files overlap: ' + name)
            files[source] = 'toolchain/' + name
            if inputs is not None:
                inputs.bind(source, digest, 'portable_toolchain')
    return path,roots,files,configs,bindings,directories

def execute(bundle,out,trusted_inputs_sha256=None):
    bundle=Path(bundle).resolve();out=Path(out).resolve()
    from portable_trust import trusted_execution, child_environment
    record = trusted_execution(bundle, trusted_inputs_sha256)
    if backend_inventory()!=record['backends']:raise ValueError('Portable execution backend differs from recorded dependencies')
    work=bundle/'workspace'
    with tempfile.TemporaryDirectory(prefix='qianxing-portable-run-')as temporary:
        scratch=Path(temporary);trace=scratch/'trace';trace.mkdir()
        beyond_backend = PLUGIN / 'vendor/beyond'
        active = work / record['job']
        native_lock = unbundled_canvas_lock(read_json(active), beyond_backend, active.parent)
        env = child_environment()
        if 'graph_export_epoch' in record:
            env['MILIASTRA_WONDERLAND_GRAPH_EXPORT_EPOCH'] = str(record['graph_export_epoch'])
        if native_lock is not None:
            native_root = scratch / 'native-canvas'
            copy_canvas_payload(bundle / 'native-canvas', native_root, native_lock)
            env['MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'] = str(native_root)
        read_roots=[str(work),str(out.parent),str(scratch),str(Path(sys.base_prefix).resolve()),str(Path(sys.prefix).resolve())]
        package_paths=[]
        for name in('PIL',):
            spec=importlib.util.find_spec(name)
            if spec and spec.submodule_search_locations:
                read_roots.extend(spec.submodule_search_locations)
                package_paths.extend(str(Path(p).parent)for p in spec.submodule_search_locations)
        boundary={'read_roots':read_roots,'blocked_roots':[str(work/'toolchain')],'write_roots':[str(out.parent),str(scratch)],'trace':str(trace)}
        read_roots.append(str(PLUGIN))
        runner=PLUGIN/'scripts/dependency_runner.py'
        command=[sys.executable,'-X','utf8','-B',str(runner),str(PLUGIN/'scripts/qianxing.py'),'produce',str(work/record['job']),'--out',str(out)]
        env.update(MILIASTRA_WONDERLAND_BUILD_BOUNDARY=json.dumps(boundary), TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch),
                   PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=os.pathsep.join(dict.fromkeys(package_paths)))
        process=subprocess.run(command,cwd=scratch,env=env,capture_output=True,text=True,encoding='utf-8',timeout=900)
        if process.returncode:raise ValueError('Portable build failed: '+(process.stdout+process.stderr)[-18000:])
        traces=list(trace.glob('*.json'));reads=sorted({name for path in traces for name in read_json(path)})
        return {'status':'passed','python_processes':len(traces),'python_read_files':len(reads),'scope':'trusted Python producers and compiler children; external runtime dependencies fingerprinted','editor':'not_checked','host':'not_checked'}

def produce(path,out,evidence,*,job=None,job_digest=None):
    path=Path(path).resolve()
    if job is None:
        source=path.read_bytes()
        job=json.loads(source.decode('utf-8-sig'));job_digest=sha(source)
    original=ProductionInputs({str(path):job_digest})
    path,roots,files,configs,bindings,directories=collect(path,job['portable'],inputs=original)
    from portable_records import LAYOUT, derived_inputs, rebase
    derived = derived_inputs(path, files, configs, bindings, job['portable'])
    receipts = {relative: original[str(source)] for source, relative in files.items()}
    backends=backend_inventory()
    with output_directory(out)as stage:
        bundle=stage/'portable';work=bundle/'workspace';raw=bundle/'original'
        for relative,_,_ in directories.values():(work/relative).mkdir(parents=True,exist_ok=True)
        for source,relative in files.items():
            target=work/relative;target.parent.mkdir(parents=True,exist_ok=True)
            if relative in derived:
                continue
            shutil.copyfile(source,target)
            if sha_file(target) != receipts[relative]:
                raise ValueError('复制便携输入时文件内容发生了变化')
            if not relative.startswith('toolchain/'):
                saved=raw/relative;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(target,saved)
        relocations=[]
        for config,container,key,target in bindings:
            # Directories have no entry in files: derive their root ownership.
            name,root=max(((n,r)for n,r in roots.items()if target.is_relative_to(r)),key=lambda item:len(item[1].parts))
            relative=name+'/'+target.relative_to(root).as_posix()
            value=Path(os.path.relpath(work/relative,(work/files[config]).parent)).as_posix()
            before = {'absolute': True} if Path(container[key]).is_absolute() else {'original': container[key]}
            relocations.append({'configuration':files[config],'field':key,**before,'relocated':value})
            container[key]=value
        for source,(_,value)in configs.items():write_json(work/files[source],value)
        beyond_backend = PLUGIN / 'vendor/beyond'
        active = work / files[path]
        native_lock = unbundled_canvas_lock(read_json(active), beyond_backend, active.parent)
        if native_lock is not None:
            from beyond_native import NATIVE_BINARY, native_library_path
            binary = native_library_path(beyond_backend, lock=native_lock)
            native_root = binary.parents[len(Path(NATIVE_BINARY).parts) - 1]
            copy_canvas_payload(native_root, bundle / 'native-canvas', native_lock)
        write_json(bundle / 'portable.json', {
            'schema': 1, 'job': files[path], 'backends': backends,
            'original_inputs': receipts, 'derived_inputs': sorted(derived), 'relocations': relocations,
            'graph_export_epoch': int(time()),
            'files': inventory(bundle),
            'directories': sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob('*') if p.is_dir()),
        })
        snapshot=inventory(bundle)
        with tempfile.TemporaryDirectory(prefix='qianxing-portable-output-',dir=stage.parent)as directory:
            from portable_trust import closure
            result=Path(directory)/'result';execution=execute(bundle,result,closure(bundle)[1])
            inner=read_json(result/'manifest.json')
            # The outer delivery writes its own reports after collecting the final files.
            for item in result.iterdir():
                if item.name not in ('manifest.json', 'production-report.json'):
                    shutil.move(str(item), str(stage/item.name))
        if snapshot!=inventory(bundle):raise ValueError('Portable input snapshot changed during production')
        if any(directory_listing(source, graphs) != listing for source, (_, listing, graphs) in directories.items()):raise ValueError('Portable input directory changed during production')
        evidence.update(rebase(stage, inner));evidence['portable_inputs']={'status':'passed','report':'portable/portable.json'}
        if backend_inventory()!=backends:raise ValueError('Execution backend changed during portable production')
        from delivery_artifacts import roles
        def packaged(relative):
            directory = 'workspace' if relative.startswith('toolchain/') or relative in derived else 'original'
            return 'portable/' + directory + '/' + relative

        report = finish(stage, original, kind='production', specification='portable/workspace/' + files[path],
                        stages=inner['stages'], evidence=evidence, source_layout=LAYOUT,
                        portable={'schema': 1, 'root': 'portable', 'execution': execution})
        report['inputs'] = {packaged(name): report['files'][packaged(name)] for name in receipts}
        report_path = stage / 'production-report.json'
        write_json(report_path, report)
        report['files'][report_path.name] = sha_file(report_path)
        report['artifacts']=roles(report['files']);write_json(stage/'manifest.json',report)
    return report
