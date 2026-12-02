"""无界面引擎的公共入口。按调用需要载入对应模块。"""
from importlib import import_module


_MODULE_EXPORTS = {
    "engine.graph.models": (
        "GraphModel", "NodeModel", "EdgeModel",
        "PortModel", "BasicBlock", "serialize_graph",
        "deserialize_graph", "get_content_hash", "GraphConfig",
        "LevelVariableDefinition", "LevelVariableOverride", "GraphVariableConfig",
        "SignalParameterConfig", "SignalConfig", "ComponentConfig",
        "TemplateConfig", "InstanceConfig", "CombatPresets",
        "ManagementData",
    ),
    "engine.nodes": (
        "NodeRegistry", "get_node_registry",
    ),
    "engine.graph": (
        "GraphCodeParser", "CompositeCodeParser", "GraphParseError",
        "validate_graph_model",
    ),
    "engine.validate.api": (
        "validate_files",
    ),
    "engine.utils.graph.graph_utils": (
        "is_flow_port_name",
    ),
    "engine.utils.logging.logger": (
        "log_info", "log_error", "log_warn",
    ),
    "engine.configs.settings": (
        "settings", "Settings",
    ),
}
_EXPORTS = {name: module for module, names in _MODULE_EXPORTS.items() for name in names}
__all__ = list(_EXPORTS)


def __getattr__(name):
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()).union(__all__))
