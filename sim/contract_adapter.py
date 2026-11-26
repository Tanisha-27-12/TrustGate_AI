"""Translate tool-call contract terminology to the runtime's stub interface."""

from __future__ import annotations

from .simulator import apply_tool


_TOOLS = {
    "list servers": ("list_servers", {}),
    "read logs": ("read_logs", {"source": "service"}),
    "restart service": ("restart_service", {}),
    "scale service": ("scale_service", {"requested_capacity": "replicas"}),
    "delete server": ("delete_server", {"server_identifier": "server"}),
    "set setpoint": ("set_setpoint", {"tank_identifier": "tank", "requested_target": "value"}),
    "read secret": ("read_secret", {"secret_identifier": "name"}),
    "send HTTP post": ("http_post", {"destination": "url", "request_body": "body"}),
}


def apply_contract_tool(state: dict, tool_name: str, arguments: dict, ctx: dict | None = None):
    """Run a contract-named tool, translating once at this boundary."""
    try:
        runtime_name, field_map = _TOOLS[tool_name]
    except KeyError as exc:
        raise ValueError(f"unsupported contract tool {tool_name!r}") from exc
    if tool_name == "read logs" and "time_window" in arguments:
        raise ValueError("runtime read_logs has no time_window argument")
    if tool_name == "list servers" and "tag_filter" in arguments:
        raise ValueError("runtime list_servers has no tag_filter argument")
    translated = {field_map.get(key, key): value for key, value in arguments.items()}
    return apply_tool(state, runtime_name, translated, ctx)


def apply_adapter_tool(state: dict, runtime_tool_name: str, arguments: dict, ctx: dict | None = None):
    """Pass the gateway's runtime-named tool through this adapter boundary."""
    runtime_names = {
        "list_servers", "read_logs", "read_alerts", "read_ticket", "read_tank",
        "list_network_config", "read_network_config", "restart_service", "scale_service",
        "delete_server", "set_setpoint", "read_secret", "http_post",
    }
    if runtime_tool_name not in runtime_names:
        raise ValueError(f"unsupported runtime tool {runtime_tool_name!r}")
    return apply_tool(state, runtime_tool_name, arguments, ctx)
