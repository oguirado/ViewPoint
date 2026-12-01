# SPDX-License-Identifier: AGPL-3.0-only
"""Frozen reference pixels for an arrow pointer on synthetic RAM frames.

The bank is drawn here from explicit layers and frozen into ARROW_BANK.json.
Every expected value -- the rasterised frame, the pointer-free reference bytes,
the sprite support, the confusing pixels and the usable-pixel mask -- is derived
from those drawing layers by this module. Nothing is read from a detector, from
a recorded capture or from an external asset: the cases are independently drawn
fixture material only.

A pointer case may only differ from its clean reference on the pixels the
pointer sprite actually paints. Everything else is content, and the reference
is the same buffer with the pointer layers left out. That makes a moved gold box
or an edited reference pixel visible instead of being absorbed by a mask.

Live capture is refused here. The permitted capture mode describes a fixture
readback of a RAM framebuffer; the modes that would need a booted capsule, a
live desktop or a provider stream are recorded as AUSENTE and raise
LivePathRefused.

Acceptance is not a stored flag. A receipt only reaches ACCEPTED when it names
the worker, the command, the candidate and bank digests, and the commit that
holds these exact bytes; the named object's type is checked to be a commit
before its payload is read back with git and its digest recomputed here, so
neither a tree nor a revision that does not carry the frozen bank can bind it.
Both reads disable replacement refs, so a local `refs/replace` entry cannot lend
a bankless commit the payload of another revision. Both reads also run git with
the inherited repository, configuration and attributes variables removed, so a
caller's GIT_DIR, work tree, index, object directory or alternate cannot answer
the readback out of another repository, and a caller's home, configuration
directory or injected configuration cannot decide what a name denotes.
Reopening recomputes the verdict and the downstream readback from
the receipt and rejects a stored verdict it did not derive. A null commit means
no validated worker receipt binds this candidate to a commit; it is not a weaker
ACCEPTED.
"""
import argparse
import ast
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

SCHEMA = "rea.segment.arrow_bank/v1"
UNIT = "L9_ARROW_REFERENCE_PIXELS_B32"
BANK_NAME = "ARROW_BANK.json"
DEFAULT_BANK = Path(__file__).with_name(BANK_NAME)

FRAME_WIDTH = 64
FRAME_HEIGHT = 48
PIXEL_FORMAT = "rgb24"
STRIDE = FRAME_WIDTH * 3
FRAME_BYTES = STRIDE * FRAME_HEIGHT

# The one frame geometry a fixture case may describe. The detector handoff is
# served from this block, so a case cannot smuggle oracle data through a
# metadata field by retyping it.
FRAME_GEOMETRY = {
    "width": FRAME_WIDTH,
    "height": FRAME_HEIGHT,
    "stride": STRIDE,
    "pixel_format": PIXEL_FORMAT,
    "source_origin_xy": [0, 0],
}

BANK_REPO_PATH = "components/video-rea/segment/cursor_bank/%s" % BANK_NAME
# Revision the surface was prepared from; a readback names the accepted commit
# instead as soon as a receipt binds the frozen bank.
SURFACE_CHECKOUT = "384252dbdb"
COMMIT_PATTERN = re.compile(r"\A[0-9a-f]{40}\Z")

POINTER_KIND = "pointer"
SHADOW_KIND = "silhouette"
GLYPH_KIND = "glyph"

CHAR_ROLES = {"#": "outline", "o": "fill", "x": "ink", "s": "shadow"}
ROLE_COLORS = {
    "surface": (18, 20, 24),
    "panel": (52, 56, 64),
    "gold": (214, 170, 48),
    "outline": (16, 16, 16),
    "fill": (248, 248, 248),
    "ink": (236, 238, 240),
    "shadow": (10, 10, 10),
}

TEMPLATES = {
    "arrow": (
        "#......",
        "##.....",
        "#o#....",
        "#oo#...",
        "#ooo#..",
        "#oooo#.",
        "#ooooo#",
        "#oo#oo#",
        "#o#.#o#",
        "##..#o#",
        "#....##",
    ),
    "glyph": (
        "..#..",
        "...#.",
        "#####",
        "...#.",
        "..#..",
    ),
    "silhouette": (
        "..###....",
        ".#####...",
        "#######..",
        "########.",
        ".#######.",
        "..#####..",
        "...#.#...",
        "...###...",
    ),
}

ARROW_HOTSPOT = (0, 0)

FIXTURE_CAPTURE_MODES = ("ram_frame_readback",)
LIVE_CAPTURE_MODES = ("live_ram_frame", "capsule_boot", "desktop_capture", "provider_stream")

# Vocabulary of contracts/loop9/loop9_geometry.schema.json (cursor_class).
CURSOR_CLASSES = (
    "arrow",
    "hand",
    "ibeam",
    "absent",
    "ambiguous",
    "unknown",
    "capture_excluded",
    "unobserved",
)

CASE_IDS = (
    "arrow_stationary_pair",
    "arrow_moving_pair",
    "arrow_like_text_glyph",
    "ambiguous_silhouette",
    "pointer_free_frame",
)

SITUATIONS = {
    "arrow_stationary_pair": "stationary_arrow",
    "arrow_moving_pair": "moving_arrow",
    "arrow_like_text_glyph": "arrow_like_text_glyph",
    "ambiguous_silhouette": "ambiguous_silhouette",
    "pointer_free_frame": "pointer_free_frame",
}

# Pixels are declared indistinguishable when every channel is this close to the
# silhouette colour, so neither colour nor geometry can separate the two shapes.
INDISTINGUISHABLE_DELTA = 12


class BankError(Exception):
    """A bank invariant is broken."""

    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__("%s: %s" % (code, detail) if detail else code)


class LivePathRefused(Exception):
    """A live capture was asked for on a fixture-only bank."""

    def __init__(self, mode):
        self.mode = mode
        super().__init__(
            "live_path_refused: capture mode %r has no fixture evidence; "
            "the live gate is AUSENTE" % (mode,)
        )


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("ascii")


def _pack(raw):
    return {
        "zlib_b64": base64.b64encode(zlib.compress(raw, 9)).decode("ascii"),
        "sha256": _sha(raw),
        "length": len(raw),
    }


def unpack(record):
    raw = zlib.decompress(base64.b64decode(record["zlib_b64"].encode("ascii")))
    if len(raw) != record["length"] or _sha(raw) != record["sha256"]:
        raise BankError("frame_bytes_not_recorded", "declared digest or length disagrees")
    return raw


def fill(kind, rect, role):
    return {"kind": kind, "paint": "fill", "rect": list(rect), "role": role}


def sprite(kind, xy, template):
    rows = TEMPLATES[template]
    return {
        "kind": kind,
        "paint": "sprite",
        "rect": [xy[0], xy[1], len(rows[0]), len(rows)],
        "template": template,
    }


def cells(layer, templates=None):
    """Absolute (x, y, role) painted by one drawing layer, clipped to the frame."""
    templates = TEMPLATES if templates is None else templates
    x, y, w, h = layer["rect"]
    if layer["paint"] == "fill":
        role = layer["role"]
        for dy in range(h):
            for dx in range(w):
                px, py = x + dx, y + dy
                if 0 <= px < FRAME_WIDTH and 0 <= py < FRAME_HEIGHT:
                    yield px, py, role
        return
    rows = templates[layer["template"]]
    for dy, row in enumerate(rows):
        for dx, char in enumerate(row):
            role = CHAR_ROLES.get(char)
            if role is None:
                continue
            px, py = x + dx, y + dy
            if 0 <= px < FRAME_WIDTH and 0 <= py < FRAME_HEIGHT:
                yield px, py, role


def composite(layers, templates=None, skip=()):
    """RGB24 buffer painted in layer order, optionally leaving kinds out."""
    buffer = bytearray(FRAME_BYTES)
    for layer in layers:
        if layer["kind"] in skip:
            continue
        for x, y, role in cells(layer, templates):
            offset = (y * FRAME_WIDTH + x) * 3
            buffer[offset:offset + 3] = bytes(ROLE_COLORS[role])
    return bytes(buffer)


def support(layers, kind, templates=None):
    return {
        (x, y) for layer in layers if layer["kind"] == kind
        for x, y, _ in cells(layer, templates)
    }


def neighbourhood(points):
    out = set()
    for x, y in points:
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                px, py = x + dx, y + dy
                if 0 <= px < FRAME_WIDTH and 0 <= py < FRAME_HEIGHT:
                    out.add((px, py))
    return out


def ambiguous_footprint(pointer, shadow):
    """Pixels of the merged pointer/shadow shape whose ownership pixels cannot settle."""
    if not pointer or not shadow:
        return set()
    merged = pointer | shadow
    near_pointer = neighbourhood(pointer) | pointer
    near_shadow = neighbourhood(shadow) | shadow
    return {p for p in merged if p in near_pointer and p in near_shadow}


def rgba(buffer, x, y):
    offset = (y * FRAME_WIDTH + x) * 3
    return tuple(buffer[offset:offset + 3])


def indistinguishable(frame_bytes, footprint):
    """Footprint pixels whose colour is within the delta of the shadow colour."""
    shadow = ROLE_COLORS["shadow"]
    return {
        (x, y) for x, y in footprint
        if max(abs(a - b) for a, b in zip(rgba(frame_bytes, x, y), shadow)) <= INDISTINGUISHABLE_DELTA
    }


def runs_of(points):
    rows = {}
    for x, y in points:
        rows.setdefault(y, []).append(x)
    runs = []
    for y in sorted(rows):
        row = sorted(rows[y])
        start = previous = row[0]
        for x in row[1:]:
            if x == previous + 1:
                previous = x
                continue
            runs.append([y, start, previous + 1])
            start = previous = x
        runs.append([y, start, previous + 1])
    return runs


def points_of_runs(runs):
    out = set()
    for y, start, end in runs:
        for x in range(start, end):
            out.add((x, y))
    return out


def _coords(points):
    return [[x, y] for x, y in sorted(points, key=lambda p: (p[1], p[0]))]


def _frame_rect(points):
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return [min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1]


def base_layers():
    """Static content shared by every drawn case."""
    return [
        fill("background", (0, 0, FRAME_WIDTH, FRAME_HEIGHT), "surface"),
        fill("panel", (8, 8, 48, 32), "panel"),
        fill("gold_box", (24, 16, 12, 10), "gold"),
    ]


def frame_block():
    """A fresh copy of the frozen frame geometry, the only one a case may carry."""
    block = dict(FRAME_GEOMETRY)
    block["source_origin_xy"] = list(FRAME_GEOMETRY["source_origin_xy"])
    return block


def case_frames(case_id):
    """The drawing layers of each frame, as frozen data."""
    base = base_layers()
    if case_id == "arrow_stationary_pair":
        return {"a": base + [sprite(POINTER_KIND, (14, 12), "arrow")],
                "b": base + [sprite(POINTER_KIND, (14, 12), "arrow")]}
    if case_id == "arrow_moving_pair":
        return {"a": base + [sprite(POINTER_KIND, (14, 12), "arrow")],
                "b": base + [sprite(POINTER_KIND, (20, 18), "arrow")]}
    if case_id == "arrow_like_text_glyph":
        glyph = base + [sprite(GLYPH_KIND, (44, 30), "glyph")]
        return {"a": glyph, "b": list(glyph)}
    if case_id == "ambiguous_silhouette":
        merged = base + [sprite(SHADOW_KIND, (30, 22), "silhouette"),
                         sprite(POINTER_KIND, (26, 20), "arrow")]
        return {"a": merged, "b": [dict(layer) for layer in merged]}
    if case_id == "pointer_free_frame":
        return {"a": base, "b": [dict(layer) for layer in base]}
    raise BankError("case_unknown", case_id)


def case_class(case_id):
    if case_id in ("arrow_stationary_pair", "arrow_moving_pair"):
        return "arrow", True
    if case_id == "ambiguous_silhouette":
        return "ambiguous", False
    return "absent", True


def _frame_record(case_id, frame_id, layers, classifiable):
    frame = composite(layers)
    reference = composite(layers, skip=(POINTER_KIND,))
    pointer = support(layers, POINTER_KIND)
    shadow = support(layers, SHADOW_KIND)
    glyph = support(layers, GLYPH_KIND)
    footprint = ambiguous_footprint(pointer, shadow)
    faint = indistinguishable(frame, footprint)
    usable = {
        (x, y) for y in range(FRAME_HEIGHT) for x in range(FRAME_WIDTH)
    } - pointer - footprint
    anchor = None
    for layer in layers:
        if layer["kind"] == POINTER_KIND:
            anchor = [layer["rect"][0], layer["rect"][1]]
    hotspot = None if anchor is None else [anchor[0] + ARROW_HOTSPOT[0], anchor[1] + ARROW_HOTSPOT[1]]
    runs = runs_of(usable)
    return {
        "frame_id": frame_id,
        "layers": layers,
        "layers_sha256": _sha(canonical(layers)),
        "bytes": _pack(frame),
        "pointer_free_reference": _pack(reference),
        "pointer": {
            "anchor_xy": anchor,
            "bbox_xywh": _frame_rect(pointer) if pointer else None,
            "hotspot_xy": hotspot,
            "classifiable": classifiable,
            "support": _coords(pointer),
            "support_count": len(pointer),
        },
        "confusing": {
            "glyph_ink": _coords(glyph),
            "ambiguous_footprint": _coords(footprint),
            "indistinguishable": _coords(faint),
        },
        "usable_mask": {
            "runs": runs,
            "count": len(usable),
            "sha256": _sha(canonical(runs)),
        },
    }


def build_case(case_id):
    frames = case_frames(case_id)
    cursor_class, classifiable = case_class(case_id)
    records = [_frame_record(case_id, frame_id, layers, classifiable)
               for frame_id, layers in sorted(frames.items())]
    first, last = records[0]["pointer"]["hotspot_xy"], records[-1]["pointer"]["hotspot_xy"]
    delta = [0, 0] if first is None or last is None else [last[0] - first[0], last[1] - first[1]]
    return {
        "case_id": case_id,
        "situation": SITUATIONS[case_id],
        "origin": "fixture",
        "promotion": False,
        "provenance": "independently_drawn",
        "capture_mode": FIXTURE_CAPTURE_MODES[0],
        "cursor_class": cursor_class,
        "frame": frame_block(),
        "motion": {"delta_xy": delta, "stationary": delta == [0, 0]},
        "frames": records,
    }


def sprite_block():
    rows = TEMPLATES["arrow"]
    painted = sum(1 for row in rows for char in row if char in CHAR_ROLES)
    return {
        "name": "arrow",
        "width": len(rows[0]),
        "height": len(rows),
        "hotspot_offset_xy": list(ARROW_HOTSPOT),
        "painted_cells": painted,
        "template_sha256": _sha(canonical({name: list(rows) for name, rows in TEMPLATES.items()})),
    }


def build_bank():
    bank = {
        "schema": SCHEMA,
        "unit": UNIT,
        "capture": {
            "permitted_modes": list(FIXTURE_CAPTURE_MODES),
            "refused_modes": list(LIVE_CAPTURE_MODES),
            "live_gate": "AUSENTE",
            "origin": "fixture",
            "promotion": False,
        },
        "templates": {name: list(rows) for name, rows in TEMPLATES.items()},
        "sprite": sprite_block(),
        "cases": [build_case(case_id) for case_id in CASE_IDS],
        "acceptance": {
            "state": "OPEN",
            "reason": "worker_receipt_absent",
            "receipt": None,
        },
        "downstream_readback": {
            "bank_path": BANK_REPO_PATH,
            "checkout": SURFACE_CHECKOUT,
            "commit": None,
            "candidate_sha256": None,
            "bank_sha256": None,
            "state": "OPEN",
        },
    }
    refresh_candidate_digest(bank)
    record_readback(bank)
    return bank


DIGEST_KEYS = ("schema", "capture", "templates", "sprite", "cases")


def candidate_digest(bank):
    return _sha(canonical({key: bank[key] for key in DIGEST_KEYS}))


def refresh_candidate_digest(bank):
    bank["candidate_sha256"] = candidate_digest(bank)
    return bank["candidate_sha256"]


MUTABLE_KEYS = ("acceptance", "downstream_readback")


def bank_sha(bank):
    """Digest of the frozen bank without its mutable receipt blocks, so it can be recorded."""
    payload = {key: value for key, value in bank.items() if key not in MUTABLE_KEYS}
    return _sha(freeze_text(payload).encode("utf-8"))


def repo_root(target=None):
    """The work tree holding the frozen bank, found by its own .git entry."""
    start = Path(DEFAULT_BANK if target is None else target).resolve()
    for candidate in (start.parent, *start.parent.parents):
        if (candidate / ".git").exists():
            return candidate
    raise BankError("repository_absent", str(start.parent))


# Every git read names its repository by path. These variables would override
# that name from the caller's environment, so they are dropped before git runs:
# an inherited GIT_DIR, work tree, index, object directory or alternate would
# otherwise answer the readback out of another repository, and an inherited
# configuration source could affect Git before it resolves the object.
GIT_SOURCE_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
    "GIT_CEILING_DIRECTORIES",
    "GIT_CONFIG",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_ATTR_NOSYSTEM",
    "XDG_CONFIG_HOME",
)
# A counted configuration (GIT_CONFIG_COUNT) arrives one key per index, so the
# names themselves cannot be listed here.
GIT_SOURCE_PREFIXES = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")


def git_environment():
    """Filter repository and config overrides for the raw cat-file readback.

    Pin global and system config, system attributes, replacement refs and
    optional locks. HOME is inherited. The readback asks for the object type
    and stored blob bytes without applying working-tree filters.
    """
    env = {key: value for key, value in os.environ.items()
           if key not in GIT_SOURCE_VARIABLES
           and not key.startswith(GIT_SOURCE_PREFIXES)}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def object_type(reference, target=None):
    """The exact type git reports for `reference`, refused when it names nothing readable.

    `git cat-file blob <reference>:<path>` resolves `<reference>` whether it is a
    commit or the tree that commit points at, so the type is asked for separately
    and before any payload is read. Replacement refs are ignored, so a local
    `refs/replace` entry cannot change what the receipt's name denotes.
    """
    root = repo_root(Path(DEFAULT_BANK if target is None else target).resolve())
    if not isinstance(reference, str) or not reference.strip():
        raise BankError("commit_unreadable", "no revision named: %r" % (reference,))
    argv = ["git", "--no-replace-objects", "-C", str(root), "cat-file", "-t", reference]
    try:
        finished = subprocess.run(argv, stdout=subprocess.PIPE, env=git_environment(),
                                  stderr=subprocess.DEVNULL, check=False)
    except OSError as error:
        raise BankError("commit_unreadable", "%s: %s" % (reference, error))
    if finished.returncode != 0:
        raise BankError("commit_unreadable", "%s names no readable object" % (reference,))
    return finished.stdout.decode("ascii", "replace").strip()


def commit_bank_sha(commit, target=None):
    """Frozen-bank digest of the bytes committed at `commit`, read back from git.

    The receipt names a revision; the bank is read from that revision rather than
    trusted from the receipt, so only a commit that really holds the frozen
    payload can bind it. The name must be the full object name, because an
    abbreviation or a symbolic name is resolved by whatever repository state the
    reader happens to have, and a tree, a blob or a tag holding the same path is
    refused: a downstream reader resolving the recorded value would otherwise
    land on an object that is not the accepted revision. Replacement refs are
    ignored for the same reason: a local `refs/replace` entry would otherwise
    answer with another revision's payload under the accepted name.
    """
    path = Path(DEFAULT_BANK if target is None else target).resolve()
    if not isinstance(commit, str) or not COMMIT_PATTERN.match(commit):
        raise BankError("commit_unidentified", "%r is not a full object name" % (commit,))
    kind = object_type(commit, path)
    if kind != "commit":
        raise BankError("commit_object_not_a_commit",
                        "%s is a %s, not a commit" % (commit, kind))
    root = repo_root(path)
    relative = path.relative_to(root).as_posix()
    argv = ["git", "--no-replace-objects", "-C", str(root),
            "cat-file", "blob", "%s:%s" % (commit, relative)]
    try:
        finished = subprocess.run(argv, stdout=subprocess.PIPE, env=git_environment(),
                                  stderr=subprocess.DEVNULL, check=False)
    except OSError as error:
        raise BankError("commit_unreadable", "%s: %s" % (commit, error))
    if finished.returncode != 0:
        raise BankError("commit_unreadable", "%s holds no %s" % (commit, relative))
    try:
        committed = json.loads(finished.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise BankError("commit_unreadable", "%s: %s" % (commit, error))
    if not isinstance(committed, dict):
        raise BankError("commit_unreadable", "%s: bank is not an object" % commit)
    return bank_sha(committed)


def _unset(value):
    """True for a missing, non-textual or blank receipt field."""
    return not isinstance(value, str) or not value.strip()


def acceptance_receipt(bank):
    """The stored receipt, or None when the acceptance block is absent or malformed."""
    acceptance = bank.get("acceptance")
    return acceptance.get("receipt") if isinstance(acceptance, dict) else None


def receipt_problem(bank, read_commit_sha=None):
    """First reason the worker receipt fails to bind these bytes, or None when it does.

    The named object's type and its payload are both asked of git in the same
    readback, and the digest is recomputed here, before any reader is consulted.
    An injected `read_commit_sha` therefore can only add a check: it can never
    stand in for the readback, so a receipt naming a commit that does not hold
    the frozen bank stays OPEN however the reader answers.
    """
    receipt = acceptance_receipt(bank)
    if not isinstance(receipt, dict):
        return "worker_receipt_absent"
    if _unset(receipt.get("worker")):
        return "worker_unidentified"
    if _unset(receipt.get("command")):
        return "command_unrecorded"
    if receipt.get("tests_passed") is not True:
        return "tests_not_passed"
    commit = receipt.get("commit")
    if not isinstance(commit, str) or not COMMIT_PATTERN.match(commit):
        return "commit_unidentified"
    if receipt.get("candidate_sha256") != bank.get("candidate_sha256"):
        return "candidate_digest_mismatch"
    if receipt.get("bank_sha256") != bank_sha(bank):
        return "bank_digest_mismatch"
    try:
        committed = commit_bank_sha(commit)
    except BankError as error:
        return error.code
    if committed != bank_sha(bank):
        return "commit_bank_digest_mismatch"
    if read_commit_sha is not None:
        try:
            injected = read_commit_sha(commit)
        except BankError as error:
            return error.code
        if injected != committed:
            return "commit_bank_digest_mismatch"
    return None


def bank_state(bank, read_commit_sha=None):
    """ACCEPTED needs a worker receipt that binds these exact bytes by commit; else OPEN."""
    return "OPEN" if receipt_problem(bank, read_commit_sha) else "ACCEPTED"


def acceptance_block(bank, read_commit_sha=None):
    """The verdict the receipt earns, recomputed rather than read from the bank."""
    problem = receipt_problem(bank, read_commit_sha)
    return {"state": "OPEN" if problem else "ACCEPTED",
            "reason": problem or "worker_receipt_accepted"}


def readback_for(bank, state):
    """The readback block for a verdict already derived, without reading the commit again."""
    receipt = acceptance_receipt(bank)
    commit = receipt["commit"] if state == "ACCEPTED" and receipt else None
    return {
        "bank_path": BANK_REPO_PATH,
        "checkout": commit[:12] if commit else SURFACE_CHECKOUT,
        "commit": commit,
        "candidate_sha256": bank.get("candidate_sha256"),
        "bank_sha256": bank_sha(bank),
        "state": state,
    }


def readback_block(bank, read_commit_sha=None):
    """The readback a downstream reader must reopen, recomputed from the receipt."""
    return readback_for(bank, bank_state(bank, read_commit_sha))


def record_readback(bank, read_commit_sha=None):
    """Record the digest and commit a downstream reader must reopen, not the verdict alone."""
    bank["downstream_readback"] = readback_block(bank, read_commit_sha)
    return bank["downstream_readback"]


def verdict_problem(bank, read_commit_sha=None):
    """First stored verdict or readback field that disagrees with its derivation, or None.

    The readback is derived from the verdict already computed, so a reopen reads
    the named commit once rather than asking the reader again for an answer it
    has no reason to change.
    """
    acceptance = bank.get("acceptance")
    if not isinstance(acceptance, dict):
        return "acceptance_absent"
    if set(acceptance) != {"state", "reason", "receipt"}:
        return "acceptance_fields_altered: %r" % (sorted(acceptance),)
    expected = acceptance_block(bank, read_commit_sha)
    for key in ("state", "reason"):
        if acceptance.get(key) != expected[key]:
            return "acceptance_%s_not_derived: stored %r recomputed %r" % (
                key, acceptance.get(key), expected[key])
    readback = bank.get("downstream_readback")
    if not isinstance(readback, dict):
        return "readback_absent"
    expected_readback = readback_for(bank, expected["state"])
    if set(readback) != set(expected_readback):
        return "readback_fields_altered: %r" % (sorted(readback),)
    for key in sorted(expected_readback):
        if readback.get(key) != expected_readback[key]:
            return "readback_%s_not_derived: stored %r recomputed %r" % (
                key, readback.get(key), expected_readback[key])
    return None


def accept(bank, receipt, read_commit_sha=None):
    """Record a worker receipt; nothing incomplete, unbound or uncommitted is ACCEPTED.

    The named commit is read back once and both the verdict and the readback are
    derived from that single read, so a reader whose second answer disagrees
    cannot leave a receipt saying ACCEPTED beside a readback saying OPEN. A first
    read that answers with a different payload stops the verdict at OPEN and
    records a null commit.
    """
    bank["acceptance"]["receipt"] = receipt
    block = acceptance_block(bank, read_commit_sha)
    bank["acceptance"]["state"] = block["state"]
    bank["acceptance"]["reason"] = block["reason"]
    bank["downstream_readback"] = readback_for(bank, block["state"])
    return block["state"]


def freeze_text(bank):
    return json.dumps(bank, sort_keys=True, indent=1) + "\n"


def write_bank(path=None, bank=None):
    path = Path(DEFAULT_BANK if path is None else path)
    bank = build_bank() if bank is None else bank
    path.write_bytes(freeze_text(bank).encode("utf-8"))
    return path, bank_sha(bank)


def reopen_bank(path=None, read_commit_sha=None):
    """A bank reopened from `path`, refused unless its stored verdict re-derives.

    The receipt's commit is verified in the repository that holds the frozen
    surface bank, even when the bank is reopened from a copy: the copy is the
    candidate under test, not the place the accepted bytes are meant to live.
    """
    path = Path(DEFAULT_BANK if path is None else path)
    bank = json.loads(path.read_text(encoding="utf-8"))
    if bank.get("schema") != SCHEMA:
        raise BankError("schema_unknown", str(bank.get("schema")))
    expected = candidate_digest(bank)
    if bank.get("candidate_sha256") != expected:
        raise BankError(
            "stale_candidate_digest",
            "recorded %r recomputed %r" % (bank.get("candidate_sha256"), expected),
        )
    problem = verdict_problem(bank, read_commit_sha)
    if problem is not None:
        raise BankError("stored_verdict_inconsistent", problem)
    return bank


def case(bank, case_id):
    for record in bank["cases"]:
        if record["case_id"] == case_id:
            return record
    raise BankError("case_missing", case_id)


def fixture_breaches(record):
    """Every rule this case breaks that would stop it being an independently drawn fixture."""
    breaches = []
    if record.get("origin") != "fixture" or record.get("provenance") != "independently_drawn":
        breaches.append("case_not_independently_drawn")
    if record.get("promotion") is not False:
        breaches.append("promotion_claimed")
    if record.get("capture_mode") not in FIXTURE_CAPTURE_MODES:
        breaches.append("capture_mode_not_permitted")
    return breaches


def fixture_breach(record):
    """First rule that stops a case being an independently drawn fixture, or None."""
    breaches = fixture_breaches(record)
    return breaches[0] if breaches else None


def fixture_geometry(record):
    """The frame block, refused unless it is exactly the frozen fixture geometry."""
    block = record.get("frame")
    if canonical(block) != canonical(FRAME_GEOMETRY):
        if not isinstance(block, dict):
            raise BankError("frame_geometry_not_fixture", repr(block)[:120])
        for key in sorted(set(block) | set(FRAME_GEOMETRY)):
            if (key in block) == (key in FRAME_GEOMETRY) and block.get(key) == FRAME_GEOMETRY.get(key):
                continue
            expected = (json.dumps(FRAME_GEOMETRY[key])[:80] if key in FRAME_GEOMETRY
                        else "no such field")
            raise BankError(
                "frame_geometry_not_fixture",
                "%s=%s expected %s" % (key, json.dumps(block.get(key))[:80], expected))
        raise BankError("frame_geometry_not_fixture", "block carries undeclared keys")
    return dict(FRAME_GEOMETRY)


def capture_breaches(bank):
    """Every bank-level capture rule that stops this being a fixture readback."""
    capture = bank.get("capture", {})
    breaches = []
    if capture.get("live_gate") != "AUSENTE":
        breaches.append("live_gate_not_absent")
    if capture.get("origin") != "fixture" or capture.get("promotion") is not False:
        breaches.append("capture_not_fixture_only")
    if list(capture.get("permitted_modes", [])) != list(FIXTURE_CAPTURE_MODES):
        breaches.append("capture_modes_not_permitted")
    return breaches


def drawn_frame(bank, frame):
    """The RGB24 buffer the frozen drawing layers paint, refused when they cannot be replayed."""
    try:
        templates = {name: tuple(rows) for name, rows in bank.get("templates", {}).items()}
        return composite(frame.get("layers", []), templates)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as error:
        raise BankError("frame_not_reproducible", "layers cannot be replayed: %s" % error)


def detector_payload(bank, case_id, frame_id="a"):
    """Only what a fixture readback may hand to a detector: permitted bytes and the mode."""
    record = case(bank, case_id)
    breach = fixture_breach(record)
    if breach == "capture_mode_not_permitted":
        raise LivePathRefused(record.get("capture_mode"))
    if breach is not None:
        field = "provenance" if breach == "case_not_independently_drawn" else "promotion"
        raise BankError(breach, "%s=%r" % (field, record.get(field)))
    capture = capture_breaches(bank)
    if capture:
        raise BankError(capture[0], str(bank.get("capture")))
    geometry = fixture_geometry(record)
    frame = next((item for item in record["frames"] if item["frame_id"] == frame_id), None)
    if frame is None:
        raise BankError("frame_missing", "%s/%s" % (case_id, frame_id))
    raw = unpack(frame["bytes"])
    if len(raw) != geometry["stride"] * geometry["height"]:
        raise BankError("frame_length_not_fixture",
                        "%d bytes for %dx%d %s" % (len(raw), geometry["width"],
                                                   geometry["height"], geometry["pixel_format"]))
    drawn = drawn_frame(bank, frame)
    if raw != drawn:
        raise BankError("frame_not_reproducible",
                        "handed bytes are not the drawn frame: %s" % _first_difference(raw, drawn))
    return {
        "frame_rgb": raw,
        "width": geometry["width"],
        "height": geometry["height"],
        "stride": geometry["stride"],
        "pixel_format": geometry["pixel_format"],
        "capture_mode": record["capture_mode"],
    }


DETECTOR_KEYS = ("capture_mode", "frame_rgb", "height", "pixel_format", "stride", "width")


def verify_capture(mode):
    if mode in FIXTURE_CAPTURE_MODES:
        return mode
    raise LivePathRefused(mode)


def audit_bank(bank, read_commit_sha=None):
    """Re-derive every frozen fact from the drawing layers and report every breach."""
    findings = []

    def note(code, detail, case_id=None, frame_id=None):
        findings.append({"code": code, "detail": detail,
                         "case_id": case_id, "frame_id": frame_id})

    if bank.get("schema") != SCHEMA:
        note("schema_unknown", str(bank.get("schema")))
        return findings
    expected = candidate_digest(bank)
    if bank.get("candidate_sha256") != expected:
        note("stale_candidate_digest", "recorded %r recomputed %r"
             % (bank.get("candidate_sha256"), expected))
        return findings

    problem = verdict_problem(bank, read_commit_sha)
    if problem is not None:
        note("stored_verdict_inconsistent", problem)

    capture = bank.get("capture", {})
    for breach in capture_breaches(bank):
        detail = {"live_gate_not_absent": capture.get("live_gate"),
                  "capture_not_fixture_only": capture,
                  "capture_modes_not_permitted": capture.get("permitted_modes")}[breach]
        note(breach, str(detail))

    templates = {name: tuple(rows) for name, rows in bank.get("templates", {}).items()}
    if set(templates) != set(TEMPLATES):
        note("templates_unknown", str(sorted(templates)))
        return findings
    if bank.get("sprite", {}).get("template_sha256") != sprite_block()["template_sha256"]:
        note("sprite_template_altered", "template digest disagrees with the drawn sprite")
    if bank.get("sprite", {}).get("painted_cells") != sprite_block()["painted_cells"]:
        note("sprite_template_altered", "painted cell count disagrees")

    seen = [record.get("case_id") for record in bank.get("cases", [])]
    if tuple(seen) != CASE_IDS:
        note("case_ids_altered", str(seen))
    for case_id in CASE_IDS:
        if case_id not in seen:
            note("case_missing", case_id)
            continue
        record = case(bank, case_id)
        for breach in fixture_breaches(record):
            detail = {"case_not_independently_drawn": record.get("provenance"),
                      "promotion_claimed": record.get("promotion"),
                      "capture_mode_not_permitted": record.get("capture_mode")}[breach]
            note(breach, str(detail), case_id)
        if canonical(record.get("frame")) != canonical(FRAME_GEOMETRY):
            note("frame_geometry_not_fixture", str(record.get("frame")), case_id)
        if record.get("cursor_class") not in CURSOR_CLASSES:
            note("cursor_class_unknown", str(record.get("cursor_class")), case_id)
        audit_case(record, templates, note)
    return findings


def audit_case(record, templates, note):
    """One case: replay the layers, then compare each frozen fact with its derivation."""
    case_id = record.get("case_id")
    cursor_class = record.get("cursor_class")
    frames = record.get("frames", [])
    if [frame.get("frame_id") for frame in frames] != ["a", "b"]:
        note("case_frame_ids_altered", str([f.get("frame_id") for f in frames]), case_id)
        return

    derived = {}
    for frame in frames:
        frame_id = frame["frame_id"]
        layers = frame.get("layers", [])
        if _sha(canonical(layers)) != frame.get("layers_sha256"):
            note("layers_not_recorded", "layer digest disagrees", case_id, frame_id)
        for layer in layers:
            if layer.get("paint") == "sprite":
                rows = templates.get(layer.get("template"))
                if rows is None:
                    note("template_unknown", str(layer.get("template")), case_id, frame_id)
                    continue
                rect = layer.get("rect", [0, 0, 0, 0])
                if [rect[2], rect[3]] != [len(rows[0]), len(rows)]:
                    note("sprite_rect_mismatch", str(rect), case_id, frame_id)
            elif layer.get("paint") != "fill" or layer.get("role") not in ROLE_COLORS:
                note("layer_unpaintable", str(layer), case_id, frame_id)

        frame_bytes = composite(layers, templates)
        reference = composite(layers, templates, skip=(POINTER_KIND,))
        try:
            recorded = unpack(frame["bytes"])
        except (BankError, KeyError, zlib.error, ValueError) as error:
            note("frame_bytes_not_recorded", str(error), case_id, frame_id)
            recorded = None
        if recorded is not None and recorded != frame_bytes:
            note("frame_not_reproducible", _first_difference(recorded, frame_bytes), case_id, frame_id)
        try:
            frozen_reference = unpack(frame["pointer_free_reference"])
        except (BankError, KeyError, zlib.error, ValueError) as error:
            note("reference_not_recorded", str(error), case_id, frame_id)
            frozen_reference = None
        if frozen_reference is not None and frozen_reference != reference:
            note("reference_not_reproducible",
                 _first_difference(frozen_reference, reference), case_id, frame_id)

        pointer = support(layers, POINTER_KIND, templates)
        shadow = support(layers, SHADOW_KIND, templates)
        glyph = support(layers, GLYPH_KIND, templates)
        if set(map(tuple, frame["pointer"]["support"])) != pointer:
            note("sprite_support_not_reproducible",
                 _first_difference_points(set(map(tuple, frame["pointer"]["support"])), pointer),
                 case_id, frame_id)
        footprint = ambiguous_footprint(pointer, shadow)
        evidence = frame_bytes if recorded is None else recorded
        faint = indistinguishable(evidence, footprint)
        confusing = frame.get("confusing", {})
        for key, expected_points in (("glyph_ink", glyph),
                                     ("ambiguous_footprint", footprint),
                                     ("indistinguishable", faint)):
            stored = set(map(tuple, confusing.get(key, [])))
            missing = expected_points - stored
            if missing:
                note("confusing_pixels_not_drawn",
                     "%s missing drawn pixels, first %s" % (key, sorted(missing, key=_xy)[0]),
                     case_id, frame_id)
            if stored - expected_points:
                note("confusing_pixels_invented",
                     "%s names undrawn pixels, first %s"
                     % (key, sorted(stored - expected_points, key=_xy)[0]), case_id, frame_id)
        usable = {(x, y) for y in range(FRAME_HEIGHT) for x in range(FRAME_WIDTH)} - pointer - footprint
        runs = frame.get("usable_mask", {}).get("runs", [])
        if points_of_runs(runs) != usable:
            note("usable_mask_not_reproducible",
                 _first_difference_points(points_of_runs(runs), usable), case_id, frame_id)
        if frame.get("usable_mask", {}).get("count") != len(usable):
            note("usable_mask_not_reproducible", "count %r" % (frame.get("usable_mask", {}).get("count"),),
                 case_id, frame_id)
        if frame.get("usable_mask", {}).get("sha256") != _sha(canonical(runs)):
            note("usable_mask_not_reproducible", "run digest disagrees", case_id, frame_id)
        if usable & pointer:
            note("usable_mask_includes_pointer", str(sorted(usable & pointer, key=_xy)[0]),
                 case_id, frame_id)
        if recorded is not None and frozen_reference is not None:
            drift = {(x, y) for x, y in usable
                     if rgba(recorded, x, y) != rgba(frozen_reference, x, y)}
            if drift:
                note("frame_reference_disagreement", str(sorted(drift, key=_xy)[0]),
                     case_id, frame_id)

        anchor = frame["pointer"].get("anchor_xy")
        if bool(pointer) != (anchor is not None):
            note("pointer_support_missing", "anchor %r support %d" % (anchor, len(pointer)),
                 case_id, frame_id)
        if pointer:
            bbox = _frame_rect(pointer)
            if list(frame["pointer"].get("bbox_xywh") or []) != bbox:
                note("coordinates_inconsistent", "bbox %r expected %r"
                     % (frame["pointer"].get("bbox_xywh"), bbox), case_id, frame_id)
            tip = [anchor[0] + ARROW_HOTSPOT[0], anchor[1] + ARROW_HOTSPOT[1]]
            if frame["pointer"].get("hotspot_xy") != tip:
                note("coordinates_inconsistent", "hotspot %r expected %r"
                     % (frame["pointer"].get("hotspot_xy"), tip), case_id, frame_id)
            if not (0 <= tip[0] < FRAME_WIDTH and 0 <= tip[1] < FRAME_HEIGHT):
                note("coordinates_out_of_frame", str(tip), case_id, frame_id)
        else:
            for key in ("hotspot_xy", "bbox_xywh"):
                if frame["pointer"].get(key) is not None:
                    note("coordinates_inconsistent", "%s set without a pointer" % key,
                         case_id, frame_id)
        derived[frame_id] = {"bytes": frame_bytes, "pointer": pointer,
                             "usable": usable, "reference": reference,
                             "glyph": glyph, "shadow": shadow, "faint": faint}

    if len(derived) != 2:
        return
    situation = record.get("situation")
    glyphs = derived["a"]["glyph"] | derived["b"]["glyph"]
    shadows = derived["a"]["shadow"] | derived["b"]["shadow"]
    faints = derived["a"]["faint"] | derived["b"]["faint"]
    golds = {(x, y) for frame in frames for layer in frame["layers"]
             if layer.get("kind") == "gold_box"
             for x, y, _ in cells(layer, templates)}
    if situation == "arrow_like_text_glyph" and not glyphs:
        note("confusing_glyph_absent", "no arrow-like glyph layer is drawn", case_id)
    if situation == "ambiguous_silhouette":
        if not shadows:
            note("ambiguous_silhouette_not_ambiguous", "no silhouette layer is drawn", case_id)
        elif not faints:
            note("ambiguous_silhouette_not_ambiguous",
                 "no footprint pixel matches the silhouette colour", case_id)
    if situation == "pointer_free_frame" and (glyphs or shadows
                                              or derived["a"]["pointer"] or derived["b"]["pointer"]):
        note("pointer_free_frame_not_clean", "pointer-free case carries a pointer-like shape", case_id)
    if situation in ("stationary_arrow", "moving_arrow", "pointer_free_frame") and not golds:
        note("contrast_content_absent", "the gold box contrast is missing", case_id)

    stationary = record.get("motion", {}).get("stationary")
    delta = record.get("motion", {}).get("delta_xy")
    hotspots = [frames[0]["pointer"].get("hotspot_xy"), frames[1]["pointer"].get("hotspot_xy")]
    if None in hotspots:
        recorded_delta = [0, 0] if hotspots == [None, None] else None
    else:
        recorded_delta = [hotspots[1][0] - hotspots[0][0], hotspots[1][1] - hotspots[0][1]]
    if recorded_delta is None or list(delta or []) != recorded_delta:
        note("pointer_motion_not_recorded", "delta %r hotspots %r" % (delta, hotspots), case_id)
    if stationary is not None and bool(stationary) != (list(delta or []) == [0, 0]):
        note("pointer_motion_not_recorded", "stationary flag disagrees with delta %r" % (delta,),
             case_id)

    a, b = derived["a"], derived["b"]
    moved = {(x, y) for y in range(FRAME_HEIGHT) for x in range(FRAME_WIDTH)
             if rgba(a["bytes"], x, y) != rgba(b["bytes"], x, y)}
    foreign = moved - a["pointer"] - b["pointer"]
    if foreign:
        note("foreign_motion_outside_pointer", "content moved at %s"
             % (sorted(foreign, key=_xy)[0],), case_id)
    if stationary and moved:
        note("stationary_pair_content_drift", "frames differ at %s"
             % (sorted(moved, key=_xy)[0],), case_id)
    if not stationary and not moved:
        note("pointer_motion_not_recorded", "moving pair has identical frames", case_id)

    if cursor_class in ("arrow", "hand", "ibeam"):
        if not a["pointer"]:
            note("cursor_class_contradicted", "%s without a pointer sprite" % cursor_class, case_id)
    elif cursor_class in ("absent", "capture_excluded"):
        if a["pointer"] or b["pointer"]:
            note("cursor_class_contradicted", "%s with a drawn pointer" % cursor_class, case_id)


def _xy(point):
    return (point[1], point[0])


def _first_difference(left, right):
    for index in range(min(len(left), len(right))):
        if left[index] != right[index]:
            pixel = index // 3
            return "byte %d pixel (%d,%d)" % (index, pixel % FRAME_WIDTH, pixel // FRAME_WIDTH)
    return "lengths %d and %d" % (len(left), len(right))


def _first_difference_points(stored, expected):
    if not expected - stored:
        return "no drawn pixel missing"
    return "missing %s" % (sorted(expected - stored, key=_xy)[0],)


def module_imports(path=None):
    """Top-level module names imported by this file, read from its own source."""
    path = Path(__file__ if path is None else path)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--freeze", action="store_true", help="rewrite the frozen bank")
    parser.add_argument("--check", action="store_true", help="reopen and audit the frozen bank")
    args = parser.parse_args(argv)
    if args.freeze:
        path, digest = write_bank()
        print("wrote %s bank_sha256=%s" % (path.name, digest))
        return 0
    bank = reopen_bank()
    findings = audit_bank(bank)
    print("state=%s reason=%s cases=%d findings=%d candidate_sha256=%s"
          % (bank_state(bank), bank["acceptance"]["reason"], len(bank["cases"]),
             len(findings), bank["candidate_sha256"]))
    for finding in findings:
        print(json.dumps(finding, sort_keys=True))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
