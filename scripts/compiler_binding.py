"""Runs the bundled compiler on the plugin's node table. Installed in the compiler process before it loads."""
from functools import lru_cache
from importlib import import_module
import json
import sys

from compiler_table import DECLARED, library
from node_table import SERVER_TYPES, TABLE, catalogue, named_option, nodes, option_number, options, table

NEW_TYPES = {'玩家凭证': 'Cred'}
# The compiler turns `for` over a list into the server's loop node, with that node's port names. Skill graphs have
# their own node for it, whose flows are stored the other way round.
LIST_LOOP = 200055
LOOP_PORTS = {'实体列表': '迭代列表', '当前实体': '迭代值', '流程出': '循环完成', '执行': '循环体'}


def semantic_map():
    names = {str(row['id']): {'scope': row['scope'], 'graph_generater_node_name': row['spec']['name'],
                              'semantic_id': row['spec'].get('semantic_id', '')} for row in library()}
    # A second number spelling, because one node answers to both names.
    names[f'0{LIST_LOOP}'] = {'scope': 'client', 'graph_generater_node_name': '列表迭代循环', 'semantic_id': ''}
    # The compiler knows the case labels of the server's branch node only; the client pass renumbers it.
    branch = next(key for key, row in names.items() if row['scope'] == 'client' and row['graph_generater_node_name'] == '多分支')
    names['03'] = names.pop(branch)
    return names


def loop_spec():
    row = next(row for row in library() if row['id'] == LIST_LOOP)
    rename = lambda ports: [(LOOP_PORTS.get(name, name), kind) for name, kind in ports]
    return {**row['spec'], 'name': '列表迭代循环', 'inputs': [*rename(row['spec']['inputs']), ('跳出循环', '流程')],
            'outputs': rename(row['spec']['outputs'])}


def index_document():
    """The node index the compiler reads, in its own field names."""
    entries, types = catalogue()
    return {
        'GameVersion': table()['game'], 'NodesList': list(entries.values()),
        'TypesList': [{'ID': number, 'Name': name, 'Expression': name} for name, number in types.items()],
        'EnumList': [
            {'ID': int(ident), 'Name': row['zh'],
             'Items': [{'ID': int(value), 'Name': name} for value, name in row['values'].items()]}
            for ident, row in table()['enums'].items()],
    }


def _expression(token):
    return 'E<?>' if token.startswith('E<') else token


@lru_cache(maxsize=1)
def pin_records():
    """Where every port of a node is stored. Ports a declaration decides are left to the compiler."""
    result = {}
    for row in library():
        source, ports = nodes()[row['id']], row['ports']
        if row['id'] in DECLARED:
            continue
        flows, data = [], []
        for side, key, direction in (('in', 'inputs', 'In'), ('out', 'outputs', 'Out')):
            names = [name for name, kind in row['spec'][key] if kind == '流程']
            for index, pin in enumerate(source.get('flow_' + side, ())):
                label = names[index] if index < len(names) else pin[0]
                flows.append({'Direction': direction, 'Type': '', 'Label': {'zh-Hans': label}, 'Identifier': label,
                              'ShellIndex': index, 'KernelIndex': options(pin).get('kernel', index)})
            if side == 'in' and any('~' in name for name, _ in row['spec']['inputs']):
                data.append({'Direction': direction, 'Type': 'Int', 'Label': {'zh-Hans': ''}, 'Identifier': '',
                             'ShellIndex': 0, 'KernelIndex': 0})  # How many of the repeated ports are in use.
            for name, index in ports[side].items():
                pin = source[side][index]
                data.append({'Direction': direction, 'Type': _expression(pin[1]), 'Label': {'zh-Hans': name},
                             'Identifier': name, 'ShellIndex': index, 'KernelIndex': options(pin).get('kernel', index)})
        if row['id'] == LIST_LOOP:
            for entries in (flows, data):
                entries += [{**entry, 'Label': {'zh-Hans': LOOP_PORTS[entry['Identifier']]},
                             'Identifier': LOOP_PORTS[entry['Identifier']]}
                            for entry in entries if entry['Identifier'] in LOOP_PORTS]
            flows.append({'Direction': 'In', 'Type': '', 'Label': {'zh-Hans': '跳出循环'}, 'Identifier': '跳出循环',
                          'ShellIndex': 1, 'KernelIndex': 1})  # Refused by the client pass once something uses it.
        result[row['id']] = {'ID': row['id'], 'FlowPins': flows, 'DataPins': data}
    return result


def enum_number(ident, port, value):
    """The number an enum constant stores. A generic port learns its enum from its link, after compilation."""
    text = value if isinstance(value, int) else str(value).strip()
    if isinstance(text, str) and text.isdigit():
        text = int(text)
    row = next((row for row in library() if row['id'] == ident), None)
    position = row['ports']['in'].get(port) if row else None
    if position is None or isinstance(text, int):
        return text if isinstance(text, int) else None
    token = nodes()[ident]['in'][position][1]
    if 'R<' in token:
        return named_option(text)
    try:
        return option_number(token, text)
    except ValueError as exc:
        raise ValueError(f"节点「{row['spec']['name']}」的「{port}」{exc}") from exc


def install(workspace):
    """Bind the table before any compiler module copies the names it replaces."""
    semantic_path, index_path = workspace / 'node-map.json', workspace / 'node-index.json'
    semantic_path.write_text(json.dumps(semantic_map(), ensure_ascii=False), encoding='utf-8')
    index_path.write_text(json.dumps(index_document(), ensure_ascii=False), encoding='utf-8')
    _register_types()

    import engine.graph  # noqa: F401  The compiler's packages import each other; this order resolves.
    from engine.nodes.pipeline.types import ExtractedSpec

    def specs(_files):
        return [*(ExtractedSpec(file_path=row['source'][0], function_name=row['call'], **row['spec']) for row in library()),
                ExtractedSpec(file_path=TABLE, function_name='列表迭代循环', **loop_spec())]

    def resolve_enum(*, node_type_id_int, port_name, raw_value, **_):
        return enum_number(node_type_id_int, port_name, raw_value)

    semantics = 'ugc_file_tools.node_graph_semantics.'
    _replace('engine.nodes.pipeline.extractor_ast', 'extract_specs', specs)
    _replace('ugc_file_tools.writeback_defaults', 'default_node_graph_mapping_json_path', lambda: semantic_path)
    _replace('ugc_file_tools.node_data_index', 'resolve_default_node_data_index_path', lambda: index_path)
    _replace(semantics + 'enum_codec', 'load_node_data_index_doc', lambda: json.loads(index_path.read_bytes()))
    _replace(semantics + 'enum_codec', 'resolve_enum_item_id_for_input_constant', resolve_enum)
    for module in ('gia_export.node_graph.asset_bundle_builder_node_editor_pack', 'node_graph_writeback.node_editor_pack'):
        _replace('ugc_file_tools.' + module, '_load_node_editor_pack_nodes_by_id', pin_records)
    for module in ('gia_export.node_graph.asset_bundle_builder_node_editor_pack', 'node_graph_writeback.node_editor_pack',
                   'node_graph_semantics.port_type_inference'):
        _name_ports('ugc_file_tools.' + module)
    _number_repeated_ports(semantics)
    # The graph already holds every port a user can see; the editor adds the rest itself.
    _replace('ugc_file_tools.gia_export.node_graph.asset_bundle_builder_nep_pin_filler',
             'fill_missing_pins_from_node_editor_pack', lambda **_: None)

    _store_credentials(semantics)
    # A level without named prefabs or entities has nothing to look up, which is not an error.
    placeholders = 'ugc_file_tools.node_graph_writeback.pipeline_parts.pipeline_placeholders'
    prefabs, entities = (getattr(import_module(placeholders), f'_resolve_{kind}_id_registry_for_writeback')
                         for kind in ('component', 'entity'))
    _replace(placeholders, prefabs.__name__, lambda **given: (prefabs(**given)[0] or {}, None))
    _replace(placeholders, entities.__name__, lambda **given: entities(**given) or {})
    _type_client_variables()
    # A client graph reads local variables by name, so the server's rules on them do not apply.
    for module, rule in (('local_var_initial_value', 'LocalVarInitialValueRule'), ('local_var_usage', 'LocalVarUsageRule')):
        _server_only(getattr(import_module('engine.validate.rules.code_structure.' + module), rule))


def _server_only(rule):
    from engine.validate.rules.ast_utils import infer_graph_scope

    apply = rule.apply
    rule.apply = lambda self, context: [] if infer_graph_scope(context) == 'client' else apply(self, context)


def _type_client_variables():
    """A client graph reads a local variable by name, so its type is the one written under that name."""
    from engine.graph.port_type_effective_resolver import EffectivePortTypeResolver as Resolver

    resolve, reading = Resolver.resolve, set()

    def name_of(node):
        return (node.input_constants or {}).get('变量名')

    def typed(self, node_id, port_name, *, is_input):
        found = resolve(self, node_id, port_name, is_input=is_input)
        node = self.graph_model.nodes.get(node_id)
        if is_input or '泛型' not in found or port_name != '变量值' or node is None or node.title != '获取局部变量':
            return found
        if node_id in reading:
            return found
        reading.add(node_id)
        try:
            for other in self.graph_model.nodes.values():
                if other.title == '设置局部变量' and name_of(other) == name_of(node):
                    written = resolve(self, other.id, '变量值', is_input=True)
                    if '泛型' not in written:
                        self._memo[node_id, port_name, False] = written
                        return written
        finally:
            reading.discard(node_id)
        return found

    Resolver.resolve = typed


def _name_ports(module):
    """A port is found by its name. Guessing by order would hide a wrong name behind a wrong port."""
    find = import_module(module)._find_nep_pin_def

    def by_name(node_record, *, is_flow, direction, port_name, ordinal):
        return find(node_record, is_flow=is_flow, direction=direction, port_name=port_name,
                    ordinal=-1 if port_name else ordinal)

    _replace(module, '_find_nep_pin_def', by_name)


def _number_repeated_ports(semantics):
    repeated = {row['spec']['name']: row['ports']['in'] for row in library()
                if any('~' in name for name, _ in row['spec']['inputs'])}
    number = import_module(semantics + 'pin_rules')._map_inparam_pin_index_for_node

    def index(*, node_title, port_name, slot_index):
        position = repeated.get(node_title, {}).get(port_name)
        if position is None:
            return number(node_title=node_title, port_name=port_name, slot_index=slot_index)
        return position

    _replace(semantics + 'pin_rules', '_map_inparam_pin_index_for_node', index)


def _store_credentials(semantics):
    """A player credential is stored like a configuration ID, and its list like theirs, under their own types."""
    var_base, mappings = import_module(semantics + 'var_base'), 'ugc_file_tools.contracts.node_graph_type_mappings'
    like = {SERVER_TYPES['Cred']: SERVER_TYPES['Cfg'], SERVER_TYPES['L<Cred>']: SERVER_TYPES['L<Cfg>'],
            SERVER_TYPES['Snapshot']: SERVER_TYPES['Loc']}  # A snapshot pin is emptied again after compilation.
    empty = var_base._build_var_base_message_server_empty
    token_type = import_module(mappings).map_type_mapping_token_to_server_var_type_int
    element_type = import_module(mappings).try_map_list_var_type_to_element_var_type_int

    def build_empty(*, var_type_int):
        if var_type_int not in like:
            return empty(var_type_int=var_type_int)
        return {**empty(var_type_int=like[var_type_int]),
                '4': var_base._build_var_base_item_type_server(var_type_int=var_type_int)}

    _replace(semantics + 'var_base', '_build_var_base_message_server_empty', build_empty)
    _replace(mappings, 'map_type_mapping_token_to_server_var_type_int',
             lambda token: SERVER_TYPES[token] if token in ('Cred', 'L<Cred>') else token_type(token))
    _replace(mappings, 'try_map_list_var_type_to_element_var_type_int',
             lambda number: SERVER_TYPES['Cred'] if number == SERVER_TYPES['L<Cred>'] else element_type(number))
    constants = import_module('ugc_file_tools.gia_export.node_graph.asset_bundle_builder_constants')
    constants._LIST_LIKE_VAR_TYPES.add(SERVER_TYPES['L<Cred>'])
    blackboard = import_module('ugc_file_tools.gia_export.node_graph.asset_bundle_builder_blackboard')
    blackboard._ID_LIKE_VAR_TYPES += (SERVER_TYPES['Cred'],)


def _replace(module, name, value):
    """Replace a compiler function where it is defined and wherever a loaded module already copied it."""
    old = getattr(import_module(module), name)
    for loaded in [found for key, found in sys.modules.items() if key.partition('.')[0] in ('engine', 'ugc_file_tools')]:
        for key in [key for key, found in vars(loaded).items() if found is old]:
            setattr(loaded, key, value)


def _register_types():
    from types import MappingProxyType

    from engine import type_registry as registry
    from ugc_file_tools import var_type_map

    for name, token in NEW_TYPES.items():
        listed = name + '列表'
        registry._BASE_TYPES_MUT[name] = {'display_name': name, 'description': name, 'default': 0}
        registry._LIST_TYPES_MUT[listed] = {'base_type': name, 'index_start': 0, 'pass_by': '引用'}
        registry.BASE_TO_LIST_TYPE_MAP = MappingProxyType({**registry.BASE_TO_LIST_TYPE_MAP, name: listed})
        for group in ('VARIABLE_TYPES', 'BASIC_STRUCT_SUPPORTED_TYPES', 'INGAME_SAVE_STRUCT_SUPPORTED_TYPES'):
            setattr(registry, group, (*getattr(registry, group), name, listed))
        for group in ('COMPOSITE_ALLOWED_DATA_PIN_TYPES', 'PIN_TYPE_ANNOTATION_ALLOWED_TYPES'):
            getattr(registry, group).update((name, listed))
        var_type_map.SERVER_PORT_TYPE_TEXT_TO_VAR_TYPE_ID.update({
            name: SERVER_TYPES[token], listed: SERVER_TYPES[f'L<{token}>']})
        var_type_map.VAR_TYPE_ID_TO_SERVER_PORT_TYPE_TEXT.update({
            SERVER_TYPES[token]: name, SERVER_TYPES[f'L<{token}>']: listed})
