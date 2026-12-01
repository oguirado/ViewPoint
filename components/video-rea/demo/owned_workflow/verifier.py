# SPDX-License-Identifier: AGPL-3.0-only
"""Hold the private fixture journal and independently reopen the observed run."""

from dataclasses import dataclass
from io import BytesIO
import json
import os
from secrets import choice

from PIL import Image

from source.proc import require_namespace
from source.records import canonical, digest
from workflow_graph.evidence import pinned, reopen_manifest, require

from .capture import archive_path, build_archive, capture, module
from .cuts import bound_clock, make_cuts, reopen_capture
from .package_facts import reopen_package


JOURNAL = "action-journal.json"
FACTS = "package-facts.json"
RECEIPT = "receipt.json"

# Reference RGB tiles rendered from the expected text with Pillow 10.2.0.
# These pins are independent of the application and captured frame digests.
TITLE_BOX = (8, 40, 152, 60)
CONTROLS_BOX = (8, 60, 152, 85)
PANEL_PINS = {
    "Start": (
        (23, 59, 92),
        "e52e6dc8cc953460688bf53b341e489bcae110b7a8b0cf2bb1dc9cd6e59dc9c9",
        "9ff8eab32159f5923016ecb26c7b89859f4bc4a2d7014d5d99562bb6d382a9d6",
    ),
    "Details": (
        (35, 87, 65),
        "4e59fa6ea6b95f3f051d207e41fb6a8578a8afdef47de219b1c97f08390d11d3",
        "d48c784d3b55c44fb06c352e4275d77ea80a3193a4f0617604ad98206064ed7b",
    ),
    "Options": (
        (108, 53, 81),
        "e7beb7a9b3a36d9befd4480505b7c8f52412bd207f5d14277a95c372e21117c3",
        "babaf887187edcba87b421e2f183f19e9dbfa197b30fad4ec6fa81d62d3a29b5",
    ),
}


@dataclass(frozen=True)
class Trial:
    inputs: bytes
    panels: tuple[str, ...]

    @classmethod
    def issue(cls):
        return choice((
            cls(b".1b2b2b", ("Start", "Start", "Details", "Start", "Options", "Start", "Options", "Start")),
            cls(b".2b1b1b", ("Start", "Start", "Options", "Start", "Details", "Start", "Details", "Start")),
        ))

    def persist(self, directory):
        with open(directory / JOURNAL, "xb", opener=private_file) as file:
            file.write(canonical({"inputs": self.inputs.decode("ascii"), "panels": self.panels}))


def private_file(path, flags):
    return os.open(path, flags, 0o600)


def verify_run(directory, manifest_pins, capture_sha256, trial):
    witness = reopen_capture(directory, capture_sha256)
    build_sha256 = witness["archive_sha256"]
    facts = reopen_package(archive_path(directory, build_sha256), build_sha256)
    manifest_paths = []
    position = 0
    for ordinal, pin in enumerate(manifest_pins):
        path = directory / f"cut-{ordinal}" / f"{pin}.json"
        manifest = reopen_manifest(path, pin)
        require((manifest["session"], manifest["epoch"], manifest["ordinal"]) ==
                (witness["session"], witness["epoch"], ordinal), "cut belongs to another captured run")
        clock = bound_clock(directory, manifest["clock"], witness)
        for sample in manifest["samples"]:
            require(position < len(clock.kept) and sample["parent_ordinal"] == clock.parents[position],
                    "cut omits or repeats a captured occurrence")
            position += 1
        manifest_paths.append(path)
    require(position == len(witness["frames"]), "cuts omit captured occurrences")
    graph_directory = directory / "graph"
    receipt = json.loads(module("workflow_graph", *manifest_paths, "--out", graph_directory, "--self-check"))
    graph = json.loads(pinned(graph_directory / "workflow_graph.json", receipt["sha256"]))
    verify_trial(directory, graph, facts, trial)
    return facts, receipt["sha256"]


def verify_trial(directory, graph, facts, trial):
    occurrences = graph["occurrences"]
    require(len(occurrences) == len(trial.panels) == len(trial.inputs) + 1,
            "fixture journal and occurrence counts disagree")
    observed = []
    for occurrence, panel in zip(occurrences, trial.panels, strict=True):
        cut = occurrence["witness"]["segment"]
        sha256 = occurrence["frame_sha256"]
        frame = pinned(directory / cut / "w1" / "artifacts" / f"{sha256}.png", sha256)
        background, title_sha256, controls_sha256 = PANEL_PINS[panel]
        with Image.open(BytesIO(frame)) as image:
            require(
                image.getpixel((0, 0)) == background
                and digest(image.crop(TITLE_BOX).tobytes()) == title_sha256
                and digest(image.crop(CONTROLS_BOX).tobytes()) == controls_sha256,
                "visible panel disagrees with verifier journal",
            )
        observed.append((panel, occurrence["state"], occurrence["id"]))
    require(len({state for _, state, _ in observed}) == len({(panel, state) for panel, state, _ in observed})
            == len(set(trial.panels)), "rendered panel repeats or branches disagree")

    declared = {(fact["from"], fact["action"], fact["to"]) for fact in facts["actions"]}
    transitions = set()
    exercised = set()
    for (before, _, source), (after, _, target), key in zip(observed[:-1], observed[1:], trial.inputs, strict=True):
        if key == ord("."):
            require(before == after, "observation changed the visible panel")
        else:
            exercised.add((before, chr(key), after))
            transitions.add((source, target))
    require(declared == exercised, "literal action declarations disagree with verifier journal")
    edges = [(edge["before"], edge["after"]) for edge in graph["transitions"]]
    require(len(edges) == len(transitions) and set(edges) == transitions and
            all(edge["action"] == "unknown" for edge in graph["transitions"]),
            "video graph transitions disagree with verifier journal")


def exercise(directory, custody):
    require_namespace()
    directory, custody = directory.resolve(), custody.resolve()
    require(not (directory == custody or directory in custody.parents or custody in directory.parents),
            "verifier custody and output must have disjoint paths")
    directory.mkdir(mode=0o700)
    custody.mkdir(mode=0o700)
    trial = Trial.issue()
    archive_sha256 = build_archive(directory)
    capture_sha256 = capture(directory, archive_sha256, trial.inputs)
    manifests = make_cuts(directory, capture_sha256)
    module("workflow_graph", *manifests, "--out", directory / "graph")
    manifest_pins = [path.stem for path in manifests]
    facts, graph_sha256 = verify_run(directory, manifest_pins, capture_sha256, trial)
    trial.persist(custody)
    facts_bytes = canonical(facts)
    (directory / FACTS).write_bytes(facts_bytes)
    receipt = {
        "schema": "rea.owned_workflow.fixture_receipt/v1",
        "origin": "fixture", "visibility": "private", "promotion": False,
        "archive_sha256": archive_sha256, "capture_sha256": capture_sha256,
        "manifest_sha256": manifest_pins, "graph_sha256": graph_sha256,
        "package_facts_sha256": digest(facts_bytes),
    }
    (directory / RECEIPT).write_bytes(canonical(receipt))
    return receipt
