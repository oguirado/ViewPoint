"""Allowlist and replay the closed Go recorder and independent terminal exports."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from engine.capture.replay import replay_status
from engine.custody.archive import ArchiveError, ExportPolicy, _safe_leaf


CUT_SCHEMA = "viewpoint.capture.cut.v1"
TERMINAL_SCHEMA = "viewpoint.capture.terminal.v1"
COUNTS = dict.fromkeys(("offered", "unsampled", "sampled", "emitted", "dropped", "drained"), int)
BOUNDARY = {
    **dict.fromkeys(("attempt", "sequence", "tick_ns", "counter", "clock_domain", "stage"), int),
    "counter_valid": bool,
}
IDENTITY = {"schema": str, "kind": str, "row_key": str, "producer": int}
CUT_FIELDS = {
    "header": {**IDENTITY, "counts": COUNTS, "first": int, "last": int, "sealed_count": int},
    "sealed_sequence": {**IDENTITY, "sealed_sequence": int},
    "record": {**IDENTITY, "ordinal": int, "boundary": BOUNDARY},
}
TERMINAL_FIELDS = {
    "schema": str, "producer": int, "attempt": int, "clock_domain": int,
    "start_ns": int, "finish_ns": int, "disposition": str,
}
SCHEMAS = {
    CUT_SCHEMA: ({key: rule for fields in CUT_FIELDS.values() for key, rule in fields.items()}, ("row_key",)),
    TERMINAL_SCHEMA: (TERMINAL_FIELDS, ("producer", "attempt")),
}
TERMINAL_DISPOSITIONS = {"COMPLETED", "FAILED", "STOPPED", "CENSORED"}


def collector_conserves(counts):
    """Check accounting independently of timing coverage and product success."""
    return (
        isinstance(counts, Mapping) and all(_uint(counts.get(key)) for key in COUNTS)
        and counts["unsampled"] + counts["sampled"] == counts["offered"]
        and counts["emitted"] + counts["dropped"] == counts["sampled"]
        and counts["emitted"] == counts["drained"]
    )


def _require(condition, reason):
    if not condition:
        raise ArchiveError(reason)


def _uint(value, *, bits=64, minimum=0):
    return type(value) is int and minimum <= value < (1 << bits)


def _validate_row(schema, row):
    if schema == CUT_SCHEMA:
        kind = row.get("kind")
        fields = CUT_FIELDS.get(kind) if type(kind) is str else None
    else:
        fields = TERMINAL_FIELDS
    _require(fields is not None and row.keys() == fields.keys() and _safe_leaf(row, fields),
             "capture_row_shape")
    _require(row["schema"] == schema, "capture_row_schema")
    numbers = ((row[field], 32 if field == "clock_domain" else 64) for field, rule in fields.items()
               if rule is int)
    _require(all(_uint(value, bits=bits) for value, bits in numbers) and row["producer"] > 0,
             "capture_row_integer")
    if schema == TERMINAL_SCHEMA:
        _require(row["attempt"] > 0 and row["clock_domain"] > 0 and
                 row["start_ns"] <= row["finish_ns"] and row["disposition"] in TERMINAL_DISPOSITIONS,
                 "capture_terminal_invalid")
    elif row["kind"] == "record":
        boundary = row["boundary"]
        _require(boundary.keys() == BOUNDARY.keys() and all(
            _uint(value, bits={"clock_domain": 32, "stage": 16}.get(field, 64))
            for field, value in boundary.items() if field != "counter_valid"
        ) and boundary["attempt"] > 0 and boundary["clock_domain"] > 0 and boundary["stage"] > 0
            and (boundary["counter_valid"] or boundary["counter"] == 0), "capture_boundary_invalid")
    elif row["kind"] == "header":
        counts = row["counts"]
        _require(counts.keys() == COUNTS.keys() and all(map(_uint, counts.values())),
                 "capture_counters_invalid")


class _CapturePolicy(ExportPolicy):
    def validate(self, row):
        super().validate(row)
        _validate_row(self.native_schema, row)


def export_policy(path, owner, schema):
    """Register an owner-approved source path under its exact native schema."""
    fields, keys = SCHEMAS[schema]
    required = ("schema", "kind", "producer") if schema == CUT_SCHEMA else tuple(fields)
    return _CapturePolicy(Path(path), owner, schema, deepcopy(fields), keys, required)


@dataclass(frozen=True)
class CaptureBinding:
    """Trusted cut IDs and native identities supplied after an independently closed arm."""

    capture_cut: str
    terminal_cut: str
    capture_source: str
    terminal_source: str
    generation: str
    producer: int
    clock_domain: int
    first: int
    last: int
    attempts: dict[str, int]

    def __post_init__(self):
        _require(_uint(self.producer, minimum=1)
                 and _uint(self.clock_domain, bits=32, minimum=1)
                 and _uint(self.first) and _uint(self.last) and self.first <= self.last
                 and self.capture_cut != self.terminal_cut and self.capture_source != self.terminal_source,
                 "capture_binding_invalid")
        _require(type(self.attempts) is dict and self.attempts and
                 all(_uint(value, minimum=1) for value in self.attempts.values()) and
                 len(set(self.attempts.values())) == len(self.attempts), "capture_attempt_binding_invalid")


def _read(archive, cut_id, schema, source, generation, owner, producer):
    cut = archive.read_cut(cut_id)
    manifest = cut["manifest"]
    _require(
        manifest["status"] == "CLOSED" and manifest["native_schema"] == schema
        and manifest["key_fields"] == list(SCHEMAS[schema][1])
        and manifest["exact_field"] is None
        and (manifest["source"], manifest["generation"], manifest["producer"]) == (source, generation, owner),
        "capture_source_unbound",
    )
    for entry in cut["rows"]:
        row = entry["row"]
        _validate_row(schema, row)
        _require(row["producer"] == producer, "capture_producer_unbound")
    return cut["rows"]


def read_terminals(archive, binding, *, witness):
    """Read the independent journal even when optional capture has a fault."""
    entries = _read(archive, binding.terminal_cut, TERMINAL_SCHEMA, binding.terminal_source,
                    binding.generation, witness, binding.producer)
    terminals = {}
    for entry in entries:
        row = entry["row"]
        attempt = row["attempt"]
        _require(attempt not in terminals, "capture_duplicate_terminal")
        _require(row["clock_domain"] == binding.clock_domain, "capture_terminal_clock_unbound")
        terminals[attempt] = entry
    return terminals


def read_capture(archive, binding, terminals, *, collector):
    """Replay the closed cut against the already authenticated terminal journal."""
    counts, records, _ = _read_capture(archive, binding, terminals, collector=collector)
    return counts, records


def read_replay(archive, binding, *, collector, witness):
    """Return the native ReplayCut disposition and attribution for a verified join."""
    terminals = read_terminals(archive, binding, witness=witness)
    expected = set(binding.attempts.values())
    _require(expected <= terminals.keys(), "capture_missing_terminal")
    _require(terminals.keys() <= expected, "capture_unbound_terminal")
    counts, _, sealed_count = _read_capture(archive, binding, terminals, collector=collector)
    return replay_status(counts, sealed_count)


def _read_capture(archive, binding, terminals, *, collector):
    optional = _read(archive, binding.capture_cut, CUT_SCHEMA, binding.capture_source,
                     binding.generation, collector, binding.producer)
    _require(optional and optional[0]["row"]["kind"] == "header", "capture_header_missing")
    header = optional[0]["row"]
    key = f"cut:{binding.producer}:{binding.first}"
    _require((header["row_key"], header["first"], header["last"]) ==
             (key, binding.first, binding.last), "capture_window_unbound")
    sealed_count = header["sealed_count"]
    counts = header["counts"]
    _require(
        collector_conserves(counts) and len(optional) == 1 + sealed_count + counts["drained"],
        "capture_counts_mismatch",
    )
    population = sealed_count + counts["offered"]
    _require(
        (binding.last == population == 0 if binding.first == 0 else
         population == 0 or population == binding.last - binding.first + 1),
        "capture_window_population_mismatch",
    )
    sequences, records, ordinals = set(), [], set()
    for index, entry in enumerate(optional[1:]):
        row = entry["row"]
        kind = "sealed_sequence" if index < sealed_count else "record"
        _require(row["kind"] == kind, "capture_unexpected_row_kind")
        sequence = row["sealed_sequence"] if kind == "sealed_sequence" else row["boundary"]["sequence"]
        _require(binding.first <= sequence <= binding.last and sequence not in sequences
                 and row["row_key"] == f"{key}:sequence:{sequence}", "capture_sequence_unbound")
        sequences.add(sequence)
        if kind == "record":
            ordinal, boundary = row["ordinal"], row["boundary"]
            _require(0 < ordinal <= counts["offered"] and ordinal not in ordinals,
                     "capture_ordinal_unbound")
            ordinals.add(ordinal)
            terminal = terminals.get(boundary["attempt"])
            _require(terminal is not None and boundary["clock_domain"] == binding.clock_domain
                     and terminal["row"]["start_ns"] <= boundary["tick_ns"] <= terminal["row"]["finish_ns"],
                     "capture_boundary_unbound")
            records.append(boundary)

    latest = {}
    for boundary in sorted(records, key=lambda row: row["sequence"]):
        attempt, tick = boundary["attempt"], boundary["tick_ns"]
        _require(tick >= latest.get(attempt, 0), "capture_tick_regressed")
        latest[attempt] = tick
    return counts, records, sealed_count
