"""Signal GIA declarations: native peer links, roles and parameter dialects.

GIA has no GIL section10/5 registry. Read its own declaration metadata instead;
never manufacture a registry or infer a role from the localized node title.
"""
from collections import Counter
from miliastra.native.core import get,ref
from miliastra.native.ports import declared_ports


def declarations(model):
    result={}
    for ident,d in model['definitions'].items():
        behavior=get(d,107,default=b'');kind=get(behavior,1,0)
        if kind not in(1001,1002,1006)and not any(get(behavior,k)for k in(101,102)):continue
        shell=get(get(d,4,default=b''),1,default=b'')
        role={(20000,1001):1,(20000,1002):2,(20002,1001):7,(20000,1006):8}.get((get(shell,2,0),kind))
        info=get(behavior,{1002:102,1006:108}.get(kind,101),default=b'')
        result[ident]={'definition':ident,'role':role,'name':get(info,1,default=b'').decode('utf-8'),
                       'peers':{k:get(info,k,default=b'')for k in(2,3,4)}}
    return result


def client_number(number):
    from node_table import CLIENT_TYPES,SERVER_TYPES
    return next((CLIENT_TYPES.get(name) for name,known in SERVER_TYPES.items() if known==number),None)


def descriptor_problem(raw,typ,client=False,*,editor_gil=False):
    """Validate calibrated scalar/list descriptors, not arbitrary type numbers.

    Mapping is specific to signal_writeback/gia_export.py, whose GUID encoding
    differs from helpers.py's GIL writer. Only the 18 public signal types are
    admitted; this does not certify their behavior in the host.
    """
    scalar={1:1,2:2,3:3,4:5,5:7,6:9,12:11 if editor_gil else 12,20:20,21:21}
    lists={7:2,8:3,9:4,10:5,11:6,13:1,15:12,22:20,23:21}
    if typ not in scalar and typ not in lists:return 'unresolved'
    # The editor numbers a client's types as its own node table does. Files this plugin exported before 7.3 use the other set.
    mapped=scalar[typ]if typ in scalar else scalar[lists[typ]]+1
    expected={mapped,client_number(typ)} if client else {typ}
    if get(raw,3,0) not in expected or get(raw,4,0)!=get(raw,3,0):return 'type mismatch'
    if typ in lists:
        if get(raw,1,0)!=10002:return 'list descriptor mismatch'
        child=get(get(raw,102,default=b''),1)
        if child is None:return 'list element absent'
        return descriptor_problem(child,lists[typ],client,editor_gil=editor_gil)
    if get(raw,102)is not None:return 'unexpected list descriptor'
    if get(raw,1,0,0)!={1:0,2:1,3:2,4:6,5:4,6:5,12:7,20:1,21:1}[typ]:return 'scalar descriptor mismatch'
    if typ==4 and get(get(raw,101,default=b''),1,0)!=1 and not client:return 'boolean descriptor mismatch'
    return None


def legacy_client_senders(model,records):
    """Older GIL registrations store the peer locators only in the client sender."""
    from miliastra.native.resources import locator_key
    definitions=model['definitions']
    registry={get(s,3,default=b'').decode('utf-8'):s for s in model['signals']}
    found={}
    for ident,item in records.items():
        if item['role']!=7 or not item['name'] or item['name'] not in registry:continue
        row=registry[item['name']]
        if get(row,7)is not None:continue
        listener,sender=(get(row,k,default=b'')for k in (2,1))
        peers=(listener,sender)
        if any(not locator or locator_key(locator)!=locator_key(item['peers'][field])
               for field,locator in zip((2,3),peers)):continue
        ids=(ident,ref(listener),ref(sender))
        if any(i not in definitions for i in ids):continue
        if any(records.get(i,{}).get('name')!=item['name'] or records[i]['role']!=role
               for i,role in zip(ids,(7,2,1))):continue
        if any(locator_key(locator)!=locator_key(get(get(definitions[i],4,default=b''),1,default=b''))
               for i,locator in zip(ids[1:],peers)):continue
        versions={get(get(definitions[i],4,default=b''),5,0,0)for i in ids}
        if len(versions)!=1:continue
        ports=[declared_ports(definitions[i])for i in ids]
        if any({k for k in ps if k[0]in(1,2)}!=flows or {k for k in ps if k[0]in(5,6)}!=meta
               for ps,flows,meta in zip(ports,({(1,0),(2,0)},{(2,0)},{(1,0),(2,0)}),
                                        ({(5,0),(5,1)},{(5,0)},{(5,0)}))):continue
        if any(descriptor_problem(get(ports[1].get((4,i),b''),4,default=b''),typ)
               for i,typ in enumerate((1,2,1))):continue
        client,listen,send=[
            {index-offset:p for (direction,index),p in ps.items()if direction==kind and index>=offset}
            for ps,kind,offset in zip(ports,(3,4,3),(0,3,0))
        ]
        if set(client)!=set(listen) or set(client)!=set(send):continue
        for index,p in send.items():
            raw=get(p,4,default=b'')
            typ=get(raw,3,0)
            if any(get(other,1)!=get(p,1) or descriptor_problem(get(other,4,default=b''),typ,is_client,editor_gil=True)
                   for other,is_client in ((p,False),(listen[index],False),(client[index],True))):
                break
        else:
            found.setdefault(item['name'],[]).append(ident)
    return {ids[0] for ids in found.values()if len(ids)==1}


def audit_gia_signals(model):
    from miliastra.native.resources import locator_key
    issues=[];unknown=[];records=declarations(model)
    if model['format']!='gia':return issues,unknown,records
    definitions=model['definitions'];groups={}
    resources={r['id']:r for r in model['resources']if r['class']==23}
    roles={}
    for item in records.values():roles.setdefault(item['name'],set()).add(item['role'])
    for ident,item in records.items():
        where={'definition':ident,'signal':item['name']};role=item['role']
        if role is None:issues.append({**where,'error':'GIA signal role unrecognized'});continue
        shell=get(get(definitions[ident],4,default=b''),1,default=b'')
        if locator_key(shell)!=(10001,20002 if role==7 else 20000,22001,0,ident):
            issues.append({**where,'error':'GIA signal declaration locator mismatch'})
        if not item['name']:issues.append({**where,'error':'GIA signal name absent'})
        groups.setdefault(item['name'],{}).setdefault(role,[]).append(ident)
        script=8 in roles.get(item['name'],())
        expected_roles={field:peer for field,peer in zip((2,3,4),{1:(2,7,8),2:(1,7,8),7:(2,1,8),8:(1,7,2)}[role])
                        if script or peer!=8}
        dependencies={tuple(x)for x in resources[ident]['references']}
        for field,expected in expected_roles.items():
            locator=item['peers'][field];target=ref(locator);peer=records.get(target)
            context={**where,'field':field,'target':target}
            if peer is None:issues.append({**context,'error':'GIA signal peer absent'});continue
            if peer['role']!=expected or peer['name']!=item['name']:
                issues.append({**context,'error':'GIA signal peer role or name mismatch'})
            shell=get(get(definitions[target],4,default=b''),1,default=b'')
            if locator_key(locator)!=locator_key(shell):issues.append({**context,'error':'GIA signal peer locator mismatch'})
            if (23,target)not in dependencies:issues.append({**context,'error':'GIA signal peer dependency absent'})
    for name,group in groups.items():
        where={'signal':name}
        if set(group)-{8}!={1,2,7}or any(len(ids)!=1 for ids in group.values()):
            issues.append({**where,'error':'GIA signal requires unique send/listen/client roles'});continue
        ids={role:items[0]for role,items in group.items()}
        ports={role:declared_ports(definitions[ident])for role,ident in ids.items()}
        versions={get(get(definitions[i],4,default=b''),5,0,0)for i in ids.values()}
        if len(versions)!=1:issues.append({**where,'error':'GIA signal role version mismatch'})
        for role,ps in ports.items():
            flows={k for k in ps if k[0]in(1,2)}
            if flows!=({(2,0)}if role==2 else{(1,0),(2,0)}):
                issues.append({**where,'definition':ids[role],'error':'GIA signal flow interface mismatch'})
            if any(k[0]==(3 if role==2 else 4)for k in ps):
                issues.append({**where,'definition':ids[role],'error':'GIA signal data direction mismatch'})
            if {k for k in ps if k[0]==5}!=({(5,0),(5,1)}if role==7 else{(5,0)}):
                issues.append({**where,'definition':ids[role],'error':'GIA signal metadata interface mismatch'})
        for index,typ in enumerate((1,2,1)):
            p=ports[2].get((4,index))
            if p is None or descriptor_problem(get(p,4,default=b''),typ):
                issues.append({**where,'port':[4,index],'error':'GIA signal fixed output mismatch'})
        # What a script receives starts with the player it goes to.
        params={role:{index-{2:3,8:1}.get(role,0):p for(kind,index),p in ps.items()
                      if kind==(4 if role==2 else 3)and index>={2:3,8:1}.get(role,0)}for role,ps in ports.items()}
        expected=set(range(len(params[1])))
        if any(set(ps)!=expected for ps in params.values()):
            issues.append({**where,'error':'GIA signal parameter slots mismatch'});continue
        names=[get(p,1,default=b'')for p in params[1].values()]
        if any(not n for n in names)or any(n>1 for n in Counter(names).values()):
            issues.append({**where,'error':'GIA signal parameter names absent or duplicate'})
        for index,p in params[1].items():
            typ=get(get(p,4,default=b''),3,0);pname=get(p,1,default=b'')
            for role in params:
                other=params[role][index];context={**where,'definition':ids[role],'parameter':index}
                if get(other,1,default=b'')!=pname:issues.append({**context,'error':'GIA signal parameter name mismatch'})
                problem=descriptor_problem(get(other,4,default=b''),typ,role==7)
                if problem=='unresolved':unknown.append({**context,'type':typ,'error':'GIA signal parameter dialect uncalibrated'})
                elif problem:issues.append({**context,'error':'GIA signal parameter '+problem})
    return issues,unknown,records
