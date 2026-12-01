# SPDX-License-Identifier: AGPL-3.0-only
"""Segment admitted recordings and publish a single artifact through the caller's sink."""
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile

from source.records import canonical, digest

from .fixture_ocr import REPLAY_ERROR, FixtureOCR, summary
from .fixture_scope import LIVE_PARKED, OwnerHolds, load_scope, mask_boxes, redact, visible_parts
from .geometry import area, detect, overlap
from .inputs import DirectoryInputs, Recording, locator, require
from .ocr import TESSDATA, crop_bounds, open_ocr
from .recording_policy import CLOCK_FILES, MISSING_AUTHORITY, POLICY_OPTIONS, RECORDING, RecordingPolicy
from .retained_clock import ParentClock
from .temporal import compare, descriptor_return


REPORT = "segmentation.json"


class LocalSink:
    def __init__(self, destination, *, private=False, before_publish=None):
        self.destination = Path(destination)
        self.mode = 0o700 if private else 0o777
        self.before_publish = before_publish

    def write(self, name, data):
        if not name or name in {".", ".."} or name != Path(name).name:
            raise ValueError("sink requires a basename")
        destination = self.destination / name
        self.destination.mkdir(mode=self.mode, exist_ok=False)
        tmp = None
        try:
            if self.before_publish is not None:
                self.destination.chmod(0o700)
            with tempfile.NamedTemporaryFile(dir=self.destination, delete=False) as stream:
                tmp = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if self.before_publish is not None:
                self.before_publish()
            tmp.replace(destination)
        except BaseException:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            self.destination.rmdir()
            raise
        return name


class NoOCR:
    engine = None
    reason = "ocr_disabled_private_recording"
    calls = hits = timeouts = 0

    def read(self, rgb, detection):
        return None, self.reason


def element(detection, witness, ocr, rgb, masks=(), *, fixture_ocr=None):
    provenance = witness["provenance"]
    element_id = digest(canonical([detection.kind, detection.layer, detection.bbox]))
    box = crop_bounds(detection.ink, rgb.shape[1], rgb.shape[0]) if detection.ink else None
    if box and any(area(overlap(box, mask)) for mask in masks):
        text, reason = None, "privacy_mask"
    elif fixture_ocr is not None:
        text, reason = fixture_ocr.read(rgb, detection, witness["occurrence"], element_id, box)
    else:
        text, reason = ocr.read(rgb, detection)
    bounds = detection.bbox
    if detection.visible != (bounds,):
        # Keep one observation per control. Pick the rectangle with the best
        # coverage of the complete visible shape, including occlusion as error.
        visible_area = sum(map(area, detection.visible))
        largest = max(detection.visible, key=area)
        if area(largest) * area(bounds) > visible_area**2:
            bounds = largest
    record = {
        "schema": "rea.ui_element/v1", "provenance": provenance, "status": "ok",
        "kind": detection.kind, "bbox": bounds, "text": text,
        "confidence": 0.80, "degraded_reason": None, "element_id": element_id,
    }
    return {
        "record": record, "sha256": digest(canonical(record)), "layer": detection.layer,
        "visible_regions": detection.visible, "ink_bbox": detection.ink,
        "small": bounds[2] < 44 or bounds[3] < 24,
        "ocr_reason": reason,
    }


def admitted_recording(inputs, cut):
    recording = Recording(inputs.read, refs_sha256=cut["refs_sha256"])
    recording.verify_source()
    require(recording.source == cut["clip_sha256"], "recording clip digest mismatch")
    require(len(recording.occurrences) == cut["stop"] - cut["first"], "recording cut extent mismatch")
    period = recording.clock.get("sample_period_ms")
    require(type(period) is int and period > 0, "invalid W1 sampling period")
    require(isinstance(recording.gaps, list), "invalid W1 clock gaps")
    sampling = []
    shapes = {
        "owner_gap": {"pts", "event"},
        "skipped_range": {"first_index", "last_index"},
        "sampling_gap": {"before_index", "after_index", "delta_ticks"},
        "repeated_pts": {"before_index", "after_index", "delta_ticks"},
    }
    for gap in recording.gaps:
        require(isinstance(gap, dict) and isinstance(gap.get("kind"), str) and gap["kind"] in shapes
                and gap.keys() == shapes[gap["kind"]] | {"kind"}
                and all(type(gap[key]) is int for key in shapes[gap["kind"]] - {"event"}), "invalid W1 clock gap")
        if gap["kind"] == "sampling_gap":
            sampling.append((gap["before_index"], gap["after_index"], gap["delta_ticks"]))
    ticks = [row["pts"] for row in recording.occurrences]
    expected = [(i - 1, i, tick - previous) for i, (previous, tick) in enumerate(zip(ticks, ticks[1:]), 1)
                if (tick - previous) * recording.base * 1000 > period]
    require(sampling == expected, "W1 sampling gaps disagree with presentation clock")
    return recording


def analyze(inputs, tessdata_dir=TESSDATA, diagnostics=None, *, fixture_scope_sha256=None, _retained_ocr=None,
            recording_policy=None, cut=None, retained_clock=None):
    private = recording_policy is not None
    if private:
        require(fixture_scope_sha256 is None and _retained_ocr is None and cut is not None,
                "recording cannot use fixture OCR evidence")
    scope = None if private else load_scope(inputs.read, fixture_scope_sha256)
    masks = ()
    holds = None
    recording = (admitted_recording(inputs, cut) if private else
                 Recording(inputs.read, refs_sha256=scope["refs_sha256"] if scope is not None else None))
    if private or scope is not None:
        masked_scope = recording_policy.record if private else scope
        masks = mask_boxes(masked_scope["masks"], recording.width, recording.height)
        holds = OwnerHolds(recording.gaps, recording.occurrences)
    sampling_gaps = {gap["after_index"] for gap in recording.gaps if gap["kind"] == "sampling_gap"} if private else set()
    # W1's manifest validator loads the sibling visioncore package.
    engine = str(Path(__file__).resolve().parents[2] / "vision-engine")
    sys.path.insert(0, engine)
    try:
        from vadapt.cu_marks import candidates
    finally:
        sys.path.remove(engine)
    from visioncore.change import global_vector

    frames, boundaries = [], []
    backdrop = backdrop_rows = None
    menu_free = None
    previous_rgb = previous_detections = previous_witness = None
    older_rgb = older_rows = None
    state = 0
    pixels = iter(recording)
    if retained_clock is not None:
        verified = retained_clock.cut_pixels(recording, cut["first"], cut["stop"])
        pixels = ((rgb, witness) for rgb, witness, _ in verified)
    observations = ((redact(rgb, masks), witness) for rgb, witness in pixels)
    observation = next(observations, None)

    def owner_gap(before, after):
        lo, hi = before["pts_ticks"], after["pts_ticks"]
        if holds is not None:
            return holds.separates(lo, hi)
        return any(g["kind"] == "owner_gap" and lo <= g["pts"] < hi for g in recording.gaps)

    def detect_visible(rgb, alternative):
        rows = detect(rgb, backdrop, backdrop_rows or (), candidates(rgb, extra=True),
                      alternative=alternative)
        if not masks:
            return rows
        visible = []
        for row in rows:
            fragments = visible_parts(row.visible, masks)
            if fragments:
                visible.append(replace(row, visible=tuple(fragments)))
        return visible

    if private:
        ocr_context = nullcontext(NoOCR())
    else:
        ocr_context = open_ocr(tessdata_dir) if _retained_ocr is None else nullcontext()
    with ocr_context as ocr:
        fixture_ocr = FixtureOCR(ocr, _retained_ocr) if scope is not None else None
        while observation is not None:
            rgb, witness = observation
            next_observation = next(observations, None)
            evidence = None
            held = holds is not None and previous_witness is not None and owner_gap(previous_witness, witness)
            if held or witness["occurrence"] in sampling_gaps:
                # Reset detector history at every admitted chain break.
                state += 1
                evidence = {"owner_gap": held, "boundary": False}
                backdrop = backdrop_rows = menu_free = None
                previous_rgb = previous_detections = previous_witness = None
                older_rgb = older_rows = None
            alternative = menu_free if menu_free is not None and menu_free[0] is not backdrop else None
            if previous_witness is not None and witness["duplicate_of"] == previous_witness["occurrence"]:
                detections = previous_detections
            else:
                detections = detect_visible(rgb, alternative)
            if previous_rgb is not None:
                returns = older_rgb is not None and descriptor_return(
                    older_rows, detections, older_rgb, rgb)
                exact_recurrence = witness["duplicate_of"]
                # A local one-frame departure that immediately returns is transient.
                # Preserve durable revisits and large screen/overlay changes.
                evidence = compare(previous_rgb, rgb, previous_detections, detections, global_vector)
                if evidence["boundary"] and evidence["changed_pixels"] * 25 < rgb.shape[0]*rgb.shape[1]:
                    returns_next = False
                    if (next_observation is not None and not owner_gap(witness, next_observation[1])
                            and next_observation[1]["occurrence"] not in sampling_gaps):
                        next_rgb, next_witness = next_observation
                        returns_next = next_witness["rgb_sha256"] == previous_witness["rgb_sha256"]
                        if not returns_next:
                            next_rows = detect_visible(next_rgb, alternative)
                            returns_next = descriptor_return(
                                previous_detections, next_rows, previous_rgb, next_rgb)
                    if returns_next or (returns and frames[-1]["change"]
                                        and frames[-1]["change"].get("transient_return")):
                        evidence["boundary"] = False
                        evidence["transient_return"] = True
                evidence["descriptor_return"] = returns
                evidence["exact_prior_occurrence"] = exact_recurrence
                evidence["owner_gap"] = owner_gap(previous_witness, witness)
                if evidence["boundary"] and not evidence["owner_gap"]:
                    state += 1
                    boundary = {"before": previous_witness, "after": witness, "evidence": evidence}
                    if private or scope is not None:
                        boundary["transition"] = {
                            "schema": "rea.transition/v1", "transition_id": f"transition-{state}",
                            "from_screen": frames[-1]["screen"]["screen_id"], "to_screen": f"segment-{state}",
                            "provenance": witness["provenance"], "before": previous_witness["provenance"],
                            "after": witness["provenance"], "trigger": None, "action_refs": [],
                            "guard": None, "alternatives": [],
                        }
                    boundaries.append(boundary)
            elements = [element(row, witness, ocr, rgb, masks, fixture_ocr=fixture_ocr) for row in detections]
            reasons = [] if elements else ["no_visible_widgets"]
            ocr_reason = fixture_ocr.reason if fixture_ocr is not None else ocr.reason
            if ocr_reason:
                reasons.append(ocr_reason)
            if private or scope is not None:
                local_reasons = {row["ocr_reason"] for row in elements} - {None, "no_visible_ink"}
                if masks:
                    local_reasons.add("privacy_mask")
                reasons.extend(sorted(local_reasons - set(reasons)))
            screen = {
                "schema": "rea.screen/v1", "provenance": witness["provenance"],
                "screen_id": f"segment-{state}", "element_sha256": [row["sha256"] for row in elements],
                "status": "degraded" if reasons else "ok", "degraded_reasons": reasons,
            }
            raster = (0, 0, recording.width, recording.height)
            dialogs = [row.bbox for row in detections if row.kind == "dialog" and row.layer == "foreground"]
            if not dialogs:
                backdrop, backdrop_rows = rgb, detections
                if not any(row.kind == "menu" and row.container for row in detections):
                    menu_free = (rgb, detections)
            surfaces = {"foreground": visible_parts(dialogs or [raster], masks),
                        "parent": tuple(visible_parts([raster], (*dialogs, *masks))) if dialogs else [],
                         "menus": [box for row in detections if row.kind == "menu" and row.container
                                   for box in (row.visible if masks else (row.bbox,))]}
            frames.append({"source": witness, "screen": screen, "elements": elements,
                           "surfaces": surfaces, "change": evidence})
            if private:
                frames[-1]["masked_rgb_sha256"] = digest(rgb.tobytes())
            older_rgb, older_rows = previous_rgb, previous_detections
            previous_rgb, previous_detections, previous_witness = rgb, detections, witness
            observation = next_observation
        if diagnostics is not None and not private:
            diagnostics.update(cold_ns=ocr.cold_ns, warm_calls=ocr.calls, warm_total_ns=ocr.total_ns,
                               warm_ns=ocr.warm_ns, cache_hits=ocr.hits)
        report = {"schema": "rea.segmentation/v1", "derived_from": recording.parents,
                  "video_sha256": recording.source, "reference_size": [recording.width, recording.height],
                  "time_base": recording.time_base,
                  "ocr": fixture_ocr.report() if fixture_ocr is not None else summary(ocr),
                  "frames": frames, "boundaries": boundaries, "clock_gaps": recording.gaps}
        if scope is not None:
            report.update(origin=scope["origin"], visibility=scope["visibility"], promotion=scope["promotion"],
                          fixture_scope_sha256=fixture_scope_sha256, status="fixture_candidate",
                          unavailable_regions=[{"bbox": box, "reason": "privacy_mask"} for box in masks])
        if private:
            report.update(RECORDING, recording_policy_sha256=recording_policy.sha256, cut_id=cut["id"],
                          status="fixture_candidate",
                          unavailable_regions=[{"bbox": box, "reason": "privacy_mask"} for box in masks])
        return report


def reopen_fixture(inputs, scope_sha256, data, expected_sha256, tessdata_dir=TESSDATA):
    """Recompute fixture geometry and state using OCR evidence from the pinned report."""
    require(scope_sha256 is not None, "fixture scope requires a SHA-256 pin")
    require(isinstance(data, bytes) and digest(data) == expected_sha256, "fixture report pin mismatch")
    report = json.loads(data)
    require(isinstance(report, dict) and isinstance(report.get("ocr"), dict), REPLAY_ERROR)
    observed = analyze(inputs, tessdata_dir, fixture_scope_sha256=scope_sha256, _retained_ocr=report["ocr"])
    require(canonical(observed) == data, "fixture report disagrees with replay")
    return report


def reopen_recording(inputs, policy, cut, data):
    observed = analyze(inputs, recording_policy=policy, cut=cut)
    require(canonical(observed) == data, "recording report disagrees with no-OCR replay")
    return json.loads(data)


def publish_report(report, sink):
    data = canonical(report)
    sha = digest(data)
    path = sink.write(REPORT, data)
    return {
        "artifact_refs": [{
            "schema": "vp.artifact_ref/v1", "locator": locator(sha), "sha256": sha,
            "bytes": len(data), "media_type": "application/json", "stage": "record", "copy": "none",
        }],
        "receipt": {"path": path, "sha256": sha},
    }


def segment(args, inputs, sink):
    """Segment an explicitly pinned fixture or operator-approved private recording.

    Fixture inputs use the transport's reader and sink. Private recordings
    require local W1 inputs and a local sink at the approved cut's gui path.
    """
    if isinstance(args, Mapping) and args.get("op") == "rea.live.tap":
        raise ValueError(LIVE_PARKED)
    accepted = {"op", "goal_id", "inputs", "seed", "permit_ref", "dry_run", "tessdata_dir",
                "fixture_scope_sha256", *POLICY_OPTIONS}
    if not isinstance(args, Mapping) or args.keys() - accepted:
        raise ValueError("unexpected segmentation options")
    tessdata = args.get("tessdata_dir", TESSDATA)
    if not isinstance(tessdata, (str, Path)) or not str(tessdata):
        raise ValueError("tessdata_dir must be a nonempty directory path")
    if args.get("op") != "rea.segment":
        raise ValueError("expected rea.segment selector")
    if args.get("dry_run", False):
        raise ValueError("dry-run is handled by the transport")
    policy = RecordingPolicy.from_controls(*(args.get(name) for name in POLICY_OPTIONS))
    if policy is None:
        if "fixture_scope_sha256" not in args:
            load_scope(inputs.read, None)
            raise ValueError(MISSING_AUTHORITY)
        pin = args["fixture_scope_sha256"]
        require(pin is not None, "fixture scope requires a SHA-256 pin")
        return publish_report(analyze(inputs, tessdata, fixture_scope_sha256=pin), sink)

    require("fixture_scope_sha256" not in args, "recording cannot use a fixture scope pin")
    require(type(inputs) is DirectoryInputs and type(sink) is LocalSink,
            "recording requires local W1 inputs and a local gui sink")
    w1 = policy.directory(inputs.root)
    require(w1.name == "w1", "recording manifest must be in the cut's w1 directory")
    cut = policy.cut(w1.parent)
    out = sink.destination
    require(out.name == "gui" and policy.directory(out.parent) == w1.parent,
            "recording output must be the approved cut's gui directory")
    require(not os.path.lexists(out), "recording gui directory already exists")
    clock = ParentClock.from_bytes(*(policy.clock_bytes(w1.parent.parent, name) for name in CLOCK_FILES))
    report = analyze(inputs, recording_policy=policy, cut=cut, retained_clock=clock)
    return publish_report(report, LocalSink(out, private=True, before_publish=policy.check_epoch))
