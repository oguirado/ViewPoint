"""Offline C1 custody reducers for registered fixture cuts and the pinned T3 archive."""

from collections import Counter, deque
from fractions import Fraction
from hashlib import sha256
import gzip
import json
from zlib import crc32

from engine.custody.archive import ArchiveError, _parse
from engine.custody.capture import _require, _uint, collector_conserves
from engine.observation.stages import Duration, Span, Tick, _nested_timings
from engine.trials.stat_certificate import assigned_rank


IPC = "connected_core_go_adapter_ipc"
FRAME = "live_frame_publication_and_reader_custody"
EXPORT = "recorder_and_archive_custody"
TIMING = "timing_loss_stage_veto_and_observer_interference"
T3 = "toro_t3_reducer_replay"
PEERS = (1, 4, 16)
MODES = ("closed", "open")
FORMATS = ("rgb24", "png")
FRAME_CAPACITY = 8
COLLECTOR_CAPACITY = 256
CELLS = {
    IPC: {"peers": PEERS, "modes": MODES},
    FRAME: {"peers": PEERS, "modes": MODES, "formats": FORMATS},
    EXPORT: {},
    TIMING: {"capacity": COLLECTOR_CAPACITY},
    T3: {"readers": (1, 2, 4), "formats": ("rgba", "png"), "comparable": None},
}
FIXTURE_CELLS = (IPC, FRAME, EXPORT, TIMING)

FIXTURE_SCHEMA = "viewpoint.c1.fixture-cut.v1"
ROLES = ("schedule", "product", "witness")
TIMING_ROLES = (*ROLES, "collector")
NANOSECONDS = 1_000_000_000


def _digest(data):
    return sha256(data).hexdigest()


def _named(value):
    return isinstance(value, str) and bool(value.strip())


def _hex(value, reason):
    _require(isinstance(value, str), reason)
    try:
        data = bytes.fromhex(value)
    except ValueError as exc:
        raise ArchiveError(reason) from exc
    _require(value == data.hex(), reason)
    return data


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _between(value, start, end):
    return _uint(value) and start <= value <= end


def fixture_cut(encoded, *, cell, run, role, owner, clock):
    data = _parse(encoded)
    _check_fixture_cut(data, cell=cell, run=run, role=role, owner=owner, clock=clock)
    return data


def _check_fixture_cut(data, *, cell, run, role, owner, clock):
    _require(isinstance(data, dict) and data.keys() ==
             {"schema", "cell", "run", "role", "owner", "clock", "status", "rows", "config"}
             and (data["schema"], data["cell"], data["run"], data["role"], data["owner"],
                  data["clock"], data["status"]) ==
             (FIXTURE_SCHEMA, cell, run, role, owner, clock, "CLOSED")
             and isinstance(data["rows"], list) and isinstance(data["config"], dict)
             and all(isinstance(row, dict) for row in data["rows"]), "c1_unbound_cut")


def _index(rows, *, reader=False):
    indexed = {}
    for row in rows:
        key = row.get("occurrence_id")
        _require(_named(key) and _uint(row.get("generation")), "c1_unbound_occurrence")
        if reader:
            _require(_named(row.get("reader")), "c1_unbound_reader")
            key = key, row["reader"]
        _require(key not in indexed, "c1_duplicate_occurrence")
        indexed[key] = row
    return indexed


def _retired(row, finish, close, expected_holders):
    return (
        _between(row.get("retired_ns"), finish, close)
        and row.get("released") == expected_holders
        and row.get("remaining") == []
    )


def _ipc(expected, product, witness, close):
    size = expected.get("envelope_bytes")
    _require(_uint(size, minimum=1) and _sha(expected.get("effect_sha256")), "c1_ipc_schedule")
    sent = witness.get("prefix_bytes")
    admitted = product.get("admitted")
    offer = product["offer_ns"]
    if _uint(sent, minimum=1) and sent == size and admitted is True:
        work = product.get("work_ns")
        end = product.get("work_end_ns")
        admission = product.get("admission_ns")
        if (
            _between(admission, offer, close) and _between(work, admission, close)
            and _between(end, work, witness["receipt_ns"])
            and witness.get("effect_sha256") == expected["effect_sha256"]
            and witness.get("status") == "verified" and product.get("status") == "replied"
        ):
            try:
                effect = _hex(witness.get("effect_hex"), "c1_unreadable_effect")
            except ArchiveError:
                return "invalid_envelope"
            if _digest(effect) == expected["effect_sha256"]:
                return "verified"
    if (
        _uint(sent, minimum=1) and sent < size and admitted is False
        and product.get("status") == "closed" and witness.get("status") == "partial_envelope"
        and witness.get("effect_sha256") is None and witness.get("effect_hex") is None
        and all(product.get(stage) is None for stage in ("admission_ns", "work_ns", "work_end_ns"))
    ):
        return "partial_envelope"
    return "invalid_envelope"


def _png_chunks_valid(data, width, height):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    offset = 8
    phase = "header"
    compressed_bytes = 0
    while len(data) - offset >= 12:
        size = int.from_bytes(data[offset:offset + 4], "big")
        end = offset + size + 8
        name, payload = data[offset + 4:offset + 8], data[offset + 8:end]
        if size > 0x7fff_ffff or end + 4 > len(data):
            return False
        if crc32(name + payload) != int.from_bytes(data[end:end + 4], "big"):
            return False
        if phase == "header":
            if (name != b"IHDR" or size != 13
                    or max(width, height) >= 1 << 31
                    or int.from_bytes(payload[:4], "big") != width
                    or int.from_bytes(payload[4:8], "big") != height):
                return False
            depth, color, compression, filtering, interlace = payload[8:]
            depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
            if depth not in depths.get(color, ()) or compression or filtering or interlace > 1:
                return False
            phase = "before_data"
        elif name == b"IHDR":
            return False
        elif name == b"IDAT":
            if phase == "after_data":
                return False
            compressed_bytes += size
            phase = "data"
        elif name == b"IEND":
            return compressed_bytes > 0 and size == 0 and end + 4 == len(data)
        elif phase == "data":
            phase = "after_data"
        offset = end + 4
    return False


def _frame_publication(expected, product, close):
    width, height = expected.get("width"), expected.get("height")
    _require(_uint(width, minimum=1) and _uint(height, minimum=1)
             and _sha(expected.get("rgb_sha256"))
             and _sha(expected.get("input_sha256"))
             and _named(expected.get("surface")) and _uint(expected.get("native_sequence")),
             "c1_frame_schedule")
    if any(product.get(field) != expected[field] for field in ("surface", "native_sequence")):
        return "wrong_frame_identity"
    try:
        data = _hex(product.get("input_hex"), "c1_unreadable_input")
    except ArchiveError:
        return "wrong_frame_input"
    if _digest(data) != expected["input_sha256"]:
        return "wrong_frame_input"
    if expected["format"] == "rgb24":
        if len(data) != width * height * 3 or expected["input_sha256"] != expected["rgb_sha256"]:
            return "wrong_frame_input"
    elif not _png_chunks_valid(data, width, height):
        return "wrong_frame_input"
    anchor = expected["due_ns"]
    for field in ("offer_ns", "capture_ns", "payload_ns", "published_ns", "emitted_ns", "committed_ns"):
        tick = product.get(field)
        if not _between(tick, anchor, close):
            return "missing_frame_boundary"
        anchor = tick
    if not _uint(product.get("journal_seq")) or product.get("rgb_sha256") != expected["rgb_sha256"]:
        return "wrong_commit"
    return None


def _frame(expected, product, witness, publication_issue, *, evictor):
    if publication_issue is not None:
        return publication_issue
    if any(witness.get(field) != expected[field] for field in ("surface", "native_sequence")):
        return "wrong_frame_identity"
    if product["committed_ns"] > witness["receipt_ns"]:
        return "missing_frame_boundary"
    if witness.get("journal_seq") != product["journal_seq"]:
        return "wrong_commit"
    if witness.get("status") == "evicted":
        if (evictor is not None and witness.get("successor") == evictor["occurrence_id"]
                and _between(evictor["published_ns"], product["published_ns"], witness["receipt_ns"])
                and witness.get("rgb_hex") is None and witness.get("rgb_sha256") is None):
            return "evicted"
        return "unproved_eviction"
    if (witness.get("status") == "verified" and evictor is not None
            and witness["receipt_ns"] >= evictor["published_ns"]):
        return "stale_frame_acceptance"
    try:
        pixels = _hex(witness.get("rgb_hex"), "c1_unreadable_rgb")
    except ArchiveError:
        return "unproved_readback"
    if len(pixels) != expected["width"] * expected["height"] * 3:
        return "wrong_rgb_length"
    if _digest(pixels) != expected["rgb_sha256"] or witness.get("rgb_sha256") != expected["rgb_sha256"]:
        return "corrupt_reader_digest"
    if witness.get("status") == "verified":
        return "verified"
    return "unproved_readback"


def _export(expected, product, witness, close):
    members = expected.get("members")
    _require(isinstance(members, list) and members and all(
        isinstance(member, list) and len(member) == 2 and _named(member[0]) and _sha(member[1])
        for member in members
    ) and len({member[0] for member in members}) == len(members)
        and _named(expected.get("target")), "c1_export_schedule")
    if any(row.get("target") != expected["target"] for row in (product, witness)):
        return "foreign_export_target"
    try:
        payload = _hex(witness.get("archive_hex"), "c1_unreadable_export")
    except ArchiveError:
        return "unreadable_export"
    if witness.get("status") == "duplicate_target":
        if (product.get("status") == "refused" and product.get("started_ns") is None
                and product.get("sealed_ns") is None
                and _sha(expected.get("prior_sha256"))
                and _digest(payload) == expected["prior_sha256"]):
            return "duplicate_target"
        return "prior_export_changed"
    if (not _between(product.get("started_ns"), product["offer_ns"], witness["receipt_ns"])
            or product.get("accepted") != [member[0] for member in members]):
        return "missing_export_boundary"
    if witness.get("producer_survives") is not True:
        return "producer_custody_lost"
    if product.get("status") == "interrupted" and witness.get("status") == "interrupted_export":
        if any(row.get(field) is not None
               for row in (product, witness) for field in ("sealed_ns", "archive_sha256")):
            return "unsealed_export"
        return "interrupted_export"
    try:
        archive = _parse(payload)
    except ArchiveError:
        return "unreadable_export"
    if (product.get("status") != "sealed" or witness.get("status") != "verified"
            or not _between(product.get("sealed_ns"), product["started_ns"], witness["receipt_ns"])
            or product.get("archive_sha256") != _digest(payload)
            or not isinstance(archive, list)
            or any(not isinstance(member, list) or len(member) != 2 or not _named(member[0])
                   for member in archive)):
        return "unsealed_export"
    try:
        reopened = [[name, _digest(_hex(content, "c1_unreadable_member"))] for name, content in archive]
    except ArchiveError:
        return "unreadable_export"
    return "verified" if reopened == members else "export_members_changed"


def _collector(schedule, product, rows, config):
    capacity = config.get("capacity")
    _require(capacity == COLLECTOR_CAPACITY, "c1_collector_capacity")
    pending, drained, emitted = {}, set(), set()
    submitted = 0
    roster = tuple(schedule)
    lost = Counter()
    trigger = None
    latched = False
    last_tick = 0
    for row in rows:
        occurrence, op, tick = row.get("occurrence_id"), row.get("op"), row.get("tick_ns")
        expected = schedule.get(occurrence)
        output = product.get(occurrence)
        _require(expected is not None and output is not None and output.get("admitted") is True
                 and _uint(row.get("generation"))
                 and row["generation"] == output["generation"] == expected["generation"]
                 and _between(output.get("offer_ns"), expected["due_ns"], config["close_ns"])
                 and _between(tick, max(last_tick, output["offer_ns"]), config["close_ns"]),
                 "c1_unbound_collection")
        _require(op == "queue_saturated" or "marker" not in row, "c1_collector_duplicate_marker")
        last_tick = tick
        if op == "drain":
            _require(pending and next(iter(pending)) == occurrence, "c1_collector_drain")
            pending.pop(occurrence)
            drained.add(occurrence)
            continue
        if op == "emitted":
            _require(occurrence in drained and occurrence not in emitted, "c1_collector_emission")
            emitted.add(occurrence)
            continue
        _require(submitted < len(roster) and occurrence == roster[submitted],
                 "c1_collector_submit_order")
        submitted += 1
        if latched:
            _require(op == "disabled", "c1_collector_latch")
            lost["disabled"] += 1
        elif len(pending) == capacity:
            _require(op == "queue_saturated" and row.get("marker") ==
                     "frame timings disabled: queue saturated", "c1_collector_full")
            latched = True
            trigger = submitted
            lost["queue_saturated"] += 1
        else:
            _require(op == "queued", "c1_collector_admission")
            pending[occurrence] = None
    counts = dict(offered=len(schedule), unsampled=0, sampled=submitted, emitted=len(emitted),
                  dropped=sum(lost.values()), drained=len(drained))
    _require(not pending and collector_conserves(counts), "c1_collector_conservation")
    return {**counts, "trigger": trigger, "losses": dict(lost)}


def _stage_timings(cell, expected, product, witness, clock):
    due, offer = expected["due_ns"], product["offer_ns"]
    arrival, terminal = witness["receipt_ns"], witness["terminal_ns"]
    points = {"scheduled_offer": due, "actual_offer": offer, "receipt_arrival": arrival,
              "verified_effect": terminal, "retirement": witness["retired_ns"]}
    names = {
        FRAME: (("capture_ns", "capture"), ("payload_ns", "payload_available"),
                ("published_ns", "publisher_commit"), ("emitted_ns", "adapter_emit"),
                ("committed_ns", "core_commit")),
        EXPORT: (("started_ns", "export_started"), ("sealed_ns", "export_sealed")),
    }.get(cell, (("admission_ns", "admission"), ("work_ns", "work_start"),
                 ("work_end_ns", "work_end")))
    points.update({label: product[key] for key, label in names})
    chain = ("scheduled_offer", "actual_offer", *(label for _, label in names),
             "receipt_arrival", "verified_effect")
    spans = [
        Span("scheduled_response", Tick(clock, due), Tick(clock, terminal)),
        Span("retirement", Tick(clock, terminal), Tick(clock, witness["retired_ns"])),
    ]
    for left, right in zip(chain, chain[1:]):
        spans.append(Span(f"{left}_to_{right}", Tick(clock, points[left]), Tick(clock, points[right]),
                          parent="scheduled_response",
                          queue=right in ("admission", "work_start")))
    reasons = []
    timing = _nested_timings(spans, (), reasons, Tick(clock, due),
                             Duration(witness["retired_ns"] - due))
    _require(not reasons, "c1_unqualified_stage_spans")
    return timing


def reduce_fixture(cell, cuts):
    """Reconcile the external assignment and independently observed terminal roster."""
    _require(cell in FIXTURE_CELLS, "c1_unknown_fixture_cell")
    roles = TIMING_ROLES if cell == TIMING else ROLES
    _require(isinstance(cuts, dict) and cuts.keys() == set(roles), "c1_role_binding")
    _require(all(isinstance(cut, dict) for cut in cuts.values()), "c1_unbound_cut")
    run, clock = (cuts["schedule"].get(field) for field in ("run", "clock"))
    _require(_named(run) and _named(clock), "c1_unbound_cut")
    for role, cut in cuts.items():
        owner = cut.get("owner")
        _require(_named(owner), "c1_unbound_cut")
        _check_fixture_cut(cut, cell=cell, run=run, role=role, owner=owner, clock=clock)
    _require(cuts["product"]["owner"] not in {cuts["schedule"]["owner"], cuts["witness"]["owner"]},
             "c1_independent_owner_required")
    config = cuts["schedule"]["config"]
    schedule = _index(cuts["schedule"]["rows"])
    product = _index(cuts["product"]["rows"])
    witnesses = _index(cuts["witness"]["rows"], reader=cell == FRAME)
    close = config.get("close_ns")
    _require(schedule and _uint(close, minimum=1)
             and all(_uint(row.get("due_ns")) and row["due_ns"] < close for row in schedule.values()),
             "c1_invalid_schedule")
    if cell in (IPC, FRAME):
        peers = {row.get("peer") for row in schedule.values() if _named(row.get("peer"))}
        _require(type(config.get("peers")) is int and config["peers"] in PEERS
                 and len(peers) == config["peers"] and config.get("mode") in MODES
                 and all(_named(row.get("peer")) and _named(row.get("session"))
                         for row in schedule.values()), "c1_peer_matrix")
    if cell == FRAME:
        _require(config.get("format") in FORMATS and config.get("capacity") == FRAME_CAPACITY,
                 "c1_frame_capacity")
    assigned = {}
    for row in schedule.values():
        occurrence = row["occurrence_id"]
        if cell == FRAME:
            readers = row.get("readers")
            _require(isinstance(readers, list) and readers and all(map(_named, readers))
                     and len(set(readers)) == len(readers), "c1_reader_roster")
            holders = row.get("reader_holders")
            _require(isinstance(holders, dict) and holders.keys() == set(readers),
                     "c1_reader_holder_roster")
            assigned.update({
                (occurrence, reader): {**row, "holders": holders[reader], "format": config["format"]}
                for reader in readers
            })
        else:
            assigned[occurrence] = row
    for row in assigned.values():
        holders = row.get("holders")
        _require(isinstance(holders, list) and holders and all(map(_named, holders))
                 and len(set(holders)) == len(holders), "c1_missing_holders")
    _require(product.keys() <= schedule.keys() and witnesses.keys() <= assigned.keys(),
             "c1_unscheduled_observation")
    evictors, publication_issues = {}, {}
    if cell == FRAME:
        for occurrence, row in product.items():
            expected = assigned[occurrence, schedule[occurrence]["readers"][0]]
            if any(row.get(field) != expected[field] for field in ("generation", "peer", "session")):
                publication_issues[occurrence] = "wrong_frame_identity"
            else:
                publication_issues[occurrence] = _frame_publication(expected, row, close)
        publications = sorted((row for key, row in product.items() if publication_issues[key] is None),
                              key=lambda row: row["published_ns"])
        last_journal = -1
        retained = deque(maxlen=FRAME_CAPACITY)
        for index, row in enumerate(publications):
            if index:
                previous = publications[index - 1]
                _require(previous["generation"] < row["generation"]
                         and previous["published_ns"] < row["published_ns"], "c1_publication_rail")
            if row["journal_seq"] <= last_journal:
                publication_issues[row["occurrence_id"]] = "wrong_commit"
                continue
            last_journal = row["journal_seq"]
            if len(retained) == FRAME_CAPACITY:
                evictors[retained[0]["occurrence_id"]] = row
            retained.append(row)
    dispositions, received, stages = {}, {}, {}
    for key, expected in assigned.items():
        occurrence, generation = expected["occurrence_id"], expected["generation"]
        output, witness = product.get(occurrence), witnesses.get(key)
        reason = "missing_product_terminal" if output is None else "missing_witness_terminal"
        if output is not None and witness is not None:
            reason = "wrong_generation"
            if output["generation"] == witness["generation"] == generation:
                reason = "wrong_peer_session"
                if cell not in (IPC, FRAME) or all(
                    row.get(field) == expected[field] for row in (output, witness)
                    for field in ("peer", "session")
                ):
                    reason = "unbound_ticks"
                    offer, receipt, verified = (output.get("offer_ns"), witness.get("receipt_ns"),
                                                witness.get("terminal_ns"))
                    if (_between(offer, expected["due_ns"], close) and _between(receipt, offer, close)
                            and _uint(verified) and verified >= receipt):
                        reason = "late_witness" if verified > close else "unverified_retirement"
                        if verified <= close and _retired(witness, verified, close, expected["holders"]):
                            if cell == FRAME:
                                reason = _frame(expected, output, witness, publication_issues[occurrence],
                                                   evictor=evictors.get(occurrence))
                            else:
                                oracle = _export if cell == EXPORT else _ipc
                                reason = oracle(expected, output, witness, close)
        received[key] = witness.get("receipt_ns") if witness is not None else None
        if reason == "verified":
            stages[key] = _stage_timings(cell, expected, output, witness, clock)
        dispositions[key] = reason
    _check_closed_loop(cell, config, schedule, witnesses, dispositions)
    all_reader_elapsed = {}
    if cell == FRAME:
        for occurrence, row in schedule.items():
            keys = [(occurrence, reader) for reader in row["readers"]]
            complete = all(dispositions[key] == "verified" for key in keys)
            all_reader_elapsed[occurrence] = (
                max(witnesses[key]["terminal_ns"] for key in keys) - product[occurrence]["payload_ns"]
                if complete else None
            )
    return {
        "dispositions": dispositions, "receipt_ns": received, "stage_timings": stages,
        "all_reader_elapsed_ns": all_reader_elapsed,
        "collector": _collector(schedule, product, cuts["collector"]["rows"], config) if cell == TIMING else None,
        **_fixture_metrics(cell, config, schedule, witnesses, dispositions),
    }


def _check_closed_loop(cell, config, schedule, witnesses, dispositions):
    if cell not in (IPC, FRAME) or config["mode"] != "closed":
        return
    settled = ("verified", "evicted") if cell == FRAME else ("verified", "partial_envelope")
    previous = {}
    for occurrence, row in schedule.items():
        peer = row["peer"]
        _require(peer not in previous or previous[peer] is not None and row["due_ns"] >= previous[peer],
                 "c1_closed_loop_early_offer")
        keys = [(occurrence, reader) for reader in row["readers"]] if cell == FRAME else [occurrence]
        previous[peer] = (max(witnesses[key]["terminal_ns"] for key in keys)
                          if all(dispositions[key] in settled for key in keys) else None)


def _fixture_metrics(cell, config, schedule, witnesses, dispositions):
    window = config["close_ns"] - min(row["due_ns"] for row in schedule.values())
    timely, total_bytes = [], 0
    for key, reason in dispositions.items():
        if reason != "verified":
            continue
        if cell == FRAME:
            expected = schedule[key[0]]
            # Canonical JSON prevents separator collisions between occurrence and reader IDs.
            identity = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
            total_bytes += expected["width"] * expected["height"] * 3
        else:
            expected, identity = schedule[key], key
        timely.append((identity, witnesses[key]["terminal_ns"] - expected["due_ns"]))
    assigned, verified = len(dispositions), len(timely)
    return {
        "assigned": assigned, "verified": verified, "verified_rgb_bytes": total_bytes,
        "verified_per_second": Fraction(verified * NANOSECONDS, window),
        "verified_rgb_bytes_per_second": Fraction(total_bytes * NANOSECONDS, window),
        "assigned_p95": assigned_rank(timely, assigned, Fraction(95, 100), common_censoring=False),
        "coverage": "COMPLETE" if verified == assigned else "INCOMPLETE",
    }


T3_PIN = "2f36c12497d0831aa061f67e30e91af7de39471c"
T3_DIGESTS = {
    "manifest.json": "b6f57f24f042dcfcc9a606c126e86fb0549fe2ec6c8cec1e275b3d10cd9b1fc4",
    "schedule.json": "c68cc8edabff047365dc9eeeedf6eedda7b1791d0ae0fd27d59f7cf028d34914",
    "raw.jsonl.gz": "e3b783f55eb76d5995a8f476064e9459d7272500d6ecee311f0abf0fd20416c3",
    "reopen.json": "82a49c7726e0bb69d7013319ca2d20c87a83e356dffc635d3cd83561110f8e9f",
    "service_receipts.json": "6d5308dd80ceaec453986555a0f27d3c2e29911d65e3008307c300a831d2466a",
    "stat.json": "93cceb7df04348875581eb2e7b6c25c00101efbaa24c2165fcb75b22df314b3a",
    "commands.json": "6ca89c24f185c40344b1f656bb31bc2996561216b6e315d8fadf84c983a28997",
}


def _t3_service(entry):
    schema = "toro.sealed-pipe.refusal-checkpoint/v1"
    rows = [_parse(line.encode()) for line in entry["checkpoints_jsonl"].splitlines()]
    _require(len(rows) == 2, "t3_service_open_cut")
    start, end = rows
    _require(start["final"] is False and end["final"] is True
             and start["schema_version"] == end["schema_version"] == schema
             and _named(start["producer_id"]) and start["producer_id"] == end["producer_id"]
             and entry["refusals_jsonl"] == ""
             and all(type(end[key]) is int and end[key] == 0 for key in
                     ("attempted_count", "written_count", "persisted_count", "open_errno",
                      "write_errno", "partial_errno", "sync_errno", "partial_sequence"))
             and end["missing"] == {}
             and end["drops_by_reason"] == dict.fromkeys((
                 "sink_unavailable", "file_limit", "serialization", "write_failed",
                 "partial_write", "after_partial_write",
             ), 0), "t3_service_tail")


def _t3_arm(arm, entries, fixtures, logs):
    _require(entries, "t3_arm_empty")
    terminal = entries[-1]
    wall = terminal.get("WallNS")
    _require(terminal.get("Kind") == "terminal" and terminal.get("Status") == "complete"
             and _uint(wall, minimum=1)
             and _between(terminal.get("ActiveNS"), 1, wall)
             and terminal.get("Frame") == arm["frames"] and terminal.get("Reader") == 0,
             "t3_arm_terminal")
    common = {"Arm": arm["arm"], "Format": arm["format"], "Width": arm["width"],
              "Readers": arm["readers"]}
    _require(all(terminal.get(key) == value for key, value in common.items()), "t3_terminal_binding")
    suffixes = {"BENCH_RC=0", "SCOPE_RC=0"}
    if arm["arm"] != "A":
        suffixes.add("SERVICE_RC=0")
    _require(suffixes <= set(logs.splitlines()), "t3_command_status")
    members = {(frame, reader) for frame in range(1, arm["frames"] + 1)
               for reader in range(1, arm["readers"] + 1)}
    seen, starts, last = set(), {}, {}
    total_rgb, total_input = 0, 0
    for row in entries[:-1]:
        frame, reader = row.get("Frame"), row.get("Reader")
        _require(_uint(frame, minimum=1) and _uint(reader, minimum=1)
                 and (frame, reader) in members and (frame, reader) not in seen
                 and row.get("Kind") == "frame" and row.get("Status") == "verified"
                 and all(row.get(key) == value for key, value in common.items()), "t3_delivery_roster")
        seen.add((frame, reader))
        fixture = fixtures[arm["width"], arm["format"], frame]
        _require(row.get("InputSHA") == fixture["InputSHA"] and row.get("RGBSHA") == fixture["RGBSHA"]
                 and row.get("Height") == fixture["Height"]
                 and row.get("InputBytes") == fixture["Bytes"]
                 and row.get("Ranges") == len(fixture["Ranges"])
                 and row.get("RGBBytes") == arm["width"] * fixture["Height"] * 3, "t3_rgb_witness")
        start, end = row.get("StartNS"), row.get("EndNS")
        _require(_between(start, 0, wall) and _between(end, start + 1, wall)
                 and row.get("LatencyNS") == end - start
                 and starts.setdefault(frame, start) == start, "t3_receipt_clock")
        last[frame] = max(last.get(frame, 0), end)
        total_rgb += row["RGBBytes"]
        total_input += row["InputBytes"]
    _require(seen == members, "t3_missing_delivery")
    return {
        "deliveries": len(seen), "wall_ns": wall,
        "decoded_rgb_bytes": total_rgb, "input_bytes": total_input,
        "decoded_rgb_bytes_per_second": Fraction(total_rgb * NANOSECONDS, wall),
        "all_reader_elapsed_ns": {frame: last[frame] - starts[frame] for frame in sorted(starts)},
    }


def replay_t3(artifacts):
    """Independently reopen the archived roster and exact receipt-based measurements."""
    _require(artifacts.keys() == T3_DIGESTS.keys() and all(
        _digest(artifacts[name]) == digest for name, digest in T3_DIGESTS.items()
    ), "t3_archive_seal")
    manifest = _parse(artifacts["manifest.json"])
    schedule = _parse(artifacts["schedule.json"])
    stat = _parse(artifacts["stat.json"])
    reopen = _parse(artifacts["reopen.json"])
    service = _parse(artifacts["service_receipts.json"])
    commands = _parse(artifacts["commands.json"])
    raw = gzip.decompress(artifacts["raw.jsonl.gz"])
    _require(
        manifest["Schema"] == "toro.t3.frames.manifest/v1" and manifest["Seed"] == schedule["seed"]
        and schedule["schema"] == "toro.t3.frames.schedule/v1"
        and stat["schema"] == "toro.t3.frames.stat/v1"
        and all(stat[key] is None for key in
                ("comparable", "historical_observe_stage_attribution", "native_exclusive_stage_shares"))
        and stat["raw_size"] == len(raw) and stat["raw_sha256"] == _digest(raw)
        and all(stat[f"{key}_sha256"] == T3_DIGESTS[name] for key, name in (
            ("manifest", "manifest.json"), ("schedule", "schedule.json"),
            ("raw_gzip", "raw.jsonl.gz"), ("commands", "commands.json"),
            ("service_receipts", "service_receipts.json"),
        )), "t3_archive_manifest",
    )
    fixtures = {}
    for frame in manifest["Frames"]:
        key = frame["Width"], frame["Format"], frame["Frame"]
        _require(key not in fixtures and _sha(frame["InputSHA"]) and _sha(frame["RGBSHA"])
                 and _uint(frame["Height"], minimum=1) and _uint(frame["Bytes"], minimum=1)
                 and frame["Ranges"] and all(map(_sha, frame["Ranges"])), "t3_fixture_manifest")
        fixtures[key] = frame
    offset, totals = 0, Counter()
    arms, service_ids, aa = {}, set(), {}
    _require(len(schedule["arms"]) == len(stat["arms"]) == stat["complete_arms"], "t3_arm_count")
    for arm, seal in zip(schedule["arms"], stat["arms"], strict=True):
        arm_id = arm["id"]
        _require(arm_id not in arms and all(seal.get(k) == v for k, v in arm.items())
                 and seal["offset"] == offset and seal["status"] == "complete" and seal["rc"] == 0,
                 "t3_arm_schedule")
        data = raw[offset:offset + seal["raw_size"]]
        _require(len(data) == seal["raw_size"] and data.endswith(b"\n")
                 and _digest(data) == seal["raw_sha256"], "t3_arm_seal")
        entries = [_parse(line) for line in data.splitlines()]
        _require(len(entries) == seal["rows"], "t3_arm_rows")
        result = _t3_arm(arm, entries, fixtures, commands[arm_id])
        _require(result["decoded_rgb_bytes"] == seal["stats"]["rgb_bytes_delivered"]
                 and result["input_bytes"] == seal["stats"]["input_equivalent_bytes_delivered"],
                 "t3_legacy_totals")
        if arm["arm"] != "A":
            _t3_service(service[arm_id])
            _require(seal["native_refusals"] == 0, "t3_service_tail")
            service_ids.add(arm_id)
        arms[arm_id] = result
        if arm["group"] == "AA":
            stratum = arm["width"], arm["format"], arm["readers"]
            aa.setdefault(stratum, []).append((arm["position"], result))
        offset += len(data)
        totals["control_deliveries" if arm["group"] == "verify" else "full_deliveries"] += result["deliveries"]
        totals["rows"] += len(entries)
        totals["wall_ns"] += result["wall_ns"]
    _require(offset == len(raw) and service.keys() == service_ids and reopen == {
        "schema": "toro.t3.frames.reopen/v1", "checked_arms": len(arms),
        "checked_rows": totals["rows"], "corrupted_rgb_witness_refused": True,
        "raw_sha256": stat["raw_sha256"], "stat_sha256": T3_DIGESTS["stat.json"], "rc": 0,
    }, "t3_reopen_receipt")
    aa_replay = {}
    for stratum, pair in aa.items():
        _require([position for position, _ in pair] == [1, 2], "t3_aa_order")
        (_, baseline), (_, comparison) = pair
        first, second = (row["all_reader_elapsed_ns"] for row in (baseline, comparison))
        _require(first.keys() == second.keys(), "t3_aa_membership")
        aa_replay[stratum] = {
            "elapsed_delta_ns": {frame: second[frame] - first[frame] for frame in first},
            "wall_rate_delta": comparison["decoded_rgb_bytes_per_second"]
            - baseline["decoded_rgb_bytes_per_second"],
        }
    return {
        **totals, "arms": arms, "manifest_frames": len(fixtures), "service_pairs": len(service_ids),
        "aa_replay": aa_replay, "comparable": stat["comparable"], "role": "reducer only",
        "deployment": "STANDBY",
    }
