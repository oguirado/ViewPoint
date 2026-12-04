"""Discriminating offline controls for the C1 custody reducers."""

from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import gzip
from inspect import getsource
import json
import os
import struct
import subprocess
import zlib

import pytest

from engine.custody import c1_ipc_frames as c1
from engine.custody.archive import ArchiveError
from engine.custody.capture import collector_conserves


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(payload):
    return sha256(payload).hexdigest()


def fixture_png(rgb):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + (
        chunk(b"IDAT", zlib.compress(b"\0" + rgb)) + chunk(b"IEND", b"")
    )


def fixture(cell, *, count=1, peers=1, mode="open", format="rgb24"):
    config = {"close_ns": count * 100 + 100, "peers": peers, "mode": mode, "format": format,
              "capacity": 256 if cell == c1.TIMING else 8}
    rows, products, witnesses = [], [], []
    for i in range(count):
        identity = f"work-{i}"
        due = 100 * i
        peer = i % peers
        binding = dict(occurrence_id=identity, generation=i + 1, peer=f"peer-{peer}",
                       session=f"session-{peer}")
        expected = dict(binding, due_ns=due, holders=[f"fd-{i}"], envelope_bytes=32,
                        effect_sha256=digest(encoded(identity)))
        output = dict(binding, offer_ns=due + 1, work_ns=due + 3, work_end_ns=due + 4,
                      admitted=True, admission_ns=due + 2, status="replied")
        terminal = dict(binding, prefix_bytes=32, effect_sha256=expected["effect_sha256"],
                        effect_hex=encoded(identity).hex(),
                        status="verified", receipt_ns=due + 10, terminal_ns=due + 11,
                        retired_ns=due + 20, released=expected["holders"], remaining=[])
        if cell == c1.FRAME:
            pixels = bytes((0, 0, i % 256))
            payload = fixture_png(pixels) if format == "png" else pixels
            expected.update(surface="surface", native_sequence=i, width=1, height=1,
                            readers=["reader"], reader_holders={"reader": [f"mapping-{i}"]},
                            rgb_sha256=digest(pixels), input_sha256=digest(payload))
            output.update(surface="surface", native_sequence=i, capture_ns=due + 2,
                          payload_ns=due + 3, published_ns=due + 4, emitted_ns=due + 5,
                          committed_ns=due + 6, journal_seq=1000 + i, rgb_sha256=digest(pixels),
                          input_hex=payload.hex())
            terminal.update(reader="reader", surface="surface", native_sequence=i,
                            journal_seq=1000 + i, rgb_hex=pixels.hex(), rgb_sha256=digest(pixels),
                            released=[f"mapping-{i}"])
        if cell == c1.EXPORT:
            pixels = b"rgb"
            archive = encoded([["frame-1", pixels.hex()]])
            expected.update(target="recording", members=[["frame-1", digest(pixels)]])
            output.update(target="recording", started_ns=due + 2, accepted=["frame-1"],
                          status="sealed", sealed_ns=due + 4, archive_sha256=digest(archive))
            terminal.update(target="recording", archive_hex=archive.hex(), producer_survives=True)
        rows.append(expected)
        products.append(output)
        witnesses.append(terminal)
    by_role = {"schedule": rows, "product": products, "witness": witnesses}
    if cell == c1.TIMING:
        by_role["collector"] = []
    return {role: dict(schema=c1.FIXTURE_SCHEMA, cell=cell, run="run", role=role, owner=role,
                       clock="fixture-boot/time-namespace", status="CLOSED", rows=rows,
                       config=config if role == "schedule" else {})
            for role, rows in by_role.items()}


def test_cell_registration():
    matrix = {"peers": (1, 4, 16), "modes": ("closed", "open")}
    assert c1.CELLS == {
        c1.IPC: matrix, c1.FRAME: {**matrix, "formats": ("rgb24", "png")},
        c1.EXPORT: {}, c1.TIMING: {"capacity": 256},
        c1.T3: {"readers": (1, 2, 4), "formats": ("rgba", "png"), "comparable": None},
    }


@pytest.mark.parametrize("role,field,value,reason", [
    ("product", "status", "OPEN", "c1_unbound_cut"),
    ("witness", "clock", "CLOCK_REALTIME", "c1_unbound_cut"),
    ("witness", "run", "other-run", "c1_unbound_cut"),
    ("witness", "owner", "product", "c1_independent_owner_required"),
    ("schedule", "owner", "product", "c1_independent_owner_required"),
    ("schedule", "clock", " ", "c1_unbound_cut"),
    ("schedule", "run", "", "c1_unbound_cut"),
    ("product", "owner", "", "c1_unbound_cut"),
    ("product", "role", "witness", "c1_unbound_cut"),
    ("product", "schema", "foreign", "c1_unbound_cut"),
    ("product", "cell", c1.FRAME, "c1_unbound_cut"),
    ("witness", "rows", [None], "c1_unbound_cut"),
    ("product", "config", None, "c1_unbound_cut"),
])
def test_fixture_cut_envelopes_bind_before_reduction(role, field, value, reason):
    cuts = fixture(c1.IPC)
    assert c1.reduce_fixture(c1.IPC, cuts)["verified"] == 1
    cuts[role][field] = value
    with pytest.raises(ArchiveError, match=reason):
        c1.reduce_fixture(c1.IPC, cuts)


@pytest.mark.parametrize("cell,role", [(c1.IPC, "extra"), (c1.IPC, "witness"), (c1.TIMING, "collector")])
def test_fixture_requires_exact_role_roster(cell, role):
    cuts = timing(False, count=1) if cell == c1.TIMING else fixture(cell)
    assert c1.reduce_fixture(cell, cuts)["verified"] == 1
    if role == "extra":
        cuts[role] = cuts["witness"]
    else:
        cuts.pop(role)
    with pytest.raises(ArchiveError, match="c1_role_binding"):
        c1.reduce_fixture(cell, cuts)

@pytest.mark.parametrize("field,value,reason", [
    ("peers", 2, "c1_peer_matrix"), ("peer_roster", 4, "c1_peer_matrix"),
    ("capacity", 64, "c1_frame_capacity"),
])
def test_unregistered_frame_matrix(field, value, reason):
    cuts = fixture(c1.FRAME, count=2, peers=2 if field == "peers" else 1)
    cuts["schedule"]["config"]["peers" if field == "peer_roster" else field] = value
    with pytest.raises(ArchiveError, match=reason):
        c1.reduce_fixture(c1.FRAME, cuts)


@pytest.mark.parametrize("peers", [1, 4, 16])
@pytest.mark.parametrize("mode", ["open", "closed"])
@pytest.mark.parametrize("cell,fmt", [(c1.IPC, None), (c1.FRAME, "rgb24"), (c1.FRAME, "png")])
def test_registered_peer_matrix(cell, mode, peers, fmt):
    cuts = fixture(cell, count=peers * 2, peers=peers, mode=mode, format=fmt)
    result = c1.reduce_fixture(cell, cuts)
    assert result["coverage"] == "COMPLETE"
    assert result["verified"] == result["assigned"] == peers * 2
    assert result["assigned_p95"]["value_ns"] == 11
    if cell == c1.FRAME:
        assert result["verified_rgb_bytes"] == peers * 2 * 3


def partial(cuts):
    prod, client = cuts["product"]["rows"][0], cuts["witness"]["rows"][0]
    prod.update(admitted=False, status="closed", admission_ns=None, work_ns=None, work_end_ns=None)
    client.update(prefix_bytes=16, status="partial_envelope", effect_sha256=None, effect_hex=None)


def test_partial_is_visible_and_credits_neither_business_nor_tail():
    cuts = fixture(c1.IPC, count=2)
    partial(cuts)
    result = c1.reduce_fixture(c1.IPC, cuts)
    assert result["dispositions"] == {"work-0": "partial_envelope", "work-1": "verified"}
    assert result["assigned"] == 2 and result["verified"] == 1
    assert result["assigned_p95"]["reason"] == "arbitrary_missingness"
    assert result["receipt_ns"]["work-1"] == 110
    timings = {span.name: span for span in result["stage_timings"]["work-1"]}
    assert timings["scheduled_response"].inclusive.ns == 11
    assert timings["scheduled_response"].queue_ns == 2
    assert timings["receipt_arrival_to_verified_effect"].inclusive.ns == 1


@pytest.mark.parametrize("cell,field,value,reason", [
    (c1.IPC, "effect_hex", None, "invalid_envelope"),
    (c1.IPC, "effect_hex", "zz", "invalid_envelope"),
    (c1.FRAME, "rgb_hex", None, "unproved_readback"),
    (c1.FRAME, "rgb_hex", "0a0", "unproved_readback"),
    (c1.FRAME, "rgb_hex", "00", "wrong_rgb_length"),
    (c1.EXPORT, "archive_hex", None, "unreadable_export"),
    (c1.EXPORT, "archive_hex", "zz", "unreadable_export"),
])
def test_bad_witness_bytes_preserve_other_assignments(cell, field, value, reason):
    cuts = fixture(cell, count=2)
    witness = cuts["witness"]["rows"][0]
    witness[field] = value
    if cell == c1.FRAME and reason == "unproved_readback":
        witness["status"] = "unproved"
    result = c1.reduce_fixture(cell, cuts)
    dispositions = {key[0] if cell == c1.FRAME else key: state
                    for key, state in result["dispositions"].items()}
    assert dispositions == {"work-0": reason, "work-1": "verified"}
    assert (result["assigned"], result["verified"]) == (2, 1)

def test_full_envelope_cannot_claim_partial_refusal():
    cuts = fixture(c1.IPC)
    partial(cuts)
    cuts["witness"]["rows"][0]["prefix_bytes"] = 32
    assert c1.reduce_fixture(c1.IPC, cuts)["dispositions"]["work-0"] == "invalid_envelope"


@pytest.mark.parametrize("fault,reason", [
    ("admitted_prefix", "invalid_envelope"), ("stale_session", "wrong_peer_session"),
    ("held_fd", "unverified_retirement"),
])
def test_ipc_fault_needs_partial_progress_session_and_retirement(fault, reason):
    cuts = fixture(c1.IPC)
    partial(cuts)
    prod, client = cuts["product"]["rows"][0], cuts["witness"]["rows"][0]
    if fault == "admitted_prefix":
        prod["admitted"] = True
    elif fault == "stale_session":
        client["session"] = "stale"
    else:
        client["remaining"] = ["fd-0"]
    result = c1.reduce_fixture(c1.IPC, cuts)
    assert result["dispositions"]["work-0"] == reason
    assert result["verified"] == 0


def test_closed_loop_uses_independent_terminal():
    cuts = fixture(c1.IPC, count=2, mode="closed")
    cuts["schedule"]["rows"][1]["due_ns"] = 9
    with pytest.raises(ArchiveError, match="c1_closed_loop_early_offer"):
        c1.reduce_fixture(c1.IPC, cuts)


@pytest.mark.parametrize("second_due", [0, 11])
def test_closed_loop_peer_serializes_across_sessions(second_due):
    cuts = fixture(c1.IPC, count=2, mode="closed")
    for cut in cuts.values():
        cut["rows"][1]["session"] = "session-1"
    cuts["schedule"]["rows"][1]["due_ns"] = second_due
    if second_due == 0:
        with pytest.raises(ArchiveError, match="c1_closed_loop_early_offer"):
            c1.reduce_fixture(c1.IPC, cuts)
    else:
        assert c1.reduce_fixture(c1.IPC, cuts)["verified"] == 2


@pytest.mark.parametrize("fault", [None, "missing", "terminal_after_offer", "wrong_digest"])
def test_closed_loop_requires_every_reader_to_settle(fault):
    cuts = fixture(c1.FRAME, count=2, mode="closed")
    first, second = cuts["schedule"]["rows"]
    second["due_ns"] = 15
    first["readers"].append("reader-2")
    first["reader_holders"]["reader-2"] = ["mapping-2"]
    witnesses = cuts["witness"]["rows"]
    reader = {**witnesses[0], "reader": "reader-2", "released": ["mapping-2"]}
    if fault == "terminal_after_offer":
        reader["terminal_ns"] = 16
    elif fault == "wrong_digest":
        reader["rgb_sha256"] = "0" * 64
    if fault != "missing":
        witnesses.append(reader)
    if fault is None:
        assert c1.reduce_fixture(c1.FRAME, cuts)["verified"] == 3
    else:
        with pytest.raises(ArchiveError, match="c1_closed_loop_early_offer"):
            c1.reduce_fixture(c1.FRAME, cuts)


@pytest.mark.parametrize("claimed", ["rgb24", "png"])
def test_frame_format_cannot_borrow_the_other_input_stratum(claimed):
    cuts = fixture(c1.FRAME, format="png" if claimed == "rgb24" else "rgb24")
    cuts["schedule"]["config"]["format"] = claimed
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"]["work-0", "reader"] == "wrong_frame_input"
    assert result["verified"] == 0


def test_stalled_frame_uses_ninth_publication_and_keeps_all_offered():
    cuts = fixture(c1.FRAME, count=9)
    witness = cuts["witness"]["rows"][0]
    witness.update(status="evicted", rgb_hex=None, rgb_sha256=None, successor="work-8", receipt_ns=808,
                   terminal_ns=809, retired_ns=810)
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"]["work-0", "reader"] == "evicted"
    assert result["assigned"] == 9 and result["verified"] == 8
    assert result["verified_rgb_bytes"] == 24
    assert result["verified_rgb_bytes_per_second"] == Fraction(24_000_000_000, 1000)
    cuts["product"]["rows"].pop()
    assert c1.reduce_fixture(c1.FRAME, cuts)["dispositions"]["work-0", "reader"] == "unproved_eviction"


@pytest.mark.parametrize("receipt,rgb_hex,claimed_digest,reason", [
    (825, None, None, "evicted"), (819, None, None, "missing_frame_boundary"),
    (825, None, "0" * 64, "unproved_eviction"), (825, "000000", None, "unproved_eviction"),
])
def test_frame_ring_can_evict_before_lagging_core_commit(receipt, rgb_hex, claimed_digest, reason):
    cuts = fixture(c1.FRAME, count=9)
    cuts["product"]["rows"][0]["committed_ns"] = 820
    cuts["witness"]["rows"][0].update(
        status="evicted", successor="work-8", rgb_hex=rgb_hex, rgb_sha256=claimed_digest,
        receipt_ns=receipt, terminal_ns=receipt + 1, retired_ns=receipt + 2,
    )
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"]["work-0", "reader"] == reason
    assert (result["assigned"], result["verified"]) == (9, 8)


@pytest.mark.parametrize("last_journal", [10, 9, 1])
def test_frame_journals_must_increase_to_credit_commit_and_eviction(last_journal):
    cuts = fixture(c1.FRAME, count=9)
    for i, (output, witness) in enumerate(zip(cuts["product"]["rows"], cuts["witness"]["rows"])):
        output["journal_seq"] = witness["journal_seq"] = i + 2 if i < 8 else last_journal
    cuts["witness"]["rows"][0].update(receipt_ns=808, terminal_ns=809, retired_ns=810)
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert (result["assigned"], result["verified"]) == (9, 8)
    assert result["dispositions"]["work-0", "reader"] == (
        "stale_frame_acceptance" if last_journal == 10 else "verified"
    )
    assert result["dispositions"]["work-8", "reader"] == (
        "verified" if last_journal == 10 else "wrong_commit"
    )

@pytest.mark.parametrize("receipt,reason", [
    (803, "verified"), (804, "stale_frame_acceptance"), (808, "stale_frame_acceptance"),
])
def test_reader_at_or_after_eviction_gets_no_credit(receipt, reason):
    cuts = fixture(c1.FRAME, count=9)
    cuts["witness"]["rows"][0].update(receipt_ns=receipt, terminal_ns=809, retired_ns=810)
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"]["work-0", "reader"] == reason
    verified = 9 if reason == "verified" else 8
    assert (result["assigned"], result["verified"], result["verified_rgb_bytes"]) == (9, verified, 3 * verified)


@pytest.mark.parametrize("field,value,reason", [
    ("rgb_sha256", "0" * 64, "wrong_commit"), ("surface", "foreign", "wrong_frame_identity"),
    ("generation", 99, "wrong_generation"), ("committed_ns", 1, "missing_frame_boundary"),
    ("input_hex", "zz", "wrong_frame_input"), ("payload_ns", 805, "missing_frame_boundary"),
])
def test_invalid_publication_keeps_assignments_and_cannot_evict(field, value, reason):
    cuts = fixture(c1.FRAME, count=9)
    cuts["product"]["rows"][-1][field] = value
    cuts["witness"]["rows"][0].update(receipt_ns=808, terminal_ns=809, retired_ns=810)
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"]["work-0", "reader"] == "verified"
    assert result["dispositions"]["work-8", "reader"] == reason
    assert (result["assigned"], result["verified"]) == (9, 8)


def test_product_digest_fault_preserves_other_occurrences():
    cuts = fixture(c1.FRAME, count=2)
    cuts["product"]["rows"][0]["rgb_sha256"] = "0" * 64
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["dispositions"] == {("work-0", "reader"): "wrong_commit", ("work-1", "reader"): "verified"}
    assert (result["assigned"], result["verified"]) == (2, 1)


@pytest.mark.parametrize("fault", ["truncated_header_only", "bad_crc", "missing_iend", "missing_idat"])
def test_png_rejects_bad_chunks_even_when_the_schedule_pins_them(fault):
    cuts = fixture(c1.FRAME, format="png")
    expected = cuts["schedule"]["rows"][0]
    output = cuts["product"]["rows"][0]
    data = bytes.fromhex(output["input_hex"])
    changes = {
        "truncated_header_only": data[:33], "bad_crc": data[:32] + bytes([data[32] ^ 1]) + data[33:],
        "missing_iend": data[:-12], "missing_idat": data[:33] + data[-12:],
    }
    bad = changes[fault]
    expected["input_sha256"], output["input_hex"] = digest(bad), bad.hex()
    assert c1.reduce_fixture(c1.FRAME, cuts)["dispositions"]["work-0", "reader"] == "wrong_frame_input"


@pytest.mark.parametrize("field,value,reason", [
    ("rgb_sha256", "0" * 64, "corrupt_reader_digest"),
    ("rgb_hex", "010000", "corrupt_reader_digest"),
    ("journal_seq", 999, "wrong_commit"), ("native_sequence", 999, "wrong_frame_identity"),
    ("terminal_ns", 30_000_000_001, "late_witness"),
])
def test_reader_oracle_requires_independent_content_and_identity(field, value, reason):
    cuts = fixture(c1.FRAME)
    cuts["witness"]["rows"][0][field] = value
    result = c1.reduce_fixture(c1.FRAME, cuts)
    assert result["verified_rgb_bytes"] == 0 and result["assigned"] == 1
    assert result["dispositions"]["work-0", "reader"] == reason
    assert result["assigned_p95"]["value_ns"] is None


def test_reader_fanout_credits_each_reader_once_and_exposes_a_missing_reader():
    cuts = fixture(c1.FRAME)
    assignment = cuts["schedule"]["rows"][0]
    assignment["readers"].append("reader-2")
    assignment["reader_holders"]["reader-2"] = ["mapping-2"]
    first = c1.reduce_fixture(c1.FRAME, cuts)
    assert first["assigned"] == 2 and first["verified_rgb_bytes"] == 3
    assert first["dispositions"]["work-0", "reader-2"] == "missing_witness_terminal"
    assert first["all_reader_elapsed_ns"]["work-0"] is None
    rows = cuts["witness"]["rows"]
    rows.append({**rows[0], "reader": "reader-2", "released": ["mapping-2"]})
    healthy = c1.reduce_fixture(c1.FRAME, cuts)
    assert healthy["verified_rgb_bytes"] == 6
    assert healthy["all_reader_elapsed_ns"]["work-0"] == 8
    rows.append(rows[1])
    with pytest.raises(ArchiveError, match="c1_duplicate_occurrence"):
        c1.reduce_fixture(c1.FRAME, cuts)


def test_reader_past_thirty_second_fixture_horizon_keeps_assignment():
    cuts = fixture(c1.FRAME)
    cuts["schedule"]["config"]["close_ns"] = 30_000_000_000
    witness = cuts["witness"]["rows"][0]
    witness["terminal_ns"] = witness["retired_ns"] = 30_000_000_001
    late = c1.reduce_fixture(c1.FRAME, cuts)
    assert late["assigned"] == 1 and late["verified"] == 0
    assert late["all_reader_elapsed_ns"]["work-0"] is None
    assert late["dispositions"]["work-0", "reader"] == "late_witness"
    witness["terminal_ns"] = witness["retired_ns"] = 30_000_000_000
    assert c1.reduce_fixture(c1.FRAME, cuts)["verified"] == 1


def test_nominal_and_interrupted_export_and_prior_target():
    cuts = fixture(c1.EXPORT)
    assert c1.reduce_fixture(c1.EXPORT, cuts)["verified"] == 1
    product, opener = cuts["product"]["rows"][0], cuts["witness"]["rows"][0]
    product.update(status="interrupted", sealed_ns=None, archive_sha256=None)
    opener.update(archive_hex=b'[["frame'.hex(), status="interrupted_export")
    result = c1.reduce_fixture(c1.EXPORT, cuts)
    assert result["dispositions"] == {"work-0": "interrupted_export"}
    assert result["coverage"] == "INCOMPLETE" and result["verified"] == 0
    product.update(status="refused", started_ns=None)
    opener["status"] = "duplicate_target"
    cuts["schedule"]["rows"][0]["prior_sha256"] = digest(b'[["frame')
    assert c1.reduce_fixture(c1.EXPORT, cuts)["dispositions"]["work-0"] == "duplicate_target"


@pytest.mark.parametrize("payload,seal_claim,reason", [
    (b"", {}, "interrupted_export"), (b"[]", {}, "interrupted_export"),
    (b"[]", {"sealed_ns": 4}, "unsealed_export"),
    (b"[]", {"archive_sha256": digest(b"[]")}, "unsealed_export"),
])
def test_export_interruption_does_not_depend_on_json_parse(payload, seal_claim, reason):
    cuts = fixture(c1.EXPORT, count=2)
    product = cuts["product"]["rows"][0]
    product.update(status="interrupted", sealed_ns=None, archive_sha256=None)
    product.update(seal_claim)
    cuts["witness"]["rows"][0].update(archive_hex=payload.hex(), status="interrupted_export")
    result = c1.reduce_fixture(c1.EXPORT, cuts)
    assert result["dispositions"] == {"work-0": reason, "work-1": "verified"}
    assert (result["assigned"], result["verified"]) == (2, 1)


@pytest.mark.parametrize("member,reason", [
    (["m0", "zz"], "unreadable_export"), (["frame-1", None], "unreadable_export"),
    ([" ", "00"], "unsealed_export"), ([1, "00"], "unsealed_export"),
])
def test_unreadable_export_members_preserve_other_assignments(member, reason):
    cuts = fixture(c1.EXPORT, count=2)
    payload = encoded([member])
    cuts["product"]["rows"][0]["archive_sha256"] = digest(payload)
    cuts["witness"]["rows"][0]["archive_hex"] = payload.hex()
    result = c1.reduce_fixture(c1.EXPORT, cuts)
    assert result["dispositions"] == {"work-0": reason, "work-1": "verified"}
    assert (result["assigned"], result["verified"]) == (2, 1)

@pytest.mark.parametrize("change,reason", [
    ("seal", "unsealed_export"), ("membership", "export_members_changed"),
    ("prior_target", "prior_export_changed"), ("holder", "unverified_retirement"),
])
def test_export_rejects_unsealed_changed_or_owned_artifacts(change, reason):
    cuts = fixture(c1.EXPORT)
    product, opener = cuts["product"]["rows"][0], cuts["witness"]["rows"][0]
    if change == "seal":
        product["archive_sha256"] = "0" * 64
    elif change == "membership":
        changed = encoded([["frame-9", b"rgb".hex()]])
        opener["archive_hex"] = changed.hex()
        product["archive_sha256"] = digest(changed)
    elif change == "prior_target":
        product.update(status="refused", started_ns=None, sealed_ns=None)
        opener["status"] = "duplicate_target"
        cuts["schedule"]["rows"][0]["prior_sha256"] = digest(b"other")
    else:
        opener["remaining"] = ["temp-path"]
    assert c1.reduce_fixture(c1.EXPORT, cuts)["dispositions"]["work-0"] == reason


def timing(saturated, *, count=258):
    cuts = fixture(c1.TIMING, count=count)
    events = cuts["collector"]["rows"]
    for i, row in enumerate(cuts["schedule"]["rows"]):
        base = {key: row[key] for key in ("occurrence_id", "generation")}
        tick = row["due_ns"] + 1
        if saturated and i == 256:
            events.append(dict(base, op="queue_saturated", tick_ns=tick,
                               marker="frame timings disabled: queue saturated"))
            for entry in list(events[:256]):
                events.append({**entry, "op": "drain", "tick_ns": tick + 1})
                events.append({**entry, "op": "emitted", "tick_ns": tick + 1})
        elif saturated and i > 256:
            events.append(dict(base, op="disabled", tick_ns=tick))
        else:
            events.append(dict(base, op="queued", tick_ns=tick))
            if not saturated:
                events.append(dict(base, op="drain", tick_ns=tick + 1))
                events.append(dict(base, op="emitted", tick_ns=tick + 2))
    return cuts


def test_collector_256_to_257_and_latch_keeps_product_population():
    stalled, draining = (c1.reduce_fixture(c1.TIMING, timing(mode)) for mode in (True, False))
    assert stalled["verified"] == draining["verified"] == 258
    assert stalled["collector"] == dict(offered=258, unsampled=0, sampled=258, emitted=256,
                                       dropped=2, drained=256, trigger=257,
                                       losses={"queue_saturated": 1, "disabled": 1})
    assert draining["collector"]["trigger"] is None and draining["collector"]["drained"] == 258


@pytest.mark.parametrize("fault,reason", [
    ("early_drain", "c1_collector_admission"), ("missing_marker", "c1_collector_full"),
    ("reopened_latch", "c1_collector_latch"), ("missing_emission", "c1_collector_conservation"),
    ("missing_drain", "c1_collector_emission"),
])
def test_collector_rejects_wrong_dose_marker_latch_and_drain(fault, reason):
    cuts = timing(True)
    rows = cuts["collector"]["rows"]
    if fault == "early_drain":
        rows[257]["tick_ns"] = 1
        rows.insert(1, rows.pop(257))
    elif fault == "missing_marker":
        rows[256].pop("marker")
    elif fault == "reopened_latch":
        rows[-1]["op"] = "queued"
    elif fault == "missing_emission":
        rows.pop(-2)
    else:
        rows.pop(-3)
    with pytest.raises(ArchiveError, match=reason):
        c1.reduce_fixture(c1.TIMING, cuts)


@pytest.mark.parametrize("fault", ["before_offer", "unadmitted"])
def test_collector_operations_bind_to_an_admitted_offer(fault):
    cuts = timing(False)
    output = cuts["product"]["rows"][0]
    if fault == "unadmitted":
        partial(cuts)
        output["offer_ns"] = 5
    cuts["collector"]["rows"][0]["tick_ns"] = 0 if fault == "before_offer" else 5
    with pytest.raises(ArchiveError, match="c1_unbound_collection"):
        c1.reduce_fixture(c1.TIMING, cuts)


@pytest.mark.parametrize("generation", [0, 1])
def test_collector_requires_integer_generation_from_every_row(generation):
    cuts = timing(False, count=1)
    for cut in cuts.values():
        for row in cut["rows"]:
            row["generation"] = generation
    assert c1.reduce_fixture(c1.TIMING, cuts)["collector"]["emitted"] == 1
    row = cuts["collector"]["rows"][0]
    row["generation"] = bool(generation)
    with pytest.raises(ArchiveError, match="c1_unbound_collection"):
        c1.reduce_fixture(c1.TIMING, cuts)
    del row["generation"]
    with pytest.raises(ArchiveError, match="c1_unbound_collection"):
        c1.reduce_fixture(c1.TIMING, cuts)


@pytest.mark.parametrize("counts,expected", [
    (dict(offered=1, unsampled=0, sampled=1, emitted=1, dropped=0, drained=1), True),
    (dict(offered=1, unsampled=2, sampled=-1, emitted=-1, dropped=0, drained=-1), False),
    (dict(offered=True, unsampled=False, sampled=True, emitted=True, dropped=False, drained=True), False),
    ({"offered": 1}, False), (None, False),
])
def test_collector_conservation_requires_unsigned_counts(counts, expected):
    assert collector_conserves(counts) is expected

def test_reader_digest_control_kills_a_weakened_oracle(monkeypatch):
    # The control test must fail when an incorrect reader digest receives success credit.
    with monkeypatch.context() as patch:
        frame = c1._frame

        def ignore_reader_digest(expected, product, witness, publication_issue, *, evictor):
            changed = {**witness, "rgb_sha256": expected["rgb_sha256"]}
            return frame(expected, product, changed, publication_issue, evictor=evictor)

        patch.setattr(c1, "_frame", ignore_reader_digest)
        with pytest.raises(AssertionError):
            test_reader_oracle_requires_independent_content_and_identity(
                "rgb_sha256", "0" * 64, "corrupt_reader_digest",
            )


def weaken(monkeypatch, fn, original, replacement):
    source = getsource(fn)
    assert source.count(original) == 1
    namespace = {}
    exec(compile(source.replace(original, replacement), fn.__code__.co_filename, "exec"),
         fn.__globals__, namespace)
    monkeypatch.setitem(fn.__globals__, fn.__name__, namespace[fn.__name__])


@pytest.mark.parametrize("cells", [{}, {key: config for key, config in c1.CELLS.items() if key != c1.T3}])
def test_registration_kills_missing_cells(monkeypatch, cells):
    monkeypatch.setattr(c1, "CELLS", cells)
    with pytest.raises(AssertionError):
        test_cell_registration()


@pytest.mark.parametrize("fn,original,replacement,control,args", [
    (c1._ipc, 'and sent < size and admitted is False', 'and sent <= size and admitted is False',
     test_full_envelope_cannot_claim_partial_refusal, ()),
    (c1._frame, 'witness["receipt_ns"] >= evictor["published_ns"]', 'False',
     test_reader_at_or_after_eviction_gets_no_credit, (804, "stale_frame_acceptance")),
    (c1._frame, 'witness.get("successor") == evictor["occurrence_id"]', 'False',
     test_stalled_frame_uses_ninth_publication_and_keeps_all_offered, ()),
    (c1._png_chunks_valid, 'if crc32(name + payload) != int.from_bytes(data[end:end + 4], "big"):',
     'if False:', test_png_rejects_bad_chunks_even_when_the_schedule_pins_them, ("bad_crc",)),
    (c1._export, 'or product.get("archive_sha256") != _digest(payload)', '',
     test_export_rejects_unsealed_changed_or_owned_artifacts, ("seal", "unsealed_export")),
    (c1._collector, '_require(op == "disabled", "c1_collector_latch")', 'pass',
     test_collector_rejects_wrong_dose_marker_latch_and_drain, ("reopened_latch", "c1_collector_latch")),
    (c1._collector, 'emitted=len(emitted)', 'emitted=len(drained)',
     test_collector_rejects_wrong_dose_marker_latch_and_drain,
     ("missing_emission", "c1_collector_conservation")),
    (c1.reduce_fixture, 'config["peers"] in PEERS', 'config["peers"] in range(100)',
     test_unregistered_frame_matrix, ("peers", 2, "c1_peer_matrix")),
    (c1.reduce_fixture, 'len(peers) == config["peers"] and ', '',
     test_unregistered_frame_matrix, ("peer_roster", 4, "c1_peer_matrix")),
    (c1.reduce_fixture, 'and config.get("capacity") == FRAME_CAPACITY', '',
     test_unregistered_frame_matrix, ("capacity", 64, "c1_frame_capacity")),
    (c1._check_fixture_cut, 'data["clock"], data["status"])', 'clock, data["status"])',
     test_fixture_cut_envelopes_bind_before_reduction, ("witness", "clock", "CLOCK_REALTIME", "c1_unbound_cut")),
    (c1._frame, 'and witness.get("rgb_sha256") is None', '',
     test_frame_ring_can_evict_before_lagging_core_commit, (825, None, "0" * 64, "unproved_eviction")),
    (c1.reduce_fixture, 'if row["journal_seq"] <= last_journal:', 'if row["journal_seq"] == last_journal:',
     test_frame_journals_must_increase_to_credit_commit_and_eviction, (1,)),
    (c1._export, 'if product.get("status") == "interrupted" and witness.get("status") == "interrupted_export":',
     'if payload and product.get("status") == "interrupted" and witness.get("status") == "interrupted_export":',
     test_export_interruption_does_not_depend_on_json_parse, (b"", {}, "interrupted_export")),
])
def test_c1_fixture_controls_kill_weakened_rules(monkeypatch, fn, original, replacement, control, args):
    weaken(monkeypatch, fn, original, replacement)
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        control(*args)


def _read_t3_artifacts():
    root = os.environ.get("VP_C1_TORO_REPO")
    if not root:
        pytest.fail("AUSENTE — no inventar: VP_C1_TORO_REPO must locate the pinned Toro Git object")
    return {name: subprocess.check_output(
        ["git", "--no-optional-locks", "-C", root, "show", f"{c1.T3_PIN}:evidencia/frames/{name}"],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"},
    ) for name in c1.T3_DIGESTS}


t3_artifacts = pytest.fixture(scope="module", name="t3_artifacts")(_read_t3_artifacts)


def test_t3_reads_pinned_objects_without_optional_locks_or_fetch(monkeypatch, tmp_path):
    monkeypatch.delenv("VP_C1_TORO_REPO", raising=False)
    with pytest.raises(pytest.fail.Exception, match="AUSENTE.*VP_C1_TORO_REPO"):
        _read_t3_artifacts()
    monkeypatch.setenv("VP_C1_TORO_REPO", str(tmp_path))
    commands = []

    def read(command, *, env):
        assert command[:5] == ["git", "--no-optional-locks", "-C", str(tmp_path), "show"]
        assert env["GIT_OPTIONAL_LOCKS"] == "0" and env["GIT_NO_LAZY_FETCH"] == "1"
        commands.append(command[5])
        return b"fixture"

    monkeypatch.setattr(subprocess, "check_output", read)
    assert _read_t3_artifacts() == dict.fromkeys(c1.T3_DIGESTS, b"fixture")
    assert commands == [f"{c1.T3_PIN}:evidencia/frames/{name}" for name in c1.T3_DIGESTS]


def test_pinned_t3_reconciles_every_archived_row(t3_artifacts):
    result = c1.replay_t3(t3_artifacts)
    assert result["manifest_frames"] == 400
    assert len(result["arms"]) == 60 and result["rows"] == 11_820
    assert result["full_deliveries"] == 11_200 and result["control_deliveries"] == 560
    assert result["wall_ns"] == 316_591_367_285 and result["service_pairs"] == 24
    assert len(result["aa_replay"]) == 12
    assert result["comparable"] is None and result["deployment"] == "STANDBY"
    for arm in result["arms"].values():
        assert arm["decoded_rgb_bytes_per_second"] == Fraction(
            arm["decoded_rgb_bytes"] * 1_000_000_000, arm["wall_ns"],
        )
    with pytest.raises(ArchiveError, match="t3_archive_seal"):
        c1.replay_t3({**t3_artifacts, "reopen.json": b"{}"})


@pytest.mark.parametrize("fault,reason", [
    ("digest", "t3_rgb_witness"), ("missing", "t3_missing_delivery"),
    ("clock", "t3_receipt_clock"),
])
def test_t3_inner_oracle_rejects_bad_rows_after_seal_check(t3_artifacts, fault, reason):
    arm = json.loads(t3_artifacts["schedule.json"])["arms"][0]
    entries = [json.loads(row) for row in
               gzip.decompress(t3_artifacts["raw.jsonl.gz"]).splitlines()[:arm["frames"] + 1]]
    fixtures = {(v["Width"], v["Format"], v["Frame"]): v
                for v in json.loads(t3_artifacts["manifest.json"])["Frames"]}
    logs = json.loads(t3_artifacts["commands.json"])[arm["id"]]
    assert c1._t3_arm(arm, entries, fixtures, logs)["deliveries"] == arm["frames"]
    changed = deepcopy(entries)
    if fault == "digest":
        changed[0]["RGBSHA"] = "0" * 64
    elif fault == "missing":
        changed.pop(0)
    else:
        changed[0]["EndNS"] = 30_000_000_001
    with pytest.raises(ArchiveError, match=reason):
        c1._t3_arm(arm, changed, fixtures, logs)


def test_t3_control_kills_ignored_reader_digest(monkeypatch, t3_artifacts):
    weaken(monkeypatch, c1._t3_arm, ' and row.get("RGBSHA") == fixture["RGBSHA"]', '')
    with pytest.raises(pytest.fail.Exception):
        test_t3_inner_oracle_rejects_bad_rows_after_seal_check(t3_artifacts, "digest", "t3_rgb_witness")


@pytest.mark.parametrize("kind", ["plant", "sham", "under_threshold", "missing_owner"])
def test_w5_leak_sensitivity_reopens_with_c1_capture_controls(tmp_path, kind):
    from engine.custody.cas import EvidenceCAS
    profiles = pytest.importorskip("engine.qualification.profiles")
    venue = pytest.importorskip("engine.safety.venue")
    if not hasattr(profiles, "reopen_c1_cells") or not hasattr(venue, "C1_WARMUP"):
        pytest.skip("W5 C1 qualification interfaces are required for this integration test")

    count = venue.C1_WARMUP + venue.C1_MEASURED
    clock = "fixture-boot/time-namespace"
    slope = {"plant": 1_048_576, "sham": 0, "under_threshold": 524_287,
             "missing_owner": 1_048_576}[kind]
    registered, observations = [], []
    for i in range(count):
        block = f"cycle-{i}"
        deadline = i * 6_000_000_000 + 5_000_000_000
        ticks = [deadline - 2 * venue.C1_CADENCE_NS, deadline - venue.C1_CADENCE_NS]
        retained = max(0, i - venue.C1_WARMUP) * slope
        registered.append(dict(id=block, peak_ticks_ns=ticks, drain_deadline_ns=deadline,
                               phase="warmup" if i < venue.C1_WARMUP else "measured"))
        samples = []
        for tick in (*ticks, deadline):
            owners = [] if kind == "missing_owner" and i == count - 1 else [
                dict(generation="boot:pid:start", tick_ns=tick, pss_bytes=4096 + retained,
                     rss_anon_bytes=2048 + retained)]
            samples.append(dict(tick_ns=tick, processes=owners, shmem_bytes=0,
                                scope_peak_bytes=4096 + retained))
        observations.append(dict(id=block, clock=clock, settled=samples[-1], peaks=samples[:-1]))
    cell = profiles.C1_CELLS[2]
    control = "sham" if kind == "sham" else "plant"
    registration = dict(endpoint="census", control=control, block="memory", clock=clock,
                        generations=["boot:pid:start"], max_skew_ns=0, cycles=registered)
    cas = EvidenceCAS(tmp_path / "census-cas")
    pins = [cas.put(encoded(dict(cell=cell, registration=registration))),
            cas.put(encoded(dict(cell=cell, observations=dict(cycles=observations))))]
    manifest = cas.bind("census", pins, dict(cell=cell, origin="fixture"))
    result = profiles.reopen_c1_cells(cas, manifest)["census"]
    if kind == "missing_owner":
        assert result["pss_slope"] is None
        assert result["issues"] == ((f"cycle-{count - 1}", "incomplete_or_duplicate_process_census"),)
    elif kind == "under_threshold":
        assert result["pss_slope"] == 524_287
        assert result["issues"] == (("memory", "retention_plant_below_sensitivity"),)
    else:
        assert result["pss_slope"] == slope
        assert result["measured_cycles"] == 20
        assert not result["issues"]
