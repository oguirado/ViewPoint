# SPDX-License-Identifier: AGPL-3.0-only
"""Read a workflow graph from pinned committed REA cuts."""

from pathlib import Path

from segment.recording_policy import RECORDING
from source.records import canonical, digest

from .evidence import ParentClock, coordinate, reopen_cut, reopen_manifest, require


SCHEMA = "rea.workflow_graph/v1"


def build_graph(manifests, *, policy=None):
    """Build the graph from an iterable of (manifest path, SHA-256 pin) pairs."""
    cuts = []
    orders, cut_ids = set(), set()
    bank = None
    if policy is not None:
        policy.check_epoch()
    for path, sha256 in manifests:
        path = Path(path)
        manifest = reopen_manifest(path, sha256, policy)
        if policy is not None:
            path = policy.directory(path.parent) / path.name
            require(bank is None or path.parent.parent == bank, "mixed recording banks")
            bank = path.parent.parent
            require(manifest["id"] == path.parent.name, "recording cut path disagrees with manifest")
        order = (manifest["session"], manifest["epoch"], manifest["ordinal"])
        require(order not in orders and manifest["id"] not in cut_ids, "conflicting cut replay")
        orders.add(order)
        cut_ids.add(manifest["id"])
        cuts.append((order, path, sha256, manifest))
    require(cuts, "no committed segment manifests")
    cuts.sort(key=lambda cut: cut[0])
    if policy is not None:
        approved_cuts = policy.record["cuts"]
        require([(order[2], manifest["id"]) for order, _, _, manifest in cuts]
                == [(index, cut["id"]) for index, cut in enumerate(approved_cuts)],
                "manifests do not cover the ordered approved recording cuts")

    clocks = {}
    inventories, inventory_reports, nodes = [], [], {}
    occurrences, transitions, starts_or_gaps = [], [], []
    seen, external_predecessors = set(), set()
    previous_cut = previous = None
    for order, path, manifest_sha, manifest in cuts:
        domain = order[:2]
        clock_pins = manifest["clock"]
        clock_key = (path.parent.parent, digest(canonical(clock_pins)))
        if clock_key not in clocks:
            clocks[clock_key] = ParentClock.reopen(path.parent.parent, clock_pins)
        clock = clocks[clock_key]
        approved = approved_cuts[order[2]] if policy is not None else None
        if approved is not None:
            require(approved_cuts[-1]["stop"] == len(clock.kept), "approved cuts do not cover retained clock")
        cut = reopen_cut(path, manifest, clock, policy, approved)
        report = cut.report
        inventories.append([manifest["id"], manifest["inventory"]])
        inventory_reports.append({
            "segment": manifest["id"], "manifest_sha256": manifest_sha,
            "ref": manifest["inventory"], "report": report,
        })
        same_domain = previous_cut is not None and previous_cut[0][:2] == domain
        boundary_gap = False
        if same_domain:
            prior_order, prior_pins, prior_cut = previous_cut
            require(order[2] == prior_order[2] + 1 and prior_pins == clock_pins
                    and cut.first == prior_cut.last + 1, "missing or unverified cut interval")
            require(prior_cut.masks == cut.masks, "privacy mask changed within an epoch")
            before = coordinate(*clock.kept[prior_cut.last][1:])
            after = coordinate(*clock.kept[cut.first][1:])
            boundary_gap = (after - before) * 1000 > min(prior_cut.sample_period_ms, cut.sample_period_ms)
        else:
            previous = None

        boundaries = {row["after"]["occurrence"]: row for row in report["boundaries"]}
        for index, (sample, frame) in enumerate(zip(manifest["samples"], report["frames"], strict=True)):
            if approved is not None:
                position = cut.first + index
                starts = (position == 0 or index in cut.gaps
                          or (index == 0 and (boundary_gap or approved["gap_before"])))
                require(sample["id"] == f"sample-{position}", "recording occurrence ID disagrees with replay")
                require(sample["prev"] == (None if starts else f"sample-{position - 1}"),
                        "recording predecessor disagrees with approved gaps")
            key = (*domain, sample["id"])
            require(key not in seen, "conflicting occurrence replay")
            seen.add(key)
            screen = frame["screen"]
            screen_sha = digest(canonical(screen))
            element_shas = screen["element_sha256"]
            require(element_shas == [digest(canonical(row["record"])) for row in frame["elements"]],
                    "invalid UI element witness")
            current = {
                **sample, "session": domain[0], "epoch": domain[1],
                "screen_id": screen["screen_id"], "screen_sha256": screen_sha,
                "frame_sha256": frame["source"]["png_sha256"],
            }
            state = current["state"]
            if state not in nodes:
                nodes[state] = {"id": state, "screens": [], "occurrences": []}
            node = nodes[state]
            node["screens"].append({"segment": manifest["id"], "screen_id": screen["screen_id"],
                                    "sha256": screen_sha})
            node["occurrences"].append(sample["id"])
            occurrences.append(current)

            chain_break = index == 0 and (boundary_gap or sample["prev"] is None)
            if previous is None or index in cut.gaps or chain_break:
                require(sample["prev"] is None or (previous is None and cut.first > 0),
                        "predecessor crosses an evidence gap")
                if sample["prev"] is not None:
                    external_predecessors.add((*domain, sample["prev"]))
                starts_or_gaps.append(sample["id"])
            else:
                require(sample["prev"] == previous["id"], "missing or conflicting predecessor")
                boundary = boundaries.get(index)
                if previous["state"] != state:
                    transition = {
                        "session": domain[0], "epoch": domain[1],
                        "before": previous["id"], "after": sample["id"],
                        "from": previous["state"], "to": state, "action": "unknown",
                        "scope": "within_cut" if index else "between_cuts",
                        "kind": "inventory_boundary" if boundary is not None else "visual_change",
                        "witness": {
                            "before": previous["witness"], "after": sample["witness"],
                            "before_sha256": previous["frame_sha256"], "after_sha256": current["frame_sha256"],
                        },
                    }
                    if boundary is not None:
                        transition["witness"]["inventory_boundary_sha256"] = digest(canonical(boundary))
                    transitions.append(transition)
            previous = current
        previous_cut = (order, clock_pins, cut)

    require(seen.isdisjoint(external_predecessors), "snapshot start names an internal predecessor")
    provenance = {"origin": "private", "profile": "offline_fixture", "visibility": "private", "promotion": False}
    if policy is not None:
        policy.check_epoch()
        provenance = {**RECORDING, "recording_policy_sha256": policy.sha256}
    return {
        "schema": SCHEMA, **provenance,
        "inventories": inventories, "inventory_reports": inventory_reports,
        "nodes": list(nodes.values()), "occurrences": occurrences,
        "transitions": transitions, "starts_or_gaps": starts_or_gaps,
    }
