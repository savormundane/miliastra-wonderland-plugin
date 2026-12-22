"""Native port existence, independent of whether an instance happens to store a pin."""
from functools import lru_cache
import re

from miliastra.native.core import get,slot,ref,definition_id,node_records,put
from level_inventory import fields,vals
from node_table import CLIENT_TYPES,FLOWS,SIDES,fill,nodes,specialisations,type_number


SERVER_BUILTIN = (10001, 20000, 22000, 0)
EDITOR_LIST_CAPACITY = 100
# Client graph kinds share three node families. A palette name says which family stores the node.
CLIENT_CATEGORIES = (20001,20002,20007)
CLIENT_FAMILIES = {'filter':20001,'skill':20002,'creation_skill':20002,'control_skill':20002,
                   'creation_status':20007,'creation_decision':20007}
CLIENT_CONVERSIONS = {
    801:(3,7),802:(3,9),803:(1,9),804:(14,9),805:(5,3),
    806:(5,9),807:(7,3),808:(7,9),809:(11,9),810:(16,9),
}


@lru_cache(maxsize=2048)
def client_node(n):
    locator,_,_=node_records(n)
    return get(locator,1,0)==10001 and get(locator,2,0) in CLIENT_CATEGORIES


@lru_cache(maxsize=None)
def client_ports(ident,kernel):
    """The types a client node's pins store. None marks a generic pin whose own value names the type."""
    row=nodes()[ident]
    types=specialisations(ident).get(kernel)
    if types is None:
        if kernel!=row.get('kernel'):return None
        types={}
    ports={(kind,index):type_number(fill(pin[1],types),True)
           for kind,side in SIDES.items() for index,pin in enumerate(row.get(side,()))}
    ports.update({(kind,index):None for kind,side in FLOWS.items() for index in range(len(row.get(side,())))})
    ports.update({(5,index):CLIENT_TYPES.get(token) for index,token in enumerate(row.get('exec',()))})
    return ports


@lru_cache(maxsize=2048)
def client_contract(n):
    generic,concrete,_=node_records(n)
    category,ident,cid=get(generic,2,0),ref(generic),get(concrete,5,0,0)
    row=nodes().get(ident)
    if row is None or row['side']!='client' or not concrete:return None
    families={CLIENT_FAMILIES[name] for name in row['graphs']}
    if category not in CLIENT_CATEGORIES or families and category not in families:return None
    # Older fixed point projectile launches use a server-category locator for
    # the same fixed kernel. The shell and port contract remain Skill.
    kernel_category=20000 if (category,ident,cid)==(20002,200052,2000) and get(concrete,2,0)==20000 else category
    if any((get(loc,1,0),get(loc,2,0),get(loc,3,0),get(loc,4,0,0))!=(10001,scope,22000,0)
           for loc,scope in ((generic,category),(concrete,kernel_category))):
        return None
    return client_ports(ident,cid)


def client_value_type(value):
    descriptor=get(value,4,default=b'')
    return get(get(descriptor,101,default=b''),2,0) if get(descriptor,1,0)==2 else None


def client_generic_type(n,kind,index):
    """A generic pin without its own kernel names its type by its position in the node's list of choices."""
    generic,_,pins=node_records(n)
    row=nodes()[ref(generic)]
    token=row[SIDES[kind]][index][1]
    value=get(pins.get((kind,index),b''),3,default=b'')
    wrapper=get(value,110,default=b'')
    position=get(wrapper,1,0,0)
    names=re.findall(r'R<(\w)>',token)
    choices=row.get('choices',{}).get(names[0],()) if len(names)==1 else ()
    if get(value,1,0)!=10000 or not wrapper or not 0<=position<len(choices):return None
    native_type=client_value_type(get(wrapper,2,default=b''))
    return native_type if native_type==type_number(fill(token,{names[0]:choices[position]}),True) else None


def client_conversion(n,kind,index):
    if (kind,index) not in ((3,1),(4,0)):return None
    _,_,pins=node_records(n)
    selector=pins.get((3,0),b'')
    if vals(fields(selector),5):return None
    value=get(get(get(selector,3,default=b''),110,default=b''),2,default=b'')
    if get(value,1,0)!=6 or client_value_type(value)!=13:return None
    types=CLIENT_CONVERSIONS.get(get(get(value,106,default=b''),1,0))
    return types[kind==4] if types is not None else None


def declared_kernel_matches(n,definition):
    signature=get(definition,4,default=b'')
    generic,concrete,_=node_records(n)
    shell,kernel=get(signature,1),get(signature,2)
    if not shell or not kernel:return False
    # A distinct kernel must match both locators from the same declaration.
    # The declaration's own role, class and peer contract are audited separately.
    identity=lambda locator:tuple(get(locator,i,0,0) for i in (1,2,3,4,5))
    return identity(generic)==identity(shell) and identity(concrete)==identity(kernel)


def server_builtin(n, ident):
    locator, _, _ = node_records(n)
    return (ref(locator) == ident and tuple(get(locator, field, 0, 0) for field in (1, 2, 3, 4)) == SERVER_BUILTIN)


@lru_cache(maxsize=256)
def editor_list_storage(n):
    """Calibrated editor list specialization, including in-file structure types."""
    if not server_builtin(n, 169):
        return False
    _, locator, _ = node_records(n)
    return (ref(locator) in specialisations(169)
            and tuple(get(locator,i,0,0) for i in (1,2,3,4))==SERVER_BUILTIN) or struct_list_assembly(n)


@lru_cache(maxsize=128)
def struct_list_assembly(n):
    """The structure specialization has no concrete locator and uses a registered item type."""
    if not server_builtin(n,169):return False
    _,concrete,pins=node_records(n)
    if concrete:return False
    from miliastra.native.core import structure_ids
    output=get(pins.get((4,0),b''),3,default=b'')
    variant=get(output,110,default=b'')
    descriptor=get(get(variant,2,default=b''),4,default=b'')
    registered={get(get(r,100,default=b''),1,0) for r in vals(fields(n),10)}-{None}
    return (get(output,1,0)==10000 and get(variant,1,0)==10 and
            get(descriptor,1,0)==1 and get(get(descriptor,100,default=b''),1,0)==26 and
            len(registered)==1 and structure_ids(n,4,0,{})==registered)


@lru_cache(maxsize=256)
def declared_ports(definition):
    ports={};uids=set()
    for kind,group in((1,100),(2,101),(3,102),(4,103),(5,106)):
        for ordinal,p in enumerate(vals(fields(definition),group)):
            uid=get(p,8,0)
            if uid is not None:
                if uid in uids:raise ValueError('Duplicate declaration port UID '+str(uid))
                uids.add(uid)
            descriptor=get(p,3)
            # Calibration includes editor selectors (e.g. struct update target)
            # without a port descriptor. They must not alias data input zero.
            if descriptor is None and kind!=5:continue
            # Meta entries use their group ordinal when they have no shell
            # descriptor (calibrated signal-name selectors).
            index=get(descriptor,2,0,0)if descriptor is not None else ordinal
            key=(kind,index)
            if key in ports:raise ValueError('Duplicate declaration port '+str(key))
            declared_kind=get(descriptor,1,0,kind)if descriptor is not None else kind
            if declared_kind!=kind:raise ValueError('Declaration port kind disagrees with group')
            ports[key]=p
    return ports


def declaration_type(port):
    descriptor=get(port,4,default=b'')
    typ=get(descriptor,3,0)
    enum=get(get(descriptor,101,default=b''),1,0)
    if get(descriptor,1,0)==6 and get(descriptor,4,0)==14 and enum and typ==10000+enum:
        return 14
    if typ is None and (get(descriptor,1,0),get(descriptor,4,0),enum)==(6,4,1):
        return 4  # Modify Structure's per-field write switch.
    return typ


def structure_update(definition):
    return get(get(definition,107,default=b''),1,0)==1005


def instance_declared_port(n,definition,kind,index):
    ports=declared_ports(definition)
    if structure_update(definition) and kind==3:
        _,_,pins=node_records(n)
        uid=get(pins.get((kind,index),b''),7,0)
        if uid is not None:
            # The stored slot can predate new members inserted into the
            # structure. Composite pin UIDs survive that ordinal change.
            return next((p for (k,_),p in ports.items()if k==kind and get(p,8,0)==uid),None)
        if (kind,index) not in pins:
            current={get(p,8,0):i for (k,i),p in ports.items()if k==kind}
            if any(k==kind and get(p,7,0) in current and current[get(p,7,0)]!=i
                   for (k,i),p in pins.items()):
                return None  # No stored identity for an implicit moved slot.
    return ports.get((kind,index))


def reference_error(n,definitions):
    generic=ref(get(n,2,default=b''));concrete=ref(get(n,3,default=b''))
    if generic in definitions:
        if concrete is not None and concrete!=generic and not declared_kernel_matches(n,definitions[generic]):
            return 'declaration references disagree'
        return None
    if client_contract(n) is not None:return None
    row=nodes().get(generic)
    if row is None:return 'generic node definition absent'
    if generic in(300000,300001,300002,300003,300004):return None
    if row['side']=='client' and concrete is not None:return 'client node locator or kernel outside its contract'
    # A concrete ID is scoped to this generic family, not merely to any known
    # node or user definition in the file. Omission retains the generic form.
    if concrete is not None and concrete!=generic and concrete not in specialisations(generic):
        return 'concrete type outside generic family'
    return None


def resolve_dynamic(n,definitions,signals,roles):
    """Resolve generic signal selectors against this file's actual declarations."""
    generic=ref(get(n,2,default=b''));concrete=ref(get(n,3,default=b''))
    ident=definition_id(n,definitions)
    if generic not in(300000,300001,300002,300003,300004)and ident not in roles:return n,None
    if (concrete is not None and concrete not in definitions and concrete!=generic and
            not (generic in definitions and declared_kernel_matches(n,definitions[generic]))):
        return n,'dynamic concrete declaration absent'
    if generic in roles and concrete in roles and generic!=concrete:
        return n,'signal declaration references disagree'
    if generic in(300002,300003,300004):
        return (n,None)if ident in definitions else(n,'dynamic structure declaration absent')
    meta_index=1 if roles.get(ident,(None,None))[1]==7 else 0
    meta=next((p for p in vals(fields(n),4)if slot(p)==(5,meta_index)),None)
    name=None
    if meta is not None:
        value=get(meta,3)
        if value is None or vals(fields(meta),5):return n,'dynamic selector must be a constant'
        from miliastra.native.model import constant
        name=constant(value)
        if not isinstance(name,str):return n,'dynamic selector must be a string'
    if ident in definitions:
        if generic in(300000,300001)and ident not in roles:return n,'signal role not registered'
        if ident in roles:
            expected,role=roles[ident]
            if generic in(300000,300001)and role!={300000:1,300001:2}[generic]:return n,'signal role disagrees with generic node'
            if name is not None and name!=expected:return n,'signal selector disagrees with declaration'
        return n,None
    if generic not in(300000,300001):return n,'dynamic structure declaration absent'
    if name is None:return n,'signal selector absent'
    matches=[i for i,r in roles.items()if r==(name,{300000:1,300001:2}[generic])]
    if len(matches)!=1:return n,'signal selector absent or ambiguous in registry'
    declaration=definitions.get(matches[0])
    locator=get(get(declaration,4,default=b''),1)if declaration is not None else None
    if locator is None or ref(locator)not in definitions:return n,'signal role declaration absent'
    return put(n,3,locator),None


def exists(n,kind,index,definitions,*,stored=False):
    """True/False from a known contract; None means the contract is unresolved."""
    if kind not in(1,2,3,4,5,6)or index<0:return False
    definition=definitions.get(definition_id(n,definitions))
    if definition is not None:
        if instance_declared_port(n,definition,kind,index) is not None:return True
        return None if structure_update(definition) and kind==3 else False
    contract=client_contract(n)
    if contract is not None:
        if (kind,index) not in contract:return False
        if kind not in SIDES or contract[kind,index] is not None:return True
        if ref(get(n,2,default=b''))==200022:
            return True if client_conversion(n,kind,index) is not None else None
        return True if client_generic_type(n,kind,index) is not None else None
    ident=ref(get(n,2,default=b''));row=nodes().get(ident)
    if row is None:return None
    if kind in(1,2):
        if ident==3 and kind==2:
            # Multiple_Branches stores its ordered case labels at InParam 1.
            p=next((p for p in vals(fields(n),4)if slot(p)==(3,1)),None)
            if p is None:return index==0
            if vals(fields(p),5)or get(p,3)is None:return None
            from miliastra.native.model import constant
            cases=constant(get(p,3))
            if not isinstance(cases,list):return False
            return index<=len(cases)
        return index<len(row.get(FLOWS[kind],()))
    if kind in(5,6):
        # Metadata layout differs by builtin family. Do not infer its schema
        # from the data port list; dynamic declarations are checked above.
        return None
    if ident in(300000,300001,300002,300003,300004):
        # The builtin catalogue describes only the unbound skeleton.
        return None
    if ident==169 and kind==3:
        # Assembly_List's first native input is the count, followed by items.
        _,_,pins=node_records(n)
        p=pins.get((3,0))
        expanded=editor_list_storage(n)
        if p is None:return 1<=index<=EDITOR_LIST_CAPACITY if expanded else None
        if vals(fields(p),5)or get(p,3)is None:return None
        from miliastra.native.model import constant
        count=constant(get(p,3))
        if type(count)!=int or not 0<=count<=EDITOR_LIST_CAPACITY:return False
        item=pins.get((kind,index),b'')
        return index<=(EDITOR_LIST_CAPACITY if stored and expanded and not vals(fields(item),5) else count)
    return index<len(row.get(SIDES[kind],()))
