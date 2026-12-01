"""Fixture bindings for the remaining overnight measurement cells."""

from dataclasses import dataclass
from pathlib import Path


COMPONENT = Path(__file__).resolve().parents[3]
MCAP2_REA_REVISION = "495a5bb21766615cabf8baada4cc8d5efa1da1d9"
MEDICION_REVISION = "1692fd598624245ca0c239b67c4e23ba7cee5f26"
UNMEASURED = "AUSENTE — no inventar"
PRIMARY = "verified_outer_p95_ns"
FACES = ("cli", "json", "mcp", "router")
Q1OPT_CELL = "M-SEAM-Q1OPT"
EVIDENCE = "/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124/strategy-evidence"
MEDICION_CAMPAIGN = "/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/vp-medicion-0"
Q1OPT_RULING = f"{MEDICION_CAMPAIGN}/w41r/out/q1opt/REPORT.md"
Q1OPT_DISPOSITION = f"{MEDICION_CAMPAIGN}/w41r/out/q1opt/DISPOSITION.json"
Q1STAMP = "51d51bb397f2f0c82d9b27e31edd82322d7e78bd"
Q1OPT = "661c41ef1828edcbe623d95728af890913c15c86"
TORO_OWNER_GATE = "D-TORO-STANDBY-NO-CONNECTION"
Q_OWNER_GATES = ("actual install", "T03", "T05", "T06", "MAIN enrolment")
NATIVE_OPEN = "collector_binding_absent"

# Nanosecond budgets from architecture v4 §9 and its appendix or the pinned Medicion draft.
SCORE = (250_000_000, 5_000_000, 1_000_000, 5_000_000)
AGENT_STEP = (2_000_000_000, 20_000_000, 10_000_000, 30_000_000)
MOVEMENT = (5_000_000_000, 50_000_000, 25_000_000, 50_000_000)
OBSERVE = (500_000_000, 10_000_000, 5_000_000, 10_000_000)
V_STRATA = {
    f"{fixture}.{resolution}": {"fixture": fixture, "resolution": resolution}
    for fixture in ("synth_game", "synth_gui") for resolution in ("720p", "1080p")
}
BANK = ("contracts/oracle/INDEX.json", "slot_host/adapters/rea/fixtures.json")
Q1_PRODUCTS = (
    "slot_host/adapters/rea/offline-receipts.json",
    "slot_host/adapters/rea/projections.json",
)
CANON_INPUTS = {
    f"{EVIDENCE}/context/RF-K/VECTORS.json": "9d72d099bc24a7299e0a686adbac2c80d1162aa98d3346a39306d3f1287cc43f",
    f"{EVIDENCE}/context/RF-K/REFERENCE_EXPECTED.json": "502bdd854125a2bcbcdfdc7602c004a8d957d1eca4e9d190f7bb144bc1af4d62",
    "/home/OPERATOR/Documentos/publish/viewpoint-asset-factory/components/asset-factory/asset_factory/core.py":
        "460ae3890316cf7e6124f0f6aafe845be413dbfe764bdf4b0259c4da8b09cb69",
}


@dataclass(frozen=True, kw_only=True)
class Cell:
    stage: str
    path: str
    questions: tuple
    comparisons: tuple
    strata: dict
    timing: tuple
    work: str
    metric: str
    guard: str
    fixtures: tuple
    sources: tuple
    reason: str
    external_pins: dict | None = None
    prior: dict | None = None
    secondary: tuple = ()
    gates: tuple = ()


def transport_strata(cell):
    return {face: {"cell": cell, "transport": face} for face in FACES}


def toro_cell(question, role, gate, work, guard):
    return Cell(
        stage="toro_bridge", path="other", questions=(question,),
        comparisons=(f"{role}.ordinary-path-fixture", f"{role}.standby-refusal-fixture"),
        strata={"offline-standby": {"role": role, "rung": "offline-standby"}},
        timing=SCORE, work=work, metric="standby refusal and exact ordinary-path fallback",
        guard=guard + " Require zero physical connections in both arms.",
        fixtures=(), sources=(), reason=gate, gates=(TORO_OWNER_GATE,),
        external_pins={
            f"{MEDICION_CAMPAIGN}/engine-repo/docs/DECISION_QUESTIONS.json":
                "b2dc91587932f077a52cc0cf0e525e7fd3e54b1886f9fbaa6c6c36abc58e6dba",
        },
    )


CELLS = {
    "M-K-CANON": Cell(
        stage="kernel.canonicalize", path="other", questions=("M-K-CANON",),
        comparisons=("af-core-and-rea-pins", "re-kernel-4f15d2f44"),
        strata={"corpus": {"corpus": "RF-K frozen S and R vectors"}},
        timing=SCORE, work="Run both arms on the same frozen integer-only S and REA R corpus.",
        metric="exact canonical bytes, digests and refusals",
        guard="Verify byte and digest parity within each profile against REFERENCE_EXPECTED.json. Inspect peak RSS.",
        fixtures=("contracts/PINS.json", "contracts/ext/PINS.json"),
        sources=("contracts/pins.py", "factory/re_factory/kernel/profiles.py"),
        reason=NATIVE_OPEN, secondary=("peak_rss_bytes",),
        external_pins=CANON_INPUTS,
        prior={
            "status": "OPEN", "fixture_status": "NOISE_FLOOR", "capture_profile": "off",
            "question_registration": "queued",
            "disposition": f"{EVIDENCE}/measure/canon/DISPOSITION.json",
            "sha256": "bf74cbaf8e389f8179e6b15affc4e529efd29e2df06076ec63ee6843528ea2a3",
        },
    ),
    "M-SEED-LOAD": Cell(
        stage="seed.load", path="other", questions=("M-SEED-LOAD",),
        comparisons=("seed.legacy-fixture", "seed.proposed-fixture"),
        strata={
            "visual": {"fixture_family": "visual"},
            "adverse": {"fixture_family": "adverse"},
        },
        timing=SCORE, work="Load and score identical public cases per fixture family.",
        metric="identical case IDs and dispositions",
        guard="Compare every public case ID and its disposition. Private scoring stays in the custodian run.",
        fixtures=("game/scene/scene.fixtures.json",
                  "factory/re_factory/gates/g-all-receipt/adverse-fixtures.json"),
        sources=(), reason="proposed_loader_absent",
    ),
    "M-SEAM-Q1": Cell(
        stage="seam.q1.verify", path="agent_loop", questions=("Q-REA-1",),
        comparisons=("q1-1d1665116fdca4ae09be34c9b28be398cdefabfc",
                     "q1-x1-19ff24efb6b631a9b9fe07a9d4c4e8ea82954d55"),
        strata=transport_strata("M-SEAM-Q1"),
        timing=AGENT_STEP, work="Offer the same pinned Q1 cases and polarities over each projection transport.",
        metric="exact verdict and byte audit",
        guard="Audit all nominal and negative verdicts, receipts and projection bytes against the pinned Q1 products.",
        fixtures=BANK + Q1_PRODUCTS,
        sources=("slot_host/adapters/rea/adapter_gate.py", "factory/re_factory/exchange_candidate/validate.py"),
        reason=NATIVE_OPEN,
        prior={
            "status": "OPEN", "fixture_status": "NOISE_FLOOR",
            "disposition": f"{EVIDENCE}/measure/seam2/DISPOSITION.json",
            "sha256": "5ddbf189e23bc3c026f5fe3deb52b47600557a97b27f2194cfb5839fc9431ce8",
            "x1_disposition": f"{EVIDENCE}/measure/seam/DISPOSITION.json",
            "x1_disposition_sha256": "aeec8c97728f29189e5337929c2f8d9d35ddc1eb814e5f12d2bebb5985fc8c42",
        },
    ),
    "M-V-Q4": Cell(
        stage="align", path="other", questions=("Q-REA-4",),
        comparisons=("replay.full-comparison-fixture", "replay.journal-first-fixture"),
        strata=V_STRATA, timing=MOVEMENT,
        work="Compare identical recordings with full comparison versus journal-first ordering.",
        metric="exact PTS and replay event correspondence",
        guard="Require exact PTS, aligned events and unchanged per-role coverage. Check held-out trajectories wherever emitted.",
        fixtures=("game/scene/scene.fixtures.json",), sources=("source/timeline.py",),
        reason="rf_v_reference_and_candidate_bindings_pending",
    ),
    "M-V-Q6": Cell(
        stage="segment", path="other", questions=("Q-REA-6",),
        comparisons=("analysis.complete-fixture", "analysis.change-driven-fixture"),
        strata=V_STRATA, timing=MOVEMENT,
        work="Run complete and change-driven analysis on identical recordings with the same visible roles.",
        metric="per-role coverage and exact PTS",
        guard="Preserve PTS, event alignment and covered roles. Witness segmentation and OCR against the same recording truth.",
        fixtures=("game/scene/scene.fixtures.json",), sources=("segment/provider.py", "segment/temporal.py"),
        reason="rf_v_reference_and_candidate_bindings_pending",
    ),
    "M-V-Q7": Cell(
        stage="track", path="observation", questions=("Q-REA-7",),
        comparisons=("tracking.reference-fixture", "tracking.candidate-fixture"),
        strata=V_STRATA, timing=AGENT_STEP,
        work="Estimate camera and pose on identical recordings and compare to held-out trajectories.",
        metric="held-out trajectory, events and per-role coverage",
        guard="Check exact PTS and aligned events, retain abstentions and require an independent calibrated witness for trajectory claims.",
        fixtures=("game/scene/scene.fixtures.json",),
        sources=("game/scene/calibration.py", "game/scene/reconstruct.py"),
        reason="rf_v_reference_and_candidate_bindings_pending",
    ),
    "M-Q-AGENT-LOOP": Cell(
        stage="agent step", path="agent_loop", questions=("Q-REA-1",),
        comparisons=("dispatch.admitted-reference-fixture", "dispatch.candidate-fixture"),
        strata=transport_strata("M-Q-AGENT-LOOP"), timing=AGENT_STEP,
        work="Offer the same dispatch request, action and result verification on each transport.",
        metric="transport verdict, evidence and terminal cleanup parity",
        guard="Check route, binding, result and independent verified readback; observe terminal drain and cleanup on each transport.",
        fixtures=BANK, sources=("slot_host/adapters/rea/adapter_gate.py",),
        reason="owner_gates_pending", gates=Q_OWNER_GATES,
    ),
    "M-Q-DATA-MOVEMENT": Cell(
        stage="report", path="data_movement", questions=("Q-REA-1",),
        comparisons=("dispatch.transfer-reference-fixture", "dispatch.transfer-candidate-fixture"),
        strata=transport_strata("M-Q-DATA-MOVEMENT"), timing=AGENT_STEP,
        work="Offer identical dispatch payload and result bundle bytes on each transport.",
        metric="transport payload integrity and terminal cleanup parity",
        guard="Verify full payload and result digest, provenance, ownership and terminal drain by transport.",
        fixtures=BANK, sources=("slot_host/adapters/rea/adapter_gate.py",),
        reason="owner_gates_pending", gates=Q_OWNER_GATES,
    ),
    "M-A-OBS": Cell(
        stage="observe", path="observation", questions=("Q-REA-3", "Q-REA-7"),
        comparisons=("observe.reference-fixture", "observe.candidate-fixture"),
        strata={
            f"{title}.{rung}": {"title": title, "rung": rung}
            for title in ("synth_game", "synth_gui") for rung in ("capsule", "vm", "microvm")
        },
        timing=OBSERVE, work="Observe identical journals by title and rung on admitted observation paths.",
        metric="verified post-state readback",
        guard="Require independent matching post-state and unchanged journal/tick provenance.",
        fixtures=("factory/re_factory/capsule/fixtures/valid/restore.json",
                  "factory/re_factory/capsule/fixtures/valid/checkpoint_journal.json"),
        sources=("factory/re_factory/capsule/validate.py",), reason="admitted_observation_paths_pending",
    ),
    "Q-TORO-3": toro_cell(
        "Q-TORO-3", "telemetry", "telemetry_binding_absent",
        "Exercise offline telemetry standby refusal and fallback fixture; physical telemetry requirements are AUSENTE.",
        "Require refusal of a telemetry request without clearance and exact ordinary observation output.",
    ),
    "Q-TORO-1": toro_cell(
        "Q-TORO-1", "ingress", TORO_OWNER_GATE,
        "Exercise offline full-payload ingress refusal and ordinary-route fallback fixture.",
        "Require refusal before physical ingress and exact fallback digest on the same fixture payload.",
    ),
    "Q-TORO-6": toro_cell(
        "Q-TORO-6", "copy", TORO_OWNER_GATE,
        "Exercise offline shared-view refusal and explicit-copy fallback fixture.",
        "Require refusal before any physical shared view and exact fallback bytes and ownership readback.",
    ),
    Q1OPT_CELL: Cell(
        stage="seam.q1.confirm", path="agent_loop", questions=("Q-REA-1",),
        comparisons=(f"q1stamp-{Q1STAMP}", f"q1opt-{Q1OPT}"),
        strata=transport_strata(Q1OPT_CELL), timing=AGENT_STEP,
        work="Offer the full pinned case-and-polarity bank with fresh serial sessions and independent timing per face.",
        metric="exact Q1 product bytes and independently guardable face p95",
        guard="Preserve full-bank verdicts, receipts and projection bytes across both arms and all faces.",
        fixtures=BANK + Q1_PRODUCTS,
        sources=("slot_host/adapters/rea/adapter_gate.py", "slot_host/projections/schema.py"),
        reason=NATIVE_OPEN, secondary=("per_face_p95_ns", "verified_outer_p50_ns", "case_polarity_p95_ns"),
        prior={
            "fixture_status": "INSUFFICIENT", "status": "OPEN",
            "value_id": "q1opt:sha256:f62662bed39eb3d75d4dbd6940096d1a581e9b6f3bce5d051abd2038767be592",
            "report": Q1OPT_RULING,
            "report_sha256": "f27c75262a1e2d04ee3a84259dd98cc9e238e30250285c990a0a5f09f14c453d",
            "disposition": Q1OPT_DISPOSITION,
            "sha256": "0f4c7ae2c953467a32d227ff2c37c7a983243a9a43f3e22978c491316ed33e02",
        },
    ),
}
