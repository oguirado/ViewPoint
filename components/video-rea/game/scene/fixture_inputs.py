# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the frozen RF-V public evidence and materialize observation inputs."""
from dataclasses import dataclass
from fractions import Fraction
from io import BytesIO
from itertools import chain
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont

from contracts.ext.verify import Catalog, canonical_digest, decode
from demo.synth_gui.scene import State, render
from source.records import COMPONENT, canonical, digest

from .frames import Frame

# Independently expected raw digests of the supplied public evidence.
PREP_RECEIPT = "9aa09e80287c3066f6106ca09f125716dfdb15b3af966b41660f2934cd9e79b0"
VISUAL_SEAL = "84bd4968e9f1e4fca7290d75b538039220268c4b315675155586769f3e5daf4d"
# Canonical family-to-commitment map derived from the cases under VISUAL_SEAL.
PUBLIC_SEED_COMMITMENTS_SHA256 = "d9c86e7a0aa73297e0da0dec80f3d15d18bcb31e783af41b38531b9cf12ea5c0"
BASE_REVISION = "50250eb621743e98c8276c0f0c70debeb290d4cd"
GENERATION = "6deabcc80b13c15c792858fb62c36a103bbf84d40691e32bc755785f12cd4d35"
PREP_FILES = ("SOURCE_PINS.json", "READBACK.json", "REFERENCE_OBSERVATIONS.json")
PHYSICS = "ad2bd8f8cd0f6431fe23a8a3bd024fa37f0bfc8b19c808c2fbd5127df7d5d17f"
TIME_BASE = Fraction(1, 1000)


def pinned_bytes(root, name, expected):
    root = Path(root).absolute()
    path = root / name
    if root not in path.parents or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"noncanonical fixture path: {name}")
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f"fixture pin mismatch: {name}")
    return data


def _reopen(root, seal_name, seal_pin):
    seal = decode(pinned_bytes(root, seal_name, seal_pin))
    files = {}
    for row in seal["files"]:
        name = Path(row["path"])
        if name.is_absolute():
            # v1prep recorded absolute locators. Only the pinned basenames
            # can be used to reopen files from the caller's public pack.
            if seal_name != "RECEIPT.json":
                raise ValueError("absolute file path in visual seal")
            name = Path(name.name)
        name = name.as_posix()
        if name in files:
            raise ValueError(f"duplicate file in fixture seal: {name}")
        files[name] = pinned_bytes(root, name, row["sha256"])
    return seal, files


@dataclass(frozen=True)
class PublicEvidence:
    readback: dict
    references: dict
    manifest: dict
    cases: dict
    media: dict
    records: dict
    pins: dict


def reopen_public(prep, visual):
    prep_receipt, prep_files = _reopen(prep, "RECEIPT.json", PREP_RECEIPT)
    visual_seal, visual_files = _reopen(visual, "SEAL.json", VISUAL_SEAL)
    prep_pins, readback, refs = (decode(prep_files[name]) for name in PREP_FILES)
    require_prep = (
        prep_pins["acceptance"]["record"]["unit"] == "SHARDS"
        and prep_pins["acceptance"]["record"]["rc"] == 0
        and prep_receipt["checkout"]["revision"] == BASE_REVISION
        and digest(canonical(prep_receipt["files"])) == prep_receipt["candidate_sha256"]
        and readback["status"] == "PASS"
        and readback["exact_time_base"] == [TIME_BASE.numerator, TIME_BASE.denominator]
        and readback["raw_observations_sha256"] == digest(prep_files[PREP_FILES[2]])
        and readback["case_sha256"] == {key: canonical_digest(value) for key, value in refs.items()}
    )
    if not require_prep:
        raise ValueError("v1prep public readback does not reopen")
    manifest, cases, visual_readback = (
        decode(visual_files[name]) for name in ("MANIFEST.json", "CASES.json", "READBACK.json")
    )
    case_pins = {row["id"]: row["payload_sha256"] for row in manifest["cases"]}
    media = {name: visual_files[name] for name in manifest["media_sha256"]}
    if (visual_seal["revision"] != BASE_REVISION or manifest["revision"] != BASE_REVISION
            or manifest["generation"] != GENERATION
            or visual_readback["status"] != "PASS"
            or visual_readback["manifest_sha256"] != digest(visual_files["MANIFEST.json"])
            or manifest["media_sha256"] != {name: digest(data) for name, data in media.items()}
            or len(case_pins) != len(manifest["cases"])
            or case_pins != {key: canonical_digest(value) for key, value in cases.items()}):
        raise ValueError("S2 public fixture readback does not reopen")

    # Verify the pinned components used by the candidate in its own checkout,
    # accounting for the legacy scene modules that V1 intentionally extends.
    pin_rows = {Path(row["path"]).name: row for row in prep_pins["files"]}
    generation_root = COMPONENT / "contracts/ext/generations" / GENERATION
    bank = decode(pinned_bytes(generation_root, "fixtures.json", pin_rows["fixtures.json"]["sha256"]))
    pinned_bytes(COMPONENT / "demo/synth_gui", "scene.py", pin_rows["scene.py"]["sha256"])
    scene_raw = pinned_bytes(COMPONENT / "game/scene", "scene.fixtures.json",
                             pin_rows["scene.fixtures.json"]["sha256"])
    scene_pins = decode((COMPONENT / "game/scene/PINS.json").read_bytes())
    if canonical_digest(decode(scene_raw)) != scene_pins["files"]["scene.fixtures.json"]:
        raise ValueError("legacy scene fixture canonical pin mismatch")

    pins = {name: digest(prep_files[name]) for name in PREP_FILES}
    pins.update({"v1prep_receipt_sha256": PREP_RECEIPT,
                 "v1prep_candidate_sha256": prep_receipt["candidate_sha256"],
                 "s2_seal_sha256": VISUAL_SEAL, "extension_sha256": GENERATION,
                 "base_revision": BASE_REVISION})
    return PublicEvidence(readback, refs, manifest, cases, media, bank["records"], pins)


def contract_catalog():
    return Catalog(COMPONENT, GENERATION)


@dataclass(frozen=True)
class Recording:
    case_id: str
    arm: str
    family: str
    frames: tuple[Frame, ...]
    duration_ticks: tuple[int | None, ...]
    source_bytes: bytes
    sparse: bool = False

    @property
    def resolution(self):
        height, width = self.frames[0].image.shape[:2]
        return [int(width), int(height)]


def _recording(case, arm, family, images, *, pngs=None, sparse=False):
    """Build fixture source identity from occurrence order and encoded bytes."""
    rows = []
    for index, ticks, image, duration, raw in images:
        if raw is None:
            png = BytesIO()
            Image.fromarray(image).save(png, format="PNG")
            raw = png.getvalue()
        rows.append((index, ticks, image, duration, digest(raw), digest(image.tobytes())))
    source = canonical({"case_id": case, "arm": arm, "family": family,
                        "time_base": [TIME_BASE.numerator, TIME_BASE.denominator],
                        "occurrences": [[index, ticks, duration, png, rgb]
                                        for index, ticks, _, duration, png, rgb in rows],
                        "public_media": pngs})
    source_hash = digest(source)
    origin = min(0, rows[0][1])
    frames = tuple(Frame(image, index, ticks, TIME_BASE, source_hash, png, rgb, origin)
                   for index, ticks, image, _, png, rgb in rows)
    return Recording(case, arm, family, frames, tuple(row[3] for row in rows), source, sparse)


def _course_raster(x):
    """The public v1prep registration plate, shared by camera and crossing inputs."""
    width, height, tile = 192, 112, 16
    rgb = np.full((height, width, 3), (48, 61, 72), dtype=np.uint8)
    for k in range(40):
        rgb[19 + k * 31 % 64, (k * 71 - x // 4) % width] = (173, 182, 208)
    rgb[height - tile:] = (121, 109, 90)
    rgb[height - tile] = (236, 190, 120)
    rgb[height - tile, (tile - 1 - x) % tile::tile] = (121, 109, 90)
    rgb[4:20, 12:140] = (68, 37, 65)
    rgb[7:18:3, 14:138:3] = (232, 231, 220)
    return rgb


def _dense(case, arm, family, images, spacing):
    return _recording(case, arm, family,
                      ((i, i * spacing, image, None, None) for i, image in enumerate(images)))


def _crossing(positions, colors):
    for left, right in positions:
        rgb = _course_raster(0)
        for x, color in zip((left, right), colors, strict=True):
            rgb[70:82, x:x + 8] = color
        yield rgb


def _dense_recordings():
    stop = ((36, 100), (52, 84), (60, 76), (52, 84), (36, 100))
    cross = ((36, 100), (52, 84), (68, 68), (84, 52), (100, 36))
    reverse = cross[:3] + tuple((b, a) for a, b in cross[3:])
    red, green = (229, 36, 24), (36, 229, 24)
    cases = (
        ("v1-cross-001", stop, cross, (red, green)),
        ("v1-ambig-001", cross, reverse, (red, red)),
    )
    for case, a, b, colors in cases:
        for arm, positions in (("a", a), ("b", b)):
            yield _dense(case, arm, "synth_game", _crossing(positions, colors), 20)
    for arm, offsets in (("a", (0, 4, 8, 12, 16, 20)), ("b", (0, 4, 8, 12, 200, 204))):
        yield _dense("v1-cam-001", arm, "synth_game", map(_course_raster, offsets), 40)

    state = State(project="Public sample", workspace="Lab", list_x=24, notes="draft")
    font = ImageFont.load_default(size=16)
    screens = (("main", (600, 340)), ("main", (600, 340)), ("main", (572, 330)),
               ("detail", (572, 330)), ("detail", (572, 330)))
    frames = (np.asarray(render(screen, state, pointer, None, None, font)[0])
              for screen, pointer in screens)
    yield _dense("v1-gui-001", "public", "synth_gui", frames, 40)


def validate_seed_split(public_seeds, heldout_seed_commitments):
    """Refuse duplicated seed commitments, including across family labels."""
    seen = set()
    for commitment in chain(public_seeds, heldout_seed_commitments):
        if (not isinstance(commitment, str) or len(commitment) != 64
                or any(char not in "0123456789abcdef" for char in commitment)):
            raise ValueError("invalid seed commitment")
        if commitment in seen:
            raise ValueError("shared fixture seed")
        seen.add(commitment)


def seed_commitment(seed):
    if type(seed) is not int or seed < 0:
        raise ValueError("expected a nonnegative fixture seed")
    return digest(canonical(seed))


def validate_public_seed_commitments(commitments, heldout_seed_commitments=()):
    """Verify the sealed family assignments and the public/held-out split."""
    if not isinstance(commitments, dict):
        raise ValueError("public seed commitments must be a family map")
    validate_seed_split(commitments.values(), heldout_seed_commitments)
    if canonical_digest(commitments) != PUBLIC_SEED_COMMITMENTS_SHA256:
        raise ValueError("seed commitments do not match the pinned public fixture")


def public_recordings(evidence):
    wide = evidence.cases["S2-wide-observations"]["input"]
    gui = evidence.cases["S2-synth-gui-dev"]["input"]
    seeds = {family: seed_commitment(row["seed"]) for family, row in (("WIDE", wide), ("synth_gui", gui))}
    validate_public_seed_commitments(seeds)
    recordings = list(_dense_recordings())
    for case, family, rows in (("S2-wide-observations", "WIDE", wide["frames"]),
                               ("S2-synth-gui-dev", "synth_gui", gui["frames"])):
        images = []
        for row in rows:
            timing = row.get("input_tape", row)
            raw = evidence.media[row["asset"]]
            with Image.open(BytesIO(raw), formats=["PNG"]) as image:
                if image.mode != "RGB":
                    raise ValueError("fixture frame must be RGB")
                rgb = np.asarray(image)
            images.append((timing["frame_index"], timing["pts_ms"], rgb, row.get("duration_ms"), raw))
        recordings.append(_recording(case, "public", family, images,
                                     pngs=[row["asset"] for row in rows], sparse=True))
    return recordings, seeds
