"""Read an explicit GIL UI subtree into the pinned simulator's GIA reader.

This intermediate envelope is internal, not an editor-importable deliverable.
Original control bytes and child order are retained; no native fields are written.
"""
import base64
import re
from authoring_io import schema,sha
from level_inventory import container,fields,vals,unique
from level_authoring import msg,integer,pack,stream,inspect_bindings,text
from miliastra.native.core import get

def interactive_subtree(data, binding, mapping, canvas):
    """Select the live default-layout entry, not the prototype or the library entry."""
    from level_authoring import ui_records
    preset = {(1600, 900): 'pc-16-9', (1280, 720): 'mobile-16-9'}.get(tuple(canvas))
    if not preset:
        raise ValueError('成品点击支持 1600×900 或 1280×720 画布')
    scripts = {row['id'] for row in binding['scripts'] if row['name'] == mapping}
    records = ui_records(data)
    layouts = {unique(rec, 501, 0): stream(unique(rec, 503, default=b'')) for rec in records
               if any((get(m, 501, 0), get(m, 502, 0)) == (5, 7) for m in vals(rec, 502))}
    targets = []
    for rec in records:
        layout = unique(rec, 504, 0)
        if layout not in layouts or unique(rec, 501, 0) not in layouts[layout]:
            continue
        for part in vals(rec, 505):
            if (get(part, 501, 0), get(part, 502, 0)) == (62, 82):
                targets.append(get(get(get(part, 503), 73), 501, 0))
    if len(layouts) != 1 or len(targets) != 1 or not targets[0]:
        raise ValueError('无法确认唯一生效的玩家界面')
    result = convert(data, {'source': 'level.gil', 'sha256': sha(data), 'root_guid': targets[0],
                            'canvas': preset}, include_mounted_templates=True)
    if (len(result['bindings']) != 1 or result['bindings'][0]['control_guid'] != targets[0]
            or result['bindings'][0]['script_guid'] not in scripts):
        raise ValueError('坐标试玩需要本人界面唯一挂载的实际脚本')
    return result

def convert(data,config,*,include_mounted_templates=False):
    schema(config,('source','sha256','root_guid','canvas','template_names'),('source','sha256','root_guid','canvas'))
    if sha(data)!=config['sha256']:raise ValueError('GIL digest mismatch')
    header,root=container(data)
    if header[3]!=2:raise ValueError('GIL required')
    if config['canvas'] not in ('pc-16-9','mobile-16-9'):raise ValueError('Unsupported canvas preset')
    if type(config['root_guid']) is not int:raise ValueError('Explicit root GUID required')
    binding=inspect_bindings(data)
    if binding['diagnostics']:raise ValueError('Invalid GIL bindings')
    records={}
    for raw in vals(fields(unique(root,9)),502):
        guid=get(raw,501,0)
        if guid in records:raise ValueError('Duplicate UI GUID')
        records[guid]=raw
    names = config.get('template_names', [])
    if (not isinstance(names, list) or any(not isinstance(n, str) or not n.strip() for n in names)
            or len(names) != len(set(names))):
        raise ValueError('template_names 需要不重复的模板名称。')
    seen=set()
    allowed={(1,12),(2,15),(4,86),(63,83),(64,84),(65,85),(67,90),(68,91),(70,93),(73,96),(74,97)}
    def visit(guid,selected,parent=None):
        if guid in seen or guid not in records:raise ValueError('Missing or cyclic UI child')
        seen.add(guid);raw=records[guid]
        if parent is not None and get(raw,504,0)!=parent:raise ValueError('UI parent/child mismatch')
        components=vals(fields(raw),505);signatures=[(get(c,501,0),get(c,502,0)) for c in components]
        if len(signatures)!=len(set(signatures)) or set(signatures)-allowed:raise ValueError('Uncalibrated UI component; leave pending')
        if sum(s in signatures for s in ((64,84),(65,85),(68,91),(70,93),(74,97)))!=1:raise ValueError('Unsupported or ambiguous UI kind')
        rect=next((c for c in components if get(c,501,0)==1),None)
        if rect is None:raise ValueError('Missing rectangle')
        overrides=vals(fields(rect),503)
        if len(overrides)!=1:raise ValueError('Ambiguous rectangle')
        states=vals(fields(get(get(overrides[0],13),12)),501)
        if sorted(get(s,501,0,0) for s in states)!=[0,1,2,3]:raise ValueError('Four explicit UI states required')
        for state in states:
            if get(get(state,502),508,default=b''):raise ValueError('Rotation calibration pending')
        # The chosen root is a local scope. Remove its external parent only in
        # the temporary envelope; preserve every other wire byte.
        scoped=b''.join(r for n,w,v,r in fields(raw) if not(parent is None and n==504))
        selected.append((guid,scoped))
        children=[]
        for n,w,v,r in fields(raw):
            if n==503:children.extend(stream(v) if w==2 else [v])
        if len(children)!=len(set(children)):raise ValueError('Duplicate UI child')
        actual={g for g,r in records.items() if get(r,504,0)==guid}
        if actual!=set(children):raise ValueError('Incomplete UI child list')
        for child in children:visit(child,selected,guid)

    def envelope(controls, roots):
        result = bytearray()
        for guid, raw in controls:
            labels = [get(get(c,12),501).decode('utf-8') for c in vals(fields(raw),505) if get(c,501,0)==2]
            if len(labels) != 1:
                raise ValueError('Unique control name required')
            is_root = guid in roots
            unit = (msg(1,integer(2,1)+integer(3,8)+integer(4,guid)) + text(3,labels[0])
                    + integer(5,70 if is_root else 15) + msg(19,msg(1,raw)))
            result.extend(msg(1 if is_root else 2,unit))
        return base64.b64encode(pack(bytes(result),(1,806,3))).decode()

    selected = []
    visit(config['root_guid'], selected)
    mounted = [b for b in binding['script_bindings'] if b['control_guid'] in seen]
    if include_mounted_templates:
        # Only the literal alias emitted by level_authoring.with_template_alias carries template IDs.
        # Resolve each ID against the target's own reciprocal registry; arbitrary Lua is never evaluated.
        from joint_simulator import script_from_gil

        issued = {t['instantiation_index']: t['name'] for t in binding['templates']
                  if t['reciprocal_reference_verified']}
        script_names = {s['id']: s['name'] for s in binding['scripts']}
        names = list(names)
        entry = r'\["(?:\\.|[^"\\])*"\]=([0-9]+)'
        for script_id in dict.fromkeys(b['script_guid'] for b in mounted):
            code, _ = script_from_gil(data, script_names[script_id], bindings=binding)
            header = re.match(r'^-- qianxing-template-alias: ([A-Za-z_]\w*)\nlocal \1 = \{([^\n]*)\}\n', code)
            if not header or not re.fullmatch(entry + '(?:,' + entry + ')*', header[2]):
                continue
            for match in re.finditer(entry, header[2]):
                ident = int(match[1])
                if ident not in issued:
                    raise ValueError(f'目标界面脚本 {script_names[script_id]} 已绑定的模板 {ident} 在此 GIL 中没有对应登记。')
                if issued[ident] not in names:
                    names.append(issued[ident])
    scene_ids = set(seen)
    prototypes, template_indices = [], {}
    for name in names:
        matches = {t['instantiation_index'] for t in binding['templates'] if t['name'] == name}
        if len(matches) != 1:
            raise ValueError(f'关卡中找不到唯一的「{name}」客户端模板，请核对目标关卡。')
        guid = matches.pop()
        visit(guid, prototypes)
        template_indices[name] = guid
    prototype_ids = seen - scene_ids
    if any(b['control_guid'] in prototype_ids for b in binding['script_bindings']):
        raise ValueError('预览所选的动态模板挂有脚本，当前只支持无脚本模板。')
    return {'envelope':envelope(selected, {config['root_guid']}),
            **({'templates_envelope': envelope(prototypes, set(template_indices.values())),
                'template_indices': template_indices} if prototypes else {}),
            'canvas':config['canvas'],'root_guid':config['root_guid'],'guids':[g for g,_ in selected],
            'bindings':mounted,'scripts':binding['scripts'],
            'scope':'explicit_subtree','excluded_controls':len(records)-len(seen)}
