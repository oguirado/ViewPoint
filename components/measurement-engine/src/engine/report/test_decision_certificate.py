"""Offline independent expectations and first-divergence contrasts for VERIFY."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.custody.cas import EvidenceCAS
from engine.report import decision_certificate as verify


ROOT = Path(__file__).resolve().parents[3]
CELL1 = ROOT / "fixtures" / "dual"
ROLES = ("primary", "floor", "protected", "claims")
PROTECTED = {"metric": "drain", "unit": "ns", "harm": "increase", "tolerance": "1/1"}
SCOPE = {
    "stratum": "interactive", "venue": "test-venue", "route": "fixture", "build": "build-A",
    "observer": "independent", "load": "fixed", "cache": "warm", "reset": "fresh", "workload": "w",
}


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _hash(value):
    return sha256(_encode(value)).hexdigest()


def _assignment(name, block, arm, order):
    return {"assignment": name, "block": block, "arm": arm, "order": order, "reset": f"reset-{block}"}


def _raw_row(planned, terminal, role):
    name = planned["assignment"]
    return {"assignment": name, "terminal": terminal, "reset": planned["reset"],
            "physical": [f"source-{role}", "generation", f"slot/{name}"], "clock": "boot:monotonic"}


def _terminal_counts(assigned, successes, timeouts=0):
    return {"assigned": assigned, "success": successes, "failure": 0, "timeout": timeouts, "no_dispatch": 0}


def _make_case(*, ratio=False, live=False, harm=False, leaf="MEASURED", coordinate="capture.md:1"):
    primary_roster = [_assignment(*args) for args in (
        ("p1-a1", "p1", "A", "AB"), ("p1-a2", "p1", "A", "AB"), ("p1-b", "p1", "B", "AB"),
        ("p2-b", "p2", "B", "BA"), ("p2-a", "p2", "A", "BA"),
    )]
    aa_roster = [_assignment("aa-a", "aa", "A", "AB"), _assignment("aa-b", "aa", "B", "AB")]
    origin = "live" if live else "fixture"
    points = ["1/1", "0/1"] if ratio else ["500000/1", "0/1"]
    point = "1/2" if ratio else "1000000/3"
    method = "ratio_b_over_a_minus_one" if ratio else "pooled_b_minus_a_ppm"
    reference_key = "receipt" if leaf == "MEASURED" else "coordinate"
    reference = "original-receipt" if leaf == "MEASURED" else coordinate
    claims = [
        {"claim_id": "effect", "type": "DERIVED", "origin": origin, "derivation": "registered",
         "operands": ["intermediate"]},
        {"claim_id": "intermediate", "type": "DERIVED", "origin": origin, "derivation": "registered",
         "operands": ["original"]},
        {"claim_id": "original", "type": leaf, "origin": origin, reference_key: reference},
        {"claim_id": "goal", "type": "TARGET", "origin": "fixture"},
    ]
    spec = {
        "schema": "viewpoint.decision-certificate.spec/v1",
        "obligations": ["parents", "roster", "primary", "floor", "protected", "claims", "decision"],
        "parents": [{"role": role, "source": f"source-{role}", "origin": origin, "clock": "boot:monotonic"}
                    for role in ROLES],
        "origin": origin, "scope": SCOPE.copy(), "method": method, "direction": "increase",
        "floor_kind": "physical" if live else "deterministic_fixture",
        "roster": primary_roster, "aa_roster": aa_roster,
        "design": {"draws": [[0, 1], [0, 0], [1, 1]], "ranks": [2, 3], "minimum_blocks": 2},
        "aa_design": {"draws": [[0]], "ranks": [1, 1], "minimum_blocks": 1},
        "protected": [PROTECTED.copy()], "claim_ids": [row["claim_id"] for row in claims],
    }
    floor = "0/1"
    if live:
        spec["primary_claim_id"] = "effect"
        floor = "1/10" if ratio else "1/1"
        spec["aa_design"]["resolution"] = floor
    rows = [_raw_row(plan, "timeout" if plan["assignment"] == "p1-a2" else "success", "primary")
            for plan in primary_roster]
    aa_rows = [_raw_row(plan, "success", "floor") for plan in aa_roster]
    drain = {"metric": "drain", "unit": "ns", "interval": ["2/1", "3/1"] if harm else ["0/1", "1/1"],
             "clock": "boot:monotonic"}
    raw = {
        "primary": {"scope": SCOPE.copy(), "rows": rows},
        "floor": {"scope": SCOPE.copy(), "candidate_build": "build-A", "rows": aa_rows},
        "protected": [drain], "claims": claims,
    }
    a1 = {"A": _terminal_counts(2, 1, 1), "B": _terminal_counts(1, 1)}
    a2 = {"A": _terminal_counts(1, 1), "B": _terminal_counts(1, 1)}
    value = {
        "schema": "viewpoint.decision-certificate.value/v1", "run_id": "fixture-run",
        "estimand": {"method": method, "direction": "increase"},
        "roster": [plan | row for plan, row in zip(primary_roster, rows)],
        "primary": {
            "arms": {"A": _terminal_counts(3, 2, 1), "B": _terminal_counts(2, 2)},
            "blocks": [{"block": "p1", "order": "AB", "arms": a1, "point": points[0]},
                       {"block": "p2", "order": "BA", "arms": a2, "point": points[1]}],
            "point": point, "interval": [point, points[0]], "defined_draws": 3, "ranks": [2, 3],
            "draw_digest": _hash({"indices": [[0, 1], [0, 0], [1, 1]], "points": [point, *points]}),
        },
        "floor": {
            "scope": SCOPE.copy(), "roster": [plan | row for plan, row in zip(aa_roster, aa_rows)],
            "bound": floor, "qualification": "qualified", "estimate": {
                "arms": a2, "blocks": [{"block": "aa", "order": "AB", "arms": a2, "point": "0/1"}],
                "point": "0/1", "interval": ["0/1", "0/1"], "defined_draws": 1, "ranks": [1, 1],
                "draw_digest": _hash({"indices": [[0]], "points": ["0/1"]}),
            },
        },
        "protected": [drain | {"disposition": "veto" if harm else "clear"}],
        "claims": deepcopy(claims), "verdict": "REJECT" if harm else "ADOPT",
        "reason": "protected_metric_harm" if harm else "benefit_clears_matched_floor",
    }
    return spec, raw, value, {reference: origin}


def _seal(case):
    spec, raw, value, evidence_origins = case
    objects = {}

    def seal(data):
        digest = _hash(data)
        objects[digest] = _encode(data)
        return digest

    spec_id = seal(spec)
    manifest = {
        "schema": "viewpoint.decision-certificate.evidence/v1", "spec_id": spec_id,
        "run_id": "fixture-run", "evidence_origins": evidence_origins,
        "parents": [slot | {"digest": seal(raw[role]), "bytes": len(_encode(raw[role]))}
                    for slot, role in zip(spec["parents"], ROLES)],
    }
    evidence_id = seal(manifest)
    submitted = value | {"spec_id": spec_id, "analysis_id": _hash({"spec_id": spec_id, "evidence_id": evidence_id})}
    return objects, {"spec_id": spec_id, "evidence_id": evidence_id,
                     "report": {"value": submitted, "value_id": _hash(submitted)}}


def _run(case):
    objects, arguments = _seal(case)
    return verify.verify_decision(objects.__getitem__, **arguments)


def _assert_withdrawn(result, obligation):
    assert result["status"] == "AUSENTE"
    assert result["reason"] == "replay_mismatch"
    assert result["result"] is None
    assert result["first_divergence"]["obligation"] == obligation


def test_recovered_cell1_exact_points_and_both_intervals():
    result = verify.verify_recovered_cell1((CELL1 / "cell1_operands.json").read_bytes(),
                                          (CELL1 / "cell1_medicion_reduction.json").read_bytes())
    assert result["status"] == "CERTIFIED"
    replay = result["result"]
    assert replay["arms"] == {"A": {"numerator": 97, "denominator": 120, "excluded": 0},
                              "B": {"numerator": 75, "denominator": 120, "excluded": 0}}
    assert replay["point_ppm"] == "-550000/3"
    assert replay["blocks"] == [{"block_id": index, "point_ppm": f"{point}/1"}
                                for index, point in enumerate([
                                    -400000, -200000, -300000, -100000, -200000, -200000,
                                    -100000, -100000, 0, -100000, -300000, -200000,
                                ], 1)]
    assert replay["bootstrap"] == {"interval_ppm": ["-725000/3", "-125000/1"], "defined_draws": 4000,
                                   "indices": [99, 3900], "status": "DECISION"}
    assert replay["order_statistic"] == {"median_ppm": "-200000/1", "interval_ppm": ["-300000/1", "-100000/1"],
                                         "ranks": [3, 10], "coverage": "1969/2048"}


@pytest.mark.parametrize("name", ["operands", "reduction"])
def test_cell1_rejects_reformatted_original(name):
    operands = (CELL1 / "cell1_operands.json").read_bytes()
    reduction = (CELL1 / "cell1_medicion_reduction.json").read_bytes()
    if name == "operands":
        operands += b"\n"
    else:
        reduction += b"\n"
    _assert_withdrawn(verify.verify_recovered_cell1(operands, reduction), f"cell1.{name}")


P3_ORDERS = ("ABBA", "BAAB") * 10 + ("ABBA", "ABBA")
P3_METRIC = "median_service_time_ns"


def _cell6_operands():
    rows = []
    for block, order in enumerate(P3_ORDERS, 1):
        planted = block > 20
        difference = 10_000_000 if planted else block
        positions = []
        for position, arm in enumerate(order, 1):
            reading = 20 + (difference if arm == "B" else 0)
            if (block, position) == (1, 2):
                reading += 1
            positions.append({"position": position, "arm": arm, "scenarios": {"scroll": {P3_METRIC: reading}}})
        rows.append({"block": block, "order": order, "planted": planted, "status": "INCLUDED",
                     "positions": positions})
    return {"schema": "medicion.dual.cell6-operands/v1", "rows": rows}


def _p3_reopen(operands, policy):
    digest = _hash(operands)
    return verify.reopen_cell6_exact({digest: _encode(operands)}.__getitem__, operands_id=digest,
                                     orders=P3_ORDERS, scenario="scroll", metric=P3_METRIC,
                                     order_policy=policy)


def test_p3_fixture_reopens_exact_signed_block_points_and_registered_order_design():
    operands = _cell6_operands()
    pooled = _p3_reopen(operands, "pooled")
    assert pooled["status"] == "REOPENED"
    result = pooled["result"]
    assert result["blocks"][0] == {"block": 1, "difference_ns": "3/2"}
    assert result["planted"] == [{"block": block, "difference_ns": "10000000/1"} for block in (21, 22)]
    assert result["intervals"]["pooled"] == {
        "median": "21/2", "interval": ["6/1", "15/1"], "ranks": [6, 15], "coverage": "125647/131072",
    }
    split = _p3_reopen(operands, "split")["result"]
    assert split["intervals"] == {
        "ABBA": {"median": "10/1", "interval": ["3/1", "17/1"], "ranks": [2, 9], "coverage": "501/512"},
        "BAAB": {"median": "11/1", "interval": ["4/1", "18/1"], "ranks": [2, 9], "coverage": "501/512"},
    }


def test_p3_fixture_accounts_for_exclusions_and_withholds_unsupported_split():
    operands = _cell6_operands()
    for row in operands["rows"][:10:2]:
        row.update(status="EXCLUDED", reason="guard breach")
        for position in row["positions"]:
            position["scenarios"] = None
    result = _p3_reopen(operands, "split")["result"]
    assert result["excluded"] == [{"block": block, "reason": "guard breach"} for block in (1, 3, 5, 7, 9)]
    assert result["intervals"]["ABBA"] is None
    assert not result["defined"]


@pytest.mark.parametrize("mutation, obligation", [
    ("swapped order", "cell6.block.1.order"),
    ("swapped arm", "cell6.block.1.positions.0.arm"),
    ("omitted block", "cell6.roster"),
])
def test_p3_fixture_refuses_changed_schedule_or_orientation(mutation, obligation):
    operands = _cell6_operands()
    first = operands["rows"][0]
    if mutation == "swapped order":
        first["order"] = "BAAB"
    elif mutation == "swapped arm":
        first["positions"][0]["arm"] = "B"
    else:
        operands["rows"].pop()
    _assert_withdrawn(_p3_reopen(operands, "pooled"), obligation)


@pytest.mark.parametrize("leaf", ["MEASURED", "CITED"])
def test_benefit_clears_matched_floor_with_reachable_live_leaf(leaf):
    result = _run(_make_case(live=True, leaf=leaf))
    assert result["status"] == "CERTIFIED", result
    assert result["result"]["value"]["verdict"] == "ADOPT"
    assert result["result"]["value"]["primary"]["point"] == "1000000/3"


def test_exact_threshold_equality_is_a_certified_hold():
    case = _make_case(ratio=True, live=True)
    spec, _, value, _ = case
    spec["aa_design"]["resolution"] = "1/2"
    value["floor"]["bound"] = "1/2"
    value.update(verdict="HOLD", reason="interval_does_not_clear_floor")
    result = _run(case)
    assert result["status"] == "CERTIFIED", result
    assert result["result"]["value"]["verdict"] == "HOLD"


def test_small_rational_gain_just_above_floor():
    case = _make_case(ratio=True, live=True)
    spec, _, value, _ = case
    spec["aa_design"]["resolution"] = "499999/1000000"
    value["floor"]["bound"] = "499999/1000000"
    assert _run(case)["status"] == "CERTIFIED"


@pytest.mark.parametrize("submitted", ["1000000/3", "333333/1", "2000000/6"])
def test_nonintegral_block_preserves_reduced_fraction(submitted):
    case = _make_case()
    spec, raw, value, _ = case
    plan = _assignment("p1-a3", "p1", "A", "AB")
    row = _raw_row(plan, "success", "primary")
    spec["roster"].insert(2, plan)
    raw["primary"]["rows"].insert(2, row)
    value["roster"].insert(2, plan | row)
    primary = value["primary"]
    primary["arms"]["A"] = _terminal_counts(4, 3, 1)
    primary["blocks"][0]["arms"]["A"] = _terminal_counts(3, 2, 1)
    primary["blocks"][0]["point"] = submitted
    primary.update(point="250000/1", interval=["250000/1", "1000000/3"],
                   draw_digest=_hash({"indices": [[0, 1], [0, 0], [1, 1]],
                                      "points": ["250000/1", "1000000/3", "0/1"]}))
    result = _run(case)
    if submitted == "1000000/3":
        assert result["status"] == "CERTIFIED", result
    else:
        _assert_withdrawn(result, "value.primary.blocks.0.point")


def test_registered_decrease_can_reject_in_harmful_direction():
    case = _make_case()
    spec, _, value, _ = case
    spec["direction"] = value["estimand"]["direction"] = "decrease"
    value.update(verdict="REJECT", reason="interval_clears_floor_in_harmful_direction")
    assert _run(case)["status"] == "CERTIFIED"


def test_reindex_originals_reopens_cas_objects_from_rebuilt_archive(tmp_path):
    objects, arguments = _seal(_make_case(harm=True))
    cas = EvidenceCAS(tmp_path / "raw")
    for key, raw in objects.items():
        assert cas.put(raw) == key
    source = tmp_path / "binding.jsonl"
    binding = {key: arguments[key] for key in ("spec_id", "evidence_id")}
    source.write_bytes(_encode({"id": "run", "status": "sealed", **binding}) + b"\n")
    policy = ExportPolicy(source, "fixture-custodian", "viewpoint.decision-certificate.binding/v1",
                          dict.fromkeys(("id", "status", *binding), str), ("id",), ("status",))
    archive = Archive(tmp_path / "archive", {"binding": policy}, max_cut_bytes=4096, disk_reserve_bytes=1)
    cut = archive.publish_cut("binding", "generation")
    digest = cut["manifest"]["object_digest"]

    def reopen():
        row = archive.row(digest, 1)["row"]
        return verify.verify_decision(EvidenceCAS(cas.root).get, spec_id=row["spec_id"],
                                      evidence_id=row["evidence_id"], report=arguments["report"])

    first = reopen()
    source.unlink()
    archive.index.write_bytes(b"corrupt disposable index")
    assert archive.reindex() == {"status": "COMPLETE", "cuts": 1, "issues": []}
    reopened = reopen()
    assert reopened == first
    assert reopened["status"] == "CERTIFIED"
    assert reopened["result"]["value"]["reason"] == "protected_metric_harm"
    stored = json.loads(objects[binding["evidence_id"]])["parents"][0]["digest"]
    (cas.objects / stored[:2] / stored[2:]).unlink()
    _assert_withdrawn(reopen(), "parents.primary")


def test_physical_zero_width_without_resolution_certifies_hold():
    case = _make_case(live=True)
    spec, _, value, _ = case
    spec["aa_design"].pop("resolution")
    value["floor"].update(bound=None, qualification="resolution_limited")
    value.update(verdict="HOLD", reason="floor_resolution_limited")
    result = _run(case)
    assert result["status"] == "CERTIFIED", result
    assert result["result"]["value"]["floor"]["bound"] is None


def _wrong_stratum(case):
    _, raw, value, _ = case
    raw["floor"]["scope"]["stratum"] = value["floor"]["scope"]["stratum"] = "adjacent"


@pytest.mark.parametrize("mutant, obligation", [
    ("ReverseRatio", "value.primary.point"),
    ("SubstituteMedian", "value.estimand.method"),
    ("RoundFraction", "value.primary.point"),
    ("DuplicatePhysicalOccurrence", "roster.primary.p2-a.physical"),
    ("OmitTimeout", "roster.primary.p1-a2"),
    ("WrongStratumFloor", "floor.scope"),
    ("DropVeto", "protected.roster"),
    ("LiveTargetOnly", "claims.provenance"),
])
def test_named_mutant_bank(mutant, obligation):
    case = _make_case(ratio=mutant == "ReverseRatio", harm=mutant == "DropVeto", live=mutant == "LiveTargetOnly")
    _, raw, value, _ = case
    assert _run(case)["status"] == "CERTIFIED"
    if mutant == "ReverseRatio":
        value["primary"]["point"] = "-1/3"
    elif mutant == "SubstituteMedian":
        value["estimand"]["method"] = "median_block_b_minus_a_ppm"
        value["primary"]["point"] = "250000/1"
    elif mutant == "RoundFraction":
        value["primary"]["point"] = "333333/1"
    elif mutant == "DuplicatePhysicalOccurrence":
        raw["primary"]["rows"][4]["physical"] = raw["primary"]["rows"][0]["physical"]
    elif mutant == "OmitTimeout":
        raw["primary"]["rows"].pop(1)
        value["roster"].pop(1)
        value["primary"]["arms"]["A"] = _terminal_counts(2, 2)
        value["primary"]["blocks"][0]["arms"]["A"] = _terminal_counts(1, 1)
        value["primary"]["point"] = "0/1"
    elif mutant == "WrongStratumFloor":
        _wrong_stratum(case)
    elif mutant == "DropVeto":
        raw["protected"].clear()
        value.update(protected=[], verdict="ADOPT", reason="benefit_clears_matched_floor")
    elif mutant == "LiveTargetOnly":
        raw["claims"][1]["operands"] = ["goal"]
        value["claims"] = deepcopy(raw["claims"])
    _assert_withdrawn(_run(case), obligation)


def test_mutation_proof_wrong_stratum_oracle_kills_scope_bypass(monkeypatch):
    case = _make_case()
    _wrong_stratum(case)
    _assert_withdrawn(_run(case), "floor.scope")
    original = verify._same

    def weakened(obligation, expected, observed):
        if obligation != "floor.scope":
            original(obligation, expected, observed)

    monkeypatch.setattr(verify, "_same", weakened)
    escaped = _run(case)
    assert escaped["status"] == "CERTIFIED"
    with pytest.raises(AssertionError):
        _assert_withdrawn(escaped, "floor.scope")


@pytest.mark.parametrize("mutation, obligation", [
    ("dropped disposition", "value.protected.0.disposition"),
    ("forged verdict", "value.verdict"),
    ("shifted draw", "value.primary.draw_digest"),
    ("median relabel", "value.primary.point"),
    ("cross clock", "protected.drain.clock"),
    ("swapped parents", "parents.order"),
    ("wrong build", "floor.candidate_build"),
    ("reused reset", "roster.floor.aa-a.reset"),
    ("unsupported floor", "floor.support"),
    ("cross parent duplicate", "roster.floor.aa-a.physical"),
    ("zero width live floor", "value.floor.qualification"),
    ("zero resolution", "floor.resolution"),
    ("synthetic live floor", "spec.floor_kind"),
])
def test_additional_fixed_obligation_contrasts(mutation, obligation):
    live = mutation in ("zero width live floor", "zero resolution", "synthetic live floor")
    case = _make_case(harm=True, live=live)
    spec, raw, value, _ = case
    if mutation == "dropped disposition":
        value["protected"][0].pop("disposition")
    elif mutation == "forged verdict":
        value["verdict"] = "ADOPT"
    elif mutation == "shifted draw":
        value["primary"]["draw_digest"] = _hash({"indices": [[0, 0], [0, 1], [1, 1]],
                                                 "points": ["500000/1", "1000000/3", "0/1"]})
    elif mutation == "median relabel":
        value["primary"]["point"] = "250000/1"
    elif mutation == "cross clock":
        raw["protected"][0]["clock"] = "other-boot:monotonic"
    elif mutation == "swapped parents":
        objects, arguments = _seal(case)
        manifest = json.loads(objects[arguments["evidence_id"]])
        manifest["parents"][0], manifest["parents"][1] = manifest["parents"][1], manifest["parents"][0]
        arguments["evidence_id"] = _hash(manifest)
        objects[_hash(manifest)] = _encode(manifest)
        _assert_withdrawn(verify.verify_decision(objects.__getitem__, **arguments), obligation)
        return
    elif mutation == "wrong build":
        raw["floor"]["candidate_build"] = "replacement-build"
    elif mutation == "reused reset":
        for row in spec["aa_roster"] + raw["floor"]["rows"]:
            row["reset"] = "reset-p1"
    elif mutation == "unsupported floor":
        spec["aa_design"]["minimum_blocks"] = 2
    elif mutation == "cross parent duplicate":
        spec["parents"][1]["source"] = "source-primary"
        for index, row in enumerate(raw["floor"]["rows"]):
            row["physical"] = raw["primary"]["rows"][index]["physical"]
    elif mutation == "zero width live floor":
        spec["aa_design"].pop("resolution")
    elif mutation == "zero resolution":
        spec["aa_design"]["resolution"] = "0/1"
    elif mutation == "synthetic live floor":
        spec["floor_kind"] = "deterministic_fixture"
    _assert_withdrawn(_run(case), obligation)


@pytest.mark.parametrize("mutation", ["missing", "changed bytes", "wrong extent"])
def test_broken_parent_withdraws_entire_certificate(mutation):
    objects, arguments = _seal(_make_case())
    manifest = json.loads(objects[arguments["evidence_id"]])
    binding = manifest["parents"][0]
    obligation = "parents.primary"
    if mutation == "missing":
        del objects[binding["digest"]]
    elif mutation == "changed bytes":
        objects[binding["digest"]] += b" "
    else:
        binding["bytes"] += 1
        arguments["evidence_id"] = _hash(manifest)
        objects[_hash(manifest)] = _encode(manifest)
        obligation += ".bytes"
    _assert_withdrawn(verify.verify_decision(objects.__getitem__, **arguments), obligation)


def test_keep_failure_is_durable_on_explicit_and_unexpected_failures(tmp_path):
    if not (ROOT / "tools" / "keep_bundle.sh").is_file():
        pytest.skip("AUSENTE: KEEP backup tooling is operator infrastructure and stays in the engine working copy")
    repo = tmp_path / "repo"
    script = repo / "tools" / "keep_bundle.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "tools" / "keep_bundle.sh", script)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    commands = {
        "dirname": shutil.which("dirname"), "python3": sys.executable,
        **dict.fromkeys(("git", "zstd", "ssh", "scp"), "/bin/true"),
    }
    for name, reference in commands.items():
        (binaries / name).symlink_to(reference)
    env = {"KEEP_PATH": str(binaries)}
    command = ["/bin/bash", script]
    early = subprocess.run(command, env=env, capture_output=True, text=True)
    assert early.returncode == 127
    assert "KEEP_FAIL missing gitleaks (rc=127)" in early.stderr
    (binaries / "gitleaks").symlink_to("/bin/true")
    (binaries / "date").symlink_to("/bin/false")
    unexpected = subprocess.run(command, env=env, capture_output=True, text=True)
    assert unexpected.returncode == 1
    marker = repo / "keep" / "KEEP_FAIL"
    lines = marker.read_text().splitlines()
    assert len(lines) == 2
    assert all(line.startswith("KEEP_FAIL ") for line in lines)
    first, second = [json.loads(line.removeprefix("KEEP_FAIL ")) for line in lines]
    assert first["rc"] == 127 and first["reason"] == "missing gitleaks"
    assert second["rc"] == 1 and second["reason"].startswith("line=")


@pytest.mark.parametrize("aliased", ["directory", "marker"])
def test_keep_marker_refuses_symlink_without_overwriting_target(tmp_path, aliased):
    if not (ROOT / "tools" / "keep_bundle.sh").is_file():
        pytest.skip("AUSENTE: KEEP backup tooling is operator infrastructure and stays in the engine working copy")
    script = tmp_path / "tools" / "keep_bundle.sh"
    script.parent.mkdir()
    shutil.copyfile(ROOT / "tools" / "keep_bundle.sh", script)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    (binaries / "dirname").symlink_to(shutil.which("dirname"))
    (binaries / "python3").symlink_to(sys.executable)
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "KEEP_FAIL"
    marker.write_text("sentinel")
    keep = tmp_path / "keep"
    if aliased == "directory":
        keep.symlink_to(outside, target_is_directory=True)
    else:
        keep.mkdir()
        (keep / "KEEP_FAIL").symlink_to(marker)
    result = subprocess.run(["/bin/bash", script], env={"KEEP_PATH": str(binaries)},
                            capture_output=True, text=True)
    assert result.returncode == 127
    assert "unable to persist local failure marker" in result.stderr
    assert marker.read_text() == "sentinel"


@pytest.mark.parametrize("mutation, obligation", [
    ("replay with live rows and bindings", "claims.effect.origin"),
    ("fixture headline", "claims.effect.origin"),
    ("target headline", "claims.primary"),
    ("missing primary", "claims.primary"),
    ("replay evidence binding", "claims.provenance"),
])
def test_certificate_binds_live_headline_to_custody(mutation, obligation):
    case = _make_case(live=True)
    spec, raw, value, bindings = case
    assert _run(case)["status"] == "CERTIFIED"
    if mutation == "replay with live rows and bindings":
        spec.update(origin="replay", floor_kind="deterministic_fixture")
        for slot in spec["parents"]:
            slot["origin"] = "replay"
    elif mutation == "fixture headline":
        raw["claims"][0].update(origin="fixture", operands=["goal"])
    elif mutation == "target headline":
        raw["claims"][0] = {"claim_id": "effect", "type": "TARGET", "origin": "fixture"}
    elif mutation == "missing primary":
        del spec["primary_claim_id"]
    else:
        bindings["original-receipt"] = "replay"
    value["claims"] = deepcopy(raw["claims"])
    _assert_withdrawn(_run(case), obligation)


def test_certificate_digest_matches_ascii_canonical_json():
    result = _run(_make_case(leaf="CITED", coordinate="MotorMediciónViewPoint/capture.md:1"))
    assert result["status"] == "CERTIFIED", result


@pytest.mark.parametrize("interval, extra, obligation", [
    ({"0/1": "x", "1/1": "x"}, {}, "protected.drain.interval"),
    (["0/1", "1/1", "2/1"], {}, "protected.drain.interval"),
    (["0/1", "1/1"], {"disposition": "clear"}, "protected.drain.fields"),
])
def test_protected_requires_two_rational_bounds_and_registered_fields(interval, extra, obligation):
    case = _make_case()
    _, raw, value, _ = case
    raw["protected"][0].update(interval=interval, **extra)
    value["protected"][0]["interval"] = interval
    _assert_withdrawn(_run(case), obligation)


@pytest.mark.parametrize("harm, interval, disposition, verdict, reason", [
    ("increase", ["0/1", "2/1"], "uncertain", "HOLD", "protected_metric_uncertain"),
    ("decrease", ["-1/1", "0/1"], "clear", "ADOPT", "benefit_clears_matched_floor"),
    ("decrease", ["-2/1", "0/1"], "uncertain", "HOLD", "protected_metric_uncertain"),
    ("decrease", ["-3/1", "-2/1"], "veto", "REJECT", "protected_metric_harm"),
    ("decrease", ["-2/1", "-1/1"], "uncertain", "HOLD", "protected_metric_uncertain"),
])
def test_protected_intervals_respect_harm_direction_and_strict_tolerance(harm, interval, disposition, verdict, reason):
    case = _make_case()
    spec, raw, value, _ = case
    spec["protected"][0]["harm"] = harm
    raw["protected"][0]["interval"] = interval
    value["protected"][0].update(interval=interval, disposition=disposition)
    value.update(verdict=verdict, reason=reason)
    result = _run(case)
    assert result["status"] == "CERTIFIED", result


def test_harmful_endpoint_equal_to_matched_floor_holds():
    case = _make_case(ratio=True, live=True)
    spec, _, value, _ = case
    spec["direction"] = value["estimand"]["direction"] = "decrease"
    spec["aa_design"]["resolution"] = value["floor"]["bound"] = "1/2"
    value.update(verdict="HOLD", reason="interval_does_not_clear_floor")
    result = _run(case)
    assert result["status"] == "CERTIFIED", result


@pytest.mark.parametrize("forgery, obligation", [
    (None, None),
    ("pooled point", "value.primary.point"),
    ("zero draw", "value.primary.draw_digest"),
])
def test_registered_median_uses_exact_block_and_draw_medians(forgery, obligation):
    case = _make_case()
    spec, _, value, _ = case
    spec["method"] = value["estimand"]["method"] = "median_block_b_minus_a_ppm"
    point = "1000000/3" if forgery == "pooled point" else "250000/1"
    mixed_draw = "0/1" if forgery == "zero draw" else "250000/1"
    value["primary"].update(
        point=point, interval=["250000/1", "500000/1"],
        draw_digest=_hash({"indices": spec["design"]["draws"], "points": [mixed_draw, "500000/1", "0/1"]}),
    )
    result = _run(case)
    if obligation is None:
        assert result["status"] == "CERTIFIED", result
    else:
        _assert_withdrawn(result, obligation)


@pytest.mark.parametrize("zero_reference, obligation", [
    ("block", None),
    ("pooled", "primary"),
    ("draw", "primary.draws.2"),
])
def test_pooled_ratio_requires_reference_only_for_pool_and_draws(zero_reference, obligation):
    case = _make_case(ratio=True)
    spec, raw, value, _ = case
    raw["primary"]["rows"][4]["terminal"] = value["roster"][4]["terminal"] = "timeout"
    if zero_reference == "pooled":
        raw["primary"]["rows"][0]["terminal"] = "timeout"
    elif zero_reference == "draw":
        spec["design"]["draws"].append([1, 1])

    if obligation is not None:
        _assert_withdrawn(_run(case), obligation)
        return

    design = spec["design"]
    design.update(draws=[[0, 1], [0, 0]], ranks=[1, 2])
    primary = value["primary"]
    primary["arms"]["A"] = _terminal_counts(3, 1, 2)
    primary["blocks"][1].update(arms={"A": _terminal_counts(1, 0, 1), "B": _terminal_counts(1, 1)}, point=None)
    primary.update(point="2/1", interval=["1/1", "2/1"], defined_draws=2, ranks=[1, 2],
                   draw_digest=_hash({"indices": design["draws"], "points": ["2/1", "1/1"]}))
    result = _run(case)
    assert result["status"] == "CERTIFIED", result


@pytest.mark.parametrize("order, obligation", [
    ("ABBA", None),
    ("BAAB", "roster.primary.p2.order"),
    ("AB", "roster.primary.p2.order"),
])
def test_pairs_checks_scheduled_arm_positions(order, obligation):
    case = _make_case()
    spec, raw, value, _ = case
    block = value["primary"]["blocks"][0 if order == "ABBA" else 1]
    plans = [row for row in spec["roster"] if row["block"] == block["block"]]
    block["order"] = order
    for row in plans + [row for row in value["roster"] if row["block"] == block["block"]]:
        row["order"] = order
    if order == "ABBA":
        plan = _assignment("p1-b2", "p1", "B", order)
        row = _raw_row(plan, "success", "primary")
        for roster, new_row in ((spec["roster"], plan), (raw["primary"]["rows"], row),
                                (value["roster"], plan | row)):
            roster.insert(3, new_row)
            roster.insert(3, roster.pop(1))
        block["arms"]["B"] = _terminal_counts(2, 2)
        value["primary"]["arms"]["B"] = _terminal_counts(3, 3)
    result = _run(case)
    if obligation is None:
        assert result["status"] == "CERTIFIED", result
    else:
        _assert_withdrawn(result, obligation)


def test_keep_dry_run_preflight_failure_leaves_no_live_marker(tmp_path):
    if not (ROOT / "tools" / "keep_bundle.sh").is_file():
        pytest.skip("AUSENTE: KEEP backup tooling is operator infrastructure and stays in the engine working copy")
    script = tmp_path / "tools" / "keep_bundle.sh"
    script.parent.mkdir()
    shutil.copyfile(ROOT / "tools" / "keep_bundle.sh", script)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    for name in ("dirname", "python3"):
        (binaries / name).symlink_to(shutil.which(name))
    result = subprocess.run(["/bin/bash", script], env={"KEEP_PATH": str(binaries), "KEEP_DRY_RUN": "1"},
                            capture_output=True, text=True)
    assert result.returncode == 127
    assert result.stderr.splitlines() == ["KEEP_FAIL missing git (rc=127)"]
    assert not (tmp_path / "keep").exists()


@pytest.mark.parametrize("dry", ["0", "1"])
def test_keep_verify_failure_is_reported_once_and_uses_keep_path(tmp_path, dry):
    if not (ROOT / "tools" / "keep_bundle.sh").is_file():
        pytest.skip("AUSENTE: KEEP backup tooling is operator infrastructure and stays in the engine working copy")
    repo = tmp_path / "repo"
    script = repo / "tools" / "keep_bundle.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "tools" / "keep_bundle.sh", script)
    (script.parent / "verify_keep.py").write_text(
        "from pathlib import Path\nimport sys\n"
        "if sys.argv[1] == 'verify':\n"
        "    assert Path.cwd().name == 'tree'\n"
        "    sys.exit(23)\n"
    )
    binaries = tmp_path / "bin"
    binaries.mkdir()
    for name in ("dirname", "date", "mkdir", "flock", "mktemp", "cp", "rm", "touch"):
        (binaries / name).symlink_to(shutil.which(name))
    for name in ("gitleaks", "zstd", "ssh", "scp"):
        (binaries / name).symlink_to("/bin/false")
    git = binaries / "git"
    git.write_text('#!/bin/bash\nif [[ "$3" = checkout-index ]]; then touch "$2/RESTORE.md"; fi\n')
    git.chmod(0o700)
    python = binaries / "python3"
    python.write_text('#!/bin/bash\nprintf "%s\\n" "$2" >> "$PYTHON_CALLS"\nexec "$REAL_PYTHON" "$@"\n')
    python.chmod(0o700)
    calls = tmp_path / "python-calls"
    env = {"KEEP_PATH": str(binaries), "KEEP_DRY_RUN": dry, "TMPDIR": str(tmp_path),
           "REAL_PYTHON": sys.executable, "PYTHON_CALLS": str(calls)}
    result = subprocess.run(["/bin/bash", script], env=env, capture_output=True, text=True)
    assert result.returncode == 23
    assert result.stderr.splitlines() == ["KEEP_FAIL keep verify (rc=23)"]
    marker = repo / "keep" / "KEEP_FAIL"
    if dry == "0":
        lines = marker.read_text().splitlines()
        assert len(lines) == 1
        entry = json.loads(lines[0].removeprefix("KEEP_FAIL "))
        assert (entry["rc"], entry["reason"]) == (23, "keep verify")
        assert calls.read_text().splitlines()[-1] == "-"
    else:
        assert not marker.exists()


@pytest.mark.parametrize("control", [
    "AccountedCorrection", "RetainedCopyDetectable", "HideFailedReopen",
    "UntrackedTemporaryCopy", "DoubleCountCopiedHash",
])
def test_q_toro_3_accounts_for_complete_reopen_sequence(tmp_path, control):
    objects, arguments = _seal(_make_case())
    manifest_id = arguments["evidence_id"]
    manifest = json.loads(objects[manifest_id])
    parents = [binding["digest"] for binding in manifest["parents"]]
    primary_id = parents[0]
    stage = tmp_path / "stage"
    stage.mkdir()
    for digest, data in objects.items():
        (stage / digest).write_bytes(data)
    copy = stage / "primary.copy"
    shutil.copyfile(stage / primary_id, copy)
    (stage / primary_id).write_bytes(b"corrupt")
    attempts = []
    unique = {}

    def reopen():
        reads = []

        def read(digest):
            path = copy if attempts and digest == primary_id else stage / digest
            data = path.read_bytes()
            reads.append((digest, len(data)))
            if sha256(data).hexdigest() == digest:
                unique[digest] = len(data)
            return data

        result = verify.verify_decision(read, **arguments)
        attempts.append((result["status"], reads))
        return result

    _assert_withdrawn(reopen(), "parents.primary")
    assert reopen()["status"] == "CERTIFIED"
    if control == "UntrackedTemporaryCopy":
        shutil.copyfile(copy, stage / "untracked.copy")

    expected_reads = [arguments["spec_id"], manifest_id]
    expected_attempts = [
        ("AUSENTE", [(digest, len(objects[digest])) for digest in expected_reads] + [(primary_id, len(b"corrupt"))]),
        ("CERTIFIED", [(digest, len(objects[digest])) for digest in expected_reads + parents]),
    ]
    expected_files = set(objects) | {copy.name}
    expected_unique = sum(map(len, objects.values()))
    expected_total = expected_unique + sum(len(objects[digest]) for digest in expected_reads) + len(b"corrupt")

    if control == "HideFailedReopen":
        attempts.pop(0)
    total_bytes = sum(size for _, reads in attempts for _, size in reads)
    unique_bytes = sum(unique.values())
    if control == "DoubleCountCopiedHash":
        unique_bytes += copy.stat().st_size

    census = {entry.name for entry in stage.iterdir()}
    checks = (attempts == expected_attempts, total_bytes == expected_total,
              unique_bytes == expected_unique, census == expected_files)
    assert checks == {
        "HideFailedReopen": (False, False, True, True),
        "UntrackedTemporaryCopy": (True, True, True, False),
        "DoubleCountCopiedHash": (True, True, False, True),
    }.get(control, (True, True, True, True))

    retained = {"RetainedCopyDetectable": copy, "UntrackedTemporaryCopy": stage / "untracked.copy"}
    remaining_copy = retained.get(control)
    for name in expected_files:
        path = stage / name
        if path != remaining_copy:
            path.unlink()
    assert list(stage.iterdir()) == ([remaining_copy] if remaining_copy is not None else [])
    if remaining_copy is not None:
        remaining_copy.unlink()
    assert not list(stage.iterdir())


def test_decision_withdraws_on_unexpected_arithmetic_error(monkeypatch):
    def broken_estimate(*args):
        raise ZeroDivisionError("undefined rate")

    monkeypatch.setattr(verify, "_estimate", broken_estimate)
    _assert_withdrawn(_run(_make_case()), "schema")
