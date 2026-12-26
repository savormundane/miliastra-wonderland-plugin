"""Generate Qianxing structures from typed inputs; never clone a complete game."""
from functools import lru_cache
from pathlib import Path
import argparse,hashlib,json,math,re,struct
from level_inventory import GIL_HEADER,calibrated_container,fields,vals,unique,container
import platform_schema as platform

SCHEMA='miliastra-level-spec/v1'
SCHEMAS=(SCHEMA,'qianxing-level-spec/v1')  # the earlier name still reads
KINDS={'container':4,'text':5,'image':6,'area':7}
CLIENT_KIND_COMPONENTS={(68,91):'container',(64,84):'text',(74,97):'image',(65,85):'area',(70,93):'button'}
def vi(v):
 if type(v)!=int or not 0<=v<2**64:raise ValueError('整数超出uint64范围')
 out=bytearray()
 while v>=128:out.append((v&127)|128);v>>=7
 out.append(v);return bytes(out)
def integer(n,v):return vi(n*8)+vi(v)
def msg(n,v=b''):return vi(n*8+2)+vi(len(v))+v
def text(n,v):return msg(n,v.encode('utf-8'))
def flt(n,v):return vi(n*8+5)+struct.pack('<f',v)
def encode(rows):
 return b''.join(integer(n,v) if w==0 else msg(n,encode(v) if isinstance(v,list) else v) if w==2 else vi(n*8+w)+v for n,w,v in rows)
def pack(payload,header=GIL_HEADER):
 return struct.pack('>5I',len(payload)+20,*header,len(payload))+payload+b'\0\0\x06\x79'
def repack(data,root):return pack(b''.join(r[3] for r in root),container(data)[0][1:4])
def set_section(data,n,value):
 header,root=calibrated_container(data);matches=[f for f in root if f[:2]==(n,2)]
 if len(matches)>1:raise ValueError('重复的顶层字段：'+str(n))
 payload=b''.join(msg(n,value) if f[:2]==(n,2) else f[3] for f in root)
 if not matches:payload+=msg(n,value)
 return pack(payload,header[1:4])
def stream(b):
 # Packed protobuf varints have no tags. A synthetic wire-0 field supplies framing.
 result=[];pos=0
 while pos<len(b):
  v=0
  for shift in range(0,70,7):
   if pos>=len(b):raise ValueError('截断的ID列表')
   c=b[pos];pos+=1
   if shift==63 and c>1:raise ValueError('ID超出uint64')
   v|=(c&127)<<shift
   if c<128:result.append(v);break
  else:raise ValueError('无效ID列表')
 return result

def locator(g):return integer(2,1)+integer(3,8)+integer(4,g)
def self_meta(g):return msg(11,integer(501,g))+integer(501,1)+integer(502,5)
def kind_meta(k):return msg(12,integer(501,k))+integer(501,2)+integer(502,6)
def template_meta(g):return msg(13,integer(501,g))+integer(501,3)+integer(502,3)
def reverse_meta(gs):return msg(14,msg(501,b''.join(vi(g) for g in gs)))+integer(501,4)+integer(502,4)
def component(g,prop,typeid,base_tag,base_value,value_prop,value_tag,value):
 return msg(base_tag,base_value)+integer(501,prop)+integer(502,typeid)+msg(503,msg(value_tag,value)+integer(501,value_prop)+integer(502,typeid)+integer(503,1)+msg(504,locator(g)))
def rect(g,width,height,stretch=False,*,preset=25):
 def xy(x,y):return flt(501,x)+flt(502,y)
 value=msg(501,flt(1,1)+flt(2,1)+flt(3,1))+msg(502,xy(0 if stretch else .5,0 if stretch else .5))+msg(503,xy(1 if stretch else .5,1 if stretch else .5))+msg(504)+msg(505,xy(width,height))+msg(506,xy(.5,.5))+msg(508)
 states=b''.join(msg(501,(integer(501,s) if s else b'')+msg(502,value)) for s in range(4))
 data=states+integer(502,preset)+integer(504,1)
 return component(g,1,12,11,msg(12)+integer(501,2),4,13,msg(12,data)+integer(501,2))
def script_component(g,ids):
 value=integer(501,1)+msg(502,b''.join(msg(1,integer(1,i)) for i in ids)) if ids else b''
 return component(g,63,83,73,b'',65,74,value)
def control(g,name,kind='container',width=100,height=100,scripts=(),stretch=False,image=None):
 if kind not in KINDS and kind!='button':raise ValueError('不支持的控件类型：'+str(kind))
 out=integer(501,g)+msg(502,self_meta(g))+msg(505,msg(12,text(501,name))+integer(501,2)+integer(502,15))
 out+=msg(505,component(g,4,86,14,msg(17)+integer(501,7),5,14,msg(17)+integer(501,7)))+msg(505,rect(g,width,height,stretch,preset=28 if kind=='button' else 25))+msg(505,script_component(g,scripts))
 if kind=='text':out+=msg(505,component(g,64,84,74,b'',66,75,integer(501,20)+integer(503,12)+integer(504,0xffffffff)+integer(505,0xffffff)+integer(507,858993459)+msg(510)+integer(512,20)+integer(513,20)))
 if kind=='image':
  out+=msg(505,component(g,73,96,83,b'',75,84,integer(502,0xffffffff)+(integer(503,image) if image else b'')))
  out+=msg(505,component(g,74,97,84,b'',76,85,integer(502,1)+integer(504,1)+integer(505,1)+integer(507,2)+integer(508,100)+integer(510,1)+msg(511,flt(501,8)+flt(502,8))+flt(512,85)+flt(513,85)+integer(515,1)))
 if kind=='area':out+=msg(505,component(g,65,85,75,b'',67,76,integer(501,1)))
 if kind=='button':out+=msg(505,component(g,70,93,80,b'',72,81,integer(505,1)+integer(507,1)))
 if kind=='container':out+=msg(505,component(g,68,91,78,b'',70,79,(integer(503,1)+integer(504,1)) if stretch else b''))
 out+=msg(505,component(g,67,90,77,b'',69,78,b''))
 return out

# 编辑器关卡的五个层级根：(对象类型, 根类型) -> (名称, 元数据标签)。
HIERARCHY_ROOTS={(7,14):('HierarchyRoot',17),(8,60):('HierarchyRoot',18),(9,80):('ExclusiveEleGroupHierarchyRoot',19),(10,87):('ClientUIRootHierarchyRoot',20),(11,88):('ClientUIPrototypeHierarchyRoot',21)}
def hierarchy_root(g,key,children=()):
 name,tag=HIERARCHY_ROOTS[key]
 out=integer(501,g)+msg(502,msg(tag)+integer(501,key[0])+integer(502,key[1]))+msg(502,self_meta(g))
 if children:out+=msg(503,b''.join(vi(c) for c in children))
 return out+msg(505,msg(12,text(501,name))+integer(501,2)+integer(502,15))+msg(505,component(g,1,11,11,msg(11)+integer(501,1),4,13,msg(11)+integer(501,1)))

HIDDEN_HUD=('小地图','技能区','队伍信息','角色生命值条','摇杆')

def widget_name(record):
 for n,w,v,raw in fields(record):
  if n!=505:continue
  for a,b,c,r in fields(v):
   if a==12 and b==2 and c:
    name=unique(fields(c),501)
    if isinstance(name,bytes):return name.decode('utf-8','replace')
 return ''

def hidden_widget(record):
 """全屏界面用：把小地图、技能区、队伍信息、生命值条、摇杆设为隐藏，写法同编辑器（显示状态字段 502=1）。"""
 if widget_name(record) not in HIDDEN_HUD:return record
 out=[]
 for n,w,v,raw in fields(record):
  cf=fields(v) if n==505 else None
  value=unique(cf,503) if cf is not None and unique(cf,501,0)==4 else None
  try:vf=fields(value) if value else None
  except Exception:vf=None
  state=unique(vf,14) if vf else None
  if state is None:out.append(raw);continue
  state=b''.join(r for a,b,c,r in fields(state) if a!=502)+integer(502,1)
  value=b''.join(msg(14,state) if a==14 else r for a,b,c,r in vf)
  out.append(msg(505,b''.join(msg(503,value) if a==503 else r for a,b,c,r in cf)))
 return b''.join(out)

def check_root_registry(section):
 """编辑器从根控件清单找界面起点：清单必须正好是所有没有父级的控件。"""
 fs=fields(section);records=[fields(r) for r in vals(fs,502)]
 parentless=[unique(r,501,0) for r in records if unique(r,504,0) is None]
 listed=stream(unique(fs,501,default=b''))
 if len(listed)!=len(set(listed)) or set(listed)!=set(parentless):
  missing=sorted(set(parentless)-set(listed));extra=sorted(set(listed)-set(parentless))
  raise ValueError(f'界面段根控件清单和没有父级的控件不一致：漏登记 {missing}，多登记 {extra}')

def client_control_kind(fs):
 signatures={(unique(row,501,0),unique(row,502,0)) for part in vals(fs,505) if (row:=fields(part))}
 kinds=signatures & CLIENT_KIND_COMPONENTS.keys()
 if (4,86) in signatures and len(kinds)==1:
  return CLIENT_KIND_COMPONENTS[next(iter(kinds))]

def ui_records(data):
 _,root=container(data);section=unique(root,9,default=b'')
 return [fields(x) for x in vals(fields(section),502)]
def script_records(data):
 _,root=container(data);out=[]
 for sec in vals(root,50):
  for e in vals(fields(sec),1):
   ef=fields(e);name=unique(ef,3,default=b'').decode('utf-8',errors='replace')
   out.append({'id':unique(ef,1,0),'name':name,'display_name':unique(ef,2,default=b'').decode('utf-8',errors='replace'),'bytes':len(unique(ef,5,default=b'')),'sha256':hashlib.sha256(unique(ef,5,default=b'')).hexdigest()})
 return out


SAFE_SCRIPT_NAME=re.compile(r'^[^\\/:*?"<>|\x00-\x1f]{1,120}$')
def export_scripts(path,out):
 """Write every embedded Lua body (field 50) to a new directory, named by its mapping."""
 from authoring_io import output_directory,sha_file
 src=Path(path).resolve();data=src.read_bytes();_,root=container(data);rows=[];used={'scripts.json'}
 with output_directory(out) as stage:
  for sec in vals(root,50):
   for e in vals(fields(sec),1):
    ef=fields(e);name=unique(ef,3,default=b'').decode('utf-8',errors='replace');body=unique(ef,5,default=b'');sid=unique(ef,1,0)
    file=name if SAFE_SCRIPT_NAME.match(name) and name.strip('. ')==name and name not in('.','..') else 'script-%d.lua'%sid
    if file.lower() in used:file='script-%d-%s'%(sid,file)
    used.add(file.lower());(stage/file).write_bytes(body)
    rows.append({'id':sid,'name':name,'display_name':unique(ef,2,default=b'').decode('utf-8',errors='replace'),'file':file,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()})
  (stage/'scripts.json').write_text(json.dumps({'schema':'miliastra-level-scripts/v1','input':str(src),'input_sha256':sha_file(src),'scripts':rows},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 if sha_file(src)!=hashlib.sha256(data).hexdigest():raise ValueError('输入在导出期间被改动：'+str(src))
 return {'output':str(Path(out).resolve()),'count':len(rows),'scripts':rows}

def _layer(data,base):
 """One protobuf layer with absolute content offsets: (number, wire, value, body, content_offset)."""
 out=[];at=0
 while at<len(data):
  tag,at=_varint(data,at);number,wire=tag>>3,tag&7;start=at
  if wire==0:
   value,at=_varint(data,at);out.append((number,wire,value,None,base+start))
  elif wire==1:out.append((number,wire,None,data[at:at+8],base+start));at+=8
  elif wire==2:
   length,at=_varint(data,at);out.append((number,wire,None,data[at:at+length],base+at));at+=length
  elif wire==5:out.append((number,wire,None,data[at:at+4],base+start));at+=4
  else:raise ValueError('Unsupported wire type %d at %d'%(wire,base+at))
 return out

def _varint(data,at):
 value=shift=0
 while True:
  byte=data[at];at+=1;value|=(byte&0x7f)<<shift
  if byte<0x80:return value,at
  shift+=7

def graph_layout(path):
 """Node graph ids, names and node canvas coordinates: field 10/1/1 graphs, nodes in field 3."""
 data=Path(path).read_bytes();container(data)
 graphs=[]
 for library in (f for f in _layer(data[20:20+struct.unpack('>I',data[16:20])[0]],20) if f[:2]==(10,2)):
  for group in (f for f in _layer(library[3],library[4]) if f[:2]==(1,2)):
   for graph in (f for f in _layer(group[3],group[4]) if f[:2]==(1,2)):
    rows=_layer(graph[3],graph[4]);name='';gid=None;nodes=[]
    for number,wire,value,body,offset in rows:
     if (number,wire)==(2,2):name=body.decode('utf-8','replace')
     if (number,wire)==(1,2):
      gid=([v for n,w,v,_,_ in _layer(body,offset) if (n,w)==(5,0)] or [gid])[-1]
    for number,wire,value,body,offset in rows:
     if (number,wire)!=(3,2):continue
     index=x=y=node=None
     for n,w,v,raw,at in _layer(body,offset):
      if (n,w)==(1,0):index=v
      if (n,w)==(2,2):node=([z for k,kw,z,_,_ in _layer(raw,at) if (k,kw)==(5,0)] or [node])[-1]
      if (n,w)==(5,5):x=struct.unpack('<f',raw)[0]
      if (n,w)==(6,5):y=struct.unpack('<f',raw)[0]
     nodes.append({'nodeIndex':index,'nodeId':node,'x':x,'y':y})
    graphs.append({'id':gid,'name':name,'offset':graph[4],'node_count':len(nodes),'nodes':nodes})
 return {'schema':'miliastra-graph-layout/v1','input':str(Path(path).resolve()),'graph_count':len(graphs),'graphs':graphs}

def replace_lua(data: bytes, mapping: str, code: bytes) -> bytes:
    """Replace one script body while preserving all other container fields."""
    if not isinstance(code, bytes) or not code:
        raise ValueError('Empty Lua source')
    header, root = calibrated_container(data)

    def one(fs, n):
        matches = [f for f in fs if f[0] == n and f[1] == 2]
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous field ' + str(n))
        return matches[0]

    def replace(fs, target, payload):
        return b''.join(msg(f[0], payload) if f is target else f[3] for f in fs)

    group = one(root, 50)
    entries = fields(group[2])
    matches = []
    for entry in entries:
        if entry[0:2] == (1, 2) and mapping.encode('utf-8') in vals(fields(entry[2]), 3):
            matches.append(entry)
    if len(matches) != 1:
        found = [
            name.decode('utf-8', errors='replace')
            for entry in entries
            if entry[:2] == (1, 2)
            for name in vals(fields(entry[2]), 3)
        ]
        raise ValueError(
            '脚本映射缺失或不唯一；需要完整文件名（精确相等，含.lua）。请求='
            + repr(mapping)
            + '，现有映射='
            + repr(found)
        )
    entry = matches[0]
    ef = fields(entry[2])
    one(ef, 3)
    body = one(ef, 5)
    payload = replace(root, group, replace(entries, entry, replace(ef, body, code)))
    result = pack(payload, header[1:4])
    _, after = container(result)
    if [f[3] for f in root if f is not group] != [f[3] for f in after if f[0:2] != (50, 2)]:
        raise ValueError('Protected fields changed')
    ae = fields(one(after, 50)[2])
    newentry = ae[entries.index(entry)]
    if unique(fields(newentry[2]), 5) != code:
        raise ValueError('Lua readback mismatch')
    return result


def inspect_bindings(data):
 records=ui_records(data);known={unique(fs,501,0):fs for fs in records};scripts=script_records(data);script_ids={s['id'] for s in scripts};templates=[];bindings=[];diagnostics=[];names={}
 if len(known)!=len(records):diagnostics.append('控件GUID重复')
 for item in scripts:
  if type(item['id'])!=int or not item['name']:diagnostics.append('脚本映射缺少GUID或名称')
 if len(script_ids)!=len(scripts):diagnostics.append('脚本GUID重复')
 if len({item['name'] for item in scripts})!=len(scripts):diagnostics.append('脚本映射名称重复')
 for gid,fs in known.items():
  names[gid]=''
  for c in vals(fs,505):
   cf=fields(c)
   if unique(cf,501,0)==2:names[gid]=unique(fields(unique(cf,12,default=b'')),501,default=b'').decode('utf-8',errors='replace')
 for gid,fs in known.items():
  for m in vals(fs,502):
   mf=fields(m)
   # Only kind-marked prototype/library entries use meta13 as a template pointer.
   if unique(mf,501,0)!=3 or unique(mf,502,0)!=3:continue
   t=unique(fields(unique(mf,13,default=b'')),501,0)
   target=known.get(t);valid=False
   if target:
    for rm in vals(target,502):
     rf=fields(rm)
     if unique(rf,501,0)==4 and unique(rf,502,0)==4:
      valid=gid in stream(unique(fields(unique(rf,14,default=b'')),501,default=b''))
   kind=None
   for marker in vals(fs,502):
    meta=fields(marker)
    if unique(meta,501,0)==2 and unique(meta,502,0)==6:kind=unique(fields(unique(meta,12,default=b'')),501,0)
   kind=client_control_kind(fs) or next((name for name,value in KINDS.items() if value==kind),'client-root' if kind==8 else None)
   templates.append({'kind':kind,'entry_guid':gid,'name':names[gid],'template_guid':t,'instantiation_index':t,'reciprocal_reference_verified':valid})
   if not valid:diagnostics.append('模板指向不存在或反向关联不匹配：'+str(gid))
  for c in vals(fs,505):
   cf=fields(c)
   if unique(cf,501,0)!=63 or unique(cf,502,0)!=83:continue
   for override in vals(cf,503):
    sf=fields(override)
    if unique(sf,501,0)!=65:continue
    script=fields(unique(sf,74,default=b''));group=fields(unique(script,502,default=b''))
    for ref in vals(group,1):
     sid=unique(fields(ref),1,0);bindings.append({'control_guid':gid,'control_name':names[gid],'script_guid':sid,'mapping_found':sid in script_ids})
     if sid not in script_ids:diagnostics.append('控件引用不存在的脚本映射：'+str(sid))
 return {'schema':'miliastra-client-bindings/v1','scripts':scripts,'controls':[{'guid':g,'name':names[g],'parent':unique(fs,504,0)} for g,fs in known.items()],'templates':templates,'script_bindings':bindings,'diagnostics':diagnostics,'editor_import_tested':False,'host_tested':False}

def register_script(data,name,code,display_name=None,script_id=None):
 if not isinstance(name,str) or not name.endswith('.lua') or not name.strip():raise ValueError('脚本映射名须为完整文件名，例如 main.lua')
 if not isinstance(code,bytes) or not code:raise ValueError('Lua源码不能为空')
 code.decode('utf-8-sig');existing=script_records(data)
 if any(s['name']==name for s in existing):raise ValueError('脚本映射已存在，更新请用replace-lua精确匹配：'+name)
 reserved={s['id'] for s in existing};sid=script_id if script_id is not None else max({0x40000000}|{x for x in reserved if type(x)==int})+1
 if type(sid)!=int or not 0x40000001<=sid<=0x7fffffff or sid in reserved:raise ValueError('脚本GUID越界或冲突')
 _,root=container(data);old=unique(root,50,default=b'');entries=fields(old)
 entry=integer(1,sid)+text(2,display_name or name[:-4])+text(3,name)+msg(5,code)
 # field2 is the observed script-folder marker, not a sequence counter.
 if len([f for f in entries if f[:2]==(2,0)])>1:raise ValueError('脚本文件夹标记重复，拒绝重写')
 payload=b''.join(raw for n,w,v,raw in entries)+msg(1,entry)
 if not any(f[:2]==(2,0) for f in entries):payload+=integer(2,1)
 return set_section(data,50,payload),sid

def bind_script(data,control_guid,script_id):
 scripts={s['id'] for s in script_records(data)}
 if script_id not in scripts:raise ValueError('脚本GUID不存在，请先注册映射')
 _,root=container(data);section=unique(root,9,default=b'');records=fields(section);found=0;output=[]
 for n,w,v,raw in records:
  if (n,w)!=(502,2) or unique(fields(v),501,0)!=control_guid:output.append(raw);continue
  found+=1;fs=fields(v);cs=[c for c in vals(fs,505) if unique(fields(c),501,0)==63]
  if len(cs)>1:raise ValueError('脚本组件重复，拒绝改写')
  # Preserve all other components and every existing script binding.
  ids=[b['script_guid'] for b in inspect_bindings(data)['script_bindings'] if b['control_guid']==control_guid]
  if script_id not in ids:ids.append(script_id)
  def put(blob,key,value):
   parsed=fields(blob);hits=[f for f in parsed if f[:2]==(key,2)]
   if len(hits)>1:raise ValueError('脚本组件嵌套字段重复')
   result=b''.join(msg(key,value) if f[:2]==(key,2) else f[3] for f in parsed)
   return result if hits else result+msg(key,value)
  replacement=script_component(control_guid,ids)
  if cs:
   cf=fields(cs[0]);overrides=[f for f in cf if f[:2]==(503,2) and unique(fields(f[2]),501,0)==65]
   if len(overrides)!=1:raise ValueError('未识别的脚本属性布局，拒绝覆盖')
   target=overrides[0];script_value=unique(fields(target[2]),74,default=b'')
   group=unique(fields(script_value),502,default=b'')
   present=[unique(fields(v),1,0) for v in vals(fields(group),1)]
   if script_id not in present:group+=msg(1,integer(1,script_id))
   changed=put(target[2],74,put(script_value,502,group))
   replacement=b''.join(msg(503,changed) if f is target else f[3] for f in cf)
  component_bytes=msg(505,replacement)
  out=b''.join(component_bytes if a==505 and unique(fields(b),501,0)==63 else r for a,c,b,r in fs)
  if not cs:out+=component_bytes
  output.append(msg(502,out))
 if found!=1:raise ValueError('挂载控件GUID缺失或不唯一：'+str(control_guid))
 result=set_section(data,9,b''.join(output));report=inspect_bindings(result)
 if report['diagnostics']:raise ValueError('挂载回读失败：'+repr(report['diagnostics']))
 return result

@lru_cache(maxsize=4)
def _initial_level_fields(width, height):
    # Each map size shares the same immutable payload between GIL creations.
    sections = {n: encode(getattr(platform, name)) for n, name in platform.PLATFORM_SECTIONS.items()}
    origin = msg(1, flt(1, -547.5) + flt(2, -2.5) + flt(3, -547.5)) + msg(2)
    enabled = integer(2, 1)
    cells = b''.join(
        msg(4, integer(1, ((100 + x) << 16) | (100 + z)) + enabled)
        for x in range(width) for z in range(height)
    )
    map_record = integer(1, 0x40000001) + msg(2, text(1, 'Map')) + msg(3, origin) + cells
    sections[7] = msg(1, map_record)
    sections[43] = platform.VERSION_TEXT
    head = platform.EDITOR_HEADER
    before = (
        3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23,
        25, 27, 29, 30, 31, 32, 33, 35, 36, 37, 38,
    )
    after = (43, 44, 45, 46, 48, 49, 50)
    # 字段顺序照编辑器存档；字段 41 照官方教学关卡写 5，它不是经典/超限模式的标记。
    return (b''.join(msg(n, sections.get(n, b'')) for n in before) + integer(40, head[40]) + integer(41, 5)
            + b''.join(msg(n, sections.get(n, b'')) for n in after), integer(52, head[52]) + integer(53, head[53]))


def check_editor_version(data):
    """字段 43 的版本号文本必须和字段 29 的编辑器版本一致，否则游戏会把关卡当成旧存档。"""
    _, root = container(data)
    build = fields(unique(root, 29, default=b''))
    label = unique(build, 1, default=b'').decode('utf-8', 'replace')
    version = unique(root, 43, default=b'').decode('utf-8', 'replace')
    if not version or not label.endswith(version):
        raise ValueError(f'关卡版本号不一致：字段 29 为 {label or "空"}，字段 43 为 {version or "空"}')


def initial_level(identifier, map_size=(20, 20)):
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError('存档标识不能为空')
    if not isinstance(map_size, (list, tuple)) or len(map_size) != 2:
        raise ValueError('map_size需要宽高两个整数')
    if any(type(value) != int or not 1 <= value <= 20 for value in map_size):
        raise ValueError('当前已校准地图范围为1..20格')
    body, tail = _initial_level_fields(*map_size)
    return pack(integer(1, platform.EDITOR_HEADER[1]) + text(2, identifier) + body + tail)

LUA_KEYWORDS=set('and break do else elseif end false for function goto if in local nil not or repeat return then true until while'.split())
def with_template_alias(code,alias,indices):
 if not isinstance(alias,str) or not re.fullmatch(r'[A-Za-z_]\w*',alias) or alias in LUA_KEYWORDS:raise ValueError('templates_as需要有效Lua变量名，不能是关键字')
 from miliastra.assets.pipeline import lua
 code=code.decode('utf-8-sig').encode('utf-8')
 prefix=('-- qianxing-template-alias: '+alias+'\nlocal '+alias+' = '+lua(indices)+'\n').encode('utf-8')
 if code.startswith(prefix):return code
 if code.startswith(b'-- qianxing-template-alias:'):raise ValueError('源码含不同或过期模板前缀，请使用未生成的原始Lua输入')
 return prefix+code

def compile_spec(spec,base,*,root_preamble=b''):
 if not isinstance(spec,dict) or set(spec)-{'schema','id','scripts','root_script','templates','map_size','hide_hud'} or spec.get('schema') not in SCHEMAS:raise ValueError('需要miliastra-level-spec/v1，存在未知或缺失字段')
 scripts=spec.get('scripts',[])
 if not isinstance(scripts,list):raise ValueError('scripts须为列表')
 data=initial_level(spec.get('id','qianxing_level'),spec.get('map_size',[20,20]));sources={};script_ids={};script_sources={};aliases={}
 for s in scripts:
  if not isinstance(s,dict) or set(s)-{'name','source','templates_as'} or not {'name','source'}<=set(s):raise ValueError('脚本项需要name/source，可选templates_as')
  src=(Path(base)/s['source']).resolve();code=src.read_bytes();sources[str(src)]=hashlib.sha256(code).hexdigest()
  if root_preamble and s['name']==spec.get('root_script'):
   if code.decode('utf-8-sig').startswith('-- qianxing-template-alias:'):
    raise ValueError('接入存档需要生成前的界面底稿')
   code=root_preamble+code.decode('utf-8-sig').encode()
  data,sid=register_script(data,s['name'],code);script_ids[s['name']]=sid
  script_sources[s['name']]=code
  if 'templates_as' in s:aliases[s['name']]=s['templates_as']
 name=spec.get('root_script')
 if name is not None and name not in script_ids:raise ValueError('root_script未在scripts中注册：'+str(name))
 templates=spec.get('templates',[])
 if not isinstance(templates,list):raise ValueError('templates须为控件模板列表，可为空')
 names=set();records=[];registry=[];indices={};next_id=0x40001000
 def alloc():
  nonlocal next_id
  next_id+=1;return next_id
 def group_record(g,name,kind,width,height,metas=(),parent=None,image=None):
  out=control(g,name,kind,width,height,image=image)
  for meta in metas:out+=msg(502,meta)
  if parent is not None:out+=integer(504,parent)
  return out
 # Keep the calibrated default layout GUID; all application-owned GUIDs are allocated.
 layout=0x40000001
 # 编辑器关卡固定带五个层级根：(7,14) 放界面控件组的实例，(11,88) 放客户端控件模板。
 hierarchy={key:alloc() for key in HIERARCHY_ROOTS}
 library=hierarchy[(11,88)];group_root=hierarchy[(7,14)]
 root_template=alloc();layout_group=alloc();library_group=alloc()
 # 模板和它的两个实例各自指向一个没有父级的容器节点，三个都挂脚本，和编辑器写法一致。
 template_actual=alloc();root_actual=alloc();library_actual=alloc()
 bound=[script_ids[name]] if name else []
 actual_controls=[control(g,'容器节点','container',0,0,bound,True) for g in (template_actual,root_actual,library_actual)]
 def client_group(g,actual,metas=(),parent=None):
  # Client-UI group: kind 8, object type 23, component 62 refers to its own root control.
  out=integer(501,g)+msg(502,self_meta(g))
  for meta in metas:out+=msg(502,meta)
  if parent is not None:out+=integer(504,parent)
  out+=msg(505,msg(12,text(501,'客户端控件容器'))+integer(501,2)+integer(502,15))
  out+=msg(505,component(g,4,23,14,msg(15)+integer(501,5),5,14,msg(15)+integer(501,5)))+msg(505,rect(g,0,0,True,preset=24))+msg(505,component(g,62,82,72,b'',64,73,integer(501,actual)))
  return out
 # 默认布局带编辑器自带的系统控件（小地图、退出按钮等），自定义界面排在它们后面。
 hide=spec.get('hide_hud',False)
 if type(hide) is not bool:raise ValueError('hide_hud须为布尔值')
 system=[hidden_widget(w) if hide else w for w in platform.DEFAULT_LAYOUT_WIDGETS]
 widgets=[unique(fields(w),501,0) for w in system]
 layout_meta=msg(15)+integer(501,5)+integer(502,7)+msg(503,msg(17)+integer(501,8)+integer(502,7)+integer(503,1)+msg(504,locator(layout)))
 layout_record=integer(501,layout)+msg(502,layout_meta)+msg(502,self_meta(layout))+msg(503,b''.join(vi(g) for g in widgets)+vi(layout_group))+msg(505,msg(12,text(501,'默认布局'))+integer(501,2)+integer(502,15))+msg(505,component(layout,1,11,11,msg(11)+integer(501,1),4,13,msg(11)+integer(501,1)))
 client_template=client_group(root_template,template_actual,[kind_meta(8),reverse_meta([layout_group,library_group])])
 layout_entry=client_group(layout_group,root_actual,[kind_meta(8),template_meta(root_template)],layout)
 group_entry=client_group(library_group,library_actual,[kind_meta(8),template_meta(root_template)],group_root)
 prototypes=[];members=[]
 used_slots = {8}  # The client root template and its entries share this registry slot.
 next_slot = max(8, *KINDS.values()) + 1
 for t in templates:
  if not isinstance(t,dict) or set(t)-{'name','kind','size','image'} or not {'name','kind'}<=set(t):raise ValueError('模板项需要name/kind，可选size和image')
  n=t['name'];k=t['kind'];size=t.get('size',[100,100]);image=t.get('image')
  if image is not None and (k!='image' or type(image) is not int or not 100001<=image<=0xffffffff):raise ValueError('image只用于图片模板，填官方图片素材编号（如方块100001、圆形100002）')
  if not isinstance(n,str) or not n.strip() or n in names or k not in KINDS:raise ValueError('模板名称重复或类型不支持')
  if not isinstance(size,list) or len(size)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in size):raise ValueError('模板size需要两个正数')
  names.add(n);template=alloc();entry=alloc();indices[n]=template
  slot = KINDS[k]
  if slot in used_slots:
   slot = next_slot
   next_slot += 1
  used_slots.add(slot)
  prototypes.append(group_record(template,n,k,*size,[kind_meta(slot),reverse_meta([entry])],image=image))
  members.append(group_record(entry,n,k,*size,[kind_meta(slot),template_meta(template)],library,image=image))
 # 记录顺序照编辑器：控件模板、界面控件组模板、默认布局和系统控件、各层级根及其下的实例、挂脚本的容器节点。
 placed=[layout_entry,group_entry,*members]
 def root_record(key):
  g=hierarchy[key];children=[unique(fields(rec),501,0) for rec in placed if unique(fields(rec),504,0)==g]
  return hierarchy_root(g,key,children)
 records=[*prototypes,client_template,layout_record,*system,layout_entry,root_record((7,14)),group_entry,*(root_record(k) for k in HIERARCHY_ROOTS if k!=(7,14)),*members,*actual_controls]
 # 根控件清单列出所有没有父级的控件：编辑器只从这里找界面和脚本的起点。
 registry=[unique(fields(rec),501,0) for rec in records if unique(fields(rec),504,0) is None]
 data=set_section(data,9,msg(501,b''.join(vi(i) for i in registry))+b''.join(msg(502,r) for r in records)+integer(503,1))
 for mapping,alias in aliases.items():
  data=replace_lua(data,mapping,with_template_alias(script_sources[mapping],alias,indices))
 check_root_registry(unique(container(data)[1],9));check_editor_version(data)
 report=inspect_bindings(data)
 if report['diagnostics']:raise ValueError('生成关联不闭合：'+repr(report['diagnostics']))
 report.update(root_guid=root_actual,template_indices=indices,template_aliases=aliases)
 report.update(generator='miliastra-wonderland-native-authoring',whole_game_template_used=False,source_sha256=sources,sha256=hashlib.sha256(data).hexdigest(),structural_generation=True,playable_level_verified=False)
 return data,report

def main(argv=None):
 p=argparse.ArgumentParser(description='绑定客户端脚本、导出脚本、读取节点图布局；新建关卡用 produce 的 level 阶段，查看绑定用 inspect');s=p.add_subparsers(dest='op',required=True)
 x=s.add_parser('scripts');x.add_argument('input');x.add_argument('--out',required=True)
 g=s.add_parser('graphs');g.add_argument('input')
 b=s.add_parser('bind');b.add_argument('input');b.add_argument('--control',type=int,required=True);b.add_argument('--script',required=True);b.add_argument('--mapping',required=True);b.add_argument('--out',required=True)
 a=p.parse_args(argv)
 if a.op=='scripts':return export_scripts(a.input,a.out)
 if a.op=='graphs':return graph_layout(a.input)
 data=Path(a.input).read_bytes()
 target=Path(a.out).resolve()
 if target.exists() or target==Path(a.input).resolve():raise ValueError('不覆盖原文件或现有输出，请选择新文件')
 data,sid=register_script(data,a.mapping,Path(a.script).read_bytes());data=bind_script(data,a.control,sid)
 target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('xb') as f:f.write(data)
 return {**inspect_bindings(data),'output':str(target),'sha256':hashlib.sha256(data).hexdigest()}
if __name__=='__main__':print(json.dumps(main(),ensure_ascii=False,indent=2))
