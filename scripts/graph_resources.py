"""Read and merge the code resources of a project: signals, structures and composites."""
import ast
from pathlib import Path
import json
import os

from authoring_io import DiagnosticError, ProductionInputs, resolve, sha


def resource_definition(path, *, id_name, payload_name):
    """(ID, content) of a resource file, which assigns both as plain values. (None, None) when it does not."""
    found, known = {}, {}

    class Known(ast.NodeTransformer):
        def visit_Name(self, item):
            return known.get(item.id, item)

    for item in ast.parse(Path(path).read_text(encoding='utf-8-sig'), filename=str(path)).body:
        target = item.targets[0] if isinstance(item, ast.Assign) else item.target if isinstance(item, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and item.value is not None:
            known[target.id] = value = Known().visit(item.value)
            if target.id not in (id_name, payload_name):
                continue
            try:
                found[target.id] = ast.literal_eval(value)
            except ValueError as exc:
                raise DiagnosticError('graph.resource_value', f'{Path(path).name} 的 {target.id} 要直接写出内容，不能用算出来的值。', source=str(path),
                                      line=item.lineno) from exc
    ident, payload = found.get(id_name), found.get(payload_name)
    return (str(ident), payload) if ident not in (None, '') and payload is not None else (None, None)


def merge_resources(roots, destination=None):
    """Check that resource directories agree, put them into one if asked to, and return the inputs actually read."""
    inputs = ProductionInputs()
    paths, definitions, output = {}, {}, []
    resource_types = {'信号': ('SIGNAL', 'signal_name'), '结构体定义': ('STRUCT', 'struct_name')}
    for root in map(Path, roots):
        if not root.is_dir():
            raise ValueError(f'project_resources must be a directory: {root}')
        if root.is_symlink() or getattr(root, 'is_junction', lambda: False)():
            raise ValueError(f'Linked graph resources are unsupported: {root}')
        for path in sorted(root.rglob('*')):
            relative = path.relative_to(root)
            if set(relative.parts) & {'__pycache__','.git','out','__workbench_out__'} or path.suffix in ('.pyc','.pyo'):
                continue
            if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
                raise ValueError(f'Linked graph resources are unsupported: {path}')
            if not path.is_file():
                continue
            if relative.parts[0] == '节点图' and path.suffix.lower() == '.py':
                raise ValueError('Declare all graph sources in graphs; project_resources contains supporting resources')
            # Select only files the declaration reader actually opens. A project
            # root also holds drafts, screenshots and other unrelated material.
            category = relative.parts[0]
            if (path.suffix.lower() != '.py' or '校验' in path.stem or not (
                    category == '复合节点库' or category == '管理配置'
                    and len(relative.parts) >= 3 and relative.parts[1] in resource_types)):
                continue
            raw = path.read_bytes()
            digest = sha(raw)
            inputs.bind(path, digest, 'graph_resources')
            key = relative.as_posix()
            if os.name == 'nt':key = key.casefold()
            if key in paths:
                source, expected = paths[key]
                if expected != digest:
                    raise DiagnosticError('graph.resource_path_conflict', f'Graph resource differs at {relative.as_posix()}',
                                          phase='graph_resources', source=str(path), other_source=str(source),
                                          field=relative.as_posix(), expected=expected, actual=digest)
                continue
            paths[key] = path, digest
            kind = resource_types.get(relative.parts[1]) if len(relative.parts) >= 3 and relative.parts[0] == '管理配置' else None
            if kind is not None and path.suffix.lower() == '.py' and '校验' not in path.stem:
                resource_type, name_field = kind
                ident, payload = resource_definition(path, id_name=resource_type+'_ID',
                                                     payload_name=resource_type+'_PAYLOAD')
                if ident is not None:
                    name = payload.get(name_field)
                    if isinstance(name,str):
                        name = name.strip()
                    # Storage keeps a copy of its struct in each of these
                    # directories for the graph and persistence importers.
                    roles = {'基础结构体','局内存档结构体'}
                    role = relative.parts[2] if resource_type=='STRUCT' and len(relative.parts)>=4 and relative.parts[2] in roles else None
                    struct_type = None
                    if resource_type == 'STRUCT':
                        struct_type, _ = resource_definition(path, id_name='STRUCT_TYPE',
                                                            payload_name='STRUCT_PAYLOAD')
                    definition = (ident, payload, struct_type)
                    keys = [(resource_type,'id',ident)]
                    if isinstance(name, str) and name:
                        keys.append((resource_type,'name',name))
                    already_emitted = False
                    for identity in keys:
                        if identity in definitions:
                            previous, source, emitted_roles = definitions[identity]
                            if definition != previous:
                                raise DiagnosticError('graph.resource_definition_conflict',
                                                      f'Conflicting {resource_type.lower()} {identity[1]} {identity[2]!r}',
                                                      phase='graph_resources', source=str(path), other_source=str(source),
                                                      field=identity[1], expected=previous, actual=definition)
                            already_emitted = already_emitted or role in emitted_roles
                    if already_emitted:
                        continue
                    for identity in keys:
                        definitions.setdefault(identity, (definition,path,set()))[2].add(role)
            output.append((relative, path))
    for relative, path in output if destination is not None else ():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = path.read_bytes()
        inputs.bind(path, sha(raw), 'graph_resources')
        target.write_bytes(raw)
    return inputs


def prepare_check_context(job_path, workspace, inputs):
    """Materialize declared project context without compiling any graphs."""
    def configuration(path):
        raw = path.read_bytes()
        inputs.bind(path, sha(raw), 'graph_context')
        return json.loads(raw.decode('utf-8-sig'))

    job = configuration(job_path)
    if not isinstance(job, dict) or type(job.get('schema')) is not int or job['schema'] not in (1, 2):
        raise ValueError('Graph check --job requires a production job with schema 1 or 2')
    graph = None
    graphs = {}
    roots = []
    generated = workspace / 'generated'
    if isinstance(job.get('graphs'), list):
        graph_path, graph = job_path, job
    elif 'graphs' in job:
        graph_path = resolve(job_path.parent, job['graphs']['spec'])
        graph = configuration(graph_path)
    if graph is not None:
        if graph.get('schema') not in (1,2):
            raise ValueError('Unknown graph build schema')
        for row in graph['graphs']:
            source = resolve(graph_path.parent,row['source'])
            if source in graphs:
                raise ValueError('Graph source must be unique in the build specification')
            graphs[source] = row
        if graph.get('project_resources'):
            roots.append(resolve(graph_path.parent, graph['project_resources']))
    if 'storage' in job:
        from miliastra.storage import generate

        storage = job['storage']
        spec = configuration(resolve(job_path.parent, storage['spec']))
        mode = storage.get('transport','client')
        if mode not in ('client','server'):
            raise ValueError('Storage transport must be client or server')
        (generated/'storage').mkdir(parents=True)
        previous = None
        if 'previous' in storage:
            from miliastra.storage_history import read_release
            checked = {}
            previous = read_release(resolve(job_path.parent, storage['previous']), checked)
            inputs.merge(checked, 'storage_history')
        generate(spec, generated/'storage', server_only=mode=='server', previous=previous)
        roots.append(generated/'storage/resources')
    if job.get('protocol_native'):
        from protocol_types import validate_protocol
        from protocol_codegen import generate

        generate(validate_protocol(job['protocol']), generated/'protocol')
        roots.append(generated/'protocol/resources')
    project = workspace / 'project'
    project.mkdir(parents=True, exist_ok=True)
    receipt = merge_resources(roots,project)
    inputs.merge({path:digest for path,digest in receipt.items() if not Path(path).is_relative_to(generated)},'graph_context')
    binding = resolve(graph_path.parent, graph['bindings']) if graph and graph.get('bindings') else None
    baseline = resolve(graph_path.parent, graph['base_gil']) if graph and graph.get('base_gil') else None
    return project, graphs, binding, baseline, bool(job.get('native') or job.get('level') or 'storage' in job)
