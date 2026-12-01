# SPDX-License-Identifier: AGPL-3.0-only
"""Compile a pinned RFJ fixture specification into a reproducible source bundle."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from pprint import pformat
import stat
import sys
import zipfile


ROOT = Path(__file__).resolve().parent
SPEC_SCHEMA = "re.live_observe.fixture_spec/v1"
RECEIPT_SCHEMA = "re.live_observe.fixture_build_receipt/v1"
SCOPE = {"origin": "private_fixture", "profile": "offline_fixture",
         "visibility": "private", "promotion": False}
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
FONT_PIN = "076e14fa3c2bc3583662f26f518bc8fc18f26a7dda003f211217c5e630be0ed8"
TOOLCHAIN_PIN = "0040ab12a45412c1285288dea4ce6622a7fd5add90138ccdb116fe36f73b7569"
APPLICATION_PIN = "f2477e03fec1cfc7d6de5a2eab9e20a928e7917d9aae98a8335ecfd812ae4abe"
CANVAS = (160, 96)
MAX_BYTES = 1 << 20
ARCHIVE_NAME = "app.pyz"
RECEIPT_NAME = "receipt.json"
ZIP_TIME = (2000, 1, 1, 0, 0, 0)


class Refusal(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Refusal(reason)


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate_record_key")
    return result


def read(path, limit=MAX_BYTES):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        info = os.fstat(file.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "invalid_input_file")
        data = file.read(limit + 1)
        require(len(data) == info.st_size, "invalid_input_extent")
        return data


def is_pin(value):
    return (type(value) is str and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def pinned_record(path, pin, reason):
    require(is_pin(pin), reason)
    raw = read(path)
    require(digest(raw) == pin, reason)
    record = json.loads(raw, object_pairs_hook=unique_keys)
    require(type(record) is dict, "invalid_record")
    return record


def check_toolchain():
    require(sys.flags.isolated and sys.flags.no_site, "isolated_interpreter_required")
    lock = pinned_record(ROOT / "toolchain.json", TOOLCHAIN_PIN, "toolchain_pin_mismatch")
    require(sys.implementation.name == lock["implementation"]
            and list(sys.version_info[:3]) == lock["version"]
            and digest(read(Path(sys.executable).resolve(), 32 << 20)) == lock["executable_sha256"],
            "interpreter_pin_mismatch")
    stdlib = Path(os.__file__).parent
    for relative, pin in lock["stdlib_files"].items():
        require(digest(read(stdlib / relative)) == pin, "stdlib_pin_mismatch")
    for path, pin in lock["native_files"].items():
        require(digest(read(Path(path).resolve(), 32 << 20)) == pin, "native_library_pin_mismatch")


def approved_font():
    directory = ROOT / "assets"
    require(not directory.is_symlink() and {path.name for path in directory.iterdir()} == {"font.json"},
            "undeclared_asset")
    return pinned_record(directory / "font.json", FONT_PIN, "asset_pin_mismatch")


def vector(value, length):
    return type(value) is list and len(value) == length and all(type(item) is int for item in value)


def color(value):
    return vector(value, 3) and all(0 <= channel <= 255 for channel in value)


def fits(x, y, width, height):
    return (0 <= x < x + width <= CANVAS[0] and 0 <= y < y + height <= CANVAS[1])


def project_layout(layout, font, used_text):
    require(layout.keys() == {"canvas", "background_rgb", "regions", "font"}
            and vector(layout["canvas"], 2) and tuple(layout["canvas"]) == CANVAS
            and color(layout["background_rgb"]) and layout["font"] == font["font"], "invalid_layout")
    regions = layout["regions"]
    require(type(regions) is list and 0 < len(regions) <= 16, "invalid_layout_regions")
    for region in regions:
        require(region.keys() == {"bbox", "fill_rgb", "text"}
                and vector(region["bbox"], 4) and fits(*region["bbox"]) and color(region["fill_rgb"]),
                "invalid_layout_region")
        require(type(region["text"]) is list and len(region["text"]) <= 16, "invalid_layout_text")
        for entry in region["text"]:
            require(entry.keys() == {"value", "origin", "fill_rgb"}
                    and vector(entry["origin"], 2) and color(entry["fill_rgb"]), "invalid_layout_text")
            value = entry["value"]
            require(type(value) is str and value in font["masks"], "undeclared_text_asset")
            mask = font["masks"][value]
            x, y = entry["origin"]
            left, top = mask["offset"]
            require(fits(x + left, y + top, len(mask["rows"][0]) // 2, len(mask["rows"])),
                    "text_outside_canvas")
            used_text.add(value)
    return {"background_rgb": layout["background_rgb"], "regions": regions}


def state_token(value):
    return type(value) is str and 0 < len(value) <= 160 and value.isascii() and value.isprintable()


def resolve_visual(visual, font):
    require(type(visual["timeline"]) is list and 0 < len(visual["timeline"]) <= 33,
            "invalid_visual_timeline")
    occurrences = {}
    for ordinal, row in enumerate(visual["timeline"]):
        identifier = row["id"]
        require(state_token(identifier) and state_token(row["state_id"])
                and identifier not in occurrences and row["ordinal"] == ordinal,
                "invalid_visual_occurrence")
        occurrences[identifier] = row

    require(type(visual["states"]) is list and 0 < len(visual["states"]) <= len(occurrences),
            "invalid_visible_states")
    panels = {}
    used_text = set()
    for state in visual["states"]:
        identifier, label = state["id"], state["label"]
        require(state_token(identifier) and state_token(label) and identifier not in panels
                and label not in {panel["label"] for panel in panels.values()}, "invalid_visible_state")
        listed = state["occurrences"]
        require(type(listed) is list and listed and len(set(listed)) == len(listed)
                and all(occurrences.get(key, {}).get("state_id") == identifier for key in listed),
                "invalid_state_occurrence")
        panels[identifier] = {"label": label, **project_layout(state["layout"], font, used_text)}

    initial = visual["timeline"][0]["state_id"]
    require(initial in panels, "initial_layout_unavailable")
    return panels, occurrences, initial, {text: font["masks"][text] for text in sorted(used_text)}


def visual_edges(visual, occurrences):
    edges = {}
    for edge in visual["transitions"]:
        pair = edge["before"], edge["after"]
        before, after = (occurrences[key] for key in pair)
        require(pair not in edges and edge["action"] == "unknown" and edge["trigger"] == "unknown"
                and edge["from"] == before["state_id"] and edge["to"] == after["state_id"]
                and before["ordinal"] + 1 == after["ordinal"] and after["gap_before"] is False
                and after["previous"] == before["id"], "invalid_visual_edge")
        edges[pair] = {field: edge[field] for field in ("before", "after", "from", "to")}
    return edges


def action_key(value):
    return type(value) is str and len(value) == 1 and "!" <= value <= "~" and value != "."


def resolve_actions(spec, panels, occurrences):
    visual, facts, parents = spec["visual"], spec["static_facts"], spec["parents"]
    require(all(is_pin(parents.get(key)) for key in ("video", "code", "journal", "package_facts"))
            and is_pin(facts["archive_sha256"]) and is_pin(visual["graph_sha256"])
            and is_pin(visual["capture_sha256"]) and digest(canonical(facts)) == parents["package_facts"],
            "invalid_join_parent")
    declarations = {}
    for fact in facts["actions"]:
        key = fact["from"], fact["action"]
        require(action_key(key[1]) and key not in declarations, "invalid_action_declaration")
        declarations[key] = fact

    edges = visual_edges(visual, occurrences)
    remaining = set(edges)
    covered, actions = set(), {}
    require(isinstance(spec["links"], list) and spec["links"], "missing_action_links")
    for link in spec["links"]:
        transition = link["transition"]
        pair = transition["before"], transition["after"]
        source, target, action = transition["from"], transition["to"], link["action"]
        require(pair in remaining and transition == edges[pair] and source in panels and target in panels
                and link["occurrences"] == [occurrences[key] for key in pair], "invalid_action_occurrence")
        label = panels[source]["label"]
        declaration = declarations.get((label, action))
        require(action_key(action) and declaration is not None
                and declaration["to"] == panels[target]["label"] and link["span"] == declaration["span"],
                "unproved_action")
        require(link["member"] == facts["member"] and link["archive_sha256"] == facts["archive_sha256"]
                and link["graph_sha256"] == visual["graph_sha256"]
                and link["capture_sha256"] == visual["capture_sha256"]
                and link["package_facts_sha256"] == parents["package_facts"]
                and link["same_build_receipt_sha256"] == parents["video"]
                and link["journal"] == {"sha256": parents["journal"], "input_index": occurrences[pair[0]]["ordinal"]},
                "invalid_action_provenance")
        key = source, action.encode("ascii")
        require(actions.setdefault(key, target) == target, "ambiguous_action")
        remaining.remove(pair)
        covered.add((label, action))
    require(not remaining and covered == declarations.keys(), "incomplete_action_coverage")
    return actions


def model(spec, mode, font):
    require(spec.get("schema") == SPEC_SCHEMA and spec.get("promotion") is False
            and all(spec.get(key) == value for key, value in SCOPE.items()), "fixture_scope_required")
    require(spec.get("mode") == mode and spec.get("status") == "OK"
            and type(spec.get("rc")) is int and spec["rc"] == 0,
            "spec_not_admitted")
    panels, occurrences, initial, masks = resolve_visual(spec["visual"], font)
    actions = {}
    if mode == "joined":
        actions = resolve_actions(spec, panels, occurrences)
    else:
        require(spec["links"] == [] and spec["static_facts"] is None, "unsupported_video_only_actions")
    unknowns = spec["unknowns"]
    require(type(unknowns) is list and all(
        type(row) is dict and row.keys() <= {"reason", "occurrence"} and state_token(row.get("reason"))
        and ("occurrence" not in row or row["occurrence"] in occurrences) for row in unknowns
    ), "invalid_unresolved_behavior")
    labels = {identifier: panel["label"] for identifier, panel in panels.items()}
    layouts = {labels[identifier]: {key: value for key, value in panel.items() if key != "label"}
               for identifier, panel in panels.items()}
    transitions = {(labels[source], action): labels[target] for (source, action), target in actions.items()}
    return {
        "CANVAS": CANVAS, "INITIAL": labels[initial], "PANELS": layouts,
        "TRANSITIONS": transitions, "UNKNOWN_BEHAVIOR": unknowns,
    }, masks


def literals(data):
    header = '# SPDX-License-Identifier: AGPL-3.0-only\n"""Generated from pinned fixture inputs."""\n'
    assignments = [f"{name} = {pformat(value, width=96, sort_dicts=True)}" for name, value in data.items()]
    return (header + "\n\n" + "\n\n".join(assignments) + "\n").encode("utf-8")


def zipapp(source):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as target:
        for name, data in sorted(source.items()):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            target.writestr(info, data)
    return archive.getvalue()


def expected(mode, spec_path, spec_pin):
    check_toolchain()
    font = approved_font()
    spec = pinned_record(spec_path, spec_pin, "spec_pin_mismatch")
    values, masks = model(spec, mode, font)
    extras = set(spec) - {"schema", *SCOPE, "mode", "status", "rc", "parents", "outcomes",
                          "visual", "static_facts", "links", "unknowns"}
    require(not extras, "undeclared_spec_fields")
    application = read(ROOT / "application.py")
    require(digest(application) == APPLICATION_PIN, "application_template_pin_mismatch")
    source = {
        "__main__.py": application,
        "font.py": literals({"MASKS": masks}),
        "model.py": literals(values),
    }
    archive = zipapp(source)
    require(len(archive) <= MAX_BYTES, "build_extent")
    manifest = {name: digest(data) for name, data in source.items()}
    receipt = {
        "schema": RECEIPT_SCHEMA, **SCOPE, "mode": mode, "status": "OK",
        "spec_sha256": spec_pin, "toolchain_sha256": TOOLCHAIN_PIN, "font_sha256": FONT_PIN,
        "source": manifest, "source_sha256": digest(canonical(manifest)), "artifact_sha256": digest(archive),
    }
    return source, archive, canonical(receipt)


def publish(destination, source, archive, receipt):
    # Claim the fresh directory before writing. The last write is the receipt.
    destination.mkdir(mode=0o700)
    source_path = destination / "source"
    source_path.mkdir()
    for name, data in sorted(source.items()):
        (source_path / name).write_bytes(data)
    (destination / ARCHIVE_NAME).write_bytes(archive)
    (destination / RECEIPT_NAME).write_bytes(receipt)


def verify(destination, source, archive, receipt, receipt_pin):
    require(not destination.is_symlink() and
            {path.name for path in destination.iterdir()} == {"source", ARCHIVE_NAME, RECEIPT_NAME},
            "undeclared_bundle_member")
    source_path = destination / "source"
    require(not source_path.is_symlink() and {path.name for path in source_path.iterdir()} == source.keys(),
            "undeclared_source_member")
    retained = read(destination / RECEIPT_NAME)
    require(is_pin(receipt_pin) and digest(retained) == receipt_pin, "receipt_pin_mismatch")
    for name, data in sorted(source.items()):
        require(read(source_path / name) == data, "source_replay_mismatch")
    require(read(destination / ARCHIVE_NAME) == archive, "artifact_replay_mismatch")
    require(retained == receipt, "receipt_replay_mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("live")
    for command in ("build", "verify"):
        sub = commands.add_parser(command)
        sub.add_argument("--mode", choices=("joined", "video-only"), required=True)
        sub.add_argument("--spec", type=Path, required=True)
        sub.add_argument("--spec-sha256", required=True)
        sub.add_argument("--out", type=Path, required=True)
        if command == "verify":
            sub.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    if args.command == "live":
        print(f"{LIVE_PARKED}: live admission AUSENTE", file=sys.stderr)
        return 3
    try:
        source, archive, receipt = expected(args.mode, args.spec, args.spec_sha256)
        if args.command == "build":
            publish(args.out, source, archive, receipt)
        else:
            verify(args.out, source, archive, receipt, args.receipt_sha256)
    except Refusal as error:
        print(error, file=sys.stderr)
        return 3
    except (KeyError, OSError, OverflowError, RecursionError, TypeError, ValueError):
        print("fixture_input_or_output_unavailable", file=sys.stderr)
        return 3
    print(digest(receipt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
