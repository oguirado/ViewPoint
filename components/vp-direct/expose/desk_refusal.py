"""Read-only recovery for QEMU desk refusals on the public control lanes."""

from control.core.control import validate_contract


def desk_refusal(registry, args, reply, transport_binding=None):
    if reply["op"] != "vp_capsule_call" or reply["ok"]:
        return None
    selector = args.get("op")
    if selector != "stop" and not (selector == "add" and args.get("kind") == "vm"):
        return None
    entry = registry.get("vp_capsule_call")
    row = next((item for item in entry.get("op_table", ()) if item["op"] == selector), None)
    if row is None:
        return None
    binding = row["binding"]["kind"]
    if reply["code"] == "HOLD" and not row["supported"] and binding == "none":
        reason = "op_unbound"
    elif (row["supported"] and binding == "core_route" and row["binding"]["name"] == "qemu-desk"
          and reply["code"] in {
              "HOLD",
              "TOOLS_DESK_AUTHORITY_UNAVAILABLE",
              "DESK_ADMISSION_HELD",
              "DESK_GUARDIAN_POLICY_MISMATCH",
          }):
        reason = "desk_authority_unavailable"
    elif (reply["code"] == "DESK_RELAY_CHANGED" and selector == "add"
          and row["supported"] and binding == "core_route"):
        reason = "desk_relay_changed"
    else:
        return None

    argv = ["python3", "-m", "metaviewer_agents.mvctl", "list", "--limit", "25"]
    if transport_binding is not None:
        argv.extend(transport_binding.recovery_flags())
    recovery = {
        "schema": "vp.desk_refusal/v1",
        "reason": reason,
        "retry_after": None,
        "next_command": {
            "argv": argv,
            "scope": "current_lane",
        },
    }
    validate_contract(recovery["schema"], recovery)
    return recovery
