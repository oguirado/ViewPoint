from dataclasses import replace
from fractions import Fraction
from inspect import getsource
import json
from textwrap import dedent

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.observation.stages import (
    Assignment, Calibration, Capture, Coordinate, Delivery, Frame, Freshness, Grant,
    Lease, LiveBinding, Oracle, OuterWitness, Outcome, Path, Profile, Receipt, Render,
    ScheduledOffer, Span, Tick, compare_protected_stages, dispatch_live, duration,
    qualify_observer, replay, replay_sealed, summarize,
)


MS = 1_000_000
ARTIFACT = "a" * 64
SCENE = "b" * 64
PRODUCER = "approved-observer"
SOURCE = Coordinate("c" * 64, 1)
ORACLE = Coordinate("d" * 64, 2)
TIMER = Coordinate("e" * 64, 3)
LINK = Coordinate("f" * 64, 4)


def tick(ms, clock="host-boot"):
    return Tick(clock, ms * MS)


def marks(**milestones):
    return tuple((name, tick(ms)) for name, ms in milestones.items())


def profile(path):
    return Profile(path.value, path, "owner", PRODUCER, "independent-oracle", "outer-harness")


def closed(assignment, *, boundaries, owned=(), outer_ms=100, outer_start_ms=0, frame=None,
           render=None, lease=None, artifact=ARTIFACT):
    subject = assignment.profile
    return Receipt(
        assignment.attempt, subject.id, subject.producer, subject.owner,
        Outcome.COMPLETED, SOURCE, Capture.EXACT, boundaries,
        artifact_digest=artifact, owned_boundaries=owned, frame=frame, render=render,
        lease=lease,
        oracle=Oracle(subject.oracle_issuer, assignment.attempt, artifact, True, ORACLE,
                      frame=frame),
        outer=OuterWitness(subject.timer_issuer, assignment.attempt, tick(outer_start_ms),
                           tick(outer_start_ms + outer_ms), artifact, TIMER),
    )


def protected(attempt, *, delay=0):
    assignment = Assignment(attempt, profile(Path.PROTECTED), Freshness("gen-2", 20))
    receipt = closed(
        assignment,
        boundaries=marks(sentinel=10, identity_checked=12, captured=16, decoded=21 + delay),
        owned=marks(published=23 + delay, released=25 + delay),
        outer_ms=15 + delay, outer_start_ms=10,
        frame=Frame("gen-2", 21, ARTIFACT),
    )
    return assignment, replace(receipt, counters=(("cdp_calls", 3), ("decoded_bytes", 512)))


def rendered(attempt):
    settings = Render(SCENE, "camera-A", 5, "cycles-cpu", 540, 960, "test-preset")
    assignment = Assignment(attempt, profile(Path.RENDER), render=settings)
    receipt = closed(assignment, boundaries=marks(scene_loaded=10, rendered=70, denoised=90, toned=95),
                     owned=marks(start=0, verified=100), render=settings)
    return assignment, replace(receipt, oracle=replace(receipt.oracle, noise_ppm=11, flicker_ppm=8))


def pooled(attempt):
    assignment = Assignment(attempt, profile(Path.POOL))
    grant = Grant("opaque-grant-ref", "owner", "worker-gen-8")
    receipt = closed(assignment, boundaries=(), lease=Lease(grant, grant, tick(41)),
                     owned=marks(requested=0, granted=10, verified=25,
                                 engine_stopped=40, released=45), outer_ms=45)
    return assignment, receipt


def test_protected_delay_appears_in_decode_and_independent_outer_through_release():
    base, base_receipt = protected("base")
    slow, slow_receipt = protected("slow", delay=19)
    results = replay([base, slow], [slow_receipt, base_receipt])
    a, b = results.attempts

    assert a.verified and b.verified
    assert a.parents == (SOURCE, TIMER, ORACLE)
    assert a.outer.ns == 15 * MS and b.outer.ns - a.outer.ns == 19 * MS
    a_times = {name: span.ns for name, span in a.stages}
    b_times = {name: span.ns for name, span in b.stages}
    assert b_times["captured_to_decoded"] - a_times["captured_to_decoded"] == 19 * MS
    assert b_times["published_to_released"] == a_times["published_to_released"] == 2 * MS
    assert [name for name in a_times if a_times[name] != b_times[name]] == [
        "captured_to_decoded", "sentinel_to_published", "sentinel_to_released",
    ]

    summary = summarize(results)["protected"]
    assert summary["outer"] == {"n": 2, "p50_ns": 15 * MS, "p95_ns": 34 * MS, "p99_ns": 34 * MS}
    assert summary["counters"]["cdp_calls"]["per_scheduled"] == Fraction(3)


PROTECTED_STAGES = ("identity_checked_to_captured", "captured_to_decoded")
STAGE_LIMITS = tuple((name, 0) for name in PROTECTED_STAGES)


def scheduled_attempt(line, observer="light", *, shift_capture=0, delay=0, slot="fixture-slot",
                      offset=0):
    attempt = f"fixture-attempt-{line}"
    prof = replace(profile(Path.PROTECTED), observer=observer, offer_issuer="external-schedule")
    offer = ScheduledOffer(prof.offer_issuer, attempt, slot, tick(offset), Coordinate("1" * 64, line))
    assignment = Assignment(attempt, prof, Freshness("gen-2", 20), offer=offer)
    receipt = closed(
        assignment,
        boundaries=marks(sentinel=10 + offset, identity_checked=12 + offset,
                         captured=26 + shift_capture + offset, decoded=41 + delay + offset),
        owned=marks(published=43 + delay + offset, released=45 + delay + offset),
        outer_ms=35 + delay, outer_start_ms=10 + offset, frame=Frame("gen-2", 21, ARTIFACT),
    )
    delivery = Delivery(prof.timer_issuer, attempt, ARTIFACT, tick(4 + offset), tick(44 + delay + offset),
                        Coordinate("2" * 64, line))
    return assignment, replace(
        receipt, delivery=delivery, coordinate=Coordinate("3" * 64, line),
        oracle=replace(receipt.oracle, verified_at=tick(45 + delay + offset),
                       coordinate=Coordinate("4" * 64, line)),
        outer=replace(receipt.outer, coordinate=Coordinate(TIMER.digest, line)),
    )


def scheduled_replay(line, observer="light", **fixture):
    assignment, receipt = scheduled_attempt(line, observer, **fixture)
    return replay([assignment], [receipt])


def assert_external_offer_gate():
    assignment, receipt = scheduled_attempt(1)
    nominal, = replay([assignment], [receipt]).attempts
    missing, = replay([replace(assignment, offer=None)], [receipt]).attempts
    assert nominal.offered_response.ns == 45 * MS
    assert nominal.outer.ns == 35 * MS
    assert nominal.delivery.dispatched_at == tick(4) and nominal.delivery.arrived_at == tick(44)
    assert nominal.verified_at == tick(45) and assignment.offer.coordinate in nominal.parents
    assert missing.verified and missing.outer.ns == 35 * MS
    assert missing.offered_response.ns is None and missing.offered_response.reason == "external_offer_missing"
    summary = summarize(replay([assignment], [receipt]))["protected"]["offered_response"]
    assert (summary["status"], summary["p50_ns"], summary["coverage"]) == ("COMPLETE", 45 * MS, 1)
    return assignment, receipt


def test_observation_profile_rejects_self_issued_offer():
    with pytest.raises(ValueError, match="independent offer binding"):
        replace(profile(Path.PROTECTED), offer_issuer=PRODUCER)


def test_offer_for_another_attempt_cannot_establish_offered_response():
    assignment, receipt = scheduled_attempt(1)
    assignment = replace(assignment, offer=replace(assignment.offer, attempt="other-attempt"))
    result, = replay([assignment], [receipt]).attempts
    assert result.verified
    assert result.offered_response.ns is None
    assert result.offered_response.reason == "external_offer_mismatch"


def test_rejected_receipt_with_verification_tick_cannot_establish_offered_response():
    assignment, receipt = scheduled_attempt(1)
    receipt = replace(receipt, oracle=replace(receipt.oracle, accepted=False))
    result, = replay([assignment], [receipt]).attempts
    assert not result.verified and "oracle_rejected" in result.reasons
    assert result.offered_response.ns is None
    assert result.offered_response.reason == "verification_tick_missing_or_unbound"


def test_offered_response_requires_external_offer_and_bound_clock_order():
    assignment, receipt = assert_external_offer_gate()
    cases = (
        (replace(assignment, offer=replace(assignment.offer, issuer="product")),
         receipt, "external_offer_mismatch"),
        (assignment, replace(receipt, delivery=replace(receipt.delivery, arrived_at=tick(46))),
         "offered_response_order_invalid"),
        (assignment, replace(receipt, oracle=replace(receipt.oracle, verified_at=tick(45, "foreign-boot"))),
         "offered_response_clock_mismatch"),
    )
    for planned, observed, reason in cases:
        result, = replay([planned], [observed]).attempts
        assert result.offered_response.ns is None and result.offered_response.reason == reason


@pytest.mark.parametrize("offer_ms,dispatch_ms,arrive_ms,verify_ms", [
    (0, 4, 5, 6), (100, 101, 102, 103), (0, 11, 44, 45), (0, 4, 42, 45), (5, 4, 44, 45),
])
def test_offered_response_requires_dispatch_before_execution_and_arrival_after_publish(
        offer_ms, dispatch_ms, arrive_ms, verify_ms):
    a, r = scheduled_attempt(1)
    a = replace(a, offer=replace(a.offer, at=tick(offer_ms)))
    r = replace(r, delivery=replace(r.delivery, dispatched_at=tick(dispatch_ms), arrived_at=tick(arrive_ms)),
                oracle=replace(r.oracle, verified_at=tick(verify_ms)))
    result = replay([a], [r])
    attempt, = result.attempts
    assert attempt.verified
    assert attempt.offered_response.ns is None
    assert attempt.offered_response.reason == "offered_response_order_invalid"
    assert summarize(result)["protected"]["offered_response"]["status"] == "INCOMPLETE"


@pytest.mark.parametrize("outer_present", [False, True])
def test_offered_response_requires_bound_execution_start(outer_present):
    a, r = scheduled_attempt(1)
    outer = replace(r.outer, issuer=PRODUCER, start=tick(42)) if outer_present else None
    r = replace(r, boundaries=(), capture=Capture.UNAVAILABLE, outer=outer,
                delivery=replace(r.delivery, dispatched_at=tick(42)))
    result = replay([a], [r])
    attempt, = result.attempts
    assert attempt.verified and attempt.outer.ns is None
    assert attempt.offered_response.ns is None
    assert attempt.offered_response.reason == "offered_start_missing"
    assert summarize(result)["protected"]["offered_response"]["status"] == "INCOMPLETE"


@pytest.mark.parametrize("outer_only", [False, True])
def test_either_execution_start_can_establish_offered_response(outer_only):
    a, r = scheduled_attempt(1)
    if outer_only:
        r = replace(r, boundaries=(), capture=Capture.UNAVAILABLE)
    else:
        r = replace(r, outer=None)
    attempt, = replay([a], [r]).attempts
    assert attempt.verified and attempt.offered_response.ns == 45 * MS


def test_reversed_unbound_outer_does_not_establish_offered_response():
    a, r = scheduled_attempt(1)
    r = replace(r, outer=replace(r.outer, issuer=PRODUCER, start=tick(11), end=tick(10)))
    attempt, = replay([a], [r]).attempts
    assert attempt.verified and attempt.outer.ns is None
    assert attempt.offered_response.reason == "offered_response_order_invalid"


def test_offered_dispatch_cannot_follow_outer_start():
    a, r = scheduled_attempt(1)
    r = replace(r, outer=replace(r.outer, start=tick(2)))
    attempt, = replay([a], [r]).attempts
    assert attempt.verified and attempt.outer.ns == 43 * MS
    assert attempt.offered_response.reason == "offered_response_order_invalid"


@pytest.mark.parametrize("source", ["stage", "outer"])
def test_offered_clock_must_match_stage_and_outer_witnesses(source):
    a, r = scheduled_attempt(1)
    if source == "stage":
        r = replace(r, boundaries=tuple((name, replace(at, clock="other-boot") if name == "captured" else at)
                                        for name, at in r.boundaries))
    else:
        r = replace(r, outer=replace(r.outer, end=replace(r.outer.end, clock="other-boot")))
    attempt, = replay([a], [r]).attempts
    assert attempt.verified
    assert attempt.offered_response.reason == "offered_response_clock_mismatch"


@pytest.mark.parametrize("fixture,completed_ms", [(rendered, 100), (pooled, 25)])
def test_render_and_pool_offered_arrival_requires_owned_verification(fixture, completed_ms):
    a, r = fixture("offered")
    prof = replace(a.profile, offer_issuer="external-schedule")
    a = replace(a, profile=prof, offer=ScheduledOffer(prof.offer_issuer, a.attempt, "slot", tick(0), SOURCE))
    r = replace(r, oracle=replace(r.oracle, verified_at=tick(completed_ms)),
                delivery=Delivery(prof.timer_issuer, a.attempt, ARTIFACT, tick(0), tick(completed_ms), TIMER))
    good, = replay([a], [r]).attempts
    assert good.offered_response.ns == completed_ms * MS
    r = replace(r, delivery=replace(r.delivery, arrived_at=tick(completed_ms - 1)))
    early, = replay([a], [r]).attempts
    assert early.verified and early.offered_response.reason == "offered_response_order_invalid"


def assert_delivery_witness(field, wrong_value, reason):
    a, r = scheduled_attempt(1)
    delivery = replace(r.delivery, **{field: wrong_value}) if field else None
    attempt, = replay([a], [replace(r, delivery=delivery)]).attempts
    assert attempt.verified and attempt.offered_response.ns is None
    assert attempt.offered_response.reason == reason


@pytest.mark.parametrize("field,wrong_value,reason", [
    (None, None, "delivery_witness_missing"),
    ("issuer", PRODUCER, "delivery_witness_mismatch"),
    ("attempt", "another-attempt", "delivery_witness_mismatch"),
    ("artifact_digest", SCENE, "delivery_witness_mismatch"),
])
def test_offered_response_requires_independent_bound_delivery(field, wrong_value, reason):
    assert_delivery_witness(field, wrong_value, reason)


def test_offered_summary_keeps_unfinished_assignments_in_coverage():
    a, first = scheduled_attempt(1)
    b, _ = scheduled_attempt(2, slot="second")
    summary = summarize(replay([a, b], [first]))["protected"]
    assert summary["outcomes"] == {"completed": 1, "unknown": 1}
    offered = summary["offered_response"]
    assert (offered["status"], offered["coverage"], offered["p95_ns"]) == ("INCOMPLETE", Fraction(1, 2), None)


def assert_stage_cancellation_gate():
    baseline = scheduled_replay(1)
    candidate = scheduled_replay(2, shift_capture=-10)
    assert candidate.attempts[0].offered_response == baseline.attempts[0].offered_response
    assert candidate.attempts[0].outer == baseline.attempts[0].outer
    result = compare_protected_stages(baseline, candidate, observer="light", limits_ns=STAGE_LIMITS)
    assert [delta for _, _, delta in result.deltas_ns] == [-10 * MS, 10 * MS]
    assert result.status == "VETO"
    assert result.issues == (("fixture-slot", "protected_stage_harm:captured_to_decoded"),)


def test_protected_cancellation_and_sham_withhold_for_incomplete_support():
    assert_stage_cancellation_gate()
    baseline = scheduled_replay(1)
    compare = lambda candidate: compare_protected_stages(baseline, candidate, observer="light",
                                                          limits_ns=STAGE_LIMITS)
    assert compare(scheduled_replay(2)).status == "PASS"
    assert compare(scheduled_replay(2, slot="different")).issues == (("", "offered_roster_mismatch"),)
    assignment, receipt = scheduled_attempt(2)
    missing = replay([replace(assignment, offer=None)], [receipt])
    assert compare(missing).issues == ((assignment.attempt, "external_offer_missing"),)
    sampled = replay([assignment], [replace(receipt, capture=Capture.SAMPLED)])
    assert compare(sampled).status == "INCOMPLETE"


def test_paired_stages_require_matching_inter_slot_pacing():
    def arm(line, origin, spacing):
        attempts, receipts = zip(scheduled_attempt(line, offset=origin),
                                 scheduled_attempt(line + 1, slot="second", offset=origin + spacing))
        return replay(attempts, receipts)

    baseline = arm(1, 0, 10)
    same_pacing = compare_protected_stages(
        baseline, arm(3, 100, 10), observer="light", limits_ns=STAGE_LIMITS)
    assert same_pacing.status == "PASS"
    slower_pacing = compare_protected_stages(
        baseline, arm(5, 0, 20), observer="light", limits_ns=STAGE_LIMITS)
    assert (slower_pacing.status, slower_pacing.issues) == (
        "INCOMPLETE", (("", "offered_schedule_or_profile_mismatch"),))


def test_protected_stage_allows_harm_at_the_registered_limit():
    baseline = scheduled_replay(1)
    limits = ((PROTECTED_STAGES[1], 5 * MS),)
    for delay, expected in ((4, "PASS"), (5, "PASS"), (6, "VETO")):
        result = compare_protected_stages(baseline, scheduled_replay(2, delay=delay),
                                          observer="light", limits_ns=limits)
        assert result.status == expected


def observer_pairs(delay, *, light_sham=0, detailed_sham=0):
    return ((scheduled_replay(1), scheduled_replay(2, delay=light_sham)),
            (scheduled_replay(3, "detailed"), scheduled_replay(4, "detailed", delay=detailed_sham)),
            (scheduled_replay(5), scheduled_replay(6, "detailed", delay=delay)))


def observer_check(pairs):
    return qualify_observer(*pairs, light="light", detailed="detailed", protected=PROTECTED_STAGES)


def assert_observer_plant():
    result = observer_check(observer_pairs(10))
    assert result.status == "VOID"
    assert dict(result.floors_ns) == {"offered_response": 0, **dict(STAGE_LIMITS)}
    assert ("fixture-slot", "observer_interference:offered_response") in result.issues
    assert ("fixture-slot", "observer_interference:captured_to_decoded") in result.issues
    assert dict((name, delta) for _, name, delta in result.deltas_ns)["offered_response"] == 10 * MS


def test_observer_plant_shams_and_invalid_controls():
    assert_observer_plant()
    light, detailed, mixed = observer_pairs(0)
    assert observer_check((light, detailed, mixed)).status == "PASS"
    wrong = (scheduled_replay(3), detailed[1])
    assert observer_check((light, wrong, mixed)).status == "INCOMPLETE"
    reused = (light[0], mixed[1])
    assert observer_check((light, detailed, reused)).issues == (("", "observer_evidence_reused"),)
    other_scope = (scheduled_replay(5, slot="unmatched"), scheduled_replay(6, "detailed", slot="unmatched"))
    assert observer_check((light, detailed, other_scope)).issues == (("", "observer_calibration_scope_mismatch"),)


def test_observer_uses_largest_absolute_sham_and_mixed_deltas():
    for delay, expected in ((5, "PASS"), (-5, "PASS"), (6, "VOID"), (-6, "VOID")):
        result = observer_check(observer_pairs(delay, light_sham=2, detailed_sham=-5))
        assert dict(result.floors_ns) == {
            "offered_response": 5 * MS, PROTECTED_STAGES[0]: 0, PROTECTED_STAGES[1]: 5 * MS,
        }
        assert result.status == expected


@pytest.mark.parametrize("kind", ["offer", "receipt", "delivery", "oracle", "outer", "all"])
def test_paired_stages_and_observer_reject_custody_row_reuse(kind):
    a, r = scheduled_attempt(1)
    baseline = replay([a], [r])

    def alias(witness):
        return replace(witness.coordinate, cut_id="9" * 64)

    def reuse(line, observer):
        b, s = scheduled_attempt(line, observer)
        if kind in ("offer", "all"):
            b = replace(b, offer=replace(b.offer, coordinate=alias(a.offer)))
        if kind in ("receipt", "all"):
            s = replace(s, coordinate=alias(r))
        for field in ("delivery", "oracle", "outer"):
            if kind in (field, "all"):
                s = replace(s, **{field: replace(getattr(s, field), coordinate=alias(getattr(r, field)))})
        return replay([b], [s])

    paired = compare_protected_stages(baseline, reuse(2, "light"), observer="light", limits_ns=STAGE_LIMITS)
    assert (paired.status, paired.issues) == ("INCOMPLETE", (("", "paired_evidence_reused"),))
    light, detailed, mixed = observer_pairs(0)
    cross_sham = observer_check((light, detailed, (mixed[0], reuse(6, "detailed"))))
    assert (cross_sham.status, cross_sham.issues) == ("INCOMPLETE", (("", "observer_evidence_reused"),))


@pytest.mark.parametrize("mutant", (
    "fallback_to_outer", "net_protected_stages", "ignore_observer", "fallback_without_delivery",
    "ignore_delivery_binding", "ignore_sham_floor", "signed_sham_floor", "signed_mixed_delta",
    "zero_stage_limit", "allow_self_issued_offer", "ignore_offer_attempt", "ignore_verification_result",
    "allow_dispatch_before_offer", "ignore_inter_slot_pacing",
    "allow_missing_execution_start", "trust_unbound_outer_start", "allow_reversed_outer",
))
def test_observation_oracles_kill_weakened_rules(monkeypatch, mutant):
    from engine.observation import stages

    if mutant == "fallback_to_outer":
        original = stages._offered_response

        def fallback(assignment, receipt, verified, *args):
            if assignment.offer is None:
                # The dispatch tick stands in for a missing external schedule.
                return duration(receipt.delivery.dispatched_at, receipt.oracle.verified_at)
            return original(assignment, receipt, verified, *args)

        monkeypatch.setattr(stages, "_offered_response", fallback)
        check = assert_external_offer_gate
    elif mutant == "net_protected_stages":
        original = stages._matched_stage_deltas

        def net(*args):
            result = original(*args)
            return replace(result, deltas_ns=(("fixture-slot", PROTECTED_STAGES[1],
                                               sum(delta for _, _, delta in result.deltas_ns)),))

        monkeypatch.setattr(stages, "_matched_stage_deltas", net)
        check = assert_stage_cancellation_gate
    elif mutant == "ignore_observer":
        original = stages._matched_stage_deltas

        def ignore(*args):
            result = original(*args)
            return replace(result, deltas_ns=tuple((slot, name, 0) for slot, name, _ in result.deltas_ns))

        monkeypatch.setattr(stages, "_matched_stage_deltas", ignore)
        check = assert_observer_plant
    else:
        mutations = {
            "fallback_without_delivery": (stages._offered_response,
                'Duration(None, reason="delivery_witness_missing")', "duration(offer.at, oracle.verified_at)",
                lambda: assert_delivery_witness(None, None, "delivery_witness_missing")),
            "ignore_delivery_binding": (stages._offered_response,
                'return Duration(None, reason="delivery_witness_mismatch")', "pass",
                lambda: assert_delivery_witness("issuer", PRODUCER, "delivery_witness_mismatch")),
            "ignore_sham_floor": (qualify_observer, "results[:2]", "()",
                                  test_observer_uses_largest_absolute_sham_and_mixed_deltas),
            "signed_sham_floor": (qualify_observer, "max(floors[name], abs(delta))", "max(floors[name], delta)",
                                  test_observer_uses_largest_absolute_sham_and_mixed_deltas),
            "signed_mixed_delta": (qualify_observer, "if abs(delta) > floors[name]", "if delta > floors[name]",
                                    test_observer_uses_largest_absolute_sham_and_mixed_deltas),
            "zero_stage_limit": (compare_protected_stages, "delta > limits[name]", "delta > 0",
                                 test_protected_stage_allows_harm_at_the_registered_limit),
            "allow_self_issued_offer": (Profile.__post_init__, " or self.offer_issuer == self.producer", "",
                                        test_observation_profile_rejects_self_issued_offer),
            "ignore_offer_attempt": (stages._offered_response,
                "(offer.issuer, offer.attempt) != (profile.offer_issuer, assignment.attempt)",
                "offer.issuer != profile.offer_issuer",
                test_offer_for_another_attempt_cannot_establish_offered_response),
            "ignore_verification_result": (stages._offered_response, "not verified or ", "",
                test_rejected_receipt_with_verification_tick_cannot_establish_offered_response),
            "allow_dispatch_before_offer": (stages._offered_response,
                "zip(ticks, ticks[1:])", "zip(ticks[1:], ticks[2:])",
                lambda: test_offered_response_requires_dispatch_before_execution_and_arrival_after_publish(5, 4, 44, 45)),
            "ignore_inter_slot_pacing": (stages._schedule_signature, "row.assignment.offer.at.ns - origin", "0",
                                         test_paired_stages_require_matching_inter_slot_pacing),
            "allow_missing_execution_start": (stages._offered_response,
                "if _stages(profile)[0] not in points and not outer_bound:", "if False:",
                lambda: test_offered_response_requires_bound_execution_start(False)),
            "trust_unbound_outer_start": (stages._offered_response,
                "and not outer_bound:", "and outer is None:",
                lambda: test_offered_response_requires_bound_execution_start(True)),
            "allow_reversed_outer": (stages._offered_response,
                "outer is not None and outer.end.ns < outer.start.ns", "False",
                test_reversed_unbound_outer_does_not_establish_offered_response),
        }
        original, before, after, check = mutations[mutant]
        source = dedent(getsource(original))
        assert source.count(before) == 1
        scope = {}
        code = compile(source.replace(before, after), original.__code__.co_filename, "exec")
        exec(code, vars(stages), scope)
        replacement = scope[original.__name__]
        if mutant == "allow_self_issued_offer":
            monkeypatch.setattr(Profile, "__post_init__", replacement)
        else:
            monkeypatch.setattr(stages, original.__name__, replacement)
            monkeypatch.setitem(globals(), original.__name__, replacement)
    expected_failure = pytest.fail.Exception if mutant == "allow_self_issued_offer" else AssertionError
    with pytest.raises(expected_failure):
        check()


@pytest.mark.parametrize("frame", [Frame("gen-1", 30, ARTIFACT), Frame("gen-2", 20, ARTIFACT)])
def test_stale_generation_or_occurrence_fails_even_with_accepting_independent_oracle(frame):
    assignment, good = protected("frame")
    stale = replace(good, frame=frame, oracle=replace(good.oracle, frame=frame))
    result = replay([assignment], [stale]).attempts[0]
    assert not result.verified
    assert result.reasons == ("stale_or_unbound_frame",)
    assert result.outer.ns == 15 * MS


def test_attempts_held_in_denominator_with_miss_missing_release_or_missing_receipt():
    a, good = protected("valid")
    b, miss = protected("miss")
    miss = replace(miss, outcome=Outcome.MISSED, outer=None, oracle=None,
                   counters=(("cdp_calls", 0),))
    c, unreleased = protected("unreleased")
    unreleased = replace(unreleased, owned_boundaries=marks(published=23))
    d, _ = protected("absent")
    result = replay([a, b, c, d], [good, miss, unreleased])

    assert result.attempts[2].reasons == ("incomplete_exact_boundaries", "owned_release_unproven")
    assert result.attempts[3].reasons == ("receipt_missing",)
    summary = summarize(result)["protected"]
    assert summary["scheduled"] == 4
    assert summary["verified"] == 1
    assert summary["outcomes"] == {"completed": 2, "missed": 1, "unknown": 1}
    assert summary["outer"]["n"] == 1
    assert summary["counters"]["cdp_calls"] == {
        "known": 3, "total_observed": 6, "per_scheduled": None,
    }


def test_render_keeps_measured_quality_on_rejection_and_refuses_changed_device():
    a, good = rendered("approved")
    b, wrong_device = rendered("changed-device")
    wrong_device = replace(wrong_device, render=replace(b.render, device="cycles-gpu"))
    c, rejected_quality = rendered("rejected-quality")
    rejected_quality = replace(rejected_quality, oracle=replace(rejected_quality.oracle,
                                                                 accepted=False, noise_ppm=101))
    replays = replay([a, b, c], [good, wrong_device, rejected_quality])
    nominal, mismatched, rejected = replays.attempts
    assert nominal.verified
    assert not mismatched.verified
    assert mismatched.reasons == ("render_identity_or_device_mismatch",)
    assert not rejected.verified
    assert rejected.reasons == ("quality_rejected",)
    assert dict(rejected.quality) == {"noise_ppm": 101, "flicker_ppm": 8, "detail_error_ppm": None}
    assert summarize(replays)["render"]["stages"]["scene_loaded_to_rendered"]["p95_ns"] == 60 * MS


def test_lease_binds_owned_grant_and_release_and_preserves_timed_out_wait():
    a, good = pooled("good")
    b, ambiguous = pooled("ambiguous")
    ambiguous = replace(ambiguous, lease=replace(
        ambiguous.lease, release=replace(ambiguous.lease.release, process_generation="worker-gen-9"),
    ))
    c, expired = pooled("expired")
    expired = replace(expired, lease=replace(expired.lease, expires=tick(39)))
    d, timeout = pooled("timeout")
    timeout = replace(timeout, outcome=Outcome.TIMEOUT, owned_boundaries=marks(requested=0, timeout=60),
                      outer=None, lease=None, oracle=None)
    results = replay([a, b, c, d], [good, ambiguous, expired, timeout])
    nominal, mismatch, late, censored = results.attempts
    assert nominal.verified
    assert not mismatch.verified and "ambiguous_lease" in mismatch.reasons
    assert not late.verified and "lease_order_or_expiry_unproven" in late.reasons
    assert not censored.verified and "timeout" in censored.reasons
    stats = summarize(results)["pool"]
    assert stats["scheduled"] == 4
    assert stats["stages"]["requested_to_granted"]["p50_ns"] == 10 * MS
    assert stats["stages"]["engine_stopped_to_released"]["p50_ns"] == 5 * MS
    assert stats["request_to_timeout"]["p95_ns"] == 60 * MS


def test_incomparable_clocks_keep_local_spans_and_explicit_timing_coverage():
    assignment, receipt = rendered("cross-clock")
    native = (
        ("start", tick(0)), ("scene_loaded", tick(10)), ("rendered", tick(50, "device")),
        ("denoised", tick(90)), ("toned", tick(95)), ("verified", tick(100)),
    )
    outer = replace(receipt.outer, start=tick(0), end=tick(82, "device"))
    receipt = replace(receipt, boundaries=native, outer=outer)

    unresolved = replay([assignment], [receipt])
    attempt = unresolved.attempts[0]
    assert attempt.verified
    assert attempt.outer.ns is None
    assert "clock_calibration_missing_or_ambiguous" in attempt.reasons
    stages = summarize(unresolved)["render"]
    assert stages["outer"]["n"] == 0
    assert stages["stages"]["scene_loaded_to_rendered"]["n"] == 0
    assert stages["stages"]["denoised_to_toned"]["p95_ns"] == 5 * MS

    link = Calibration("device", "host-boot", 0, 100 * MS, 20 * MS, MS, LINK)
    calibrated = replay([assignment], [receipt], calibrations=[link]).attempts[0]
    assert calibrated.verified and calibrated.outer.ns == 102 * MS
    assert calibrated.outer.uncertainty_ns == MS and LINK in calibrated.parents
    assert dict(calibrated.stages)["rendered_to_denoised"].ns == 20 * MS
    assert duration(tick(69), tick(50, "device"), (link,)).reason == "clock_uncertainty"
    assert duration(tick(69), tick(50, "device"), (link, link)).ns is None
    assert duration(tick(0), tick(101, "device"), (link,)).ns is None


def test_recorder_loss_preserves_owned_close_oracle_and_independent_timer():
    assignment, receipt = protected("optional-loss")
    receipt = replace(receipt, capture=Capture.UNAVAILABLE)
    result = replay([assignment], [receipt]).attempts[0]
    assert result.verified and result.outer.ns == 15 * MS
    assert result.reasons == ("optional_stages_unavailable",)
    assert dict(result.stages)["captured_to_decoded"].ns is None
    assert dict(result.stages)["published_to_released"].ns == 2 * MS
    assert dict(result.counters)["decoded_bytes"] is None


def test_unbound_oracle_and_timer_cannot_supply_verified_latency():
    assignment, receipt = protected("bound")
    bad_oracle = replace(receipt, oracle=replace(receipt.oracle, attempt="different-attempt"))
    bad_timer = replace(receipt, outer=replace(receipt.outer, issuer=PRODUCER))
    assert not replay([assignment], [bad_oracle]).attempts[0].verified
    timer_result = replay([assignment], [bad_timer])
    assert timer_result.attempts[0].verified
    assert timer_result.attempts[0].outer.reason == "independent_timer_mismatch"
    assert summarize(timer_result)["protected"]["outer"]["n"] == 0
    premature = replace(receipt, outer=replace(receipt.outer, end=tick(23)))
    result = replay([assignment], [premature]).attempts[0]
    assert result.outer.reason == "independent_timer_does_not_cover_boundaries"


def test_duplicates_count_once_and_conflict_survives_with_both_coordinates():
    assignment, receipt = protected("unique")
    other_coordinate = replace(receipt, coordinate=Coordinate("c" * 64, 5))
    duplicate = replay([assignment], [receipt, other_coordinate])
    assert duplicate.attempts[0].verified
    assert other_coordinate.coordinate in duplicate.attempts[0].parents
    assert summarize(duplicate)["protected"]["scheduled"] == 1
    conflict = replace(other_coordinate, counters=(("cdp_calls", 5),))
    failed = replay([assignment], [receipt, conflict]).attempts[0]
    assert not failed.verified
    assert failed.reasons == ("conflicting_attempt_receipts",)
    assert failed.parents == (SOURCE, conflict.coordinate)


def test_replay_keeps_custody_coordinates_after_reindex_and_refuses_partial_cut(tmp_path):
    schema = "observation-fixture.v1"
    export = tmp_path / "approval.jsonl"
    native = {
        "schema": schema, "attempt": "sealed", "state": "completed", "profile": "protected",
        "owner": "owner", "producer": PRODUCER, "occurrence": 21, "generation": "gen-2",
        "artifact_digest": ARTIFACT, "clock": "host-boot", "published_ns": 23 * MS,
        "released_ns": 25 * MS,
    }
    payload = json.dumps(native) + "\n"
    export.write_text(payload)
    policy = ExportPolicy(export, PRODUCER, schema, {key: type(value) for key, value in native.items()},
                          ("attempt",), tuple(native))
    archive = Archive(tmp_path / "archive", {"observations": policy},
                      max_cut_bytes=16_384, disk_reserve_bytes=1)
    cut = archive.publish_cut("observations", "g1")["cut_id"]
    assignment, fixture = protected("sealed")
    # Independent fixture witnesses are joined from a separate binding, then
    # replay verifies that their attempt, generation and artifact agree.
    independent = {"sealed": (fixture.oracle, fixture.outer)}

    def decode(row, coordinate):
        frame = Frame(row["generation"], row["occurrence"], row["artifact_digest"])
        oracle, outer = independent[row["attempt"]]
        return Receipt(
            row["attempt"], row["profile"], row["producer"], row["owner"], Outcome(row["state"]),
            coordinate, Capture.UNAVAILABLE, frame=frame, artifact_digest=frame.digest,
            oracle=oracle, outer=outer,
            owned_boundaries=tuple((name, Tick(row["clock"], row[f"{name}_ns"]))
                                   for name in ("published", "released")),
        )

    def load(cut_id, **overrides):
        inputs = dict(assignments=[assignment], producer=PRODUCER, native_schema=schema, decode=decode)
        return replay_sealed(archive, cut_id, **(inputs | overrides))

    first = load(cut)
    result, = first.attempts
    assert result.verified
    parent = result.parents[0]
    assert parent.cut_id == cut
    assert archive.row(parent.digest, parent.line)["row"] == native
    archive.reindex()
    assert load(cut) == first
    assert load(cut, producer="wrong-owner").cut_issues == ((cut, "cut_binding_mismatch"),)
    assert load(cut, decode=lambda row, coord: fixture).cut_issues == (
        (cut, "invalid_projection_at_line_1"),
    )

    with export.open("a") as stream:
        stream.write('{"unfinished":')
    partial = archive.publish_cut("observations", "g1", start_offset=len(payload.encode()))["cut_id"]
    partial_result = load(partial)
    assert partial_result.cut_issues == ((partial, "cut_not_closed"),)
    assert summarize(partial_result)["protected"]["scheduled"] == 1
    assert summarize(partial_result)["protected"]["verified"] == 0


def test_live_sampling_requires_pinned_owner_and_owner_dispatch_clearance():
    assignment, _ = protected("live")
    calls = []

    def release():
        calls.append("released")

    def owner_gate(owner, attempt, start):
        assert (owner, attempt) == ("owner", "live")
        if not ready:
            raise PermissionError("owner closed admission")
        start()

    valid = LiveBinding(assignment.profile, ARTIFACT, owner_gate)
    ready = False
    for denied in (None, replace(valid, profile=profile(Path.RENDER)),
                   replace(valid, verified_baseline_digest=""), valid):
        with pytest.raises(PermissionError):
            dispatch_live(assignment, denied, release)
    assert calls == []
    ready = True
    dispatch_live(assignment, valid, release)
    assert calls == ["released"]


@pytest.mark.parametrize(("root_window", "root_n", "child_n"), [
    ((11, 20), 1, 1),
    ((26, 34), 0, 0),
    ((8, 20), 0, 0),
    ((11, 12), 1, 0),
    ((10, 25), 1, 1),
])
def test_nested_span_tree_is_inside_independent_timer(root_window, root_n, child_n):
    assignment, receipt = protected("nested")
    start, end = root_window
    spans = (Span("decode_work", tick(start), tick(end)),
             Span("decode_child", tick(start + 1), tick(start + 2), parent="decode_work"))
    replayed = replay([assignment], [replace(receipt, spans=spans)])
    assert replayed.attempts[0].verified
    result = summarize(replayed)["protected"]
    assert result["outer"]["p95_ns"] == 15 * MS
    assert result["nested"]["decode_work"]["inclusive"]["n"] == root_n
    assert result["nested"]["decode_child"]["inclusive"]["n"] == child_n


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP E04: enqueue is accepted as device completion")
def test_enqueue_does_not_establish_device_completion():
    assignment, receipt = rendered("gpu-render")
    settings = replace(assignment.render, device="cycles-gpu")
    assignment = replace(assignment, render=settings)
    completion = replace(receipt, render=settings)
    enqueue = replace(
        completion,
        boundaries=tuple((name, tick(11) if name == "rendered" else point)
                         for name, point in completion.boundaries),
    )

    completed = summarize(replay([assignment], [completion]))["render"]
    queued = summarize(replay([assignment], [enqueue]))["render"]
    assert queued["verified"] == completed["verified"] == 1
    assert queued["outcomes"] == completed["outcomes"] == {"completed": 1}
    assert queued["outer"]["p95_ns"] == completed["outer"]["p95_ns"] == 100 * MS
    assert queued["stages"]["scene_loaded_to_rendered"]["p95_ns"] in (None, 60 * MS)


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP E08: missing receipts leave the assigned p95 unidentified")
def test_missing_slow_tail_is_not_identified():
    fast, fast_receipt = protected("fast")
    slow, slow_receipt = protected("slow", delay=100)
    complete = summarize(replay([fast, slow], [fast_receipt, slow_receipt]))["protected"]
    partial = summarize(replay([fast, slow], [fast_receipt]))["protected"]
    fast_only = summarize(replay([fast], [fast_receipt]))["protected"]

    assert complete["outer"]["p95_ns"] == 115 * MS
    assert fast_only["outer"]["p95_ns"] == 15 * MS
    assert partial["scheduled"] == 2 and partial["verified"] == 1
    assert partial["reasons"]["receipt_missing"] == 1
    assert partial["timing_coverage"]["outer"] == Fraction(1, 2)
    assert partial["outer"] != fast_only["outer"], "the conditional p95 omits the unknown assigned tail"


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP E08: aggregation discards clock calibration uncertainty")
def test_aggregate_carries_cross_clock_calibration_error():
    assignment, receipt = protected("cross-clock")
    assert receipt.outer is not None
    # Keep the calibrated end clear of the last owned boundary by more than the error.
    shifted = replace(receipt, outer=replace(receipt.outer, end=tick(135, "remote")))
    calibration = Calibration("host-boot", "remote", 0, 100 * MS, 100 * MS, 0, LINK)
    precise = replay([assignment], [shifted], calibrations=[calibration])
    uncertain = replay(
        [assignment], [shifted], calibrations=[replace(calibration, uncertainty_ns=5 * MS)],
    )
    a, = precise.attempts
    b, = uncertain.attempts
    assert a.verified and b.verified
    assert a.outer.ns == b.outer.ns == 25 * MS
    assert a.outer.uncertainty_ns == 0 and b.outer.uncertainty_ns == 5 * MS
    assert summarize(precise)["protected"]["outer"] != summarize(uncertain)["protected"]["outer"]


def test_observation_roster_does_not_prove_open_loop_offers():
    assignments = []
    receipts = []
    scheduled_ms = (10, 15, 20)
    start_ms = scheduled_ms[0]
    for index in range(len(scheduled_ms)):
        registered = replace(profile(Path.PROTECTED), offer_issuer="external-schedule")
        assignment = Assignment(f"paced-{index}", registered, Freshness("gen-2", 20))
        receipt = closed(
            assignment,
            boundaries=marks(sentinel=start_ms, identity_checked=start_ms + 2,
                             captured=start_ms + 6, decoded=start_ms + 11),
            owned=marks(published=start_ms + 13, released=start_ms + 15),
            outer_ms=15, outer_start_ms=start_ms, frame=Frame("gen-2", 21, ARTIFACT),
        )
        assignments.append(assignment)
        receipts.append(receipt)
        start_ms += 15

    assert [receipt.outer.start for receipt in receipts] == [tick(10), tick(25), tick(40)]
    assert [receipt.outer.start for receipt in receipts] != [tick(ms) for ms in scheduled_ms]
    summary = summarize(replay(assignments, receipts))["protected"]
    assert summary["scheduled"] == summary["verified"] == len(scheduled_ms)
    assert summary["outer"]["n"] == len(scheduled_ms)
    assert summary["reasons"]["external_offer_missing"] == len(scheduled_ms)
    offered = summary["offered_response"]
    assert (offered["status"], offered["observed"], offered["p95_ns"]) == ("INCOMPLETE", 0, None)


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP E10: dispatch can return without releasing the owner callback")
def test_live_dispatch_detects_suppressed_owner_callback():
    assignment, _ = protected("callback")
    releases = []

    def release():
        releases.append(assignment.attempt)

    def invoke(owner, attempt, start):
        assert (owner, attempt) == (assignment.profile.owner, assignment.attempt)
        start()

    def suppress(owner, attempt, start):
        assert (owner, attempt) == (assignment.profile.owner, assignment.attempt)
        assert callable(start)

    binding = LiveBinding(assignment.profile, ARTIFACT, invoke)
    dispatch_live(assignment, binding, release)
    assert releases == [assignment.attempt]
    with pytest.raises((PermissionError, RuntimeError)):
        dispatch_live(assignment, replace(binding, dispatch=suppress), release)
    assert releases == [assignment.attempt]
