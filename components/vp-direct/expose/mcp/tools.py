"""Project the C1 registry and frozen request contracts onto MCP tool declarations."""

from control.core import control


def registration_manifest(registry):
    """Generate ordered MCP declarations and bind them to the complete C1 snapshot."""
    entries = registry.entries()
    tools = []
    for entry in entries:
        tool = entry["tool"]
        description = "ViewPoint " + tool + "."
        if entry["operator_only"]:
            description += " Operator authorization required."
        if not entry["supported"]:
            description += " Registered for discovery. Execution awaits a qualified binding."
        schema = control._validation.mcp_input_schema(tool, entry["ops"])
        tools.append({"name": tool, "description": description, "inputSchema": schema})
    return {"registry_sha256": control.digest(entries), "tools": tools}
