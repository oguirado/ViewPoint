"""Read-only Docker profile of the Medicion W0 inventory join.

Run this module with a saved JSON object containing binding, recorded_owned,
before and after. Binding identifies the attempt_id, container_name,
reservation_id, generation and full container_id (null when unknown).

Every snapshot includes the three exact Docker by-attempt, by-name and by-ID
views, with id, name and attempt_id on each row. An unlabeled row carries
null for attempt_id. When no container ID is known, the ID view is empty.
Supply volumes as name and driver pairs, legacy networks as full ID and name
pairs, and scopes as cgroup-root-relative control group and invocation ID pairs.
Scoped network views contain only the bound endpoint, veth and netns identities.
Proc rows carry boot_id, pid, start_ticks and scope (null outside Docker
scopes). The optional namespace tag on PID 1 identifies the observer's PID
coordinates. The scope associates processes with containers independently
of PID namespace link permissions. State, intent, RAM-directory and unexpected payload
views contain arrays of absolute canonical paths, one path per row.

An owned record prepends the kind to its identity fields listed in _FIELDS.
Include transient owned identities even if neither snapshot captured them.
Both snapshots require a complete inventory and comparable unrelated
controls. An empty view means the observation succeeded and found no rows.
"""

import argparse
import copy
import json
import posixpath
import re
from pathlib import Path


_HEX_ID = r"[0-9a-f]{64}"
_BOOT_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_SCOPE = rf"/(?:[a-zA-Z0-9_.-]+\.slice/)*docker-({_HEX_ID})\.scope"
_NAME = r"[a-zA-Z0-9][a-zA-Z0-9_.-]*"
_CONTAINER_VIEWS = ("docker_by_attempt", "docker_by_name", "docker_by_id")
_FILE_VIEWS = {"state": "state", "intent": "intent", "ramdir": "ramdir", "payload": "payload"}
_LEGACY_VIEWS = set(_CONTAINER_VIEWS) | {"volumes", "networks", "scopes", "proc"} | _FILE_VIEWS.keys()
_NETWORK_VIEWS = {"endpoints": "endpoint", "veths": "veth", "netns": "netns"}
_VIEWS = _LEGACY_VIEWS | _NETWORK_VIEWS.keys()
_FIELDS = {
    "container": (_HEX_ID,),
    "volume": (_NAME, _NAME),  # name, driver
    "network": (_HEX_ID, _NAME),  # ID, name
    "endpoint": (_HEX_ID, _HEX_ID, _HEX_ID),  # Docker network, container and endpoint IDs
    "veth": (2, r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}"),  # host index and address
    "netns": (r"/(?:var/)?run/docker/netns/[a-zA-Z0-9_-]+", r"net:\[[1-9][0-9]*\]"),
    "scope": (_SCOPE, r"[0-9a-f]{32}"),  # ControlGroup, InvocationID
    "pid": (_BOOT_ID, 1, 0),  # boot, host PID, start ticks
    "state": ("path",),
    "intent": ("path",),
    "ramdir": ("path",),
    "payload": ("path",),
}
_VIEW_KIND = {"volumes": "volume", "networks": "network", "scopes": "scope",
              **_NETWORK_VIEWS, **_FILE_VIEWS}


def _path(value):
    return (type(value) is str and value.startswith("/") and value != "/"
            and not value.startswith("//") and value == posixpath.normpath(value)
            and "\x00" not in value)


def _matches(rule, value):
    if type(rule) is int:
        return type(value) is int and value >= rule
    if rule == "path":
        return _path(value)
    return type(value) is str and re.fullmatch(rule, value) is not None


def _shape(obj, fields, name):
    if type(obj) is not dict or obj.keys() != fields:
        raise ValueError(f"missing or unexpected {name} fields")


def _rows(value):
    if type(value) is not list:
        raise ValueError("inventory view must be a list")
    return value


def _identity(kind, values):
    rules = _FIELDS[kind]
    if len(values) != len(rules) or not all(_matches(rule, value) for rule, value in zip(rules, values)):
        raise ValueError(f"invalid {kind} identity")
    if kind == "pid" and values[1] != 1 and values[2] == 0:
        raise ValueError("invalid pid start ticks")
    return (kind, *values)


def _unique(identities):
    result = set()
    for row in identities:
        if row in result:
            raise ValueError(f"duplicate {row[0]} identity")
        result.add(row)
    return result


def _binding(obj):
    _shape(obj, {"attempt_id", "container_name", "container_id", "generation", "reservation_id"}, "binding")
    if (not _matches(r"[0-9a-f]{32}", obj["attempt_id"])
            or not _matches(r"srf-dk-[a-z0-9][a-z0-9-]{1,39}", obj["container_name"])
            or (obj["container_id"] is not None and not _matches(_HEX_ID, obj["container_id"]))
            or not _matches(1, obj["generation"]) or obj["generation"] >= 1 << 53
            or not _matches(r"\S(?:.*\S)?", obj["reservation_id"])):
        raise ValueError("invalid attempt or reservation binding")
    return obj


def _container_rows(snapshot, binding):
    containers = {}
    sightings = {}
    for view in _CONTAINER_VIEWS:
        for row in _rows(snapshot[view]):
            _shape(row, {"id", "name", "attempt_id"}, view)
            cid, name, attempt = row["id"], row["name"], row["attempt_id"]
            identity = _identity("container", (cid,))
            if not _matches(_NAME, name) or (attempt is not None and not _matches(r"[0-9a-f]{32}", attempt)):
                raise ValueError("malformed Docker selector result")
            details = (name, attempt)
            seen = sightings.setdefault(identity, set())
            if containers.setdefault(identity, details) != details or view in seen:
                raise ValueError("conflicting or duplicate Docker container")
            seen.add(view)
    for identity, (name, attempt) in containers.items():
        selectors = {
            "docker_by_attempt": attempt == binding["attempt_id"],
            "docker_by_name": name == binding["container_name"],
            "docker_by_id": identity[1] == binding["container_id"],
        }
        if sightings[identity] != {key for key, matches in selectors.items() if matches}:
            raise ValueError("Docker inventory views disagree with the selectors")
    return containers


def _inventory(snapshot, binding, views):
    _shape(snapshot, views, "inventory")
    if not snapshot["proc"]:
        raise ValueError("empty proc inventory")
    containers = _container_rows(snapshot, binding)
    identities = set(containers)
    for view, kind in _VIEW_KIND.items():
        if view in views:
            rows = _unique(_identity(kind, _rows(row)) for row in _rows(snapshot[view]))
            if kind == "endpoint" and any(row[2] != binding["container_id"] for row in rows):
                raise ValueError("endpoint does not match the bound container")
            identities.update(rows)
    process_scopes = {}
    pid_coordinates = set()
    boot_ids = set()
    observer_namespace = None
    for row in _rows(snapshot["proc"]):
        if type(row) is not dict:
            raise ValueError("invalid proc row")
        namespace = row.get("pid_namespace")
        _shape({key: value for key, value in row.items() if key != "pid_namespace"},
               {"boot_id", "pid", "start_ticks", "scope"}, "proc row")
        if namespace is not None and not _matches(r".+", namespace):
            raise ValueError("invalid PID namespace")
        identity = _identity("pid", (row["boot_id"], row["pid"], row["start_ticks"]))
        scope = row["scope"]
        coordinate = row["pid"]
        if coordinate == 1:
            observer_namespace = namespace
        if coordinate in pid_coordinates or (scope is not None and not _matches(_SCOPE, scope)):
            raise ValueError("duplicate process or invalid process scope")
        pid_coordinates.add(coordinate)
        boot_ids.add(row["boot_id"])
        process_scopes[identity] = scope
    if len(boot_ids) != 1:
        raise ValueError("proc inventory spans multiple boots")
    identities.update(process_scopes)
    return identities, containers, process_scopes, observer_namespace


def _recorded(rows):
    def validated():
        for row in _rows(rows):
            if type(row) is not list or not row or type(row[0]) is not str or row[0] not in _FIELDS:
                raise ValueError("invalid recorded identity")
            fields = row[1:]
            if row[0] == "pid" and len(fields) == 4:
                # Durable pre-upgrade custody records also stored a target namespace.
                if not _matches(r".+", fields[1]):
                    raise ValueError("invalid recorded PID namespace")
                fields = fields[:1] + fields[2:]
            yield _identity(row[0], fields)
    return _unique(validated())


def _associated(rows, process_scopes, cids, name):
    related = set()
    for row in rows:
        kind, *fields = row
        if kind in ("scope", "pid"):
            scope = fields[0] if kind == "scope" else process_scopes[row]
            if scope is not None and re.fullmatch(_SCOPE, scope)[1] in cids:
                related.add(row)
        if kind in ("state", "intent", "ramdir"):
            suffix = {"state": ".json", "intent": ".intent.json", "ramdir": ""}[kind]
            if posixpath.basename(fields[0]) == name + suffix:
                related.add(row)
    return related


def _join(document, retained_intent=None):
    _shape(document, {"binding", "recorded_owned", "before", "after"}, "witness document")
    binding = _binding(document["binding"])
    owned = _recorded(document["recorded_owned"])
    before_doc = document["before"]
    views = _LEGACY_VIEWS if type(before_doc) is dict and before_doc.keys() == _LEGACY_VIEWS else _VIEWS
    before, before_containers, before_proc, before_namespace = _inventory(before_doc, binding, views)
    after, after_containers, after_proc, after_namespace = _inventory(document["after"], binding, views)
    if before_namespace != after_namespace:
        raise ValueError("observer PID namespace changed")

    name, attempt, cid = (binding[key] for key in ("container_name", "attempt_id", "container_id"))
    linked = ({cid} if cid is not None else set()) | {row[1] for row in owned if row[0] == "container"}
    if cid is not None and ("container", cid) not in owned:
        raise ValueError("known container is missing from the custody record")
    native_before = {row for row, (n, a) in before_containers.items()
                     if n == name and a == attempt and (cid is None or row[1] == cid)}
    linked.update(row[1] for row in native_before)
    linked.update(row[1] for row, (n, a) in after_containers.items() if n == name and a == attempt)
    controls = before - owned - native_before - _associated(before, before_proc, linked, name)
    controls.update(before_containers.keys() - native_before)
    if not controls:
        raise ValueError("missing unrelated before inventory")

    after_only = after - before
    residuals = (owned & after) | after_containers.keys() | _associated(after, after_proc, linked, name)
    # New daemon and filesystem entries in the serial observation window
    # have unknown custody. An unrelated PID birth or PID reuse is ordinary.
    residuals.update(row for row in after_only if row[0] != "pid")
    if retained_intent is not None:
        intent = _identity("intent", (retained_intent,))
        expected = ("intent", posixpath.join(posixpath.dirname(retained_intent), name + ".intent.json"))
        if intent != expected or intent not in owned or intent not in after:
            raise ValueError("retained intent is not the recorded anchor")
        residuals.remove(intent)
    missing = controls - after
    return {
        "binding": binding, "phase": "retained_intent" if retained_intent is not None else "final",
        "settled": not residuals and not missing,
        "recorded_owned": sorted(owned), "owned_before": sorted(owned & before),
        "residuals": sorted(residuals), "missing_unrelated": sorted(missing),
        "unrelated_survivors": sorted(controls & after), "after_only": sorted(after_only),
    }


def _plant_fixtures():
    attempt, cid = "a" * 32, "a" * 64
    name, boot = "srf-dk-fixture", "a" * 8 + "-aaaa-aaaa-aaaa-" + "a" * 12
    scope = f"/system.slice/docker-{cid}.scope"
    base = {key: [] for key in _VIEWS}
    base["proc"] = [{"boot_id": boot, "pid_namespace": "ns-control", "pid": 1, "start_ticks": 5, "scope": None}]
    container = {"id": cid, "name": name, "attempt_id": attempt}
    process = {"boot_id": boot, "pid_namespace": "ns-control", "pid": 2, "start_ticks": 6, "scope": None}
    plants = {
        "container": (dict.fromkeys(_CONTAINER_VIEWS, container), ("container", cid)),
        "volume": ({"volumes": ["fixture-volume", "local"]}, ("volume", "fixture-volume", "local")),
        "network": ({"networks": ["b" * 64, "fixture-net"]}, ("network", "b" * 64, "fixture-net")),
        "endpoint": ({"endpoints": ["b" * 64, cid, "c" * 64]}, ("endpoint", "b" * 64, cid, "c" * 64)),
        "veth": ({"veths": [8, "02:00:00:00:00:01"]}, ("veth", 8, "02:00:00:00:00:01")),
        "netns": ({"netns": ["/run/docker/netns/fixture", "net:[42]"]},
                  ("netns", "/run/docker/netns/fixture", "net:[42]")),
        "scope": ({"scopes": [scope, "b" * 32]}, ("scope", scope, "b" * 32)),
        "pid": ({"proc": process}, ("pid", boot, 2, 6)),
        "state": ({"state": [f"/fixture/native-state/{name}.json"]}, ("state", f"/fixture/native-state/{name}.json")),
        "intent": ({"intent": [f"/fixture/native-state/{name}.intent.json"]}, ("intent", f"/fixture/native-state/{name}.intent.json")),
        "ramdir": ({"ramdir": [f"/fixture/ram/{name}"]}, ("ramdir", f"/fixture/ram/{name}")),
        "payload": ({"payload": ["/fixture/profile/exchange/residual"]}, ("payload", "/fixture/profile/exchange/residual")),
    }
    doc = {
        "binding": {"attempt_id": attempt, "container_name": name, "container_id": cid,
                    "generation": 1, "reservation_id": "fixture-reservation"},
        "recorded_owned": [list(identity) for _, identity in plants.values()],
        "before": copy.deepcopy(base), "after": base,
    }
    return doc, plants


def _self_check():
    nominal, plants = _plant_fixtures()
    if not _join(nominal)["settled"]:
        return sorted(plants)
    missed = []
    for kind, (rows, identity) in plants.items():
        planted = copy.deepcopy(nominal)
        for view, row in rows.items():
            planted["after"][view].append(row)
        report = _join(planted)
        if report["settled"] or report["residuals"] != [identity] or report["missing_unrelated"]:
            missed.append(kind)
    return sorted(missed)


def reconcile(document, *, retained_intent=None):
    """Return a fail-closed verdict from saved, independently collected inventories."""
    try:
        missed = _self_check()
        if missed:
            return {"settled": False, "verdict": "held_unknown", "missed_plants": missed}
        report = _join(document, retained_intent)
    except (ValueError, TypeError) as exc:
        return {"settled": False, "verdict": "held_unknown", "error": str(exc)}
    return {**report, "verdict": "settled" if report["settled"] else "held_unknown", "missed_plants": []}


def _unique_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON field: {key}")
        obj[key] = value
    return obj


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog='See the module docstring for the inventory format.')
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--retained-intent", help="exact recorded WAL anchor for the pre-removal sample")
    args = parser.parse_args(argv)
    try:
        with args.inventory.open(encoding="utf-8") as stream:
            document = json.load(stream, object_pairs_hook=_unique_json)
        report = reconcile(document, retained_intent=args.retained_intent)
    except (OSError, ValueError, RecursionError) as exc:
        report = {"settled": False, "verdict": "held_unknown", "error": str(exc)}
    print(json.dumps(report, sort_keys=True))
    return 0 if report["settled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
