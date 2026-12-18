"""Declared 7.3 platform rules from the official documents, not native field calibration."""
from authoring_io import schema

FIELDS={
 'level_capacity':('players','factions','spawn_points','revive_points'),
 'text_outline':('control','outline','characters'),
 'player_notification':('members',),
 'mirror_archive':('enabled_templates','initializes_on_enter','published_change')}
SOURCES={'level_capacity':['mhn9vpia00qc'],
 'text_outline':['mhnltrr3g966','mhen7r0djxkg','mhv38jig94kk'],
 'player_notification':['mhb4giryqciu'],'mirror_archive':['mhsqkq95pkk2']}
CAPACITY={'players':'level_players','factions':'level_factions',
          'spawn_points':'level_spawn_points','revive_points':'level_revive_points'}
OUTLINE_CHARACTERS=2166
NOTIFICATION_TYPES={'guid','int','bool','float','string','faction','vector3','component_id','config_id'}
NOTIFICATION_BLOCKED={'entity','player_credential','struct','dict'}


def check(obj,mode,limits):
    kind=obj['kind'];rows=[]
    def emit(rule,passed,detail,message=None):
        row={'object':obj['id'],'rule':kind+'.'+rule,'status':'not_checked'if passed is None else'passed'if passed else'failed','detail':detail}
        if message and passed is False:row['message']=message
        rows.append(row)
    def count(v):return v is None or (type(v)is int and v>=0)
    if kind=='level_capacity':
        if not all(count(obj[k])for k in CAPACITY):raise ValueError('Level capacity values must be null or nonnegative integers')
        for key,limit_key in CAPACITY.items():
            value=obj[key]
            if value is None:continue
            maximum=limits.get(limit_key)
            if maximum is None:
                emit(key,None,{'actual':value,'reason':'7.3 资料只给出超限模式的上限'})
                continue
            emit(key,value<=maximum,{'actual':value,'maximum':maximum},
                 f'超限模式下{ {"players":"进关人数","factions":"阵营","spawn_points":"出生点","revive_points":"复苏点"}[key] }最多 {maximum}，当前为 {value}。')
    elif kind=='text_outline':
        if obj['control']not in('text_box','popup','text_view'):raise ValueError('Unknown text control')
        if type(obj['outline'])is not bool:raise ValueError('Boolean outline flag required')
        if type(obj['characters'])is not int or obj['characters']<0:raise ValueError('Nonnegative character count required')
        fits=not obj['outline'] or obj['characters']<=OUTLINE_CHARACTERS
        emit('length',fits,{'control':obj['control'],'outline':obj['outline'],'actual':obj['characters'],'maximum_with_outline':OUTLINE_CHARACTERS},
             f'开启描边时超过 {OUTLINE_CHARACTERS} 个字无法正常显示，当前为 {obj["characters"]} 个字。请关闭描边或拆分文本。')
    elif kind=='player_notification':
        members=obj['members']
        if not isinstance(members,list)or not members:raise ValueError('Notification members required')
        names=set();blocked=[]
        for member in members:
            schema(member,('name','type','list'),('name','type','list'))
            if not isinstance(member['name'],str)or not member['name']or member['name']in names:raise ValueError('Unique member names required')
            if type(member['list'])is not bool:raise ValueError('Boolean list flag required')
            if member['type']not in NOTIFICATION_TYPES|NOTIFICATION_BLOCKED:raise ValueError('Unknown notification member type')
            names.add(member['name'])
            if member['type']in NOTIFICATION_BLOCKED:blocked.append(member['name'])
        emit('member_types',not blocked,{'unsupported':blocked,'allowed':sorted(NOTIFICATION_TYPES)},
             '玩家通知不支持实体、玩家凭证、结构体、字典及其列表：'+'、'.join(blocked)+'。')
        emit('data_size',None,'单条通知数据量上限 1000，按实际发送内容在试玩中确认')
    elif kind=='mirror_archive':
        if type(obj['enabled_templates'])is not int or obj['enabled_templates']<0:raise ValueError('Nonnegative template count required')
        if type(obj['initializes_on_enter'])is not bool:raise ValueError('Boolean initialization flag required')
        if obj['published_change']not in('none','additive','destructive'):raise ValueError('Unknown published change kind')
        emit('single_template',obj['enabled_templates']<=1,{'actual':obj['enabled_templates'],'maximum':1},
             '同一时间只能启用一个镜像存档模板。')
        emit('initialization',obj['initializes_on_enter'],'镜像存档变量进关时不会自动声明',
             '玩家进入关卡时需要先用【设置自定义变量】写入镜像存档变量的初始值。')
        emit('published_upgrade',obj['published_change']!='destructive',{'declared':obj['published_change']},
             '已发布关卡的镜像存档只建议做纯增量升级，删改已有字段可能导致旧存档无法使用。')
    return rows
