"""Offline acceptance checks for F3-1-SOL-POLICY."""

from dataclasses import asdict, replace
from hashlib import sha256
import importlib
import json
from pathlib import Path
import unittest


KIB = 1024
MIB = 1024 * KIB
GIB = 1024 * MIB
UINT64_MAX = 2**64 - 1
PROFILE_SHA256 = "a" * 64
MAIN_REVISION = "b" * 40
POLICY_RECORD = Path(__file__).resolve().parents[3] / "docs/b5/f3_host_floor.json"


def meminfo(total, available):
    return f"MemTotal: {total // KIB} kB\nMemAvailable: {available // KIB} kB\n"


class HostFloorTests(unittest.TestCase):
    def setUp(self):
        self.policy = importlib.import_module("f3_host_floor")

    def evidence(self, **changes):
        inputs = {
            "profile": self.policy.ProfileProof(PROFILE_SHA256, MAIN_REVISION),
            "meminfo": meminfo(15 * GIB, 9 * GIB),
            "sample_mono_ns": 100,
            "now_mono_ns": 110,
            "max_sample_age_ns": 10,
            "incumbent_reservations_bytes": (GIB, 2 * GIB),
            "requested_reservation_bytes": GIB,
            "configured_floor_bytes": 0,
        }
        inputs.update(changes)
        return self.policy.FloorEvidence(**inputs)

    def pin(self, evidence):
        # Derive the preimage policy id from the code so a version bump
        # moves pin and evaluator in lockstep (record pins v2 literally).
        body = json.dumps(
            [self.policy.POLICY_ID, asdict(evidence)], sort_keys=True,
            separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")
        return self.policy.EvidencePin(
            self.policy.ProfileProof(PROFILE_SHA256, MAIN_REVISION), sha256(body).hexdigest(),
        )

    def evaluate(self, evidence, pin):
        return self.policy.evaluate_candidate(evidence=evidence, pin=pin)

    def decide(self, **changes):
        evidence = self.evidence(**changes)
        # Seal independent fixture snapshots with valid types. For Python-only
        # malformed inputs use the nominal pin so serialization cannot mask a guard.
        try:
            pin = self.pin(evidence)
        except (TypeError, UnicodeEncodeError):
            pin = self.pin(self.evidence())
        return self.evaluate(evidence, pin)

    def test_rounds_up_the_exact_third_and_applies_the_minimum(self):
        floor = self.policy.candidate_floor_bytes
        self.assertEqual(floor(1 * GIB), 2 * GIB)
        self.assertEqual(floor(6 * GIB), 2 * GIB)
        self.assertEqual(floor(6 * GIB + 1), 2 * GIB + 256 * MIB)
        self.assertEqual(floor(15 * GIB - 1), 5 * GIB)
        self.assertEqual(floor(15 * GIB), 5 * GIB)
        self.assertEqual(floor(15 * GIB + 1), 5 * GIB + 256 * MIB)

    def test_floor_is_monotone_at_every_rounding_boundary_through_the_cap(self):
        floor = self.policy.candidate_floor_bytes
        quantum = 256 * MIB
        for step in range(1, 129):
            boundary = 3 * step * quantum
            expected = max(2 * GIB, step * quantum)
            next_floor = min(32 * GIB, max(2 * GIB, (step + 1) * quantum))
            with self.subTest(total_bytes=boundary):
                self.assertEqual(floor(boundary - 1), expected)
                self.assertEqual(floor(boundary), expected)
                self.assertEqual(floor(boundary + 1), next_floor)

    def test_dgx_floor_preserves_32_gib(self):
        decision = self.decide(meminfo=meminfo(121 * GIB, 36 * GIB))
        self.assertEqual(decision.policy_floor_bytes, 32 * GIB)
        self.assertEqual(decision.floor_bytes, 32 * GIB)
        self.assertEqual(decision.required_bytes, 36 * GIB)
        self.assertIsNone(decision.reason)

    def test_higher_configured_floor_is_rounded_up_and_kept_above_candidate_cap(self):
        decision = self.decide(
            meminfo=meminfo(121 * GIB, 36 * GIB), configured_floor_bytes=32 * GIB + 1,
        )
        self.assertEqual(decision.policy_floor_bytes, 32 * GIB)
        self.assertEqual(decision.floor_bytes, 32 * GIB + KIB)
        self.assertEqual(decision.required_bytes, 36 * GIB + KIB)
        self.assertEqual(decision.reason, "CAPACITY_BELOW_FLOOR")

    def test_equality_passes_after_full_incumbent_and_request_charges(self):
        decision = self.decide()
        self.assertEqual(decision.floor_bytes, 5 * GIB)
        self.assertEqual(decision.incumbent_charge_bytes, 3 * GIB)
        self.assertEqual(decision.available_bytes, 9 * GIB)
        self.assertEqual(decision.required_bytes, decision.available_bytes)
        self.assertIsNone(decision.reason)

        short = self.decide(meminfo=meminfo(15 * GIB, 9 * GIB - KIB))
        self.assertEqual(short.required_bytes - short.available_bytes, KIB)
        self.assertEqual(short.reason, "CAPACITY_BELOW_FLOOR")
        self.assertEqual(short.reply, {
            "code": "CAPACITY_BELOW_FLOOR",
            "reason": "available memory is below the floor plus reservations",
            "retry_after": None,
            "retry_on": "fresh_pinned_evidence",
            "next_command": None,
            "free_bytes": short.available_bytes,
            "needed_bytes": short.required_bytes,
        })
        self.assertIsNone(decision.reply)

        added = self.decide(incumbent_reservations_bytes=(GIB, 2 * GIB, GIB))
        self.assertEqual(added.required_bytes, 10 * GIB)
        self.assertEqual(added.reason, "CAPACITY_BELOW_FLOOR")

    def test_zero_available_is_a_valid_capacity_refusal(self):
        decision = self.decide(meminfo=meminfo(15 * GIB, 0))
        self.assertEqual(decision.available_bytes, 0)
        self.assertEqual(decision.reason, "CAPACITY_BELOW_FLOOR")

    def test_lower_override_refuses_before_it_can_replace_the_configured_floor(self):
        configured = 6 * GIB
        options = {"configured_floor_bytes": configured}
        for shortfall in (1, KIB):
            with self.subTest(shortfall=shortfall):
                with self.assertRaisesRegex(self.policy.FloorRefusal, "cannot lower") as refusal:
                    self.decide(override_floor_bytes=configured - shortfall, **options)
                self.assertEqual(refusal.exception.reply["code"], "DESK_ADMISSION_HELD")
        self.assertEqual(self.decide(override_floor_bytes=configured, **options).floor_bytes, configured)
        raised = self.decide(override_floor_bytes=7 * GIB, **options)
        self.assertEqual(raised.floor_bytes, 7 * GIB)
        self.assertEqual(raised.reason, "CAPACITY_BELOW_FLOOR")

    def test_lower_override_refuses_at_policy_floor(self):
        policy_floor = 5 * GIB
        self.assertEqual(self.decide(override_floor_bytes=policy_floor).floor_bytes, policy_floor)
        for shortfall in (1, KIB - 1, KIB):
            with self.subTest(shortfall=shortfall):
                with self.assertRaisesRegex(self.policy.FloorRefusal, "cannot lower"):
                    self.decide(override_floor_bytes=policy_floor - shortfall)

    def test_override_requires_main_authorization(self):
        evidence = self.evidence()
        with self.assertRaisesRegex(self.policy.FloorRefusal, "snapshot pin"):
            self.evaluate(replace(evidence, override_floor_bytes=6 * GIB), self.pin(evidence))

    def test_missing_duplicate_malformed_and_implausible_counters_refuse(self):
        good = meminfo(15 * GIB, 9 * GIB)
        total, available = good.splitlines(keepends=True)
        cases = {
            "missing sample": None,
            "missing available": total,
            "missing total": available,
            "duplicate available": good + available,
            "duplicate total": good + total,
            "malformed duplicate": good + "MemAvailable: unknown\n",
            "wrong unit": good.replace(" kB", " B", 1),
            "negative available": total + "MemAvailable: -1 kB\n",
            "zero total": meminfo(0, 0),
            "available above total": meminfo(15 * GIB, 15 * GIB + KIB),
            "total overflow": meminfo(2**64, 9 * GIB),
            "available overflow": meminfo(15 * GIB, 2**64),
        }
        for name, raw in cases.items():
            with self.subTest(case=name), self.assertRaisesRegex(ValueError, "telemetry"):
                self.decide(meminfo=raw)

    def test_stale_future_or_untyped_monotonic_evidence_refuses(self):
        for changes in (
            {"sample_mono_ns": 99},
            {"sample_mono_ns": 111},
            {"sample_mono_ns": None},
            {"sample_mono_ns": True},
            {"now_mono_ns": -1},
            {"max_sample_age_ns": -1},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "telemetry"):
                self.decide(**changes)

    def test_profile_and_charge_reconciliation_require_pinned_evidence(self):
        evidence = self.evidence()
        pin = self.pin(evidence)
        for field, value, reason in (
            ("profile_sha256", "c" * 64, "profile digest"),
            ("main_revision", "c" * 40, "MAIN revision"),
        ):
            changed = replace(evidence, profile=replace(evidence.profile, **{field: value}))
            with self.subTest(field=field), self.assertRaisesRegex(self.policy.FloorRefusal, reason):
                self.evaluate(changed, self.pin(changed))
        for changes in (
            {"incumbent_reservations_bytes": (2 * GIB, GIB)},
            {"incumbent_reservations_bytes": ()},
            {"meminfo": meminfo(15 * GIB, 10 * GIB)},
            {"now_mono_ns": 100},
            {"max_sample_age_ns": 11},
            {"configured_floor_bytes": 6 * GIB},
            {"requested_reservation_bytes": 2 * GIB},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(self.policy.FloorRefusal, "snapshot pin"):
                self.evaluate(replace(evidence, **changes), pin)
        empty = self.decide(incumbent_reservations_bytes=())
        self.assertEqual(empty.incumbent_charge_bytes, 0)
        self.assertEqual(empty.required_bytes, 6 * GIB)

    def test_forged_monotonic_pair_or_missing_pin_refuses(self):
        evidence = self.evidence()
        pin = self.pin(evidence)
        forged = replace(evidence, sample_mono_ns=0, now_mono_ns=0)
        with self.assertRaisesRegex(self.policy.FloorRefusal, "snapshot pin"):
            self.evaluate(forged, pin)
        for invalid in (None, True, replace(pin, snapshot_sha256="x")):
            with self.subTest(pin=invalid), self.assertRaisesRegex(self.policy.FloorRefusal, "evidence pin"):
                self.evaluate(forged, invalid)

    def test_exact_pinned_replay_is_deterministic(self):
        evidence = self.evidence()
        pin = self.pin(evidence)
        self.assertEqual(self.evaluate(evidence, pin), self.evaluate(evidence, pin))

    def test_structured_refusals_do_not_echo_the_sample(self):
        private = "private-sample-marker"
        evidence = self.evidence(meminfo=meminfo(15 * GIB, 9 * GIB) + private)
        pin = self.pin(evidence)
        cases = (
            (replace(evidence, sample_mono_ns=99), "TELEMETRY_STALE", "fresh_pinned_evidence"),
            (replace(evidence, sample_mono_ns=111), "TELEMETRY_CLOCK_SKEW", "fresh_pinned_evidence"),
            (replace(evidence, meminfo=private), "TELEMETRY_MISSING_OR_INVALID", "fresh_pinned_evidence"),
        )
        self.assertIsNone(self.evaluate(evidence, pin).reason)
        for changed, code, retry_on in cases:
            with self.subTest(code=code):
                with self.assertRaises(self.policy.FloorRefusal) as refusal:
                    self.evaluate(changed, self.pin(changed))
                self.assertIsInstance(refusal.exception, ValueError)
                self.assertEqual(refusal.exception.reply["code"], code)
                self.assertEqual(refusal.exception.reply["retry_on"], retry_on)
                self.assertIsNone(refusal.exception.reply["retry_after"])
                self.assertIsNone(refusal.exception.reply["next_command"])
                self.assertTrue(refusal.exception.reply["reason"])
                self.assertNotIn(private, str(refusal.exception))
                self.assertNotIn(private, str(refusal.exception.reply))

    def test_invalid_charge_or_floor_values_refuse(self):
        for changes in (
            {"requested_reservation_bytes": 0},
            {"incumbent_reservations_bytes": (GIB, None)},
            {"incumbent_reservations_bytes": (GIB, -1)},
            {"incumbent_reservations_bytes": (GIB, True)},
            {"incumbent_reservations_bytes": None},
            {"configured_floor_bytes": -1},
            {"configured_floor_bytes": False},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.decide(**changes)

    def test_indented_meminfo_rows_are_accepted(self):
        decision = self.decide(
            meminfo="  MemTotal: 15728640 kB\n\tMemAvailable: 9437184 kB\n"
        )
        self.assertEqual(decision.policy_floor_bytes, 5 * GIB)
        self.assertEqual(decision.floor_bytes, 5 * GIB)
        self.assertEqual(decision.available_bytes, 9 * GIB)
        self.assertIsNone(decision.reason)

    def test_leading_zero_kb_values_are_accepted(self):
        raw = "MemTotal: 0000000000000000015728640 kB\nMemAvailable: 0000000000000000009437184 kB\n"
        decision = self.decide(meminfo=raw)
        self.assertEqual(decision.policy_floor_bytes, 5 * GIB)
        self.assertEqual(decision.floor_bytes, 5 * GIB)

    def test_nul_byte_outside_counted_rows_refuses(self):
        good = meminfo(15 * GIB, 9 * GIB)
        for raw in (good + "\x00garbage\n", "MemTotal: 15728640 kB\n\x00\nMemAvailable: 9437184 kB\n"):
            with self.subTest(), self.assertRaisesRegex(ValueError, "telemetry"):
                self.decide(meminfo=raw)

    def test_candidate_floor_rejects_invalid_input(self):
        floor = self.policy.candidate_floor_bytes
        for value in (0, -1, "x", True, 2**64):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "telemetry"):
                floor(value)

    def test_override_overflow_or_non_int_refuses(self):
        for value in (2**64, "x", True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "telemetry|invalid floor"):
                self.decide(override_floor_bytes=value)

    def test_list_charges_and_bool_request_refuse(self):
        with self.assertRaises(ValueError):
            self.decide(incumbent_reservations_bytes=[GIB, 2 * GIB])
        with self.assertRaises(ValueError):
            self.decide(requested_reservation_bytes=True)

    def test_every_numeric_input_rejects_out_of_range_or_untyped_values(self):
        invalid = (-1, True, False, UINT64_MAX + 1, "x", None)
        for field, reason in (
            ("sample_mono_ns", "timestamps"),
            ("now_mono_ns", "timestamps"),
            ("max_sample_age_ns", "timestamps"),
            ("configured_floor_bytes", "configured floor"),
            ("requested_reservation_bytes", "requested reservation"),
            ("incumbent_reservations_bytes", "incumbent reservation"),
            ("override_floor_bytes", "invalid floor override"),
        ):
            for value in invalid:
                if field == "override_floor_bytes" and value is None:
                    continue
                changes = {field: (value,) if field == "incumbent_reservations_bytes" else value}
                with self.subTest(field=field, value=value), self.assertRaisesRegex(self.policy.FloorRefusal, reason):
                    self.decide(**changes)
        for field in ("configured_floor_bytes", "now_mono_ns", "sample_mono_ns"):
            with self.subTest(field=field), self.assertRaisesRegex(self.policy.FloorRefusal, {
                "configured_floor_bytes": "required bytes overflow",
                "now_mono_ns": "sample is stale",
                "sample_mono_ns": "sample is in the future",
            }[field]):
                self.decide(**{field: UINT64_MAX})
        with self.assertRaisesRegex(self.policy.FloorRefusal, "maximum age"):
            self.decide(max_sample_age_ns=UINT64_MAX)
        for value in (1, 2**63 - 1, UINT64_MAX):
            with self.subTest(total=value):
                self.assertEqual(self.policy.candidate_floor_bytes(value), (2 if value == 1 else 32) * GIB)

    def test_checked_sum_accepts_uint64_max_and_refuses_overflow(self):
        charge = UINT64_MAX - 6 * GIB
        self.assertEqual(self.decide(incumbent_reservations_bytes=(charge,)).required_bytes, UINT64_MAX)
        for charges in ((charge + 1,), (UINT64_MAX, UINT64_MAX)):
            with self.subTest(charges=charges), self.assertRaisesRegex(self.policy.FloorRefusal, "required bytes overflow"):
                self.decide(incumbent_reservations_bytes=charges)

    def test_incumbent_count_and_sample_byte_caps(self):
        # Literal pins guard against silent co-changes of code and record.
        self.assertEqual(self.policy.MAX_INCUMBENT_CHARGES, 1024)
        self.assertEqual(self.policy.MAX_MEMINFO_BYTES, 16384)
        charges = (1,) * 1024
        self.assertEqual(self.decide(incumbent_reservations_bytes=charges).incumbent_charge_bytes, len(charges))
        with self.assertRaisesRegex(self.policy.FloorRefusal, "incumbent reservation count"):
            self.decide(incumbent_reservations_bytes=charges + (1,))
        raw = meminfo(15 * GIB, 9 * GIB)
        pairs, remainder = divmod(16384 - len(raw), 2)
        bounded = raw + "é" * pairs + " " * remainder
        self.assertIsNone(self.decide(meminfo=bounded).reason)
        with self.assertRaisesRegex(self.policy.FloorRefusal, "sample exceeds"):
            self.decide(meminfo=bounded + "x")
        with self.assertRaisesRegex(self.policy.FloorRefusal, "sample exceeds"):
            self.decide(meminfo=raw.ljust(16384 + 1))

    def test_desk_refusal_replies_are_fully_structured(self):
        evidence = self.evidence()
        pin = self.pin(evidence)
        # Snapshot-pin tamper -> DESK_ADMISSION_HELD with full reply contract.
        tampered = replace(evidence, configured_floor_bytes=6 * GIB)
        with self.assertRaises(self.policy.FloorRefusal) as held:
            self.evaluate(tampered, pin)
        self.assertEqual(held.exception.reply, {
            "code": "DESK_ADMISSION_HELD",
            "reason": "evidence differs from the MAIN snapshot pin",
            "retry_after": None,
            "retry_on": "owner_or_tools_evidence_changed",
            "next_command": None,
        })
        # Profile digest differs from pin -> DESK_GUARDIAN_POLICY_MISMATCH.
        changed = replace(evidence, profile=replace(evidence.profile, profile_sha256="c" * 64))
        with self.assertRaises(self.policy.FloorRefusal) as mismatch:
            self.evaluate(changed, self.pin(changed))
        self.assertEqual(mismatch.exception.reply, {
            "code": "DESK_GUARDIAN_POLICY_MISMATCH",
            "reason": "profile digest differs from its pin",
            "retry_after": None,
            "retry_on": "owner_or_tools_evidence_changed",
            "next_command": None,
        })
        # Revision differs from pin -> same mismatch code, distinct reason.
        revised = replace(evidence, profile=replace(evidence.profile, main_revision="c" * 40))
        with self.assertRaises(self.policy.FloorRefusal) as revision:
            self.evaluate(revised, self.pin(revised))
        self.assertEqual(revision.exception.reply["code"], "DESK_GUARDIAN_POLICY_MISMATCH")
        self.assertEqual(revision.exception.reply["reason"], "MAIN revision differs from its pin")
        self.assertIsNone(revision.exception.reply["retry_after"])
        self.assertIsNone(revision.exception.reply["next_command"])

    def test_pin_and_evidence_format_negative_controls(self):
        evidence = self.evidence()
        pin = self.pin(evidence)
        forged = replace(evidence, sample_mono_ns=0, now_mono_ns=0)
        # Uppercase / wrong-length / non-hex snapshot pins refuse as held.
        for bad_snapshot in ("A" * 64, "a" * 63, "g" * 64, "a" * 32):
            with self.subTest(snapshot=bad_snapshot[:8]):
                with self.assertRaisesRegex(self.policy.FloorRefusal, "evidence pin"):
                    self.evaluate(forged, replace(pin, snapshot_sha256=bad_snapshot))
        # Uppercase / short profile pins refuse (lowercase-only documented rule).
        for bad_profile in (
            replace(pin.profile, profile_sha256="A" * 64),
            replace(pin.profile, main_revision="B" * 40),
            replace(pin.profile, main_revision="b" * 39),
        ):
            with self.subTest(profile=bad_profile):
                with self.assertRaisesRegex(self.policy.FloorRefusal, "evidence pin"):
                    self.evaluate(forged, replace(pin, profile=bad_profile))
        # Non-ProfileProof / non-dataclass inputs refuse without a traceback.
        with self.assertRaisesRegex(self.policy.FloorRefusal, "evidence pin"):
            self.evaluate(forged, replace(pin, profile="not-a-proof"))
        with self.assertRaisesRegex(self.policy.FloorRefusal, "evidence pin"):
            self.evaluate(forged, {"profile": pin.profile, "snapshot_sha256": pin.snapshot_sha256})
        with self.assertRaisesRegex(self.policy.FloorRefusal, "authorization evidence"):
            self.evaluate({"profile": evidence.profile}, pin)
        with self.assertRaisesRegex(self.policy.FloorRefusal, "authorization evidence"):
            self.evaluate(replace(evidence, profile="not-a-proof"), self.pin(evidence))
        # Bad-hex evidence profile (valid length, invalid charset) holds.
        odd = replace(evidence, profile=replace(evidence.profile, profile_sha256="g" * 64))
        with self.assertRaisesRegex(self.policy.FloorRefusal, "authorization evidence"):
            self.evaluate(odd, self.pin(odd))

    def test_equal_or_higher_override_floor_rounds_up_to_kib(self):
        configured = 5 * GIB + 1
        decision = self.decide(configured_floor_bytes=configured, override_floor_bytes=configured)
        self.assertEqual(decision.policy_floor_bytes, 5 * GIB)
        self.assertEqual(decision.floor_bytes, 5 * GIB + KIB)
        # A higher raw override can share the configured floor's KiB boundary.
        higher = self.decide(configured_floor_bytes=configured, override_floor_bytes=configured + 1)
        self.assertEqual(higher.floor_bytes, 5 * GIB + KIB)
        # Non-aligned accepted override yields a KiB-aligned floor.
        raised = self.decide(override_floor_bytes=7 * GIB + 1)
        self.assertEqual(raised.floor_bytes, 7 * GIB + KIB)
        # Override that rounds below the effective floor still refuses.
        with self.assertRaisesRegex(ValueError, "cannot lower"):
            self.decide(
                configured_floor_bytes=5 * GIB + 1, override_floor_bytes=5 * GIB,
            )

    def test_lower_unaligned_override_refuses_even_when_rounded_floors_match(self):
        configured = 5 * GIB + 900
        equal = self.decide(configured_floor_bytes=configured, override_floor_bytes=configured)
        self.assertEqual(equal.floor_bytes, 5 * GIB + KIB)
        with self.assertRaisesRegex(self.policy.FloorRefusal, "cannot lower"):
            self.decide(configured_floor_bytes=configured, override_floor_bytes=5 * GIB + 1)

    def test_large_decimal_and_unencodable_sample_refuse_cleanly(self):
        digits = "7" * 4500
        raw = f"MemTotal: {digits} kB\nMemAvailable: 0 kB\n"
        with self.assertRaisesRegex(self.policy.FloorRefusal, "MemTotal byte count"):
            self.decide(meminfo=raw)
        with self.assertRaisesRegex(self.policy.FloorRefusal, "UTF-8"):
            self.decide(meminfo=meminfo(15 * GIB, 9 * GIB) + "\ud800")


class PolicyRecordTests(unittest.TestCase):
    def test_record_matches_the_offline_policy(self):
        record = json.loads(POLICY_RECORD.read_text(encoding="utf-8"))
        policy = importlib.import_module("f3_host_floor")
        # Literal pins: a co-change of code and record must fail here.
        self.assertEqual(policy.POLICY_ID, "vp.f3_host_floor/v2")
        self.assertEqual(policy.MAX_MEMINFO_BYTES, 16384)
        self.assertEqual(policy.MAX_INCUMBENT_CHARGES, 1024)
        self.assertEqual(record, {
            "policy_id": "vp.f3_host_floor/v2",
            "owner": "MAIN",
            "mode": "offline_candidate",
            "floor": {
                "total_divisor": 3,
                "round_up_bytes": 268435456,
                "min_bytes": 2147483648,
                "max_bytes": 34359738368,
            },
            "configured_floor_round_up_bytes": 1024,
            "override": "raise_only",
            "override_round_up_bytes": 1024,
            "telemetry": {
                "source": "linux_meminfo",
                "counters": ["MemTotal", "MemAvailable"],
                "freshness": "pinned_snapshot_monotonic_ns",
                "max_sample_bytes": 16384,
            },
            "requires_authorized_profile": True,
            "incumbent_charges": "full_reconciled_reservations",
            "max_incumbent_charges": 1024,
            "evidence": "main_pinned_sha256_snapshot",
            "evidence_schema": {
                "profile_fields": ["profile_sha256", "main_revision"],
                "profile_sha256_format": "64 lowercase hexadecimal characters",
                "main_revision_format": "40 lowercase hexadecimal characters",
                "snapshot_sha256_format": "64 lowercase hexadecimal characters",
                "snapshot_fields": ["profile", "meminfo", "sample_mono_ns", "now_mono_ns", "max_sample_age_ns", "incumbent_reservations_bytes", "requested_reservation_bytes", "configured_floor_bytes", "override_floor_bytes"],
                "preimage": {
                    "json_array": ["policy_id", "snapshot_as_dict"],
                    "sort_keys": True,
                    "separators": [",", ":"],
                    "ensure_ascii": False,
                    "encoding": "utf-8",
                    "hash": "sha256",
                },
            },
            "refusals": {
                "reply_keys": ["code", "reason", "retry_after", "retry_on", "next_command"],
                "decision_reply_additional_keys": ["free_bytes", "needed_bytes"],
                "codes": {
                    "TELEMETRY_MISSING_OR_INVALID": "invalid or missing telemetry",
                    "TELEMETRY_STALE": "pinned sample is stale",
                    "TELEMETRY_CLOCK_SKEW": "pinned sample is in the future",
                    "DESK_ADMISSION_HELD": "offline pin, authorization or arithmetic hold (no issuance)",
                    "DESK_GUARDIAN_POLICY_MISMATCH": "profile or revision differs from its pin",
                    "CAPACITY_BELOW_FLOOR": "available below floor plus charges",
                },
                "retry_after": None,
                "next_command": None,
                "next_command_exemption": "offline pure evaluator: no CLI/MCP run_id; retry_on is the recovery hint",
            },
            "insufficient_capacity_reason": "CAPACITY_BELOW_FLOOR",
        })
        # Record and code must describe the same constants (code-derived).
        self.assertEqual(record["policy_id"], policy.POLICY_ID)
        self.assertEqual(record["floor"]["total_divisor"], policy.TOTAL_DIVISOR)
        self.assertEqual(record["floor"]["round_up_bytes"], policy.ROUND_UP_BYTES)
        self.assertEqual(record["floor"]["min_bytes"], policy.MIN_FLOOR_BYTES)
        self.assertEqual(record["floor"]["max_bytes"], policy.MAX_FLOOR_BYTES)
        self.assertEqual(record["configured_floor_round_up_bytes"], policy.KIB)
        self.assertEqual(record["override_round_up_bytes"], policy.KIB)
        self.assertEqual(record["telemetry"]["max_sample_bytes"], policy.MAX_MEMINFO_BYTES)
        self.assertEqual(record["max_incumbent_charges"], policy.MAX_INCUMBENT_CHARGES)
        # Evidence schema and refusals pin the code's preimage and reply shape.
        self.assertEqual(
            list(policy.FloorEvidence.__dataclass_fields__),
            record["evidence_schema"]["snapshot_fields"],
        )
        self.assertEqual(
            list(policy.ProfileProof.__dataclass_fields__),
            record["evidence_schema"]["profile_fields"],
        )
