"""Unified, isolated Graph Code build pipeline. Python 3.10-3.12; standard library."""
from pathlib import Path
import ast,collections,hashlib,json,os,re,shutil,sys,tempfile
from level_inventory import inspect_file,container,fields,vals,unique
from graph_validation import GraphBuildError, check_timer_calls
from capability_index import route
from ayaya_bridge import COMPILER_ENTRY, compiler_process, prepare_workspace
from node_contracts import catalog, node_definitions, node_contracts, port_evidence

PLUGIN=Path(__file__).resolve().parents[1]
SCHEMA=1

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def resolve_input(value,base):
    p=Path(value).expanduser();return (p if p.is_absolute() else base/p).resolve()
def json_new(path,value):
    with Path(path).open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2)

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

def graph_folder(meta, descriptor):
    scope = meta['graph_type']
    if descriptor.get('scope', scope) != scope:
        raise ValueError('构建配置的 scope 与源文件声明的 graph_type 不一致。')
    category = descriptor.get('category', meta.get('graph_category', '技能节点图' if scope == 'client' else ''))
    if category not in ('', '技能节点图', '布尔过滤器节点图', '整数过滤器节点图', '状态节点图'):
        raise ValueError(f'未识别节点图类别 {category!r}，请核对源文件或构建配置。')
    return Path('节点图') / scope / category

def normalize_new_graph_variables(path,expected):
    """Remove unreferenced calibration variables inherited by the upstream template writer.

    Only applies to new graphs whose declared variable set comes from their generated GIA.
    Existing baseline graphs are checked byte-for-byte separately.
    """
    def vi(n):
        out=bytearray()
        while n>=128:out.append((n&127)|128);n>>=7
        out.append(n);return bytes(out)
    def field(n,payload):return vi((n<<3)|2)+vi(len(payload))+payload
    changed=[];data=path.read_bytes();header,root=container(data);root_out=[]
    for n,w,value,raw in root:
        if n!=10 or w!=2:root_out.append(raw);continue
        section=[]
        for key,wire,payload,record in fields(value):
            if key!=1 or wire!=2:section.append(record);continue
            wrapper=fields(payload);graph_raw=unique(wrapper,1)
            if graph_raw is None:section.append(record);continue
            graph=fields(graph_raw);name=unique(graph,2,default=b'').decode('utf-8',errors='replace')
            if name not in expected:section.append(record);continue
            declared={v['name'] for v in expected[name]['variable_details'] if v['bytes']}
            nodes=vals(graph,3);kept=[];removed=[]
            for gn,gw,gv,gr in graph:
                if gn==6 and gw==2 and gv:
                    variable=unique(fields(gv),2,default=b'').decode('utf-8',errors='replace')
                    if variable not in declared:
                        if not variable or any(variable.encode('utf-8') in node for node in nodes):raise ValueError('Undeclared inherited variable may be referenced: '+variable)
                        removed.append(variable);continue
                kept.append(gr)
            if removed:
                new_graph=b''.join(kept)
                new_wrapper=b''.join(field(a,new_graph) if a==1 and b==2 else r for a,b,v,r in wrapper)
                section.append(field(key,new_wrapper));changed.append({'graph':name,'removed_unreferenced_calibration_variables':removed})
            else:section.append(record)
        root_out.append(field(n,b''.join(section)))
    if changed:
        payload=b''.join(root_out);head=bytearray(data[:20]);head[0:4]=(len(payload)+20).to_bytes(4,'big');head[16:20]=len(payload).to_bytes(4,'big')
        path.write_bytes(bytes(head)+payload+data[-4:])
    return changed

def build(spec_path,out_dir,preserve_container_order=False,structure_bindings=(),*,resolved_bindings=None,gia_only=False):
    spec_path=Path(spec_path).resolve();base=spec_path.parent
    from authoring_io import ProductionInputs, sha
    from miliastra.native.bindings import Bindings, bindings_for_gil, expand_graph, read_bindings
    spec_bytes=spec_path.read_bytes()
    if spec_path.suffix.lower() == '.py':
        job = {'schema': SCHEMA, 'graphs': [{'source': spec_path.name}]}
    else:
        job = json.loads(spec_bytes.decode('utf-8-sig'))
    if gia_only and (not isinstance(job, dict) or type(job.get('schema')) is not int
                     or job['schema'] != SCHEMA or job.get('formats', ['gia']) != ['gia']):
        raise ValueError('编译节点图接受节点图 .py 或 schema 1 构建配置，只输出 GIA（formats 为 ["gia"]）。要写进 GIL，把同一份配置交给 produce 的 graphs.spec。')
    if job.get('schema')==2:
        from miliastra.native.build import build as build_native
        return build_native(spec_path,out_dir)
    if job.get('schema')!=SCHEMA:raise ValueError('Expected build schema 1')
    allowed={'schema','graphs','formats','base_gil','project_resources','include_sections','allowed_top_level_fields','required_mounts','max_stored_nodes','bindings'}
    if set(job)-allowed:raise ValueError('Unknown job keys: '+repr(sorted(set(job)-allowed)))
    graphs=job.get('graphs');formats=job.get('formats',['gia'])
    if not isinstance(graphs,list) or not graphs:raise ValueError('Provide at least one graph source')
    if not isinstance(formats,list) or not formats or set(formats)-{'gia','gil'}:raise ValueError('formats must select gia and/or gil')
    sections=job.get('include_sections',['graphs'])
    if not isinstance(sections,list) or 'graphs' not in sections or set(sections)-{'graphs','signals','structs','templates','instances'}:raise ValueError('Invalid include_sections')
    if set(sections)-{'graphs'} and not job.get('project_resources'):raise ValueError('Additional resources require project_resources')
    allowed_fields=job.get('allowed_top_level_fields',[10])
    if not isinstance(allowed_fields,list) or any(type(n) is not int or n<1 for n in allowed_fields):raise ValueError('Invalid allowed_top_level_fields')
    if 50 in allowed_fields:raise ValueError('Node builds do not replace embedded Lua; use the Lua packaging workflow')
    required_mounts=job.get('required_mounts',[])
    if required_mounts and 'gil' not in formats:raise ValueError('Mount verification requires a GIL output')
    baseline=resolve_input(job['base_gil'],base) if job.get('base_gil') else None
    if 'gil' in formats:
        from level_inventory import calibrated_container
        if not baseline or not baseline.is_file():raise ValueError('GIL output requires an existing base_gil')
        calibrated_container(baseline.read_bytes())
    output=Path(out_dir).resolve()
    if output.exists():raise ValueError('输出目录已存在，请指定新目录，避免覆盖已有产物')
    if output.is_relative_to(PLUGIN):raise ValueError('Build output must be outside the plugin')
    inputs=ProductionInputs({str(spec_path):sha(spec_bytes)})
    if baseline:inputs[str(baseline)]=digest(baseline)
    bindings=resolved_bindings if resolved_bindings is not None else Bindings()
    if job.get('bindings'):
        path=resolve_input(job['bindings'],base)
        bindings,inputs[str(path)]=read_bindings(path,baseline.read_bytes() if baseline else None)
    sources=[];source_texts={};ids=set();names=set()
    official_references = {}
    timer_sequences = {}
    for item in graphs:
        if not isinstance(item,dict) or set(item)-{'source','scope','category'}:raise ValueError('Invalid graph descriptor')
        source=resolve_input(item['source'],base)
        if source.is_symlink() or not source.is_file():raise ValueError('Graph source must be a regular file')
        raw=spec_bytes if source==spec_path else source.read_bytes();code=raw.decode('utf-8-sig')
        meta=metadata(source,code,inputs=inputs)
        if 'timer_sequences' in meta:
            timer_sequences[meta['graph_id']] = meta['timer_sequences']
        if 'official_node_references' in meta:
            official_references[meta['graph_id']] = meta['official_node_references']
        folder=graph_folder(meta,item)
        if meta['graph_id'] in ids or meta['graph_name'] in names:raise ValueError('Graph IDs and names must be unique')
        ids.add(meta['graph_id']);names.add(meta['graph_name']);sources.append((source,folder));inputs[str(source)]=sha(raw)
        source_texts[source]=(raw,expand_graph(code,source,bindings))
    logs=[]
    with tempfile.TemporaryDirectory(prefix='g-') as td:
        work=Path(td);workspace=work/'workspace';project=prepare_workspace(workspace)
        composite_sources = {}
        if job.get('project_resources'):
            resources=resolve_input(job['project_resources'],base)
            from graph_resources import merge_resources
            receipt = merge_resources([resources],project)
            inputs.update(receipt)
            for name in receipt:
                original = Path(name)
                if original.suffix == '.py' and original.is_relative_to(resources / '复合节点库'):
                    composite_sources[original.relative_to(resources).as_posix()] = original
        stage=work/'delivery';stage.mkdir();(stage/'sources').mkdir();(stage/'models').mkdir();(stage/'gia').mkdir();(stage/'logs').mkdir()
        paths=[]
        for index,(source,folder) in enumerate(sources):
            path=project/folder/(str(index)+'_'+source.name);path.parent.mkdir(parents=True,exist_ok=True)
            original,compiled=source_texts[source]
            path.write_bytes(compiled.encode('utf-8'));paths.append(path)
            (stage/'sources'/path.name).write_bytes(original)
        source_paths={path:item[0] for path,item in zip(paths,sources)}
        def remap_source_paths(text):
            for staged,original in source_paths.items():
                text=text.replace(str(staged),str(original)).replace(staged.as_posix(),original.as_posix())
                for ascii_only in (False,True):
                    old=json.dumps(str(staged),ensure_ascii=ascii_only)[1:-1]
                    new=json.dumps(str(original),ensure_ascii=ascii_only)[1:-1]
                    text=text.replace(old,new)
            return text

        def call(label, action, *args):
            r = compiler_process(COMPILER_ENTRY, '--compiler-worker', workspace,
                                 action, *args, cwd=workspace)
            diagnostic=remap_source_paths(r.stdout+r.stderr)
            (stage/'logs'/(label+'.txt')).write_text(diagnostic,encoding='utf-8')
            logs.append({'stage':label,'exit_code':r.returncode})
            if r.returncode:
                rows=[]
                if action == 'validate' and r.stdout.strip():
                    try:rows=json.loads(remap_source_paths(r.stdout))['diagnostics']
                    except (ValueError,KeyError):pass
                if len(diagnostic)>16000:diagnostic=diagnostic[:12000]+'\n[diagnostic truncated]\n'+diagnostic[-4000:]
                raise GraphBuildError(label+' failed:\n'+diagnostic,rows or [
                    {'code':'graph_build_stage_failed','stage':label,'message':diagnostic},
                ])
        up_out=workspace/'out'
        for index,path in enumerate(paths):
            call('validate-'+str(index), 'validate', path)
            call('model-'+str(index), 'export', 'tool','export_graph_model_json_from_graph_code',
                 '--graph-code',path,'--graph-generater-root',workspace,
                 '--output-json','model_'+str(index)+'.json')
            shutil.copyfile(up_out/('model_'+str(index)+'.json'),stage/'models'/('model_'+str(index)+'.json'))
        timer_errors = [error for check in timer_sequences.values() for error in check.get('diagnostics', ())]
        if timer_errors:
            raise GraphBuildError(timer_errors[0]['message'], timer_errors)
        export_report = workspace / 'graph-export.json'
        args=['tool','export_project_graphs_to_gia','--project-root',project,'--out-dir','build_gia','--report',export_report]
        for path in paths:args+=['--graph-code',path]
        if baseline:args+=['--base-gil-for-signal-defs',baseline,'--id-ref-gil',baseline]
        call('gia-export', 'native-gia' if preserve_container_order else 'export', *args)
        composite_checks = {}
        for ident, binding in json.loads(export_report.read_bytes())['composite_sources'].items():
            relative = binding['resource']
            original = composite_sources.get(relative)
            if original is None:
                composite_checks[ident] = {'status': 'not_checked', 'reason': '没有已登记的工程复合节点源码。'}
                continue
            raw = original.read_bytes()
            inputs.bind(original, sha(raw), 'graph_composite_source')
            tree = ast.parse(raw, filename=relative)
            checks = check_node_calls(tree, Path(relative), binding['scope'], inputs)
            timer_errors = checks.get('timer_sequences', {}).get('diagnostics', [])
            if timer_errors:
                raise GraphBuildError(timer_errors[0]['message'], timer_errors)
            composite_checks[ident] = {'resource': relative, 'scope': binding['scope'],
                                      'coverage': 'graph_code_source_calls', **checks}
        exported=list((up_out/'build_gia').rglob('*.gia'))
        if not exported:raise ValueError('No GIA was generated')
        summaries=[];composite_summaries={};signal_audits=[];gia_structures=[];gia_variable_types=[]
        artifacts = []
        from miliastra.native.gia import bind_skill_notifications
        for index,gia in enumerate(exported):
            bound,changes=bind_skill_notifications(gia.read_bytes(),names)
            if changes:gia.write_bytes(bound)
            signal_versions=[]
            if preserve_container_order:
                from miliastra.native.gia import bind_generated_variable_types
                bound,changes=bind_generated_variable_types(gia.read_bytes())
                if changes:gia.write_bytes(bound);gia_variable_types.extend(changes)
                if structure_bindings:
                    from miliastra.native.gia import bind_generated_structures
                    bound,changes=bind_generated_structures(gia.read_bytes(),baseline.read_bytes(),structure_bindings)
                    if changes:gia.write_bytes(bound);gia_structures.extend(changes)
                from miliastra.native.signals import bind_generated_versions
                bound,signal_versions=bind_generated_versions(gia.read_bytes())
                if signal_versions:gia.write_bytes(bound)
            summary=inspect_file(gia);summaries.extend(summary['graphs'])
            if not summary['graphs']:raise ValueError('Generated GIA contains no readable graphs')
            if any(g['dangling_node_refs'] or not g['node_indices_unique'] for g in summary['graphs']+summary['composite_graphs']):raise ValueError('Generated GIA has invalid node references')
            if preserve_container_order:
                from miliastra.native.core import model,audit
                from miliastra.native.signals import audit_gia_signals
                signal_issues,signal_unknown,signal_declarations=audit_gia_signals(model(gia.read_bytes()))
                if signal_issues or signal_unknown:raise ValueError('Generated GIA signal audit failed: '+json.dumps({'issues':signal_issues,'unresolved':signal_unknown},ensure_ascii=False))
                if signal_declarations:
                    checked=audit(gia.read_bytes())
                    if checked['status']!='passed':raise ValueError('Generated GIA signal audit failed: '+json.dumps(checked,ensure_ascii=False))
                signal_audits.append({'file':str(index)+'_'+gia.name,'status':'passed','layer':'static','declarations':len(signal_declarations),
                                      'bound_versions':signal_versions})
            if summary['composite_graphs']:
                from miliastra.native.core import audit
                checked=audit(gia.read_bytes())
                if checked['status']!='passed':raise ValueError('Generated composite GIA audit failed: '+json.dumps(checked,ensure_ascii=False))
            for g in summary['composite_graphs']:
                if g['id']in composite_summaries and g!=composite_summaries[g['id']]:raise ValueError('Conflicting composite graph dependency')
                composite_summaries[g['id']]=g
            delivery_file = 'gia/' + str(index) + '_' + gia.name
            shutil.copyfile(gia, stage / delivery_file)
            if 'gia' in formats:
                artifact = {'path': delivery_file}
                for group in ('graphs', 'composite_graphs'):
                    artifact[group] = [
                        {key: graph[key] for key in ('id', 'name', 'stored_nodes')} for graph in summary[group]
                    ]
                artifacts.append(artifact)
        if len(summaries)!=len(sources) or {g['name'] for g in summaries}!=names:raise ValueError('GIA readback graph set differs from requested sources: '+repr({'expected':sorted(names),'actual':[g['name']for g in summaries]}))
        total=sum(g['stored_nodes'] for g in summaries)+sum(g['stored_nodes']for g in composite_summaries.values())
        if 'max_stored_nodes' in job and total>job['max_stored_nodes']:raise ValueError('Configured stored-node budget exceeded')
        gil_result=None
        if 'gil' in formats:
            selection={'selected_graph_code_files':[str(p) for p in paths]}
            selection_path=work/'selection.json'
            # Graph-only builds must not scan other graphs from project_resources.
            selection_arg=[]
            if set(sections)=={'graphs'}:
                selection_path.write_text(json.dumps(selection),encoding='utf-8');selection_arg=['--selection-json',selection_path]
            args=['project','import','--dangerous','--project-archive',project,'--graphs-strict',*selection_arg]
            for section,flag in [('templates','templates'),('instances','instances'),('structs','structs'),('signals','signals'),('ui','ui-widget-templates')]:
                if section not in sections:args+=['--skip-'+flag]
            newgil=up_out/'level.gil';args += [baseline,newgil];call('gil-writeback', 'export', *args)
            raw=newgil.read_bytes();calibrated_container(raw)
            bound,changes=bind_skill_notifications(raw,names)
            if changes:newgil.write_bytes(bound)
            normalization=normalize_new_graph_variables(newgil,{g['name']:g for g in summaries})
            if preserve_container_order and structure_bindings:
                from miliastra.native.core import bind_structures
                newgil.write_bytes(bind_structures(newgil.read_bytes(),structure_bindings))
            if preserve_container_order:
                from level_authoring import pack
                original_order=[n for n,w,v,r in container(baseline.read_bytes())[1]]
                current_header,current_rows=container(newgil.read_bytes());rank={n:i for i,n in reversed(list(enumerate(original_order)))}
                ordered=sorted(enumerate(current_rows),key=lambda item:(rank.get(item[1][0],len(rank)),item[0]))
                newgil.write_bytes(pack(b''.join(row[3]for _,row in ordered),current_header[1:4]))
            before_header,before=container(baseline.read_bytes());after_header,after=container(newgil.read_bytes())
            if before_header[1:4]!=after_header[1:4]:raise ValueError('Container metadata changed unexpectedly')
            if [r for n,_,_,r in before if n not in allowed_fields]!=[r for n,_,_,r in after if n not in allowed_fields]:raise ValueError('Protected field bytes or ordering changed: '+repr(sorted({n for n,_,_,_ in before+after if [r for a,_,_,r in before if a==n]!=[r for a,_,_,r in after if a==n]})))
            by_field=lambda fs:{n:[raw for a,_,_,raw in fs if a==n] for n,_,_,_ in fs}
            a,b=by_field(before),by_field(after)
            changed=sorted(n for n in set(a)|set(b) if a.get(n)!=b.get(n))
            if set(changed)-set(allowed_fields):raise ValueError('Unexpected top-level changes: '+repr(changed))
            inv=inspect_file(newgil)
            original_inventory=inspect_file(baseline)
            if composite_summaries or inv['composite_graphs']or original_inventory['composite_graphs']:
                from miliastra.native.core import model
                from miliastra.native.resources import composite_contracts
                actual=composite_contracts(model(newgil.read_bytes()))
                previous=composite_contracts(model(baseline.read_bytes()));expected_names=set()
                for file in exported:
                    for name,expected in composite_contracts(model(file.read_bytes())).items():
                        expected_names.add(name)
                        if actual.get(name)!=expected:raise ValueError('Composite GIL/GIA readback mismatch: '+repr({'name':name,'gil':actual.get(name),'gia':expected}))
                if set(actual)!=set(previous)|expected_names:raise ValueError('GIL composite dependency set differs from source exports')
            for old in original_inventory['composite_graphs']:
                found=[g for g in inv['composite_graphs']if g['id']==old['id']]
                if len(found)!=1 or found[0]['sha256']!=old['sha256']:raise ValueError('Existing composite graph changed unexpectedly')
            preserved_graphs=0
            canonical_before=canonical_after=None
            for old in original_inventory['graphs']:
                if old['name'] in names:raise ValueError('Existing graph replacement requires the dedicated sample-based patch workflow: '+old['name'])
                candidates=[g for g in inv['graphs'] if g['id']==old['id']]
                if len(candidates)!=1:raise ValueError('Existing graph body changed unexpectedly: '+old['name'])
                if candidates[0]['sha256']!=old['sha256']:
                    # The writer may emit an untouched graph's fields in another order; the content must match.
                    if canonical_before is None:
                        from level_inventory import graph_canonical_digests
                        canonical_before=graph_canonical_digests(baseline.read_bytes());canonical_after=graph_canonical_digests(newgil.read_bytes())
                    if canonical_before.get(old['id'])!=canonical_after.get(old['id']):raise ValueError('Existing graph body changed unexpectedly: '+old['name'])
                preserved_graphs+=1
            for name in names:
                found=[g for g in inv['graphs'] if g['name']==name]
                if len(found)!=1:raise ValueError('GIL graph name missing or ambiguous: '+name)
                expect=next(g for g in summaries if g['name']==name)
                compared=['stored_nodes','connections','variables','literal_values' if preserve_container_order else 'pin_values']
                mismatch={key:{'gil':found[0][key],'gia':expect[key]} for key in compared if found[0][key]!=expect[key]}
                if preserve_container_order and 'literal_values' in mismatch:
                    from miliastra.native.core import model,get,ref,slot
                    from miliastra.native.model import constant
                    from level_inventory import vals
                    actual_graph=next(g for g in model(newgil.read_bytes())['graphs']if g['name']==name)
                    candidates=[g for file in exported for g in model(file.read_bytes())['graphs']if g['name']==name]
                    if len(candidates)!=1:raise ValueError('Independent GIA graph missing')
                    def literals(graph):
                        output={}
                        for ident,node in graph['nodes'].items():
                            for pin in vals(fields(node),4):
                                kind,index=slot(pin);value=get(pin,3)
                                if kind==3 and value is not None and not vals(fields(pin),5):
                                    result=constant(value);output[(ident,kind,index)]=bool(result)if get(pin,4,0)==4 else result
                        return output
                    actual_literals=literals(actual_graph);expected_literals=literals(candidates[0])
                    added=set(actual_literals)-set(expected_literals);safe=True
                    for key in added:
                        node=actual_graph['nodes'][key[0]];typ=ref(get(node,2,default=b''));pin=next(p for p in vals(fields(node),4)if slot(p)==tuple(key[1:]))
                        if (typ,key[2])==(22,4):
                            # The bundled writer mirrors the explicit trigger Bool at input 3.
                            # An added input is equivalent only when both values match exactly.
                            trigger=expected_literals.get((key[0],3,3))
                            if type(trigger)is not bool or type(actual_literals[key])is not bool or actual_literals[key]!=trigger:safe=False
                        elif (typ,key[2])!=(50,2)or constant(get(pin,3,default=b''))!=0:safe=False
                    if safe and all(k in actual_literals and actual_literals[k]==v for k,v in expected_literals.items()):mismatch.pop('literal_values')
                    elif preserve_container_order:mismatch['literal_values']={'added':[{'port':list(k),'node_type':ref(get(actual_graph['nodes'][k[0]],2,default=b'')),'value':actual_literals[k]}for k in sorted(added)],'changed':[list(k)for k,v in expected_literals.items()if k not in actual_literals or actual_literals[k]!=v]}
                if mismatch:
                    mismatch['variable_details']={'gil':found[0]['variable_details'],'gia':expect['variable_details']}
                    raise ValueError('GIL/GIA semantic readback mismatch: '+json.dumps(mismatch,ensure_ascii=False))
                gil_types={tuple(p[:3]):p[3] for p in found[0]['pin_types'] if p[3] is not None}
                gia_types={tuple(p[:3]):p[3] for p in expect['pin_types'] if p[3] is not None}
                if any(gil_types[k]!=gia_types[k] for k in gil_types.keys()&gia_types.keys()):raise ValueError('Shared explicit port types differ')
                gi={k:v for k,v in gil_types.items()if k[1]==3};ga={k:v for k,v in gia_types.items()if k[1]==3}
                if (any(gi.get(k)!=v for k,v in ga.items())if preserve_container_order else gi!=ga):raise ValueError('Data input port types differ')
                if found[0]['dangling_node_refs']:raise ValueError('GIL contains unresolved node references')
            for mount in required_mounts:
                graph=next((g for g in inv['graphs'] if g['name']==mount['graph_name']),None)
                if graph is None or not any(m['entity_id']==mount['entity_id'] and m['graph_id']==graph['id'] for m in inv['mounts']):raise ValueError('Required entity mount not present: '+repr(mount))
            shutil.copyfile(newgil,stage/'level.gil')
            gil_result={'changed_top_level_fields':changed,'protected_fields_unchanged':True,'inventory':inv,'required_mounts_verified':len(required_mounts),'existing_graph_bodies_preserved':preserved_graphs,'compiler_template_normalization':normalization}
        for path,original in inputs.items():
            if digest(path)!=original:raise ValueError('Input changed while building: '+path)
        if 'gia' not in formats:shutil.rmtree(stage/'gia')
        report={'schema':SCHEMA,'inputs_sha256':inputs,'formats':formats,'graphs':summaries,'composite_graphs':list(composite_summaries.values()),'stored_nodes':total,
                'stages':logs,'gil':gil_result,'mount_contract_checked':bool(required_mounts),'gia_signal_audits':signal_audits,
                'gia_backend_adapters':['registered_signal_events','preserve_client_kernel_2000','bind_omitted_signal_versions','bind_variable_getter_types']if preserve_container_order else[],
                'gia_structure_bindings':gia_structures,
                'gia_variable_type_bindings':gia_variable_types,
                'editor_expanded_nodes':None,'editor_imported':False,'host_tested':False,
                'playable_level_verified':False,'note':'GIA node modules and GIL containers still require editor/runtime acceptance; unconfigured mounts are not fabricated.'}
        if official_references:
            report['official_node_references'] = official_references
        if timer_sequences:
            report['timer_sequences'] = timer_sequences
        if composite_checks:
            report['composite_source_checks'] = composite_checks
        if job.get('bindings'):
            report['binding_identity']='passed' if baseline else 'not_checked'
            if gil_result is not None and bindings.ids:
                json_new(stage/'bindings.json',bindings_for_gil((stage/'level.gil').read_bytes(),bindings))
        report['files_sha256']={p.relative_to(stage).as_posix():digest(p) for p in stage.rglob('*') if p.is_file()}
        for artifact in artifacts:
            artifact['sha256'] = report['files_sha256'][artifact['path']]
        report['graph_artifacts'] = artifacts
        json_new(stage/'build-report.json',report)
        output.parent.mkdir(parents=True,exist_ok=True)
        # Copy to a sibling staging directory, then publish only the complete build.
        staging=Path(tempfile.mkdtemp(prefix='.g-',dir=output.parent))
        try:
            shutil.copytree(stage,staging,dirs_exist_ok=True)
            if output.exists():raise ValueError('Output appeared while building')
            os.rename(staging,output)
        finally:
            if staging.exists():shutil.rmtree(staging)
    return {'output':str(output),'graphs':len(summaries),'stored_nodes':total,'formats':formats,
            'graph_artifacts':artifacts,'report':str(output/'build-report.json')}
