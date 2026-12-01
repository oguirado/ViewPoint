# SPDX-License-Identifier: AGPL-3.0-only
"""Read back public fixtures and report qualification dispositions."""
import argparse
import json

from .custody import LIVE, gate_dispositions
from .measure import compare_observations, qualify_public_replay, readback_v1
from .replay_coverage import read_replay_input
from .stochastic import qualify_public_distribution


INDEX_BUILD_SCHEMA = "rea.game.modality_index_build/v1"


def _stochastic_report(args):
    gates = gate_dispositions(origin=args.origin)
    if args.origin == "fixture" and (args.phase_verification is not None
                                     or args.runner_verification_sha256 is not None):
        stochastic = {"origin": "fixture", "promotion": False, "status": "INCOMPLETE", "comparisons": [],
                      "reason": "held-out custody inputs are outside public stochastic qualification"}
    else:
        stochastic = qualify_public_distribution(
            args.stochastic_episodes, origin=args.origin, assignment_path=args.stochastic_assignment,
            assignment_sha256=args.stochastic_assignment_sha256, elapsed_ns=args.stochastic_elapsed_ns)
    return {"gates": gates, "stochastic": stochastic}


def _rule_report(args):
    from .rules import qualify_public_rules

    gates = gate_dispositions(origin=args.origin)
    rules = {"origin": args.origin, "promotion": False, "status": "INCOMPLETE"}
    if args.origin != "fixture":
        rules["reason"] = LIVE
    elif args.phase_verification is not None or args.runner_verification_sha256 is not None:
        rules["reason"] = "held-out custody inputs are outside public rule qualification"
    else:
        try:
            rules = qualify_public_rules(
                args.v1, args.v1_receipt_sha256, origin=args.origin, prep=args.public_prep,
                visual=args.public_visual, adverse=args.public_adverse,
                rule_set=args.rule_set, rule_set_sha256=args.rule_set_sha256)
        except (OSError, ValueError) as error:
            rules.update(status="FAIL", reason=str(error))
    return {"gates": gates, "rules": rules}


def _modality_report(args):
    sources = ((args.modality_assignment, args.modality_assignment_sha256),
               (args.modality_original, args.modality_original_sha256),
               (args.modality_reconstruction, args.modality_reconstruction_sha256))
    options = {"origin": args.origin, "canary": args.modality_canary}
    heldout = args.phase_verification is not None or args.runner_verification_sha256 is not None
    if args.score_critical_oracles:
        from .critical_oracle_readback import qualify_critical_oracles

        score = qualify_critical_oracles(
            *sources, (args.modality_index, args.modality_index_sha256), heldout=heldout, **options)
        return {"gates": gate_dispositions(origin=args.origin), "modality": score}

    from .indexed_occurrence_readback import build_occurrence_index, qualify_indexed_occurrences
    from .modality import RESULT_SCHEMA, qualify_public_modality

    schema = INDEX_BUILD_SCHEMA if args.build_modality_index else RESULT_SCHEMA
    modality = {"schema": schema, "reducer": "D4_REDUCER", "origin": args.origin,
                "promotion": False, "status": "INCOMPLETE", "G15": "AUSENTE",
                "heldout_scoring": "AUSENTE", "medicion_gain": "AUSENTE"}
    if args.origin != "fixture":
        modality["reason"] = LIVE
    elif heldout:
        modality["reason"] = "held-out custody inputs are outside public modality qualification"
    else:
        try:
            if args.build_modality_index:
                modality.update(status="PASS", **build_occurrence_index(*sources, **options))
            elif args.modality_index is not None:
                modality.update(qualify_indexed_occurrences(
                    *sources, (args.modality_index, args.modality_index_sha256),
                    args.modality_assignment_id, args.modality_boundary, **options))
            else:
                modality = qualify_public_modality(*sources, **options)
        except (OSError, ValueError) as error:
            modality.update(status="FAIL", reason=str(error))
    return {"gates": gate_dispositions(origin=args.origin), "modality": modality}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--phase-verification")
    parser.add_argument("--runner-verification-sha256")
    parser.add_argument("--v1")
    parser.add_argument("--v1-receipt-sha256")
    parser.add_argument("--candidate-v1")
    parser.add_argument("--candidate-v1-receipt-sha256")
    parser.add_argument("--require-replay", action="store_true", help="check the full pinned public replay schedule")
    parser.add_argument("--public-prep", help="directory of the pinned v1prep receipt")
    parser.add_argument("--public-visual", help="directory of the pinned S2 visual seal")
    parser.add_argument("--replay-reference", help="JSON array of reference case coordinates and traces")
    parser.add_argument("--replay-candidate", help="JSON array of candidate case coordinates and traces")
    parser.add_argument("--require-stochastic", action="store_true", help="check a public stochastic fixture")
    parser.add_argument("--stochastic-assignment", help="public assignment manifest fixed before scoring")
    parser.add_argument("--stochastic-assignment-sha256", help="runner's independent raw assignment pin")
    parser.add_argument("--stochastic-episodes", help="JSON array of public episode observations")
    parser.add_argument("--stochastic-elapsed-ns", type=int, help="elapsed time of the public fixture")
    parser.add_argument("--require-rules", action="store_true", help="verify a public rule set against event occurrences")
    parser.add_argument("--public-adverse", help="directory of the pinned S3 adverse fixtures")
    parser.add_argument("--rule-set", help="sealed rea.game.rule_set/v1 JSON")
    parser.add_argument("--rule-set-sha256", help="raw SHA-256 pin of the sealed rule set")
    parser.add_argument("--require-modality", action="store_true", help="run the fixture-only D4_REDUCER")
    parser.add_argument("--modality-assignment", help="frozen public assignment manifest JSON")
    parser.add_argument("--modality-assignment-sha256", help="independent raw SHA-256 pin of the assignment")
    parser.add_argument("--modality-original", help="original reset and occurrence journal JSON")
    parser.add_argument("--modality-original-sha256", help="independent raw SHA-256 pin of the original journal")
    parser.add_argument("--modality-reconstruction", help="reconstruction reset and occurrence journal JSON")
    parser.add_argument("--modality-reconstruction-sha256", help="independent raw SHA-256 pin of the reconstruction journal")
    parser.add_argument("--modality-canary", help="public fixture leakage marker checked in the reconstruction journal")
    index_mode = parser.add_mutually_exclusive_group()
    index_mode.add_argument("--build-modality-index", action="store_true",
                            help="emit an occurrence index and the SHA-256 of its canonical JSON bytes")
    index_mode.add_argument("--modality-index", help="verifier-owned occurrence index JSON")
    parser.add_argument("--modality-index-sha256", help="raw SHA-256 pin of the occurrence index")
    parser.add_argument("--modality-assignment-id", help="assignment to read from the occurrence index")
    parser.add_argument("--modality-boundary", type=int, help="zero-based branch boundary ordinal, including the end")
    parser.add_argument("--score-critical-oracles", action="store_true",
                        help="score the frozen public oracle inventory against a pinned modality index")
    args = parser.parse_args(argv)
    rule_inputs = (args.public_adverse, args.rule_set, args.rule_set_sha256)
    stochastic_inputs = (args.stochastic_assignment, args.stochastic_assignment_sha256,
                         args.stochastic_episodes, args.stochastic_elapsed_ns)
    modality_inputs = (args.modality_assignment, args.modality_assignment_sha256, args.modality_original,
                       args.modality_original_sha256, args.modality_reconstruction,
                       args.modality_reconstruction_sha256, args.modality_canary)
    seek_inputs = (args.modality_index_sha256, args.modality_assignment_id, args.modality_boundary)
    if args.require_modality:
        if (args.require_replay or args.require_stochastic or args.require_rules
                or any(value is not None for value in (args.v1, args.v1_receipt_sha256, args.candidate_v1,
                                                       args.candidate_v1_receipt_sha256, args.public_prep,
                                                       args.public_visual, args.replay_reference,
                                                       args.replay_candidate, *rule_inputs, *stochastic_inputs))):
            parser.error("--require-modality selects a separate public fixture input")
        if args.origin == "fixture" and args.phase_verification is None and args.runner_verification_sha256 is None:
            if not all(modality_inputs):
                parser.error("--require-modality needs pinned assignment, original and reconstruction journals and a canary")
            if args.score_critical_oracles:
                if not all((args.modality_index, args.modality_index_sha256)):
                    parser.error("--score-critical-oracles requires --modality-index and its SHA-256 pin")
                if any(value is not None for value in seek_inputs[1:]):
                    parser.error("--score-critical-oracles scores the whole index without a seek cursor")
            elif args.modality_index is not None and None in seek_inputs:
                parser.error("--modality-index needs an index pin, assignment id and boundary")
            elif args.modality_index is None and any(value is not None for value in seek_inputs):
                parser.error("indexed readback options require --modality-index")
        print(json.dumps(_modality_report(args), sort_keys=True))
        return 3
    if (args.build_modality_index or args.score_critical_oracles or args.modality_index is not None
            or any(value is not None for value in (*modality_inputs, *seek_inputs))):
        parser.error("public modality options require --require-modality")
    if args.require_rules:
        if (args.require_replay or args.require_stochastic
                or any(value is not None for value in (args.candidate_v1, args.candidate_v1_receipt_sha256,
                                                       args.replay_reference, args.replay_candidate, *stochastic_inputs))):
            parser.error("--require-rules selects a separate public fixture input")
        if (args.origin == "fixture" and args.phase_verification is None
                and args.runner_verification_sha256 is None
                and not all((args.v1, args.v1_receipt_sha256, args.public_prep, args.public_visual, *rule_inputs))):
            parser.error("--require-rules requires pinned V1, v1prep, S2, S3 and rule set inputs")
        print(json.dumps(_rule_report(args), sort_keys=True))
        return 3
    if any(value is not None for value in rule_inputs):
        parser.error("public rule options require --require-rules")
    if args.require_stochastic:
        if any((args.require_replay, args.v1, args.v1_receipt_sha256, args.candidate_v1,
                args.candidate_v1_receipt_sha256, args.public_prep, args.public_visual,
                args.replay_reference, args.replay_candidate)):
            parser.error("--require-stochastic selects a separate public fixture input")
        print(json.dumps(_stochastic_report(args), sort_keys=True))
        return 3
    if any(value is not None for value in stochastic_inputs):
        parser.error("public stochastic options require --require-stochastic")
    if args.origin == "fixture":
        if args.require_replay and not all((args.v1, args.v1_receipt_sha256, args.candidate_v1,
                                           args.candidate_v1_receipt_sha256, args.public_prep, args.public_visual)):
            parser.error("--require-replay needs --v1, --v1-receipt-sha256, --candidate-v1, "
                         "--candidate-v1-receipt-sha256, --public-prep and --public-visual")
        if not args.require_replay and any((args.public_prep, args.public_visual,
                                            args.replay_reference, args.replay_candidate)):
            parser.error("public replay options require --require-replay")
    report = {"gates": gate_dispositions(
        origin=args.origin, verification_path=args.phase_verification,
        runner_verification_sha256=args.runner_verification_sha256)}
    if args.origin == "fixture" and (args.v1 or args.require_replay):
        if args.require_replay:
            report["measurement"] = qualify_public_replay(
                args.v1, args.v1_receipt_sha256, args.candidate_v1, args.candidate_v1_receipt_sha256,
                origin=args.origin,
                prep=args.public_prep, visual=args.public_visual,
                replay_reference=read_replay_input(args.replay_reference, origin=args.origin),
                replay_candidate=read_replay_input(args.replay_candidate, origin=args.origin))
        else:
            candidate = (readback_v1(args.candidate_v1, args.candidate_v1_receipt_sha256, origin=args.origin)
                         if args.candidate_v1 else [])
            rows = readback_v1(args.v1, args.v1_receipt_sha256, origin=args.origin)
            report["measurement"] = compare_observations(rows, candidate, origin=args.origin)
    print(json.dumps(report, sort_keys=True))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
