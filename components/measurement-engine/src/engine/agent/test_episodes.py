import copy
import inspect
from hashlib import sha256
import json

import pytest

from engine.agent import episodes
from engine.agent.episodes import Span, export_policy, native_schema, replay
from engine.custody.archive import Archive


PRODUCERS = {
    "assignment": "scheduler",
    "dispatch": "external-tool-observer",
    "oracle": "held-out-reference",
    "receipt": "evidence-store",
    "repair": "evidence-store",
}


def digest(value):
    return sha256(value.encode()).hexdigest()


def tick(ns, domain="external-observer.boot-a"):
    return {"clock_domain": domain, "tick_ns": ns}


def fixture_rows():
    shared = {
        "episode_id": "episode-a",
        "attempt_id": "attempt-a",
        "dispatch_key": "dispatch-a",
        "input_sha256": digest("synthetic-tape"),
    }
    occurrences = [
        {
            "event_id": event,
            "frame_index": index,
            "pts_ns": pts,
            "recording_sha256": digest("synthetic-recording"),
            "decoded_frame_sha256": digest("same-pixel-content"),
        }
        for event, index, pts in (("click", 2, 100), ("mark", 4, 180))
    ]
    result = digest("synthetic-result")
    role_fields = {
        "assignment": {"requires_media": True, "parent_episode_id": "recorded-source"},
        "dispatch": {
            "outside_capsule": True, "outcome": "complete", "occurrences": occurrences,
            "result_sha256": result,
            "ticks": {
                "episode_start": tick(10), "dispatch": tick(20),
                "usable_result": tick(40), "episode_finish": tick(45),
            },
            "stages": {"provider": {"start": tick(20), "end": tick(40)}},
        },
        "oracle": {
            "independent": True, "witness_id": "oracle-a", "verdict": "match",
            "occurrences": copy.deepcopy(occurrences), "result_sha256": result,
        },
        "receipt": {
            "receipt_id": "receipt-a", "durable": True, "result_sha256": result,
            "repair_ids": ["repair-a"], "committed": tick(70),
        },
        "repair": {
            "repair_id": "repair-a", "bytes_written": 240,
            "window": {"start": tick(100, "custody.boot-a"), "end": tick(130, "custody.boot-a")},
        },
    }
    return {
        role: {**shared, "role": role, "schema": native_schema(role), **fields}
        for role, fields in role_fields.items()
    }


def publish(tmp_path, rows, *, duplicate=(), changed=None, partial=None):
    exports = {}
    for role in rows:
        path = tmp_path / (role + ".jsonl")
        exports[role] = export_policy(path, role, PRODUCERS[role])
    archive = Archive(tmp_path / "store", exports, max_cut_bytes=100_000, disk_reserve_bytes=1)
    cuts = {}
    for role, row in rows.items():
        path = exports[role].path
        line = json.dumps(row) + "\n"
        path.write_text(line + ('{"incomplete":' if role == partial else ""))
        cuts[role] = archive.publish_cut(role, "first")["cut_id"]
        if role in duplicate:
            path.write_text(line)
            cuts[role + "-duplicate"] = archive.publish_cut(role, "second")["cut_id"]
        if changed and role == changed[0]:
            path.write_text(json.dumps(changed[1]) + "\n")
            cuts[role + "-conflict"] = archive.publish_cut(role, "changed")["cut_id"]
    return archive, cuts


def run(tmp_path, rows, **kwargs):
    archive, cuts = publish(tmp_path, rows, **kwargs)
    return replay(archive, cuts.values(), producers=PRODUCERS)


def test_replays_exact_join_idempotently_through_reindex(tmp_path):
    rows = fixture_rows()
    archive, cuts = publish(tmp_path, rows, duplicate=("assignment", "dispatch", "repair"))
    first = replay(archive, [*cuts.values(), cuts["dispatch"]], producers=PRODUCERS)
    assert first.scheduled == first.verified == 1
    episode, = first.episodes
    assert episode.issues == ()
    assert episode.attempt_id == "attempt-a"
    assert episode.parent_episode_id == "recorded-source"
    assert episode.spans["episode_to_usable"] == Span(30)
    assert episode.spans["episode_total"] == Span(35)
    assert episode.spans["provider"] == Span(20)
    assert episode.spans["finish_to_durable_commit"] == Span(25)
    assert episode.repair.observed == episode.repair.timed == 1
    assert episode.repair.bytes_written == 240
    assert episode.repair.total_ns == 30
    assert len(episode.coordinates) == len(cuts)
    for coordinate in episode.coordinates:
        original = archive.row(coordinate["digest"], coordinate["line"])
        assert coordinate in original["coordinates"]
        assert rows[original["row"]["role"]] == original["row"]
    archive.reindex()
    assert replay(archive, reversed(list(cuts.values())), producers=PRODUCERS) == first


def test_reordered_occurrences_with_matching_pixels_and_oracle_are_rejected(tmp_path):
    rows = fixture_rows()
    rows["dispatch"]["occurrences"].reverse()
    rows["oracle"]["occurrences"].reverse()
    report = run(tmp_path, rows)
    assert report.scheduled == 1
    assert report.verified == 0
    assert report.episodes[0].disposition == "REJECTED"
    assert "reordered_occurrences" in report.episodes[0].issues


def test_shifted_pts_does_not_pass_identical_pixel_comparison(tmp_path):
    rows = fixture_rows()
    rows["oracle"]["occurrences"][0]["pts_ns"] += 1
    report = run(tmp_path, rows)
    assert report.scheduled == 1
    assert report.verified == 0
    assert "oracle_occurrence_mismatch" in report.episodes[0].issues


@pytest.mark.parametrize("fault", ["missing", "same_source", "wrong_dispatch", "different_result"])
def test_independent_oracle_must_bind_exact_dispatch_and_result(tmp_path, fault):
    rows = fixture_rows()
    expected = "missing_independent_oracle"
    if fault == "missing":
        del rows["oracle"]
    elif fault == "same_source":
        rows["oracle"]["independent"] = False
    elif fault == "wrong_dispatch":
        rows["oracle"]["dispatch_key"] = "other-dispatch"
        expected = "binding_mismatch_oracle"
    else:
        rows["oracle"]["result_sha256"] = digest("other-result")
        expected = "oracle_result_mismatch"
    report = run(tmp_path, rows)
    assert report.scheduled == 1 and report.verified == 0
    assert report.episodes[0].disposition == "INCOMPLETE"
    assert expected in report.episodes[0].issues
    assert report.episodes[0].repair.total_ns == 30


def test_oracle_role_cannot_reuse_dispatch_producer(tmp_path):
    archive, cuts = publish(tmp_path, fixture_rows())
    with pytest.raises(ValueError, match="oracle_producer_must_be_independent"):
        replay(archive, cuts.values(), producers={**PRODUCERS, "oracle": PRODUCERS["dispatch"]})


def test_preserves_abstention_and_cross_domain_missing_spans(tmp_path):
    rows = fixture_rows()
    rows["oracle"].update(verdict="abstain", abstain_reason="pose-reference-ambiguous")
    rows["dispatch"]["ticks"]["usable_result"] = tick(3, "remote.boot-b")
    rows["receipt"]["committed"] = tick(70, "custody.boot-a")
    rows["repair"]["window"]["end"] = tick(3, "custody.boot-b")
    report = run(tmp_path, rows)
    episode, = report.episodes
    assert report.scheduled == 1 and report.verified == 0
    assert episode.disposition == "ABSTAINED"
    assert episode.abstain_reason == "pose-reference-ambiguous"
    assert episode.spans["episode_to_usable"] == Span(None, "incomparable_clocks")
    assert episode.spans["finish_to_durable_commit"] == Span(None, "incomparable_clocks")
    assert episode.spans["episode_total"] == Span(35)
    assert episode.repair.bytes_written == 240
    assert episode.repair.total_ns is None
    assert episode.repair.timed == 0
    assert episode.repair.spans == (("repair-a", Span(None, "incomparable_clocks")),)


def test_conflicting_dispatch_preserves_both_coordinates_and_one_denominator(tmp_path):
    rows = fixture_rows()
    alternative = {**rows["dispatch"], "outcome": "timeout"}
    report = run(tmp_path, rows, changed=("dispatch", alternative))
    assert report.scheduled == 1 and report.verified == 0
    episode, = report.episodes
    assert "conflicting_dispatch" in episode.issues
    assert len([row for row in episode.coordinates if row["source"] == "dispatch"]) == 2


@pytest.mark.parametrize("fault", ["missing_receipt", "undurable_receipt", "partial_cut", "missing_repair"])
def test_unsettled_custody_withholds_verification_and_exposes_repair_coverage(tmp_path, fault):
    rows = fixture_rows()
    partial = None
    if fault == "missing_receipt":
        del rows["receipt"]
    elif fault == "undurable_receipt":
        rows["receipt"]["durable"] = False
    elif fault == "partial_cut":
        partial = "receipt"
    else:
        del rows["repair"]
    report = run(tmp_path, rows, partial=partial)
    episode, = report.episodes
    assert report.scheduled == 1 and report.verified == 0
    assert episode.disposition == "INCOMPLETE"
    if fault == "missing_receipt":
        assert "missing_receipt" in episode.issues
        assert episode.repair.expected is None and episode.repair.observed == 1
    elif fault == "undurable_receipt":
        assert "receipt_not_durable" in episode.issues
    elif fault == "partial_cut":
        assert report.cut_issues[0][1] == "partial_final_row"
    else:
        assert "repair_lineage_incomplete" in episode.issues
        assert episode.repair.expected == 1 and episode.repair.observed == 0
        assert episode.repair.bytes_written is None and episode.repair.total_ns is None


def test_timeout_drains_to_an_uncertain_episode_without_oracle(tmp_path):
    rows = fixture_rows()
    del rows["oracle"]
    rows["assignment"]["requires_media"] = False
    rows["dispatch"].update(outcome="timeout", occurrences=[])
    report = run(tmp_path, rows)
    assert report.scheduled == 1 and report.verified == 0
    assert report.episodes[0].disposition == "UNCERTAIN"


def _scheduled_action_fixture():
    assignment = {
        "actor": "wa", "reader": "external-reader", "occurrence": "offer-1", "target": "toggle-1",
        "clock": "fixture-clock", "state": "on", "fence_required": True, "offer_ns": 10,
        "deadline_ns": 30,
    }
    action = {key: assignment[key] for key in ("occurrence", "target", "clock")}
    action.update(producer="wa", status="completed", tick_ns=20, fence="done")
    readback = {**action, "producer": assignment["reader"], "state": "on", "tick_ns": 30}
    return assignment, action, readback


def test_scheduled_action_independent_readback():
    from engine.agent.episodes import verify_action_readback

    assignment, action, readback = _scheduled_action_fixture()
    assert verify_action_readback(assignment, action, readback) is None
    assert verify_action_readback(assignment, action, dict(readback)) is None
    assert verify_action_readback(assignment, action, None) == "observer_loss"
    assert verify_action_readback(assignment, action, {**readback, "producer": "wa"}) == (
        "nonindependent_readback"
    )
    assert verify_action_readback(assignment, action, {**readback, "fence": "stale"}) == (
        "action_fence_unverified"
    )


@pytest.mark.parametrize("field,value", [
    ("actor", ""), ("reader", 7), ("reader", "wa"), ("occurrence", " "),
    ("target", ""), ("clock", ""), ("state", None), ("fence_required", 1),
])
def test_scheduled_action_rejects_malformed_assignment(field, value):
    assignment, action, readback = _scheduled_action_fixture()
    assignment[field] = value
    if field in ("occurrence", "target", "clock"):
        action[field] = readback[field] = value
    elif field == "actor":
        action["producer"] = value
    elif field == "reader":
        readback["producer"] = value
    elif field == "state":
        readback["state"] = value
    assert episodes.verify_action_readback(assignment, action, readback) == "invalid_action_assignment"


@pytest.mark.parametrize("fence", ["", " ", 7])
def test_scheduled_action_requires_string_fence(fence):
    assignment, action, readback = _scheduled_action_fixture()
    action["fence"] = readback["fence"] = fence
    assert episodes.verify_action_readback(assignment, action, readback) == "action_fence_unverified"


def test_scheduled_action_accepts_false_state_and_optional_fence():
    assignment, action, readback = _scheduled_action_fixture()
    del assignment["fence_required"], action["fence"], readback["fence"]
    assignment["state"] = readback["state"] = False
    assert episodes.verify_action_readback(assignment, action, readback) is None


@pytest.mark.parametrize("role,field,value,reason,mutation", [
    ("readback", "target", "other", "wrong_action_target",
     ('row.get("target") != assignment["target"]', "False")),
    ("readback", "occurrence", "other", "wrong_action_occurrence",
     ('for row in (action, readback):', 'for row in (action,):')),
    ("readback", "occurrence", "other", "wrong_action_occurrence", None),
    ("readback", "clock", "other", "incomparable_clocks", None),
    ("readback", "state", "off", "wrong_target_state", None),
    ("readback", "producer", "other", "wrong_reader", None),
    ("readback", "tick_ns", 20, "invalid_action_order", None),
    ("readback", "tick_ns", 30.0, "invalid_action_order", ('type(tick) is int', 'True')),
    ("action", "tick_ns", 9, "invalid_action_order",
     ('ticks[0] <= ticks[1] < ticks[2]', 'ticks[1] < ticks[2]')),
    ("action", "tick_ns", 10, None,
     ('ticks[0] <= ticks[1] < ticks[2]', 'ticks[0] < ticks[1]')),
    ("assignment", "offer_ns", -1, "invalid_action_order", ('tick >= 0', 'True')),
    ("readback", "state", 0, "wrong_target_state",
     ('bool in (type(expected_state), type(actual_state))', 'False')),
    ("readback", "state", 1, "wrong_target_state",
     ('bool in (type(expected_state), type(actual_state))', 'False')),
    ("assignment", "state", 0, "wrong_target_state",
     ('bool in (type(expected_state), type(actual_state))', 'False')),
    ("readback", "tick_ns", 31, "late_readback", None),
    ("readback", None, [], "observer_loss", None),
    ("action", "target", "other", "wrong_action_target", None),
    ("action", "status", "failed", "action_unverified", None),
    ("action", "producer", "other", "action_unverified",
     ('action.get("producer") != assignment["actor"] or', 'False or')),
    ("action", None, None, "action_unverified", None),
    ("action", None, [], "action_unverified", None),
    ("assignment", "deadline_ns", 30.0, "invalid_action_deadline", None),
    ("assignment", "deadline_ns", 9, "invalid_action_deadline", None),
])
def test_scheduled_action_faults_kill_weakened_oracle(role, field, value, reason, mutation):
    assignment, action, readback = _scheduled_action_fixture()
    inputs = {"assignment": assignment, "action": action, "readback": readback}
    if field is None:
        inputs[role] = value
    else:
        inputs[role][field] = value
        if field == "state" and type(value) is int:
            other = assignment if role == "readback" else readback
            other["state"] = bool(value)

    def assert_outcome(verify):
        assert verify(**inputs) == reason

    verify = episodes.verify_action_readback
    assert_outcome(verify)
    source = inspect.getsource(verify)
    old, new = mutation or (f'return "{reason}"', 'return False')
    assert old in source
    namespace = vars(episodes).copy()
    exec(compile(source.replace(old, new), "<action-mutant>", "exec"), namespace)
    with pytest.raises(AssertionError):
        assert_outcome(namespace[verify.__name__])
