"""Lua clients with a shared clock and network, connected to one server per scene.

Run the whole level in miliastra.play by default. Explicit graph contracts use
the restricted NativeModel for per-instance, timer and route evidence.
"""
from copy import deepcopy
from pathlib import Path
import json,re,heapq,subprocess,sys,os
from authoring_io import DiagnosticError, canonical, read_json, resolve, schema, sha, sha_file
from miliastra.native.core import get
from level_inventory import container,fields,vals

class Client:
    """One client script in the shared Lua runtime, with signal packets normalized for transport."""
    def __init__(self,source,bindings=None,mapping='main.lua',canvas=(1600,900),params=None,variables=None,timeout=30,*,pointer=False):
        from lua_host import LuaHost
        templates={t['template_guid']:{'name':t['name'],'kind':t.get('kind','container')}for t in(bindings or{}).get('templates',[])}
        self.host=LuaHost(source,mapping=mapping,canvas=tuple(canvas),templates=templates,params=params,variables=variables,timeout=timeout,pointer=pointer)
    def packets(self):
        out=self.host.packets()
        for packet in out:
            for i,kind in enumerate(packet['types']):
                if kind.endswith('List')and packet['params'][i]=={}:packet['params'][i]=[]
        return out
    def close(self):self.host.close()

def script_from_gil(raw,mapping,*,bindings=None):
    from level_authoring import inspect_bindings
    if bindings is None:bindings=inspect_bindings(raw)
    _,root=container(raw);matches=[get(e,5)for s in vals(root,50)for e in vals(fields(s),1)if get(e,3)==mapping.encode()]
    if len(matches)!=1 or matches[0] is None:raise ValueError('Exact unique embedded Lua mapping required')
    return matches[0].decode('utf-8-sig'),bindings
def differing_path(actual, expected, path=()):
    """Return the first mismatch, keeping boolean and numeric values distinct."""
    if type(actual) is dict and type(expected) is dict:
        for key in expected:
            if key not in actual:
                return (*path,key)
            mismatch=differing_path(actual[key],expected[key],(*path,key))
            if mismatch is not None:
                return mismatch
        return next(((*path,key) for key in actual if key not in expected),None)
    if type(actual) is list and type(expected) is list:
        for index,(left,right) in enumerate(zip(actual,expected)):
            mismatch=differing_path(left,right,(*path,index))
            if mismatch is not None:
                return mismatch
        return None if len(actual)==len(expected) else (*path,min(len(actual),len(expected)))
    return path if isinstance(actual,bool)!=isinstance(expected,bool) or actual!=expected else None


def scene_sources(spec, base):
    items = spec['clients'] + ([spec['server']] if 'server' in spec else [])
    if any(not isinstance(item, dict) or not isinstance(item.get('source'), str) or not item['source'] for item in items):
        raise ValueError('Each simulation client and server needs a source path')
    return {str(resolve(base, item['source'])) for item in items}


def load_scenario(path, *, replay=False):
    path = Path(path).resolve()
    value = read_json(path)
    record = value.get('replay', value) if isinstance(value, dict) else value
    is_replay = isinstance(record, dict) and record.get('kind') == 'joint-simulation-replay'
    if not is_replay and not replay:
        return value, path.parent, None
    required = ('schema', 'kind', 'scenario', 'scenario_sha256', 'base', 'inputs')
    schema(record, required, required, version=1)
    if not is_replay or sha(canonical(record['scenario']).encode('utf-8')) != record['scenario_sha256']:
        raise ValueError('Replay scene digest mismatch')
    base = Path(record['base'])
    if not base.is_absolute():
        raise ValueError('Replay requires the original absolute scenario directory')
    spec = record['scenario']
    inputs = record['inputs']
    if not isinstance(inputs, dict) or set(inputs) != scene_sources(spec, base):
        raise ValueError('Replay inputs must cover every declared scene source')
    if any(not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest) for digest in inputs.values()):
        raise ValueError('Invalid replay input digest')
    return spec, base, inputs


class Server:
    """The level of a scene. Client number n is player n unless the client names its player."""

    def __init__(self, raw, players, seed, start):
        from miliastra.play.book import Book
        from miliastra.play.world import World

        from miliastra.play.screen import plain

        # The opening graphs run inside World.__init__. Connect the transport
        # before the first player joins so that their initial messages survive.
        class SceneWorld(World):
            def to_script(world, name, player, given):
                body = getattr(player, 'player', None) or player
                if body in world.players:
                    self.sent.append((body.number, name, [0 if one is None else plain(one) for one in given]))

        self.sent = []
        self.world = SceneWorld(Book(raw), players=players, seed=seed, scripts=False)
        self.start = start

    def packets(self):
        found, self.sent = self.sent, []
        return found

    def player(self, number):
        if type(number) is not int or not 1 <= number <= len(self.world.players):
            raise ValueError(f'关卡里没有第 {number} 个玩家')
        return self.world.players[number - 1]

    def request(self, player, name, params):
        self.world.from_script(self.player(player), name, params)
        self.world.settle_queue()

    def next(self):
        return self.start + self.world.heap[0].time if self.world.heap and self.world.ended is None else None

    def run(self, clock):
        self.world.run(clock - self.start)

    def unit(self, name):
        """"level", "player:1", "character:1", the GUID of a placed object, or what an object is called."""
        w = self.world
        if name == 'level':
            return w.level
        kind, _, number = name.partition(':') if isinstance(name, str) else ('', '', '')
        if kind in ('player', 'character') and number.isdigit():
            found = self.player(int(number))
            return found if kind == 'player' else found.character
        found = w.units.get(name) if type(name) is int else next((unit for unit in w.units.values() if unit.name == name), None)
        if found is None and not (type(name) is int and name in w.placed):
            raise ValueError(f'关卡里没有 {name}')
        return found

    def look(self, item, extra):
        """What a scene asks of the level: {"entity": …, "path": …} or {"path": "ended" / "result"}."""
        from miliastra.play.screen import plain

        path = item['path']
        schema(item, ('entity', 'path', 'variable', *extra), ('entity', 'path', *extra))
        unit = self.unit(item['entity'])
        if ('variable' in item) != (path == 'variable'):
            raise ValueError('path 写 variable 时同时写变量名 variable')
        if path == 'exists':
            return unit is not None
        if path == 'ended':
            return self.world.ended is not None
        if unit is None:
            raise ValueError(f"{item['entity']} 不在场上")
        if path == 'variable':
            if item['variable'] not in unit.vars:
                raise ValueError(f"{item['entity']} 没有变量「{item['variable']}」")
            return plain(unit.vars[item['variable']])
        if path == 'position_m':
            return [round(one, 4) for one in unit.here().pos]
        if path == 'visible':
            return unit.shown
        if path == 'health':
            return round(unit.here().health, 4)
        if path == 'result':
            return {4101: 'win', 4102: 'lose'}.get(self.world.outcome(unit.player or unit))
        raise ValueError('关卡观察的 path 可写 variable、position_m、visible、health、exists、ended、result')

    def act(self, step):
        """What a player does: walk somewhere, choose an option, press a button, pick a card, use a skill."""
        w, op = self.world, step['op']
        wanted = {'walk': ('to',), 'option': ('entity', 'number'), 'press': ('button',), 'card': ('results',), 'skill': ('name',)}[op]
        schema(step, ('op', 'player', *wanted), ('op', *wanted))
        player = self.player(step.get('player', 1))
        hero, screen = player.character, w.screens[player]
        if op == 'walk':
            goal = step['to'] if isinstance(step['to'], list) else self.unit(step['to']).pos
            w.space.walk(hero, goal)
        elif op == 'option':
            unit = self.unit(step['entity'])
            if not any(row[0] is unit and row[1] == step['number'] for row in w.space.offers(hero)):
                raise ValueError(f"玩家站的地方选不到 {step['entity']} 的选项 {step['number']}")
            w.space.choose(hero, unit, step['number'])
        elif op == 'press':
            found = [ident for ident, name in screen.buttons() if step['button'] in (ident, name)]
            if len(found) != 1:
                raise ValueError(f"画面上{'有不止一个' if found else '没有'}按钮 {step['button']}")
            screen.press(found[0])
        elif op == 'card':
            if not screen.cards:
                raise ValueError('现在没有卡牌可选')
            screen.answer(screen.cards[0], list(step['results']))
        else:
            held = next((one for rows in hero.skills.values() for one in rows if w.label('skill', one.config) == step['name']), None)
            if held is None or not w.skills.use(hero, held):
                raise ValueError(f"现在用不了技能 {step['name']}")
        w.settle_queue()

    def report(self):
        w = self.world
        return {
            'ran_graphs': [{'id': plan.id, 'name': plan.name} for plan in w.book.plans.values() if any(site.runs for site in plan.sites.values())],
            'failures': [{'graph': site.graph.name, 'node': site.name, 'id': site.id, 'text': why, 'times': count, 'time': first}
                         for (site, why), (count, first) in w.machine.failures.items()],
            'problems': [{'kind': kind, **({'graph': graph} if graph else {}), 'text': text, 'times': count, 'time': first}
                         for (kind, graph, text), (count, first) in w.problems.items()],
        }


def execute(spec,base,trace=None,*,expected_inputs=None,capture=False):
    clients={}
    try:
        return _execute(spec,base,trace if trace is not None else {},expected_inputs,clients,capture)
    finally:
        for client in clients.values():client.close()


def _provenance(spec, server, client_sources, journal, play):
    """Separate fixture choices, native attachment and observations from file identity."""
    s = spec.get('server', {})
    supplied = [k for k in ('instances', 'initial', 'entity_guids', 'level_entity',
                            'timer_index_base', 'players', 'seed') if k in s]
    inputs = []
    for index, step in enumerate(spec['steps'], 1):
        if step['op'] not in ('tick', 'observe'):
            inputs.append({'step': index, **{k: step[k] for k in (
                'op', 'client', 'entity', 'source', 'target', 'name', 'trigger_entity',
                'trigger_id', 'control', 'event', 'x', 'y', 'hit', 'player', 'to', 'number', 'results', 'button') if k in step}})
    executed = []
    if server:
        origins = {(m['graph_id'], m['owner_entity']): m['origins'] for m in server.mount_origins}
        for graph, owner in sorted(server.executed_instances,
                                   key=lambda pair: (pair[0], -1 if pair[1] is None else pair[1])):
            native = origins.get((graph, owner), [])
            attached = bool(native and owner in server.entities and
                            len(native) == len({entry['section'] for entry in native}))
            executed.append({'graph_id': graph, 'owner_entity': owner, 'origins': native,
                             'mounted': attached})
    mounted = bool(executed) and all(row['mounted'] for row in executed)
    scope = ('level_model' if play else 'client_model' if not server else 'logic_only' if not mounted else
             'mounted_with_overrides' if set(supplied) - {'instances'} else 'mounted_model')
    # Receiving a packet is not proof that it caused a particular client value.
    received = {}
    for index, entry in enumerate(journal, 1):
        received[entry['target']] = index
    observed = []
    for index, row in enumerate(spec.get('assertions', []), 1):
        evidence = {'index': index, **{k: row[k] for k in
                                      ('client', 'entity', 'path', 'variable', 'control') if k in row}}
        if 'client' in row:
            evidence['last_incoming_packet'] = received.get(row['client'])
        elif server and row['path'] == 'variable':
            evidence['last_assignment'] = server.last_writers.get((row['entity'], row['variable']))
        observed.append(evidence)
    return {'scope': scope, 'server_mounts': ('not_applicable' if not server and not play else
            'confirmed' if mounted else 'unconfirmed'), 'executed': executed,
            'clients': client_sources, 'server_fixture_fields': supplied, 'stimuli': inputs,
            'observations': observed}


def checked_faults(faults):
    for fault in faults:
        schema(fault,('name','source','target','occurrence','action','delay','required'),('name','action'))
        if type(fault.get('required',True))is not bool:raise ValueError('fault.required must be boolean')
        if fault['action']not in('drop','duplicate','delay','reorder'):raise ValueError('Unknown transport fault')
        if 'occurrence'in fault and(type(fault['occurrence'])!=int or fault['occurrence']<1):raise ValueError('Positive fault occurrence required')
        if fault['action']in('delay','reorder')and(type(fault.get('delay'))not in(int,float)or not 0<=fault['delay']<=3600):raise ValueError('Nonnegative finite transport delay required')
    return faults


GRAPH_FIELDS = ('initial', 'graph_ids', 'instances', 'entity_guids', 'required_timers', 'level_entity', 'timer_index_base')
GRAPH_STEPS = ('sync_variables', 'entity_created', 'entity_removed', 'route', 'settle', 'reenter')


def _execute(spec,base,trace,expected_inputs,clients,capture):
    schema(spec,('schema','clients','server','steps','faults','assertions','observations','clock','expected_pending_packets'),('clients','steps'))
    expected_pending=spec.get('expected_pending_packets',0)
    if type(expected_pending) is not int or expected_pending<0:
        raise ValueError('expected_pending_packets must be a nonnegative integer')
    variable_bindings={};variable_syncs=[];inputs={};serial=0;queue=[];clock=0;occurrences={};journal=[]
    def check_digest(path, digest):
        if expected_inputs is not None and expected_inputs.get(str(path)) != digest:
            raise DiagnosticError('simulation.replay_input_changed', 'Replay input digest differs', phase='input',
                                  source=str(path), expected=expected_inputs.get(str(path)), actual=digest)

    def read_source(path):
        raw = path.read_bytes()
        digest = sha(raw)
        check_digest(path, digest)
        inputs[str(path)] = digest
        return raw

    if expected_inputs is not None:
        for source in expected_inputs:
            path = Path(source)
            check_digest(path, sha_file(path) if path.is_file() else None)
    if not isinstance(spec['clients'],list) or (not spec['clients'] and 'server' not in spec):
        raise ValueError('Provide independent clients or a native server')
    if not all(isinstance(client, dict) for client in spec['clients']):
        raise ValueError('每个客户端需要单独声明')
    native_only = not spec['clients']
    use_pointer = any(step.get('op') in ('tap', 'screen') for step in spec['steps'])
    if use_pointer and native_only:
        raise ValueError('点击测试需要实际的客户端界面')
    layer = 'native_graph_model' if native_only else 'lua_model'
    faults=checked_faults(spec.get('faults',[]))
    fault_counts=[{'hits':0,'scheduled':0,'delivered':0,'dropped':0} for _ in faults]
    trace.update(journal=journal,inputs=inputs,phase='startup',layer=layer,declared_sources=scene_sources(spec,base))

    if 'clock'in spec:
        schema(spec['clock'],('start',),('start',));clock=spec['clock']['start']
        if type(clock)not in(int,float)or not 0<=clock<1e12:raise ValueError('Finite nonnegative model clock required')
    server = play = None
    graph_scene = (any(field in spec.get('server', {}) for field in GRAPH_FIELDS)
                   or any('variables' in item for item in spec['clients'])
                   or any(step['op'] in GRAPH_STEPS for step in spec['steps']))
    seats = {}
    for number, item in enumerate(spec['clients'], 1):
        fields = ('id', 'source', 'mapping', 'canvas', 'params', 'variables' if graph_scene else 'player')
        schema(item, fields, ('id', 'source'))
        if item['id'] in seats:
            raise ValueError('Duplicate client ID')
        seats[item['id']] = item.get('player', number)
    client_of = {number: ident for ident, number in seats.items()}
    if len(client_of) != len(seats):
        raise ValueError('Two clients cannot be the same player')
    shown = {}
    if 'server' in spec:
        s = spec['server']
        schema(s, ('source', *GRAPH_FIELDS) if graph_scene else ('source', 'players', 'seed'), ('source',))
        path = resolve(base, s['source'])
        trace.update(source=str(path), client='server', mapping=None)
        raw = read_source(path)
        if use_pointer:
            server_level = sha(raw)
    if 'server' in spec and not graph_scene:
        players = s.get('players', max(seats.values()) if seats else None)
        play = Server(raw, players, s.get('seed', 1), clock)
    elif 'server' in spec:
        from miliastra.native.model import NativeModel
        graph_ids=s.get('graph_ids')
        if (native_only or use_pointer) and (not isinstance(graph_ids,list) or not graph_ids or
                            any(type(ident) is not int for ident in graph_ids) or len(set(graph_ids))!=len(graph_ids)):
            raise ValueError('Native-only simulation requires explicit, unique server.graph_ids' if native_only else
                             '关卡点击联测需要列明要验证的挂载图 server.graph_ids')
        required_timers=s.get('required_timers',[])
        if not isinstance(required_timers,list):raise ValueError('required_timers must be a list')
        timer_keys=set()
        for requirement in required_timers:
            schema(requirement,('entity','name','minimum_events'),('entity','name','minimum_events'))
            entity,name,count=requirement['entity'],requirement['name'],requirement['minimum_events']
            if type(entity)!=int or entity<0 or not isinstance(name,str)or not name or type(count)!=int or count<1:raise ValueError('Invalid required timer event contract')
            if (entity,name)in timer_keys:raise ValueError('Duplicate required timer identity')
            timer_keys.add((entity,name))
        server=NativeModel(raw,s.get('initial'),graph_ids,s.get('instances'),s.get('entity_guids'),s.get('level_entity'),
                           mounted_only=native_only or use_pointer,timer_index_base=s.get('timer_index_base',1))
        server.timers.time=clock
    client_sources = []
    launches = {}
    if use_pointer and server:
        server.bind_participants(item.get('id') for item in spec['clients'])

    def start_client(ident):
        source, bindings, mapping, canvas, params, pointer = launches[ident]
        if play:
            shown[ident] = {}
            initial = variables_of(play, seats[ident], shown[ident])
        else:
            initial = {row['scope'] + ':' + row['name']: server.variable(row['entity'], row['name'])
                       for row in variable_bindings[ident]}
        return Client(source, bindings, mapping, canvas, params, initial, pointer=pointer)

    for item in spec['clients']:
        selections=item.get('variables',[]);keys=set();scope_entities={}
        if not isinstance(selections,list):raise ValueError('Client variables require a list')
        for selection in selections:
            schema(selection,('scope','entity','name'),('scope','entity','name'))
            if selection['scope']not in('Level','PlayerSelf','AvatarSelf')or type(selection['entity'])is not int or selection['entity']<0 or not isinstance(selection['name'],str)or not selection['name']:
                raise ValueError('Invalid client variable selection')
            key=selection['scope']+':'+selection['name']
            if key in keys:raise ValueError('Duplicate client variable selection')
            if selection['scope']in scope_entities and scope_entities[selection['scope']]!=selection['entity']:raise ValueError('Client variable scope has conflicting entities')
            scope_entities[selection['scope']]=selection['entity']
            keys.add(key)
            if server is None:raise ValueError('Selected variables require a native server')
        variable_bindings[item['id']]=selections
        path=resolve(base,item['source']);mapping=item.get('mapping','main.lua')
        trace.update(source=str(path),client=item['id'],mapping=mapping)
        raw=read_source(path)
        source,bindings=script_from_gil(raw,mapping)if path.suffix.lower()=='.gil'else(raw.decode('utf-8-sig'),None)
        guids = {row['id'] for row in (bindings or {}).get('scripts', ()) if row['name'] == mapping}
        controls = sorted({row['control_guid'] for row in (bindings or {}).get('script_bindings', ())
                           if row['script_guid'] in guids and row.get('mapping_found')})
        client_sources.append({'client': item['id'], 'mapping': mapping if bindings else None,
                               'control_guids': controls, 'fixture_fields': [
                                   key for key in ('canvas', 'params', 'variables', 'player') if key in item]})
        canvas = item.get('canvas', (1600, 900))
        pointer = None
        if use_pointer:
            from beyond_gil import interactive_subtree
            if not bindings:
                raise ValueError('坐标点击要从关卡读取界面尺寸和挂载脚本')
            if (server or play) and sha(raw) != server_level:
                raise ValueError('坐标联测的界面、玩家和挂载图必须来自同一关卡')
            pointer = interactive_subtree(raw, bindings, mapping, canvas)
            client_sources[-1].update(root_guid=pointer['root_guid'], canvas=pointer['canvas'],
                                      pointer_scope='default_layout_subtree')
        launches[item['id']] = source, bindings, mapping, canvas, item.get('params'), pointer
        clients[item['id']] = start_client(item['id'])
    def enqueue(source,target,name,params):
        nonlocal serial
        key=(source,str(target),name);occurrences[key]=occurrences.get(key,0)+1;delay=0;copies=1
        timing_rule=copy_rule=None
        for index,f in enumerate(faults):
            if f['name']==name and f.get('source',source)==source and f.get('target',target)==target and f.get('occurrence',occurrences[key])==occurrences[key]:
                fault_counts[index]['hits']+=1
                if f['action']=='drop':
                    fault_counts[index]['dropped']+=1
                    return
                if f['action']=='duplicate':
                    copies=2;copy_rule=index
                else:
                    delay=f['delay'];timing_rule=index
        applied=tuple(index for index in (copy_rule,timing_rule) if index is not None)
        for index in applied:fault_counts[index]['scheduled']+=copies
        for _ in range(copies):
            serial+=1
            heapq.heappush(queue,(clock+delay,serial,source,target,name,params,applied))
    def collect():
        for ident,c in clients.items():
            for p in c.packets():enqueue(ident,'server',p['name'],p['params']if isinstance(p['params'],list)else [])
        if play is not None:
            for number,name,params in play.packets():
                if number in client_of:enqueue('server',client_of[number],name,params)
            for ident,c in clients.items():
                rows=variables_of(play,seats[ident],shown[ident])
                if rows:c.host.sync_variables([{'scope':key.partition(':')[0],'name':key.partition(':')[2],'value':value} for key,value in rows.items()],True)
    def drain():
        work=0
        while queue and queue[0][0]<=clock+1e-9:
            work+=1
            if work>10000:raise ValueError('Transport budget exceeded')
            time,order,source,target,name,params,applied=heapq.heappop(queue);journal.append({'time':time,'source':source,'target':target,'name':name,'params':params})
            if target=='server':
                if play:
                    play.request(seats.get(source, 1), name, params)
                elif server:
                    for p in server.request(name, params, source):
                        enqueue('server', p['target'], p['name'], p['params'])
                else:
                    raise ValueError('No level configured')
            else:
                if target not in clients:raise ValueError('Unknown signal target')
                clients[target].host.receive(name,params)
            for index in applied:fault_counts[index]['delivered']+=1
            collect()
    from miliastra.client.frames import Screens
    screens = Screens(seats, capture)
    step_index = 0

    def observe(item,expected=False):
        result_key = 'equals' if expected else 'name'
        if 'entity' in item:
            if play:
                return play.look(item, (result_key,))
            schema(item,('entity','path','variable',result_key),('entity','path',result_key))
            ident=item['entity']
            if server is None or type(ident) is not int or ident not in server.entities:
                raise ValueError('Native observation requires a placed entity')
            if item['path']=='variable':
                name=item.get('variable')
                if not isinstance(name,str) or not name:raise ValueError('Native variable observation requires a variable name')
                return deepcopy(server.variable(ident,name))
            if 'variable' in item:raise ValueError('variable is only used with the native variable path')
            if item['path']=='model_visible':return server.model_visibility.get(ident)
            if item['path']=='position_m':return server.position_m(ident)
            raise ValueError('Unknown native observation path')
        client=clients[item['client']]
        if 'control' in item:
            schema(item, ('client', 'path', 'control', result_key), ('client', 'path', 'control', result_key))
            if item['path'] != 'text' or not isinstance(item['control'], str) or not item['control']:
                raise ValueError('控件文字检查需要名称和 text 路径')
            found = [row['text'] for row in client.host.labels() if row['name'] == item['control']]
            if len(found) > 1:
                raise ValueError('出现多个可见同名文本 ' + item['control'])
            if use_pointer and expected and found and found[0] and item['equals'] == found[0]:
                screens.check(client.host, item['client'], item['control'], found[0], step_index, clock)
            return found[0] if found else None
        schema(item, ('client', 'path', result_key), ('client', 'path', result_key))
        return client.host.value(item['path'])
    values={};observation_steps=[];route_events=[];interactions=[]
    trace.update(observations=values, observation_steps=observation_steps, interactions=interactions)
    def deadline():
        return play.next() if play else server.timers.deadline() if server else None

    collect();drain()
    for step_index,step in enumerate(spec['steps'],1):
        trace.update(phase='step',step_index=step_index,step=step,clock=clock)
        op=step['op']
        screens.note(step)
        if op=='tick':
            dt=step['dt']
            if type(dt)not in(int,float)or not 0<=dt<=3600:raise ValueError('Invalid joint tick')
            end=clock+dt;boundaries=0
            while True:
                boundaries+=1
                if boundaries>200000:raise ValueError('Joint clock event budget exceeded')
                due=deadline()
                moments=[end]+([queue[0][0]]if queue else [])+([due]if due is not None else [])
                following=max(clock,min(moments));elapsed=following-clock;clock=following
                # At a shared moment: clients, then the level, then what is on its way between them.
                if elapsed or boundaries==1:
                    for c in clients.values():c.host.tick(elapsed)
                if play:
                    play.run(clock)
                elif server:
                    for p in server.tick(elapsed):
                        enqueue('server', p['target'], p['name'], p['params'])
                collect();drain()
                due=deadline()
                if clock>=end and (due is None or due>clock):break
        elif op == 'screen':
            schema(step, ('op', 'client'), ('op', 'client'))
            ident = step['client']
            screens.sample(clients[ident].host, ident, step_index, clock)
        elif op == 'tap':
            schema(step, ('op', 'client', 'x', 'y', 'hit'), ('op', 'client', 'x', 'y'))
            ident = step['client']
            target = clients[ident].host.tap(step['x'], step['y'])
            interactions.append({**step, 'hit': target, 'step': step_index, 'time': clock})
            if 'hit' in step and target != step['hit']:
                raise DiagnosticError('joint.target_missed', '画面点击没有命中预期控件',
                                      phase='step', client=ident, step_index=step_index, time=clock,
                                      x=step['x'], y=step['y'], expected=step['hit'], actual=target)
        elif op == 'restart_client':
            schema(step, ('op', 'client'), ('op', 'client'))
            ident = step['client']
            if any(ident in packet[2:4] for packet in queue):
                raise ValueError('重开前仍有在途消息。请先显式丢弃或等待它们送达')
            clients[ident].close()
            clients[ident] = start_client(ident)
            interactions.append({**step, 'step': step_index, 'time': clock})
        elif op == 'expect':
            item = {k: v for k, v in step.items() if k != 'op'}
            if 'control' not in item and 'entity' not in item:
                raise ValueError('中途检查需要指定关卡实体或可见控件')
            actual = observe(item, expected=True)
            interactions.append({**step, 'step': step_index, 'time': clock, 'actual': actual,
                                 'after_packets': len(journal)})
            if differing_path(actual, item['equals']) is not None:
                raise DiagnosticError('joint.step_mismatch', '游戏过程与预期不符',
                                      phase='step', step_index=step_index, time=clock, actual=actual,
                                      expected=item['equals'], field=item['path'],
                                      **{k: item[k] for k in ('control', 'client', 'variable', 'entity') if k in item})
        elif op=='observe':
            name=step.get('name')
            if not isinstance(name,str) or not name or name in values:
                raise ValueError('Observation step requires a unique nonempty name')
            values[name]=observe({k:v for k,v in step.items() if k!='op'})
            observation_steps.append({**{k:v for k,v in step.items() if k!='op'},'time':clock,'value':values[name]})
        elif op in('walk','option','press','card','skill'):
            if play is None:raise ValueError('Player actions require a whole level without graph overrides')
            play.act(step)
        elif op=='sync_variables':
            schema(step,('op','client','notify'),('op','client','notify'))
            if server is None or step['client']not in clients or type(step['notify'])is not bool:raise ValueError('Invalid variable synchronization target/policy')
            selections=variable_bindings[step['client']]
            if not selections:raise ValueError('Variable synchronization requires selected variables')
            rows=[]
            for selection in selections:
                if selection['entity']in server.removed_entities:raise ValueError('Variable synchronization entity removed')
                rows.append({**selection,'value':server.variable(selection['entity'],selection['name'])})
            clients[step['client']].host.sync_variables(rows,step['notify'])
            variable_syncs.append({'client':step['client'],'time':clock,'notify':step['notify'],'variables':selections})
        elif op in('entity_created','entity_removed'):
            schema(step,('op','entity'),('op','entity'))
            if server is None:raise ValueError('Native server required')
            for p in getattr(server,op)(step['entity']):enqueue('server',p['target'],p['name'],p['params'])
        elif op == 'route':
            route_fields = ('entity', 'trigger_entity', 'trigger_id', 'points_m')
            schema(step, ('op', *route_fields), route_fields)
            if server is None:
                raise ValueError('Route requires a native server')
            route = {key: step[key] for key in route_fields if key != 'points_m'}
            route.update(step_index=step_index, time=clock, geometry={'status': 'not_checked'},
                         node_execution={'status': 'not_checked'}, host='not_checked')
            route_events.append(route)
            trace['route_events'] = route_events
            for packet in server.walk_route(step['entity'], step['trigger_entity'], step['trigger_id'],
                                            step['points_m'], route):
                enqueue('server', packet['target'], packet['name'], packet['params'])
        elif op=='signal':enqueue(step['source'],step['target'],step['name'],step['params'])
        elif op in('settle','reenter'):
            if server is None:raise ValueError('Native server required')
            getattr(server,op)()
        else:
            c=clients[step['client']]
            if op=='invoke':
                c.host.invoke(step['name'],step.get('args',[]))
            elif op in('cursor','key'):c.host.fire(step['control'],'Cursor'if op=='cursor'else'Key',step['event'],step.get('data',{}))
            elif op=='lifecycle':c.host.lifecycle(step['name'])
            else:raise ValueError('Unknown joint operation')
        collect();drain()
    assertions=spec.get('assertions',[])
    for assertion_index,a in enumerate(assertions,1):
        trace.update(phase='assertion',assertion_index=assertion_index,clock=clock)
        actual=observe(a,expected=True)
        mismatch=differing_path(actual,a['equals'])
        if mismatch is not None:
            message='Joint assertion failed '+a['path']
            try:canonical(actual)
            except (TypeError,ValueError):actual=repr(actual)
            trace['diagnostic']={'code':'joint_assertion_failed','message':message,'phase':'assertion',
                                 'assertion_index':assertion_index,'field':a['path'],
                                 **{key:a[key] for key in ('client','entity','variable') if key in a},
                                 'expected':a['equals'],'actual':actual,'value_path':list(mismatch),'time':clock}
            raise ValueError(message)
    for a in spec.get('observations',[]):
        trace.update(phase='observation',clock=clock,observation=a['name'])
        if any(row['name']==a['name'] for row in observation_steps):
            raise ValueError('Final observation name collides with an observation step')
        values[a['name']]=observe(a)
    gaps=[]
    verified_steps = [i for i in interactions if i['op'] == 'expect']
    if not assertions and not verified_steps:gaps.append('no assertions executed')
    native_gaps=[]
    if server:
        if not server.work:native_gaps.append('native server not executed')
        required=set(spec['server'].get('graph_ids',[]))
        if required-server.executed_graphs:native_gaps.append('required graphs not executed: '+str(sorted(required-server.executed_graphs)))
        for requirement in spec['server'].get('required_timers',[]):
            count=sum(event.get('timer')==requirement['name']and event.get('entity')==requirement['entity']for event in server.event_log)
            if count<requirement['minimum_events']:native_gaps.append('required timer events not reached: '+canonical({**requirement,'actual':count}))
    level = play.report() if play else None
    if play and not level['ran_graphs']:
        native_gaps.append('no node graph of the level ran')
    gaps.extend(native_gaps)
    fault_report=[]
    for index,(rule,counts) in enumerate(zip(faults,fault_counts)):
        observed=counts['dropped'] or (counts['scheduled']>0 and counts['scheduled']==counts['delivered'])
        fault_report.append({'rule':rule,**counts,'status':'passed' if observed else 'not_checked'})
        if rule.get('required',True) and not observed:
            reason='required fault deliveries incomplete' if counts['scheduled'] else 'required fault not exercised'
            gaps.append(f'{reason}: {index}')
    pending_matches=len(queue)==expected_pending
    if not pending_matches:gaps.append(f'pending packets: expected {expected_pending}, actual {len(queue)}')
    acceptance={'status':'not_checked' if gaps else 'passed','gaps':gaps}
    provenance = _provenance(spec, server, client_sources, journal, play)
    assertions = assertions + verified_steps
    native_assertions=sum('entity' in assertion for assertion in assertions)
    lua_assertions=len(assertions)-native_assertions
    checks={'assertions':{'status':'passed' if assertions else 'not_checked','executed':len(assertions),
                          'level' if play else 'native':native_assertions,'lua':lua_assertions},
            'transport':{'status':'passed' if pending_matches and all(not f['rule'].get('required',True) or f['status']=='passed' for f in fault_report) else 'not_checked',
                         'pending':len(queue),'expected_pending':expected_pending},
            'coverage':acceptance}
    return {'schema':2,'layer':layer,'execution_status':'passed','status':acceptance['status'],
            'acceptance':acceptance,'checks':checks,
            'scope':provenance['scope'],'provenance':provenance,
            'diagnostics':[{'code':'joint_coverage_missing','message':gap}for gap in gaps],
            'evidence':{'lua_model':'not_applicable' if native_only else 'passed' if lua_assertions else 'not_checked',
                        'native_graph_model':('passed' if native_assertions and not native_gaps
                                              and (play or provenance['server_mounts']=='confirmed') else 'not_checked') if server or play else 'not_applicable',
                        'editor':'not_checked','host':'not_checked','real_storage_reentry':'not_checked'},
            'inputs':inputs,'journal':journal,'pending_packets':len(queue),'faults':fault_report,'observations':values,'assertions':len(assertions),'executed_graphs':sorted(server.executed_graphs)if server else [],'server_work':server.work if server else 0,'variable_syncs':variable_syncs,'server_variables':server.db if server else {},'lifecycle_events':[event for event in server.event_log if 'lifecycle'in event]if server else [],'timer_events':[event for event in server.event_log if 'timer'in event]if server else [],
            'mounts':server.mount_origins if server else [],
            'executed_instances':[{'graph_id':graph,'owner_entity':owner} for graph,owner in
                                  sorted(server.executed_instances,key=lambda pair:(pair[0], -1 if pair[1] is None else pair[1]))] if server else [],
            'model_visibility':{str(ident):visible for ident,visible in server.model_visibility.items()} if server else {},
            'model_visibility_events':[event for event in server.event_log if 'model_visible' in event] if server else [],
            'motion_events':[event for event in server.event_log if 'motion' in event] if server else [],
            **({'route_events': route_events} if route_events else {}),
            **({'level': level} if play else {}),
            **screens.report(), **({'interactions': interactions} if interactions else {}),
            'observation_steps':observation_steps,
            'host_tested':False,'editor_tested':False}


def variables_of(server,number,shown):
    """The variables the script of a player can read, those that differ from SHOWN, which then has them."""
    if server is None:return {}
    from miliastra.play.screen import plain

    player=server.player(number);found={}
    for scope,unit in(('Level',server.world.level),('PlayerSelf',player),('AvatarSelf',player.character)):
        for name,value in unit.vars.items():
            value=0 if value is None and unit.tokens.get(name)=='Ety'else plain(value)
            key=scope+':'+name
            if value is not None and(key not in shown or shown[key]!=value):found[key]=shown[key]=value
    return found


def evaluate(spec,base,*,expected_inputs=None,capture=False):
    """Collect the same failure and coverage report in the CLI and MCP workers."""
    trace={}
    try:
        return execute(spec,base,trace,expected_inputs=expected_inputs,capture=capture)
    except Exception as exc:
        import traceback
        from miliastra.native.model import UncalibratedRoute, UncalibratedVariable
        diagnostic=trace.pop('diagnostic',None)
        replay = {}
        declared = trace.pop('declared_sources', None)
        if declared and declared == set(trace['inputs']):
            replay['replay'] = {'schema': 1, 'kind': 'joint-simulation-replay', 'base': str(Path(base).resolve()),
                                'scenario': spec, 'scenario_sha256': sha(canonical(spec).encode('utf-8')),
                                'inputs': trace['inputs']}
        if isinstance(exc, (UncalibratedVariable, UncalibratedRoute)):
            gap=str(exc)
            coverage={'status':'not_checked','gaps':[gap]}
            details = ({'code': 'native_variable_default_unchecked', 'entity': exc.entity, 'variable': exc.variable}
                       if isinstance(exc, UncalibratedVariable) else
                       {'code': 'native_route_unchecked', 'step_index': trace['step_index']})
            return {'schema':2,'layer':trace.get('layer','lua_model'),'status':'not_checked',
                    'execution_status':'not_checked','acceptance':coverage,
                    'checks':{'coverage':coverage},
                    'diagnostics':[{**details, 'message': gap, 'phase': trace.get('phase','input')}],
                    **({'route_events': trace['route_events']} if 'route_events' in trace else {}),
                    'inputs':trace.get('inputs',{}),'trace':trace,'editor_tested':False,'host_tested':False,**replay}
        if isinstance(exc, DiagnosticError):
            diagnostic=exc.diagnostics[0]
        if diagnostic is None:
            diagnostic={'code':'joint_model_failed','message':str(exc),'phase':trace.get('phase','input')}
            if diagnostic['phase']=='step':
                diagnostic.update(step_index=trace['step_index'],actual=trace['step'],time=trace['clock'])
            elif diagnostic['phase']=='startup':
                diagnostic.update({key:trace[key] for key in ('client','source','mapping') if key in trace})
            elif diagnostic['phase']=='assertion':
                diagnostic.update(assertion_index=trace['assertion_index'],time=trace['clock'])
        assertion_failed=diagnostic['code']=='joint_assertion_failed'
        check_failed=assertion_failed or diagnostic['code'] in ('joint.step_mismatch', 'joint.target_missed', 'joint.text_not_visible')
        checked = sum(i['op'] == 'expect' for i in trace.get('interactions', []))
        return {'schema':2,'layer':trace.get('layer','lua_model'),'status':'failed',
                'execution_status':'passed' if assertion_failed else 'failed',
                'acceptance':{'status':'failed','gaps':[]},
                'checks':{'assertions':{'status':'failed' if check_failed else 'not_checked',
                                        'executed':checked + diagnostic.get('assertion_index',0)}},
                'diagnostics':[diagnostic],'inputs':trace.get('inputs',{}),
                **({'route_events': trace['route_events']} if 'route_events' in trace else {}),
                'error':str(exc),'trace':trace,'stack':traceback.format_exc(),
                'editor_tested':False,'host_tested':False,**replay}


class SimulationFailure(ValueError):
    def __init__(self, detail):
        self.detail = detail
        self.diagnostics = detail.get('diagnostics') or [{'code': 'joint_model_failed',
                                                           'message': detail.get('error', '联合模拟失败')}]
        issue = self.diagnostics[0]
        location = '第 ' + str(issue['step_index']) + ' 步' if 'step_index' in issue else ''
        super().__init__('联合模拟' + location + '未通过。' + issue['message'])
def run(spec,base,timeout=30,*,expected_inputs=None,capture=False):
    env=os.environ.copy();env['PYTHONPATH']=os.pathsep.join(sys.path);env['PYTHONDONTWRITEBYTECODE']='1'
    request=canonical({'spec':spec,'base':str(base),'expected_inputs':expected_inputs,'capture':capture})
    try:r=subprocess.run([sys.executable,'-X','utf8','-B',__file__,'--worker'],input=request,encoding='utf-8',capture_output=True,timeout=timeout,env=env)
    except subprocess.TimeoutExpired as e:raise ValueError('Joint model timeout')from e
    if r.returncode:
        if r.stdout:raise SimulationFailure(json.loads(r.stdout))
        raise ValueError('Joint model failed: '+r.stderr[-3000:])
    return json.loads(r.stdout)
if __name__=='__main__':
    v=json.loads(sys.stdin.read())
    result=evaluate(v['spec'],v['base'],expected_inputs=v.get('expected_inputs'),capture=v.get('capture',False))
    print(canonical(result))
    if result['status']=='failed':raise SystemExit(2)
