# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the owned workflow inputs without executing the package."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from demo.owned_workflow.capture import MAX_INPUTS, RENDERER_VERSION, SIZE, archive_path
from demo.owned_workflow.cuts import bound_clock, reopen_capture
from demo.owned_workflow.package_facts import reopen_package
from demo.owned_workflow.verifier import CONTROLS_BOX, FACTS, JOURNAL, PANEL_PINS, RECEIPT, TITLE_BOX
from source.records import canonical
from workflow_graph import build_graph
from workflow_graph.__main__ import GRAPH
from workflow_graph.evidence import reopen_manifest

from ...kernel import MAX_JSON_BYTES, canonical_s, decode_json
from ...kernel.profiles import is_sha256
from ..evidence import MAX_RECORD, ReceiptPin, Refusal, digest, directory, read_pinned, require


OWNED_SCHEMA = "rea.owned_workflow.fixture_receipt/v1"
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
OWNED_SCOPE = {"origin": "fixture", "visibility": "private", "promotion": False}
RECEIPT_DIGESTS = ("archive_sha256", "capture_sha256", "graph_sha256", "package_facts_sha256")
CONTROLS = {
    "Start": "[1] Details   [2] Options",
    "Details": "Details panel   [b] Back",
    "Options": "Options panel   [b] Back",
}


@dataclass(frozen=True)
class JournalPin(ReceiptPin):
    """A verifier-custody pin issued for the specified owned fixture receipt."""

    fixture_receipt_sha256: str


def owned_receipt(pin):
    require(isinstance(pin, ReceiptPin) and is_sha256(pin.sha256), "invalid_fixture_pin")
    with directory(pin.root) as root:
        raw = read_pinned(root, RECEIPT, MAX_RECORD, pin.sha256)
    record = decode_json(raw, profile="S")
    require(type(record) is dict, "invalid_owned_receipt")
    require(all(record.get(k) == v for k, v in OWNED_SCOPE.items())
            and record["promotion"] is False, LIVE_PARKED)
    require(record.keys() == {"schema", *OWNED_SCOPE, *RECEIPT_DIGESTS, "manifest_sha256"}
            and record["schema"] == OWNED_SCHEMA and canonical_s(record) == raw
            and all(is_sha256(record.get(key)) for key in RECEIPT_DIGESTS), "invalid_owned_receipt")
    manifests = record["manifest_sha256"]
    require(type(manifests) is list and 0 < len(manifests) <= MAX_INPUTS + 1
            and all(map(is_sha256, manifests)) and len(set(manifests)) == len(manifests),
            "invalid_owned_manifest_pins")
    return record


def reopen_code(pin):
    receipt = owned_receipt(pin)
    root_path = Path(pin.root)
    facts = reopen_package(archive_path(root_path, receipt["archive_sha256"]), receipt["archive_sha256"])
    with directory(root_path) as root:
        retained = read_pinned(root, FACTS, MAX_RECORD, receipt["package_facts_sha256"])
    require(canonical_s(facts) == retained, "package_facts_replay_mismatch")
    return facts, receipt


def _layout(raw):
    """Recognize the fixture's visible panel and retain its measured layout."""
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        require(image.mode == "RGB" and image.size == SIZE, "unexpected_fixture_raster")
        background = image.getpixel((0, 0))
        title = digest(image.crop(TITLE_BOX).tobytes())
        controls = digest(image.crop(CONTROLS_BOX).tobytes())
        labels = [label for label, witness in PANEL_PINS.items() if (background, title, controls) == witness]
        if len(labels) != 1:
            return None
        label, = labels
        # Replay the fixture layout template with colors sampled from the PNG.
        # Full pixel equality is stronger than assigning geometry from either source or labels.
        regions = [
            {"bbox": [7, 8, 146, 25], "fill_rgb": image.getpixel((7, 8)), "text": [
                {"value": "Owned workflow", "origin": [13, 13], "fill_rgb": [255, 255, 255]},
            ]},
            {"bbox": [7, 39, 146, 47], "fill_rgb": image.getpixel((7, 39)), "text": [
                {"value": label, "origin": [13, 44], "fill_rgb": image.getpixel((7, 8))},
                {"value": CONTROLS[label], "origin": [13, 64], "fill_rgb": image.getpixel((7, 8))},
            ]},
        ]
        reference = Image.new("RGB", SIZE, background)
        drawing = ImageDraw.Draw(reference)
        for region in regions:
            x, y, width, height = region["bbox"]
            drawing.rectangle((x, y, x + width - 1, y + height - 1), fill=region["fill_rgb"])
            for text in region["text"]:
                drawing.text(tuple(text["origin"]), text["value"], fill=tuple(text["fill_rgb"]))
        if reference.tobytes() != image.tobytes():
            return None
        # Use JSON arrays for all serialized coordinates and colors.
        for region in regions:
            region["fill_rgb"] = list(region["fill_rgb"])
            for text in region["text"]:
                text["fill_rgb"] = list(text["fill_rgb"])
        return {
            "label": label, "layout": {
                "canvas": list(SIZE), "background_rgb": list(background), "regions": regions,
                "font": {"name": "Pillow default", "version": RENDERER_VERSION},
            },
            "title_rgb_sha256": title, "controls_rgb_sha256": controls,
        }


def reopen_video(pin):
    receipt = owned_receipt(pin)
    root_path = Path(pin.root)
    try:
        capture = reopen_capture(root_path, receipt["capture_sha256"])
    except AttributeError as error:
        # The owned reader's scope check expects a JSON object.
        raise Refusal("invalid_capture_witness") from error
    require(capture["archive_sha256"] == receipt["archive_sha256"]
            and capture["source"] == "zipapp_stdout_bgra" and capture["size"] == list(SIZE)
            and capture["renderer"] == {"name": "Pillow", "version": RENDERER_VERSION},
            "capture_build_mismatch")
    require(1 < len(capture["frames"]) <= MAX_INPUTS + 1, "invalid_capture_extent")
    manifests = []
    segments = {}
    clock_pins = None
    for ordinal, sha256 in enumerate(receipt["manifest_sha256"]):
        cut_id = f"cut-{ordinal}"
        path = root_path / cut_id / f"{sha256}.json"
        manifest = reopen_manifest(path, sha256)
        require((manifest["session"], manifest["epoch"], manifest["ordinal"], manifest["id"])
                == (capture["session"], capture["epoch"], ordinal, cut_id), "capture_cut_mismatch")
        if clock_pins is None:
            clock_pins = manifest["clock"]
            clock = bound_clock(root_path, clock_pins, capture)
        require(manifest["clock"] == clock_pins, "capture_clock_mismatch")
        manifests.append((path, sha256))
        segments[cut_id] = sha256
    graph = build_graph(manifests)
    graph_sha256 = receipt["graph_sha256"]
    with directory(root_path) as root:
        retained = read_pinned(root, f"graph/{GRAPH}", MAX_JSON_BYTES, graph_sha256)
    require(canonical(graph) == retained, "workflow_graph_replay_mismatch")
    occurrences = graph["occurrences"]
    require([row["parent_ordinal"] for row in occurrences] == clock.parents, "missing_capture_occurrence")

    reports = {row["segment"]: row["report"] for row in graph["inventory_reports"]}
    gaps = set(graph["starts_or_gaps"])
    states, timeline, unknowns = {}, [], []
    with directory(root_path) as root:
        for occurrence in occurrences:
            slot = occurrence["parent_ordinal"]
            occurrence_id, state_id = occurrence["id"], occurrence["state"]
            witness = occurrence["witness"]
            segment, sha256 = witness["segment"], occurrence["frame_sha256"]
            gap_before = slot > 0 and occurrence_id in gaps
            previous = timeline[-1] if timeline and not gap_before else None
            row = {
                "id": occurrence_id, "state_id": state_id, "session": occurrence["session"],
                "epoch": occurrence["epoch"], "ordinal": slot, "pts": occurrence["pts"],
                "time_base": occurrence["time_base"], "previous": occurrence["prev"],
                "gap_before": gap_before,
                "repeat_of": previous["id"] if previous and previous["state_id"] == state_id else None,
                "pixel_witness": {
                    **witness, "manifest_sha256": segments[segment], "png_sha256": sha256,
                    "bgra_sha256": clock.pixels[slot], "screen_sha256": occurrence["screen_sha256"],
                },
            }
            timeline.append(row)
            if reports[segment]["unavailable_regions"]:
                unknowns.append({"reason": "privacy_mask", "occurrence": occurrence_id})
                continue
            frame = read_pinned(root, f"{segment}/w1/artifacts/{sha256}.png", MAX_RECORD, sha256)
            visible = _layout(frame)
            if visible is None:
                unknowns.append({"reason": "unrecognized_visible_layout", "occurrence": occurrence_id})
                continue
            state = states.setdefault(state_id, {"id": state_id, **visible, "occurrences": []})
            state["occurrences"].append(occurrence_id)

    by_id = {row["id"]: row for row in timeline}
    transitions, alternatives = [], {}
    for edge in graph["transitions"]:
        before, after = by_id[edge["before"]], by_id[edge["after"]]
        require(not after["gap_before"] and after["previous"] == before["id"]
                and after["ordinal"] == before["ordinal"] + 1 and edge["action"] == "unknown",
                "edge_crosses_evidence_gap")
        transitions.append({**edge, "trigger": "unknown"})
        by_target = alternatives.setdefault(edge["from"], {})
        by_target.setdefault(edge["to"], []).append({"before": before["id"], "after": after["id"]})
    return {
        "graph_sha256": graph_sha256, "capture_sha256": receipt["capture_sha256"],
        "timeline": timeline, "states": list(states.values()), "transitions": transitions,
        "alternatives": [
            {"from": source, "choices": [{"to": target, "edges": edges} for target, edges in targets.items()]}
            for source, targets in alternatives.items() if len(targets) > 1
        ],
        "unknowns": unknowns + [
            {"reason": "evidence_gap", "occurrence": row["id"]} for row in timeline if row["gap_before"]
        ],
    }, receipt


def reopen_journal(pin, fixture_receipt_sha256):
    require(isinstance(pin, JournalPin) and is_sha256(pin.sha256), "invalid_journal_pin")
    require(pin.fixture_receipt_sha256 == fixture_receipt_sha256, "journal_fixture_mismatch")
    with directory(pin.root) as root:
        raw = read_pinned(root, JOURNAL, MAX_RECORD, pin.sha256)
    journal = decode_json(raw, profile="S")
    require(type(journal) is dict and journal.keys() == {"inputs", "panels"} and canonical_s(journal) == raw,
            "invalid_journal")
    inputs, panels = journal["inputs"], journal["panels"]
    require(type(inputs) is str and inputs.isascii() and 0 < len(inputs) <= MAX_INPUTS
            and type(panels) is list and all(type(panel) is str and panel in PANEL_PINS for panel in panels)
            and len(panels) == len(inputs) + 1, "invalid_journal")
    return journal
