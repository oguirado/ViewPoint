# SPDX-License-Identifier: AGPL-3.0-only
"""Build, verify or query a private workflow graph."""

import argparse
from contextlib import suppress
import json
import os
from pathlib import Path
import stat
import tempfile

from segment.provider import REPORT
from segment.recording_policy import RecordingPolicy, add_policy_options
from source.records import canonical, digest

from . import build_graph
from .evidence import LIVE_PARKED, require


GRAPH = "workflow_graph.json"


def compare(directory, data):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(GRAPH, flags, dir_fd=directory), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or stream.read(len(data) + 1) != data:
            raise ValueError("workflow graph disagrees with replay")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(root, data, check, *, policy=None):
    if not check:
        root.mkdir(mode=0o700, exist_ok=True)
    if policy is not None:
        policy.directory(root, private=True)
        policy.check_epoch()
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if check:
            compare(directory, data)
            return
        try:
            compare(directory, data)
        except FileNotFoundError:
            with tempfile.NamedTemporaryFile(dir=root) as staged:
                staged.write(data)
                staged.flush()
                os.fsync(staged.fileno())
                if policy is not None:
                    policy.check_epoch()
                with suppress(FileExistsError):
                    os.link(Path(staged.name).name, GRAPH, src_dir_fd=directory, dst_dir_fd=directory)
                compare(directory, data)
        os.fsync(directory)
    finally:
        os.close(directory)
    sync_dir(root.parent)


def inventory_reference(manifest_path, ref, frame_index):
    return {"path": str(manifest_path.parent / "gui" / REPORT), "ref": ref, "pointer": f"/frames/{frame_index}"}


def inventory_witness(occurrence, inventories, paths):
    """Read the selected occurrence's inventory row from the verified replay."""
    segment, frame_index = occurrence["witness"]["segment"], occurrence["witness"]["frame"]
    inventory = inventories[segment]
    pin = inventory["manifest_sha256"]
    manifest_path = paths[pin]
    report = inventory["report"]
    frame = report["frames"][frame_index]
    source = frame["source"]
    png_sha = source["png_sha256"]
    witness = {
        "occurrence": occurrence,
        "manifest": {"path": str(manifest_path), "sha256": pin},
        "png": {"path": str(manifest_path.parent / "w1" / "artifacts" / f"{png_sha}.png"), "sha256": png_sha},
        "inventory": inventory_reference(manifest_path, inventory["ref"], frame_index),
        "screen": frame["screen"], "elements": frame["elements"], "surfaces": frame["surfaces"],
        "ocr_reason": report["ocr"]["reason"],
    }
    return witness, source


def occurrence_lookup(graph, manifests, occurrence_id):
    """Select one occurrence by ID without requiring an edge."""
    matches = [row for row in graph["occurrences"] if row["id"] == occurrence_id]
    require(matches, f"no verified occurrence for {occurrence_id!r}")
    require(len(matches) == 1, f"ambiguous occurrence for {occurrence_id!r}")
    inventories = {row["segment"]: row for row in graph["inventory_reports"]}
    paths = {pin: path.absolute() for path, pin in manifests}
    witness, _ = inventory_witness(matches[0], inventories, paths)
    return {"origin": "fixture", "visibility": "private", "promotion": False, "action": "unknown", **witness}


def transition_lookup(graph, manifests, before, after):
    """Resolve an ordered edge and its witnesses from a verified fixture replay."""
    matches = [row for row in graph["transitions"] if (row["before"], row["after"]) == (before, after)]
    require(matches, f"no verified transition for {before!r} -> {after!r}")
    require(len(matches) == 1, f"ambiguous transition for {before!r} -> {after!r}")
    edge = matches[0]

    domain = (edge["session"], edge["epoch"])
    occurrences = {row["id"]: row for row in graph["occurrences"] if (row["session"], row["epoch"]) == domain}
    inventories = {row["segment"]: row for row in graph["inventory_reports"]}
    paths = {pin: path.absolute() for path, pin in manifests}
    witnesses, sources = {}, {}
    for side in ("before", "after"):
        witnesses[side], sources[side] = inventory_witness(occurrences[edge[side]], inventories, paths)

    boundary = None
    boundary_sha = edge["witness"].get("inventory_boundary_sha256")
    if boundary_sha is not None:
        segment = occurrences[after]["witness"]["segment"]
        require(occurrences[before]["witness"]["segment"] == segment, "inventory boundary crosses a cut")
        candidates = [(index, row) for index, row in enumerate(inventories[segment]["report"]["boundaries"])
                      if row["before"] == sources["before"] and row["after"] == sources["after"]]
        require(len(candidates) == 1, "inventory boundary does not bind both occurrences")
        index, record = candidates[0]
        require(digest(canonical(record)) == boundary_sha, "inventory boundary digest disagrees with replay")
        boundary = {"path": witnesses["after"]["inventory"]["path"], "pointer": f"/boundaries/{index}",
                    "sha256": boundary_sha, "record": record}

    return {"origin": "fixture", "visibility": "private", "promotion": False,
            "transition": edge, "boundary": boundary, "witnesses": witnesses}


def screen_references(graph, manifests, selector):
    """Yield replayed occurrences and their sealed screen references in order."""
    occurrences = graph["occurrences"]
    require(len({row["id"] for row in occurrences}) == len(occurrences), f"ambiguous occurrence IDs in {selector}")
    inventories = {row["segment"]: row for row in graph["inventory_reports"]}
    paths = {pin: path.absolute() for path, pin in manifests}

    for row in occurrences:
        witness = row["witness"]
        inventory = inventories[witness["segment"]]
        pin = inventory["manifest_sha256"]
        path = paths[pin]
        ref = inventory_reference(path, inventory["ref"], witness["frame"])
        ref["pointer"] += "/screen"
        yield row, {"screen_id": row["screen_id"], "sha256": row["screen_sha256"],
                    "manifest": {"path": str(path), "sha256": pin}, "inventory": ref}


def timeline_lookup(graph, manifests):
    """List verified screen references and the IDs accepted by the lookup selectors."""
    rows = [
        {**{key: row[key] for key in ("id", "session", "epoch", "parent_ordinal", "pts", "time_base")},
         "screen_ref": ref}
        for row, ref in screen_references(graph, manifests, "timeline")
    ]
    return {
        "origin": "fixture", "visibility": "private", "promotion": False, "action": "unknown",
        "occurrences": rows, "starts_or_gaps": graph["starts_or_gaps"],
        "transitions": [{"before": row["before"], "after": row["after"]} for row in graph["transitions"]],
    }


def screens_lookup(graph, manifests):
    """Group identical screen records and retain their first witness and every occurrence."""
    screens = {}
    for row, ref in screen_references(graph, manifests, "screen inventory"):
        sha256 = ref["sha256"]
        if sha256 not in screens:
            screens[sha256] = {**ref, "occurrence_ids": []}
        screens[sha256]["occurrence_ids"].append(row["id"])
    return {
        "origin": "fixture", "visibility": "private", "promotion": False, "action": "unknown",
        "screens": list(screens.values()),
    }


def elements_lookup(graph, manifests):
    """List the sealed element observations for every occurrence in replay order."""
    inventories = {row["segment"]: row for row in graph["inventory_reports"]}
    paths = {pin: path.absolute() for path, pin in manifests}
    rows = []
    for occurrence in graph["occurrences"]:
        witness, _ = inventory_witness(occurrence, inventories, paths)
        inventory = witness["inventory"]
        elements = []
        for index, item in enumerate(witness["elements"]):
            record = item["record"]
            elements.append({
                "bbox": record["bbox"], "kind": record["kind"], "text": record["text"],
                "degraded_reason": record["degraded_reason"], "ocr_reason": item["ocr_reason"],
                "pointer": f"{inventory['pointer']}/elements/{index}",
            })
        rows.append({
            "occurrence_id": occurrence["id"], "session": occurrence["session"], "epoch": occurrence["epoch"],
            "manifest": witness["manifest"], "inventory": inventory,
            "degraded_reasons": witness["screen"]["degraded_reasons"], "elements": elements,
        })
    return {
        "origin": "fixture", "visibility": "private", "promotion": False, "action": "unknown",
        "occurrences": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs="*", type=Path)
    parser.add_argument("--pin", action="append", metavar="SHA256",
                        help="independent manifest digest, once per path in argument order")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--self-check", action="store_true", help="reopen inputs and compare the existing graph")
    lookup = parser.add_mutually_exclusive_group()
    lookup.add_argument("--transition", nargs=2, metavar=("BEFORE", "AFTER"),
                        help="reopen an ordered occurrence pair against the existing fixture graph")
    lookup.add_argument("--occurrence", metavar="ID",
                        help="reopen one occurrence against the existing fixture graph")
    lookup.add_argument("--timeline", action="store_true",
                        help="list occurrences and transition pairs against the existing fixture graph")
    lookup.add_argument("--screens", action="store_true",
                        help="list distinct screen records against the existing fixture graph")
    lookup.add_argument("--elements", action="store_true",
                        help="list reported elements by occurrence against the existing fixture graph")
    parser.add_argument("--live", action="store_true", help="request the parked live route")
    add_policy_options(parser)
    args = parser.parse_args(argv)
    if args.live:
        parser.exit(3, f"workflow graph refused: {LIVE_PARKED}\n")
    if not args.manifests or args.out is None:
        parser.error("manifests and --out are required")
    pins = args.pin if args.pin is not None else [path.stem for path in args.manifests]
    if len(pins) != len(args.manifests):
        parser.error("supply one --pin per manifest or use digest-named JSON manifests")
    try:
        policy = RecordingPolicy.from_args(args)
        output = args.out
        if policy is not None:
            output = policy.bank(output, existing=os.path.lexists(output))
            if os.path.lexists(output):
                policy.directory(output, private=True)
        manifests = list(zip(args.manifests, pins, strict=True))
        graph = build_graph(manifests, policy=policy)
        data = canonical(graph)
        is_lookup = (args.timeline or args.screens or args.elements
                     or args.transition is not None or args.occurrence is not None)
        publish(output, data, args.self_check or is_lookup, policy=policy)
        if args.transition is not None:
            result = transition_lookup(graph, manifests, *args.transition)
        elif args.occurrence is not None:
            result = occurrence_lookup(graph, manifests, args.occurrence)
        elif args.timeline:
            result = timeline_lookup(graph, manifests)
        elif args.screens:
            result = screens_lookup(graph, manifests)
        elif args.elements:
            result = elements_lookup(graph, manifests)
        else:
            result = {"schema": graph["schema"], "sha256": digest(data), "promotion": False}
        if is_lookup:
            result["graph_sha256"] = digest(data)
        if policy is not None:
            policy.check_epoch()
            result.update({key: graph[key] for key in (
                "schema", "profile", "origin", "visibility", "promotion", "recording_policy_sha256",
            )})
            if is_lookup:
                result["action"] = "unknown"
    except (KeyError, OSError, TypeError, ValueError, RuntimeError) as error:
        parser.exit(1, f"workflow graph refused: {error}\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
