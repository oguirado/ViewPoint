# SPDX-License-Identifier: AGPL-3.0-only
"""Detect fixture marks and associate only identities supported by the pixels."""
from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from contracts.ext.verify import canonical_digest
from source.records import digest


@dataclass(frozen=True)
class Mark:
    name: str
    role: str
    rgb: tuple[int, int, int]
    width: int
    height: int
    shape: str


# These profiles describe the public renderers' visible marks. They contain
# no actor positions, presentation times, or expected associations.
PROFILES = {
    "synth_game": (Mark("red", "other", (229, 36, 24), 8, 12, "rectangle"),
                   Mark("green", "other", (36, 229, 24), 8, 12, "rectangle")),
    "WIDE": (Mark("body", "player", (198, 190, 39), 13, 13, "body"),),
    "synth_gui": (Mark("pointer", "other", (15, 24, 32), 10, 15, "pointer"),),
}


@dataclass(frozen=True)
class Detection:
    mark: Mark
    box: tuple[int, int, int, int]
    support: bytes
    partial: bool

    @property
    def center(self):
        x, y, w, h = self.box
        return [x + (w - 1) / 2, y + (h - 1) / 2]


def detect(frame, family, hud=None):
    image = frame.image
    height, width = image.shape[:2]
    for mark in PROFILES[family]:
        mask = np.all(image == mark.rgb, axis=2)
        if hud is not None:
            mask &= ~hud.astype(bool)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        for component, row in enumerate(stats[1:], 1):
            x, y, w, h, count = map(int, row)
            at_edge = x == 0 or y == 0 or x + w == width or y + h == height
            if w > mark.width or h > mark.height:
                continue
            if mark.shape == "rectangle":
                if count != w * h or (w, h) != (mark.width, mark.height) and not at_edge:
                    continue
            elif mark.shape == "body":
                if (count < 12 or min(w, h) < 3) and not at_edge:
                    continue
            else:
                if (w, h, count) != (mark.width, mark.height, 33):
                    continue
                interior = image[y:y+h, x:x+w]
                if np.count_nonzero(np.all(interior == (255, 250, 240), axis=2)) != 37:
                    continue
            footprint = labels[y:y+h, x:x+w] == component
            if mark.shape == "pointer":
                footprint |= np.all(interior == (255, 250, 240), axis=2)
            yield Detection(mark, (x, y, w, h), footprint.astype(np.uint8).tobytes(), at_edge)


def _matching(edges, forbidden=None):
    """Return a maximum-cardinality matching of jointly possible detections."""
    owners = {}

    def augment(track, seen):
        for candidate in edges[track]:
            if candidate in seen or (track, candidate) == forbidden:
                continue
            seen.add(candidate)
            if candidate not in owners or augment(owners[candidate], seen):
                owners[candidate] = track
                return True
        return False

    for track in edges:
        augment(track, set())
    return {track: candidate for candidate, track in owners.items()}


def forced_matches(edges):
    """An edge is forced only if deleting it reduces maximum cardinality."""
    matching = _matching(edges)
    return {track: candidate for track, candidate in matching.items()
            if len(_matching(edges, (track, candidate))) < len(matching)}


def _reachable(previous, detection, frame, family):
    _, old_frame, old = previous
    elapsed = (frame.ticks - old_frame.ticks) * frame.time_base
    dx, dy = (abs(a - b) for a, b in zip(old.center, detection.center, strict=True))
    if not elapsed:
        return not (dx or dy)
    if family == "synth_game":
        # The authored plate advances by at most one mark-width pair per step.
        return max(dx, dy) <= elapsed * 800
    # The public pointer is a directly painted unique mark. Its renderer can
    # move it to any location at the next occurrence.
    return True


def _ref(record):
    return {"schema": record["schema"], "sha256": canonical_digest(record)}


def _entity(track, frame, detection):
    return {"schema": "rea.game.entity/v1", "entity_id": track, "role": detection.mark.role,
            "state": "partial" if detection.partial else "visible",
            "bbox": list(detection.box), "screen_position_px": detection.center,
            "confidence": 1, "provenance": frame.provenance, "input_reaction": None}


def track(recording, observations, scene, witnesses):
    """Return direct sprite samples and explicit gaps, without extending across a cut."""
    by_id, entities, detections = {}, {}, []
    events, unresolved, segments = [], [], []
    supports = {}
    active = defaultdict(dict)
    blocked = set()
    serial = defaultdict(int)
    previous_scope = None
    scene_ref = ({"schema": "rea.game.scene/v1", "sha256": canonical_digest(scene)}
                 if scene is not None else None)

    for frame, observation in zip(recording.frames, observations, strict=True):
        epoch = observation["geometry_epoch"]
        resolved = observation["continuity_supported"]
        scope = (epoch, None if resolved else frame.index)
        if scope != previous_scope:
            active.clear()
            blocked.clear()
        previous_scope = scope
        marks = defaultdict(list)
        for detection in detect(frame, recording.family, observation["hud_mask"]):
            marks[detection.mark.name].append(detection)
        occurrence_detections = []
        for name in sorted(marks.keys() | active.keys()):
            group = sorted(marks[name], key=lambda item: item.box)
            occurrence_detections.extend({"mark": name, "role": item.mark.role, "bbox": list(item.box),
                                          "partial": item.partial} for item in group)
            prior = active[name]
            if name in blocked:
                unresolved.append({"frame_index": frame.index, "geometry_epoch": epoch, "mark": name,
                                   "candidate_track_ids": sorted(prior), "candidate_boxes": [list(d.box) for d in group]})
                continue
            if not prior:
                matches = {}
                for index in range(len(group)):
                    serial[epoch, name] += 1
                    matches[f"{epoch}:{name}:{serial[epoch, name]}"] = index
            else:
                edges = {key: [index for index, candidate in enumerate(group)
                               if _reachable(value, candidate, frame, recording.family)]
                         for key, value in sorted(prior.items())}
                matches = forced_matches(edges)
                if len(prior) > 1 and (len(matches) != len(prior) or len(matches) != len(group)):
                    # From the first indistinguishable merge onward, no later
                    # split can certify which predecessor produced each mark.
                    blocked.add(name)
                    unresolved.append({"frame_index": frame.index, "geometry_epoch": epoch, "mark": name,
                                       "candidate_track_ids": sorted(prior),
                                       "candidate_boxes": [list(item.box) for item in group]})
                    for key in prior:
                        by_id[key]["ambiguities"].append("indistinguishable_continuation")
                    events.append((frame.index, "identity_unresolved", sorted(prior)))
                    continue
                if group and len(matches) != len(group):
                    unresolved.append({"frame_index": frame.index, "geometry_epoch": epoch, "mark": name,
                                       "candidate_track_ids": sorted(prior),
                                       "candidate_boxes": [list(item.box) for item in group]})
                    events.append((frame.index, "identity_unresolved", sorted(prior)))
                    blocked.add(name)
                    for key in prior:
                        by_id[key]["ambiguities"].append("indistinguishable_continuation")
                    continue
            for key in prior.keys() - matches.keys():
                if prior[key][0] == "visible":
                    events.append((frame.index, "mark_not_visible", [key]))
                    prior[key] = ("missing", *prior[key][1:])
            for key, index in sorted(matches.items()):
                detection = group[index]
                entity = _entity(key, frame, detection)
                entity_ref = _ref(entity)
                entities[entity_ref["sha256"]] = entity
                output = by_id.setdefault(key, {"schema": "rea.game.sprite_track/v1", "track_id": key,
                                               "scene": scene_ref, "samples": [], "gaps": [], "ambiguities": []})
                if output["samples"]:
                    state, old_frame, old = prior[key]
                    if frame.index != old_frame.index + 1 or state == "missing":
                        output["gaps"].append({"after_frame": old_frame.index, "before_frame": frame.index,
                                               "reason": "mark_not_visible" if state == "missing" else "sparse_input"})
                    if state == "missing":
                        events.append((frame.index, "mark_visible_again", [key]))
                    elif old.box != detection.box:
                        events.append((frame.index, "pointer_moved" if name == "pointer" else "mark_moved", [key]))
                # A rendered mark is an observed footprint. It is insufficient
                # to identify sprite alpha or a semantic sprite pivot.
                support_sha = digest(detection.support)
                supports[support_sha] = detection.support.hex()
                output["samples"].append(
                    {"entity": entity_ref, "witness": witnesses[frame.index], "bbox": list(detection.box),
                     "mask": {"path": f"masks/{support_sha}.bin", "media_type": "application/octet-stream",
                              "sha256": support_sha},
                     "occlusion": "partial" if detection.partial else "visible",
                     "unknown_alpha_reason": "composited_raster", "pivot_px": None})
                segments.append({"frame_index": frame.index, "pts_ticks": frame.ticks,
                                 "geometry_epoch": epoch, "track_id": key, "mark": name,
                                 "role": detection.mark.role, "support_sha256": support_sha,
                                 "clock": witnesses[frame.index]["clock"],
                                 "bbox": list(detection.box), "center_px": detection.center,
                                 "continuity": "within_epoch" if resolved else "frame_local",
                                 "position_status": "observed", "occlusion": entity["state"]})
                prior[key] = ("visible", frame, detection)
        detections.append(occurrence_detections)

    # GUI observations use the same occurrence and entity representation; the
    # sprite-track contract's mandatory game scene parent applies to games.
    sprite_tracks = list(by_id.values()) if scene_ref is not None else []
    return {"entities": entities, "tracks": sprite_tracks, "trajectories": segments,
            "unresolved": unresolved, "detections": detections, "events": events, "masks_hex": supports}


def validate_trajectory_claims(expected, proposed):
    """Check an offered assignment against the occurrence-level visual evidence."""
    fields = ("trajectories", "unresolved", "tracks")
    if any(canonical_digest(expected[field]) != canonical_digest(proposed[field]) for field in fields):
        raise ValueError("trajectory identity, occlusion or occurrence disagrees with observed marks")
