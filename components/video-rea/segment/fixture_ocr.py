# SPDX-License-Identifier: AGPL-3.0-only
"""Retain and rebind publication-time OCR outcomes for the private fixture."""
from .inputs import require
from .ocr import normalize


ENGINE_REASONS = {
    "tessdata_absent", "tessdata_pin_mismatch", "ocr_startup_timeout", "ocr_worker_unavailable",
    "tesseract_unavailable", "tesseract_initialization_failed",
}
CROP_REASONS = {
    "ocr_no_contrast", "ocr_crop_limit", "ocr_timeout", "ocr_worker_failed", "ocr_no_text",
}
REPLAY_ERROR = "fixture report disagrees with replay: invalid OCR evidence"


def summary(engine):
    return {"engine": engine.engine, "reason": engine.reason, "reads": engine.calls,
            "cache_hits": engine.hits, "timeouts": engine.timeouts}


class FixtureOCR:
    def __init__(self, engine, retained):
        self.engine = engine
        self.retained = retained
        self.observations = []
        if retained is None:
            self.initial_reason = engine.reason
        else:
            require(isinstance(retained, dict) and retained.keys() == {
                "engine", "reason", "reads", "cache_hits", "timeouts", "initial_reason", "observations",
            } and isinstance(retained["observations"], list), REPLAY_ERROR)
            self.initial_reason = retained["initial_reason"]
            require(self.initial_reason is None or
                    isinstance(self.initial_reason, str) and self.initial_reason in ENGINE_REASONS, REPLAY_ERROR)
            expected_engine = "libtesseract" if self.initial_reason is None else None
            require(retained["engine"] == expected_engine, REPLAY_ERROR)
        self.reason = self.initial_reason

    def read(self, rgb, detection, occurrence, element_id, box):
        if box is None:
            return None, self.reason or "no_visible_ink"
        binding = {"occurrence": occurrence, "element_id": element_id,
                   "crop_bbox": list(box), "light_ink": detection.light_ink}
        if self.retained is None:
            text, reason = self.engine.read(rgb, detection)
            self.reason = self.engine.reason
        else:
            observations = self.retained["observations"]
            index = len(self.observations)
            require(index < len(observations), REPLAY_ERROR)
            row = observations[index]
            require(isinstance(row, dict) and row.keys() == binding.keys() | {"text", "reason"}
                    and all(row[key] == value for key, value in binding.items()), REPLAY_ERROR)
            text, reason = row["text"], row["reason"]
            if reason is None:
                require(self.reason is None and isinstance(text, str) and bool(text)
                        and text == normalize(text), REPLAY_ERROR)
            else:
                require(text is None and isinstance(reason, str) and
                        reason in ENGINE_REASONS | CROP_REASONS and
                        (self.reason is None or reason == self.reason), REPLAY_ERROR)
                if reason in ENGINE_REASONS:
                    self.reason = reason
        self.observations.append({**binding, "text": text, "reason": reason})
        return text, reason

    def report(self):
        if self.retained is None:
            metadata = summary(self.engine)
        else:
            metadata = self.retained
            reads, hits, timeouts = (metadata[key] for key in ("reads", "cache_hits", "timeouts"))
            require(len(metadata["observations"]) == len(self.observations)
                    and metadata["reason"] == self.reason
                    and all(type(count) is int and count >= 0 for count in (reads, hits, timeouts))
                    and timeouts <= reads and reads + hits <= len(self.observations)
                    and timeouts == sum(row["reason"] == "ocr_timeout" for row in self.observations),
                    REPLAY_ERROR)
        return {**metadata, "initial_reason": self.initial_reason, "observations": self.observations}
