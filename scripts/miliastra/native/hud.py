"""Author editor-native HUD layouts and controls driven by nodes and level data."""
import math
import re
import struct

from authoring_io import schema
from level_authoring import (component, flt, integer, kind_meta, locator, msg, reverse_meta, self_meta, set_section,
                             stream, template_meta, text, vi)
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get, replace_message
from miliastra.native.gameplay import int_range, name_value, number
from miliastra.native.pictures import picture_group, text_payload
from miliastra.native.scene import typed_record
from miliastra.native.scene_edits import one, patch_fields, select_record
from miliastra.native.variables import read as read_variables

CONTROLS = {
    # native content type, base/override slots, base/override tags, rectangle kind
    'text': (25, 9, 10, 19, 19, 3),
    'button': (22, 7, 7, 17, 16, 1),
    'progress': (26, 10, 11, 20, 20, 4),
    'timer': (27, 11, 12, 21, 21, 5),
    'scoreboard': (28, 12, 13, 22, 22, 6),
    'image': (38, 21, 22, 31, 31, 9),
}
BAR_SHAPES = {'horizontal': 0, 'vertical': 1, 'ring': 2}
BAR_SHOWS = {'percent': 0, 'nothing': 1, 'value': 2, 'ratio': 3}
STYLE = ('shape','shows','color','back_color','back_opacity','text_color','font_size')
PLAIN_IMAGE = 100001  # a plain rectangle: with a colour and an opacity it is a panel


def roots(section, kind):
    return [r for r in vals(fields(section), 502) if any(get(b,502,0)==kind for b in vals(fields(r),502))]


def control_name(row):
    block = next((b for b in vals(fields(row),505) if (get(b,501,0),get(b,502,0))==(2,15)), b'')
    return get(get(block,12,default=b''),501,default=b'').decode('utf-8')


def control_content(name):
    return msg(505, msg(12,text(501,name))+integer(501,2)+integer(502,15))


def native_root(ident, kind, name):
    if kind == 7:
        layout = component(ident,5,7,15,b'',8,17,b'')
    else:
        layout = msg(17)+integer(501,7)+integer(502,14)
    return (integer(501,ident)+msg(502,layout)+msg(502,self_meta(ident))+control_content(name)
            +msg(505,component(ident,1,11,11,msg(11)+integer(501,1),4,13,msg(11)+integer(501,1))))


def rect_pair(values, label, limits, *, size=False):
    if not isinstance(values,list) or len(values)!=2 or any(type(v) not in (int,float) or abs(v)>limit or
          not math.isfinite(v) or (size and v<=0) for v,limit in zip(values,limits)):
        raise ValueError('Invalid ' + label)
    return b''.join(flt(axis,value) for axis,value in enumerate(values,501) if value)


def checked(colour):
    argb(colour,1,'color')
    return colour


def argb(colour, opacity, label):
    if not isinstance(colour,str) or not re.fullmatch('#[0-9a-fA-F]{6}',colour):
        raise ValueError(label+' 须是 "#rrggbb"')
    if type(opacity) not in (int,float) or not 0<=opacity<=1:
        raise ValueError(label+' 的不透明度须在 0–1 之间')
    return round(opacity*255)<<24 | int(colour[1:],16)


def bar_style(item):
    """How a bar looks. The editor takes a bar without these fields for one of the old form with default looks."""
    shape,shows=item.get('shape','horizontal'),item.get('shows','percent')
    if shape not in BAR_SHAPES or shows not in BAR_SHOWS:
        raise ValueError('进度条 shape 写 '+'、'.join(BAR_SHAPES)+'，shows 写 '+'、'.join(BAR_SHOWS))
    font=int_range(item.get('font_size',14),'HUD font size',1,200)
    head=(integer(501,BAR_SHAPES[shape]) if BAR_SHAPES[shape] else b'')+(integer(502,BAR_SHOWS[shows]) if BAR_SHOWS[shows] else b'')
    tail=(flt(509,360)+flt(510,85)+integer(511,argb(item.get('back_color','#111111'),item.get('back_opacity',.5),'back_color'))
          +integer(512,argb(item.get('color','#99d720'),1,'color'))+(integer(513,4 if shape=='ring' else 2) if shape!='horizontal' else b'')
          +integer(514,font)+integer(516,font)+integer(517,argb(item.get('text_color','#ffffff'),1,'text_color'))+integer(518,260326))
    return head,tail


# Where a control stands: corners and edges of the screen, as the client script's anchors.
ANCHORS = {'center': (.5,.5), 'top': (.5,1), 'bottom': (.5,0), 'left': (0,.5), 'right': (1,.5),
           'top-left': (0,1), 'top-right': (1,1), 'bottom-left': (0,0), 'bottom-right': (1,0)}
LOOKS = {'plain': 300001, 'primary': 300003, 'tool': 300005, 'secondary': 300010}


def custom_button(item, face_id=None):
    """自定义按钮: a button with a text and an icon of its own, or one that looks like a picture group. A press reaches the player's graph."""
    look = item.get('look','primary')
    if look not in LOOKS:
        raise ValueError('按钮 look 写 '+'、'.join(LOOKS))
    label = item.get('text','')
    if not isinstance(label,str) or not label and not {'image','face'}&set(item):
        raise ValueError('按钮要有 text、image 或 face')
    wait = item.get('cooldown_seconds',0)
    if type(wait) not in (int,float) or not 0<=wait<=3600:
        raise ValueError('按钮 cooldown_seconds 须是 0–3600 秒')
    hint = flt(502,-26)
    press = (integer(501,31)+integer(502,1)+integer(503,50888)+integer(504,2)+(flt(505,wait) if wait else b'')
             +msg(507)+msg(508,hint)+msg(509,hint)+integer(510,60)+integer(511,1))
    icon = (integer(501,1)+integer(502,int_range(item.get('image',101001),'Platform image ID'))
            +integer(503,argb(item.get('color','#ffffff'),1,'color'))+integer(504,1))
    words = (integer(501,1)+integer(502,int_range(item.get('font_size',20),'HUD font size',1,200))
             +msg(505,text(501,label) if label else b'')+integer(506,1))
    state = msg(501)+msg(502)+msg(503,flt(501,100)+flt(502,100))+msg(504,flt(501,1)+flt(502,1))+msg(505)
    states = [state]*4
    if face_id:
        # The same picture for every state, a little smaller while it is pressed.
        size = msg(503,b''.join(flt(n,v) for n,v in enumerate(item['size_px'],501)))
        states = [msg(501,locator(face_id))+msg(502)+size+msg(504,flt(501,k)+flt(502,k))+msg(505) for k in (1,1,.94,1)]
    face = ((integer(501,1) if face_id else b'')+msg(502,msg(501,icon)+msg(502,words)+integer(503,LOOKS[look]))
            +msg(503,b''.join(msg(n,v) for n,v in enumerate(states,501)))+integer(504,260326))
    return ((35,52,44,36,44,press),(37,54,45,38,45,integer(501,1)+integer(502,1)+msg(504)+msg(505)),(33,50,43,34,43,face))


def faces_of(record):
    """The picture groups a button shows in its states."""
    body = next((get(get(b,503),43,default=b'') for b in vals(fields(record),505) if get(b,502,0)==50 and get(b,503)), b'')
    states = [get(get(v,501,default=b''),4,0) for n,_,v,_ in fields(get(body,503,default=b''))]
    return {i for i in states if i}


def _control_ids(records, layout_copy):
    """Template, library copy and layout copy of a control, from the copy that stands in the layout."""
    held = {get(r,501,0): r for r in records}
    for ident,record in held.items():
        if get(record,504,0) is None:
            copies = next((stream(get(get(b,14),501,default=b'')) for b in vals(fields(record),502) if get(b,502,0)==4 and get(b,14)), [])
            if len(copies)==2 and copies[1]==layout_copy and set(copies)<=set(held):
                return [ident,*copies]
    raise ValueError('关卡里没有要改的界面控件')


def native_hud(data, op):
    schema(op, ('op','layout_id','player_template_id','group_name','group_key','group_replaces','group_hidden','controls'), ('controls',))
    _, root = container(data)
    section = unique(root,9,default=b'')
    records = vals(fields(section),502)
    registered = get(section,501,default=b'')
    if not records:
        if registered or section:
            raise ValueError('Existing HUD section has unsupported layout records')
        layout_id = 1073741825
        library_id = 1073741826
        if op.get('layout_id',layout_id)!=layout_id:
            raise ValueError('New native layouts use the default layout ID 1073741825')
        layout, library = native_root(layout_id,7,'默认布局'),native_root(library_id,14,'')
        registered = vi(layout_id)+vi(library_id)
        section = msg(501,registered)+msg(502,layout)+msg(502,library)
        records = [layout,library]
    else:
        layouts = roots(section,7)
        # Of several layouts the default one, unless the operation names another.
        wanted = op.get('layout_id',1073741825 if len(layouts)>1 else get(layouts[0],501,0) if layouts else None)
        layout = one((l for l in layouts if get(l,501,0)==wanted), 'Native HUD layout')
        library = one(roots(section,14), 'Native HUD control library')
        layout_id,library_id = get(layout,501,0),get(library,501,0)
        if not {layout_id,library_id}.issubset(stream(registered)):
            raise ValueError('HUD layout and library must be registered')
    replaced = {}
    for item in op['controls'] if isinstance(op['controls'],list) else ():
        if isinstance(item,dict) and 'replaces' in item:
            replaced[item['replaces']] = _control_ids(records,item['replaces'])
    gone = {i for ids in replaced.values() for i in ids}
    held_group = _control_ids(records,op['group_replaces']) if 'group_replaces' in op else None
    members = {get(r,501,0) for r in records if held_group and get(r,504,0) in held_group}
    faces = {i for r in records if get(r,501,0) in gone for i in faces_of(r)}
    faces -= {i for r in records if get(r,501,0) not in gone for i in faces_of(r)}
    members |= faces|{get(r,501,0) for r in records if get(r,504,0) in faces}
    registered = b''.join(vi(i) for i in stream(registered) if i not in faces)
    if replaced and 'group_name' in op:raise ValueError('改已有控件时不能同时编组')
    names = {control_name(row) for row in records if get(row,501,0) not in gone|members|set(held_group or ())}
    next_id = max(1073741826, *(get(r,501,0) for r in records))+1
    all_slots = [get(get(b,12,default=b''),501,0,0) for r in records for b in vals(fields(r),502)
                 if get(b,502,0)==6]
    slot = max(all_slots,default=0)
    generated, library_additions, layout_additions, created = [], [], [], []
    group_name = op.get('group_name')
    if 'group_key' in op and group_name is None:raise ValueError('HUD group_key requires group_name')
    group_ids = None
    group_children = {}
    if 'group_name'in op:
        group_name = name_value(group_name)
        if group_name in names:raise ValueError('HUD group name is already in use')
        names.add(group_name)
        if held_group:
            group_ids = held_group
            group_slot = _slot(next(r for r in records if get(r,501,0)==group_ids[0]))
        else:
            group_ids = [int_range(next_id+i,'HUD group ID',1073741825) for i in range(3)]
            next_id += len(group_ids)
            slot += 1
            group_slot = slot
        group_children = {i:[] for i in group_ids}
    items = op['controls']
    if not isinstance(items,list) or not items:
        raise ValueError('Provide at least one native HUD control')
    player_ids = [get(t,1,0) for t in vals(fields(unique(root,4,default=b'')),1) if get(t,2,0)==1000000]
    player = op.get('player_template_id', player_ids[0] if len(player_ids)==1 else None)
    variables = {r['name'] for r in read_variables(root)['records']
                 if (r['section'],r['entity_id'],r['type_id'])==(4,player,3) and player in player_ids}
    timers = {get(r,1,default=b'').decode('utf-8') for r in vals(fields(unique(root,12,default=b'')),1)}
    for item in items:
        family = item.get('kind')
        options = {'text': ('text','font_size','color'), 'button': ('key_index','text','image','face','color','font_size','look','cooldown_seconds'), 'progress': ('current','minimum','maximum',*STYLE),
                   'timer': ('timer',), 'scoreboard': ('variable','player_count'), 'image': ('image','color','opacity','stretch','rotation_deg')}
        if family not in options:
            raise ValueError('Native control kind must be text, button, progress, timer, scoreboard or image')
        required = {'text': ('text',), 'button': (), 'progress': ('current','minimum','maximum'),
                    'timer': ('timer',), 'scoreboard': ('variable','player_count'), 'image': ()}[family]
        schema(item, ('kind','key','replaces','name','anchor','position_px','size_px','hidden',*options[family]),
               ('kind','name','position_px','size_px',*required))
        name = name_value(item['name'])
        if name in names:
            raise ValueError('HUD control name is already in use')
        names.add(name)
        if type(item.get('hidden',False)) is not bool:
            raise ValueError('HUD hidden must be boolean')
        if item.get('anchor','center') not in ANCHORS:
            raise ValueError('HUD anchor 写 '+'、'.join(ANCHORS))
        corner = b''.join(flt(n,v) for n,v in enumerate(ANCHORS[item.get('anchor','center')],501) if v)
        reach = [4000,4000] if group_ids and family=='image' else [1600,900]      # a piece of a picture may stand partly off the screen
        position = rect_pair(item['position_px'],'HUD position',reach if 'anchor' in item else [800,450])
        size = rect_pair(item['size_px'],'HUD size',reach,size=True)
        if family == 'text':
            if not isinstance(item['text'],str):
                raise ValueError('HUD content must be text')
            font = int_range(item.get('font_size',24),'HUD font size',1,200)
            payload = integer(502,font)+integer(504,1)+msg(505,text(501,item['text']))
            if 'color' in item:payload = text_payload({**item,'font_size':font,'color':checked(item['color'])})
        elif family == 'button' and 'key_index' not in item:
            payload = None
        elif family == 'button':
            if set(item)&{'text','image','face','color','font_size','look','cooldown_seconds'}:
                raise ValueError('按钮写 key_index（平台的交互键）或 text、image（自己的按钮）')
            index = int_range(item.get('key_index',1),'Interaction key',1,8)
            payload = integer(501,index)+integer(502,1)+integer(503,2)+msg(509,integer(501,0xffffffffffffffff))
        elif family == 'progress':
            bound = [name_value(item[k]) for k in ('current','minimum','maximum')]
            if not set(bound).issubset(variables):
                raise ValueError('Progress requires declared integer variables on the selected player template')
            head,tail = bar_style(item) if set(STYLE)&set(item) else (b'',b'')
            payload = head+b''.join(msg(n,integer(501,100)+text(502,var)) for n,var in enumerate(bound,504))+tail
        elif family == 'image':
            payload = (integer(2,int_range(item.get('image',PLAIN_IMAGE),'Platform image ID'))+msg(3,integer(501,0xffffffffffffffff))
                       +integer(4,argb(item.get('color','#ffffff'),item.get('opacity',1),'color'))+(integer(5,1) if item.get('stretch') else b'')+msg(6)+msg(10))
        elif family == 'timer':
            timer = name_value(item['timer'])
            if timer not in timers:
                raise ValueError('HUD timer requires a declared global timer')
            payload = text(503,timer)
        else:
            var = name_value(item['variable'])
            if var not in variables:
                raise ValueError('Scoreboard requires an integer variable on the selected player template')
            count = int_range(item['player_count'],'Scoreboard player count',1,8)
            payload = integer(501,1)+integer(502,1)+b''.join(integer(n,1) for n in (506,507,508,509))
            # Player entries are zero-based. The secondary column is left unbound.
            for i in range(count):
                row = integer(501,i) if i else b''
                payload += msg(510,row+msg(502,row+text(502,var)))
            payload += b''.join(msg(511,integer(501,i)+msg(502,integer(501,0xffffffffffffffff)))
                                for i in range(1,9) if i>=count)
        kind, base_slot, override_slot, base_tag, override_tag, rect_kind = CONTROLS[family]
        earlier = replaced.get(item.get('replaces'))
        ids = earlier or [int_range(next_id+i,'HUD ID',1073741825) for i in range(3)]
        template, library_copy, layout_copy = ids
        if earlier:
            own_slot = _slot(next(r for r in records if get(r,501,0)==template))
        else:
            next_id += len(ids)
            slot += 1
            own_slot = slot
        parts = ((base_slot,kind,base_tag,override_slot,override_tag,payload),)
        if payload is None:
            face_id = None
            if 'face' in item:
                face_id = next_id
                made = picture_group(face_id,name,item['face'])
                next_id += len(made)
                generated += [msg(502,row) for row in made]
                registered += vi(face_id)
            rect_kind, parts = 12, custom_button(item,face_id)
        frame = (msg(501,flt(1,1)+flt(2,1)+flt(3,1))+msg(502,corner)+msg(503,corner)
                 +msg(504,position)+msg(505,size)+msg(506,corner)+(msg(508) if len(parts)>1 else msg(508,flt(3,number(item['rotation_deg'],'rotation_deg',-3600))) if item.get('rotation_deg') else b''))
        rect = b''.join(msg(501,(integer(501,i) if i else b'')+msg(502,frame)) for i in range(4))
        rect += integer(502,rect_kind)+(integer(504,1) if len(parts)>1 else b'')
        visible = msg(15)+integer(501,5)
        override_visible = visible + (integer(502,1) if item.get('hidden') else b'')
        parents = group_ids or (None,library_id,layout_id)
        for ident,parent in zip(ids,parents):
            record = integer(501,ident)+msg(502,self_meta(ident))+msg(502,kind_meta(own_slot))
            if group_ids:
                group_children[parent].append(ident)
            else:
                identity = reverse_meta(ids[1:]) if parent is None else template_meta(template)
                record += msg(502,identity)
            if parent is not None:
                record += integer(504,parent)
            record += control_content(name)
            record += msg(505,component(ident,4,23,14,visible,5,14,override_visible))
            record += msg(505,component(ident,1,12,11,msg(12)+integer(501,2),4,13,msg(12,rect)+integer(501,2)))
            for at,part_kind,tag,over_at,over_tag,body in parts:
                record += msg(505,component(ident,at,part_kind,tag,b'',over_at,over_tag,body))
            generated.append(msg(502,record))
        if not group_ids and not earlier:
            layout_additions.append(vi(layout_copy))
            library_additions.append(vi(library_copy))
            registered += vi(template)
        entry={'name':name,'kind':family,'template_id':template,'control_id':layout_copy,'library_id':library_copy}
        if 'key' in item:entry['key']=name_value(item['key'])
        created.append(entry)
    if group_ids:
        group_template,group_library,group_layout = group_ids
        for ident,parent in zip(group_ids,(None,library_id,layout_id)):
            metadata = component(ident,6,13,16,b'',6,15,b'')
            identity = reverse_meta(group_ids[1:]) if parent is None else template_meta(group_template)
            record = (integer(501,ident)+msg(502,self_meta(ident))+msg(502,kind_meta(group_slot))
                      +msg(502,identity)+msg(502,metadata)+msg(503,b''.join(vi(i) for i in group_children[ident])))
            if parent is not None:record += integer(504,parent)
            flag = msg(15)+integer(501,5)
            record += control_content(group_name)+msg(505,component(ident,4,23,14,flag,5,14,flag+(integer(502,1) if op.get('group_hidden') else b'')))
            generated.append(msg(502,record))
        if not held_group:
            layout_additions.append(vi(group_layout))
            library_additions.append(vi(group_library))
            registered += vi(group_template)
    for root_record, additions in ((layout,layout_additions),(library,library_additions)):
        children = get(root_record,503,default=b'')+b''.join(additions)
        section = replace_message(section,502,root_record,patch_fields(root_record,{503:(2,children)}))
    section = patch_fields(section,{501:(2,registered)})
    stay = gone|set(held_group or ())
    section = _in_place(b''.join(raw for n,_,v,raw in fields(section) if n!=502 or get(v,501,0) not in members),b''.join(generated)) + b''.join(row for row in generated if get(get(row,502),501,0) not in stay)
    report={'layout_id':layout_id,'library_id':library_id,'controls':created}
    if group_ids:
        report['group']={'template_id':group_template,'group_id':group_layout,'library_id':group_library}
        if 'group_key' in op:report['group']['key']=name_value(op['group_key'])
    return set_section(data,9,section), report


def native_picture(data, op):
    """A picture on the screen: one control group whose members draw it, shown and hidden as one thing."""
    schema(op, ('op','key','replaces','name','drawing','anchor','offset_px','hidden'), ('name','drawing'))
    x, y = op.get('offset_px',[0,0])
    name, drawing = name_value(op['name']), op['drawing']
    if 'mask' in drawing:
        raise ValueError('遮罩只用于按钮外观和素材组文件，画面上的图片不支持 mask')
    # The first member stands in front.
    rows = [{**row, 'kind': 'text' if 'text' in row else 'image', 'name': f'{name}·{n}', 'anchor': op.get('anchor','center'),
             'position_px': [row['position_px'][0]+x, row['position_px'][1]+y]} for n,row in reversed(list(enumerate(drawing['elements'],1)))]
    data, made = native_hud(data, {'op': 'native_hud', 'group_name': name, 'controls': rows,
                                   **({'group_replaces': op['replaces']} if 'replaces' in op else {}), **({'group_hidden': True} if op.get('hidden') else {})})
    return data, {'group_id': made['group']['group_id'], 'name': name, 'controls': len(rows), **({'key': op['key']} if 'key' in op else {})}


def _slot(record):
    return next(get(get(b,12,default=b''),501,0,0) for b in vals(fields(record),502) if get(b,502,0)==6)


def _in_place(section, made):
    """The section with each made record where the one with its ID was."""
    fresh = {get(row,501,0): row for row in vals(fields(made),502)}
    return b''.join(msg(502,fresh[get(v,501,0)]) if n==502 and get(v,501,0) in fresh else raw for n,_,v,raw in fields(section))


def _selector_ids(records, first):
    """The four records of a card selector that stands as it was made here or in the editor."""
    held = {get(r,501,0): r for r in records}
    if not {first,first+1,first+2,first+3}<=set(held) or get(held[first+1],504,0)!=first or get(held[first+3],504,0)!=first+2:
        raise ValueError('关卡里没有要改的卡牌选择器')
    return [first,first+1,first+2,first+3]


def native_card_selector(data, op):
    """卡牌选择器: the platform's own window for choosing among cards. A graph opens it for a player by its ID.

    It is a control group of two records, the group and its panel, made twice: the template a graph
    names and the copy in the control library. It stands in no layout.
    """
    schema(op, ('op','key','replaces','name','title','cards','seconds','warn_seconds','show_time','can_close','can_fold','pause_when_alone',
                'reveal_unknown'), ('name','cards'))
    _,root = container(data)
    section = unique(root,9,default=b'')
    records = vals(fields(section),502)
    library = one(roots(section,14),'Native HUD control library')
    name = name_value(op['name'])
    earlier = _selector_ids(records,op['replaces']) if 'replaces' in op else []
    if name in {control_name(row) for row in records if get(row,501,0) not in earlier}:
        raise ValueError('HUD control name is already in use')
    if not isinstance(op['cards'],list) or not 1<=len(op['cards'])<=30:
        raise ValueError('卡牌须是 1–30 张的列表')
    switches = {key: op.get(key,default) for key,default in (('show_time',True),('can_close',True),('can_fold',True),
                                                             ('pause_when_alone',True),('reveal_unknown',False))}
    if any(type(value) is not bool for value in switches.values()):
        raise ValueError('、'.join(switches)+' 须是 true 或 false')
    seconds = int_range(op.get('seconds',30),'卡牌选择时间',1,3600)
    warn = int_range(op['warn_seconds'],'warn_seconds',1,seconds) if 'warn_seconds' in op else 0
    cards = b''
    for n,card in enumerate(op['cards'],1):
        schema(card,('title','description','icon','button','unknown'),())
        unknown = card.get('unknown',False)
        if type(unknown) is not bool or unknown==('title' in card):
            raise ValueError(f'第 {n} 张卡牌写 title，或写 "unknown": true')
        label = card.get('button','')
        shown = {'description':card.get('description',''),'button':label,'title':card.get('title','')}
        if any(not isinstance(value,str) for value in shown.values()):
            raise ValueError(f'第 {n} 张卡牌的文字须是字符串')
        cards += msg(1,integer(1,n)+msg(4)+text(7,label) if unknown else
                     integer(1,n)+integer(2,1)+integer(3,int_range(card.get('icon',91001),'Platform icon ID'))
                     +msg(4,text(501,shown['description']))+text(5,shown['title'])+integer(6,1)+text(7,label))
    first = earlier[0] if earlier else int_range(max(1073741826,*(get(r,501,0) for r in records))+1,'HUD ID',1073741825)
    slot = max((get(get(b,12,default=b''),501,0,0) for r in records for b in vals(fields(r),502) if get(b,502,0)==6),default=0)+1
    if earlier:slot = _slot(next(r for r in records if get(r,501,0)==first))
    library_id = get(library,501,0)
    visible = msg(15)+integer(501,5)
    shown = lambda ident: msg(505,component(ident,4,23,14,visible,5,14,visible))
    half,full = flt(501,.5)+flt(502,.5),flt(501,1)+flt(502,1)
    frame = msg(501,flt(1,1)+flt(2,1)+flt(3,1))+msg(502)+msg(503,full)+msg(504)+msg(505)+msg(506,half)
    frames = b''.join(msg(501,(integer(501,i) if i else b'')+msg(502,frame)) for i in range(4))+integer(502,7)
    ones = lambda *numbers: b''.join(integer(n,1) for n in numbers)
    window = (integer(502,1)+text(503,op.get('title',name))+ones(505,506)+integer(507,3)+ones(508,510,511)+integer(512,3)+ones(513,514)
              +integer(515,seconds)+(ones(516) if switches['show_time'] else b'')+(integer(517,warn) if warn else b'')
              +b''.join(ones(n) for n,key in ((518,'pause_when_alone'),(519,'can_fold'),(520,'can_close')) if switches[key]))
    deck = b''.join(msg(503,integer(503,n)+integer(505,1)) for n in range(1,len(op['cards'])+1))+msg(504,cards)
    made = b''
    for group,panel,parent in ((first,first+1,None),(first+2,first+3,library_id)):
        identity = msg(502,reverse_meta([first+2])) if parent is None else msg(502,template_meta(first))
        folder = msg(502,component(group,6,13,16,b'',6,15,b''))
        head = msg(502,self_meta(group))+msg(502,kind_meta(slot))+identity
        made += msg(502,integer(501,group)+(folder+head if parent else head+folder)+msg(503,vi(panel))
                    +(integer(504,parent) if parent else b'')+control_content(name)+shown(group))
        made += msg(502,integer(501,panel)+msg(502,self_meta(panel))+msg(502,kind_meta(slot+1))+integer(504,group)
                    +control_content('管理器面板')+shown(panel)
                    +msg(505,component(panel,1,12,11,msg(12)+integer(501,2),4,13,msg(12,frames)+integer(501,2)))
                    +b''.join(msg(505,component(panel,at,kind,tag,b'',at+1,tag,body)) for at,kind,tag,body in (
                        (13,30,23,window),(14,31,24,ones(502,503,504)),(15,32,25,ones(502,503) if switches['reveal_unknown'] else b''),
                        (16,33,26,deck))))
    if earlier:
        section = _in_place(section,made)
    else:
        children = get(library,503,default=b'')+vi(first+2)
        section = replace_message(section,502,library,patch_fields(library,{503:(2,children)}))
        section = patch_fields(section,{501:(2,get(section,501,default=b'')+vi(first))})+made
    report = {'selector_id':first,'name':name,'cards':len(op['cards']),'seconds':seconds}
    if 'key' in op:report['key'] = name_value(op['key'])
    return set_section(data,9,section),report


def set_native_hud_control(data, op):
    changes = ('name','text','position_px','size_px','hidden')
    schema(op, ('op','template_id',*changes), ('template_id',))
    if not any(k in op for k in changes):raise ValueError('Provide a native HUD control change')
    _,root = container(data)
    section = unique(root,9,default=b'')
    records = vals(fields(section),502)
    def record(ident):
        return one((r for r in records if get(r,501,0)==ident),'HUD control identity')
    template = record(int_range(op['template_id'],'HUD control template ID'))
    def meta(r,kind):
        return one((b for b in vals(fields(r),502) if get(b,502,0)==kind), 'HUD metadata ' + str(kind))
    def copies(r):
        ids = stream(get(get(meta(r,4),14),501,default=b''))
        if len(ids)!=2 or len(set(ids))!=2:raise ValueError('Two native HUD copies required')
        return [record(i) for i in ids]
    def slot_of(r):
        return get(get(meta(r,6),12,default=b''),501,0)
    parent = get(template,504,0)
    if parent is None:
        members=[template,*copies(template)]
    else:
        group = record(parent)
        meta(group,13)
        children = [stream(get(g,503,default=b'')) for g in copies(group)]
        members=[template,*[one((record(i) for i in ids if slot_of(record(i))==slot_of(template)),'Grouped control counterpart')
                            for ids in children]]
    if 'name'in op:
        name=name_value(op['name'])
        if any(control_name(r)==name for r in records if r not in members):
            raise ValueError('HUD control name is already in use')
    if 'text'in op and not isinstance(op['text'],str):raise ValueError('HUD content must be text')
    if 'hidden'in op and type(op['hidden']) is not bool:raise ValueError('HUD hidden must be boolean')
    coordinates={}
    for key,axis,limits,is_size in (('position_px',504,[800,450],False),('size_px',505,[1600,900],True)):
        if key in op:
            rect_pair(op[key],key,limits,size=is_size)
            coordinates[axis]={i:(5,v or None) for i,v in enumerate(op[key],501)}
    for control in members:
        native={get(b,502,0) for b in vals(fields(control),505)}
        if len(native & {v[0] for v in CONTROLS.values()})!=1:
            raise ValueError('Select a calibrated native text, button, progress, timer or scoreboard control')
        revised=control
        def payload_edit(kind,tag,mutator):
            block=one((b for b in vals(fields(revised),505) if get(b,502,0)==kind),'HUD property '+str(kind))
            override=get(block,503)
            value=get(override or b'',tag)
            if value is None or get(override,502,0)!=kind:
                raise ValueError('Uncalibrated native HUD property '+str(kind))
            new_override=replace_message(override,tag,value,mutator(value))
            return replace_message(revised,505,block,replace_message(block,503,override,new_override))
        if coordinates:
            def place(wrapper):
                frames=get(wrapper,12)
                if frames is None:raise ValueError('Native HUD frame data is missing')
                states=vals(fields(frames),501)
                if len(states)!=4 or {get(r,501,0,0) for r in states}!={0,1,2,3}:
                    raise ValueError('Native HUD requires four known device frames')
                for state in states:
                    box=get(state,502)
                    for axis,values in coordinates.items():
                        previous=get(box,axis,default=b'')
                        box=patch_fields(box,{axis:(2,patch_fields(previous,values))})
                    frames=replace_message(frames,501,state,replace_message(state,502,get(state,502),box))
                return replace_message(wrapper,12,get(wrapper,12),frames)
            revised=payload_edit(12,13,place)
        if 'text'in op:
            revised=payload_edit(25,19,lambda v:patch_fields(v,{505:(2,patch_fields(get(v,505,default=b''),
                                                                     {501:(2,op['text'].encode('utf-8'))}))}))
        if 'hidden'in op:
            revised=payload_edit(23,14,lambda v:patch_fields(v,{502:(0,1 if op['hidden'] else None)}))
        if 'name'in op:
            name_block=one((b for b in vals(fields(revised),505) if (get(b,501,0),get(b,502,0))==(2,15)),'HUD name')
            value=get(name_block,12)
            named=patch_fields(value,{501:(2,name.encode('utf-8'))})
            revised=replace_message(revised,505,name_block,replace_message(name_block,12,value,named))
        section=replace_message(section,502,control,revised)
    return set_section(data,9,section), {'template_id':op['template_id'],'control_ids':[get(r,501,0)for r in members],
                                        'changes':{k:op[k]for k in changes if k in op}}


def add_native_global_timer(data, op):
    schema(op, ('op','name','seconds','countdown','section','entity_id'), ('name','seconds','section','entity_id'))
    _, root = container(data)
    timers = unique(root,12,default=b'')
    label = name_value(op['name'])
    if any(get(r,1,default=b'').decode('utf-8')==label for r in vals(fields(timers),1)):
        raise ValueError('Global timer name is already in use')
    sec = number(op['seconds'],'Timer seconds')
    countdown = op.get('countdown',True)
    if not 0<sec<=86400 or type(countdown) is not bool:
        raise ValueError('Global timers require 0 < seconds <= 86400 and a boolean countdown')
    section_id = op['section']
    if type(section_id) is not int or section_id not in (4,5):
        raise ValueError('Timer holder requires section 4 or 5')
    section = unique(root,section_id,default=b'')
    holder = select_record(section,1,op['entity_id'],'Timer holder')
    is_player = section_id==4 and get(holder,2,0)==1000000
    is_level = section_id==5 and get(get(holder,2,default=b''),1,0)==10003004
    if not (is_player or is_level):
        raise ValueError('Global timer holder must be a player template or the level entity')
    ordinal = max(len(vals(fields(timers),1)),*(get(r,501,0,0) for r in vals(fields(timers),1)),0)+1
    row = text(1,label)+flt(2,sec)+(integer(3,1) if countdown else b'')+integer(501,ordinal)
    field = 8 if is_player else 7
    typed = typed_record(holder,field,16,strict=True)
    if typed is None:
        revised = holder+msg(field,integer(1,16)+integer(2,1)+msg(26,text(1,label)))
    else:
        body = get(typed,26)
        if body is None or get(typed,2,0)!=1 or label.encode('utf-8') in vals(fields(body),1):
            raise ValueError('Uncalibrated or duplicated global timer binding')
        revised = replace_message(holder,field,typed,replace_message(typed,26,body,body+text(1,label)))
    data = set_section(data,section_id,replace_message(section,1,holder,revised))
    return set_section(data,12,timers+msg(1,row)), {'name':label,'seconds':sec,'countdown':countdown,'entity_id':op['entity_id']}


def player_countdown(data, player, name):
    """Require the native countdown to belong to this one player template and its copies."""
    _, root = container(data)
    templates = unique(root, 4)
    holder = select_record(templates, 1, player, 'Player template')
    if get(holder, 2, 0) != 1000000:
        raise ValueError('计时器没有绑定到玩家')
    timers = unique(root, 12)
    key = name_value(name).encode('utf-8')
    row = one((r for r in vals(fields(timers), 1) if get(r, 1) == key), '玩家倒计时')
    if get(row, 3, 0) != 1 or get(row, 2, 5) is None:
        raise ValueError(f'「{name}」不是可确认的倒计时')
    for part, field in ((4, 8), (5, 7)):
        for owner in vals(fields(unique(root, part)), 1):
            if part == 4:
                related = get(owner, 1, 0) == player
            else:
                slot = get(owner, 2, default=b'')
                related = get(slot, 1, 0) == player and not get(slot, 2, 0, 0)
            block = typed_record(owner, field, 16, strict=True)
            if not block and related and part == 5:
                continue  # inherits the template
            names = vals(fields(get(block or b'', 26, default=b'')), 1)
            if names.count(key) != int(related) or related and get(block, 2, 0) != 1:
                raise ValueError(f'「{name}」关联了其他对象，或有玩家单独改变了绑定')
    seconds = struct.unpack('<f', get(row, 2, 5))[0]
    if not 0 < seconds <= 86400:
        raise ValueError(f'「{name}」原始时长超出可核对的范围')
    return timers, row, seconds


def set_player_countdown(data, op):
    schema(op, ('op', 'player_template_id', 'name', 'seconds'), ('player_template_id', 'name', 'seconds'))
    player, name = op['player_template_id'], op['name']
    timers, row, old = player_countdown(data, player, name)
    sec = number(op['seconds'], 'Timer seconds')
    if not 0 < sec <= 86400:
        raise ValueError('倒计时应大于零且不超过一天')
    changed = patch_fields(row, {2: (5, sec)})
    result = set_section(data, 12, replace_message(timers, 1, row, changed))
    _, written, actual = player_countdown(result, player, name)
    if changed != written or struct.pack('<f', sec) != struct.pack('<f', actual):
        raise ValueError('倒计时写入前后不一致')
    return result, {'name': name, 'before': old, 'seconds': actual, 'player_template_id': player}


HUD_EDITS = {f.__name__: f for f in (native_hud, native_picture, native_card_selector, set_native_hud_control,
                                   add_native_global_timer, set_player_countdown)}
