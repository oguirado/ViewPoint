# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic command data for the pinned inventory and its adverse controls."""

from copy import deepcopy
from functools import cache
from hashlib import sha1, sha256
import json
from pathlib import Path
from shlex import split
import subprocess
import unittest

if __package__:
    from .inventory import verify_inventory
else:
    from inventory import verify_inventory


# Public receipt coordinates identify coverage. These commands are fixture data
# with synthetic inputs. The pin belongs to this fixture alone.
FIXTURE_PIN = "4be9d9c9f90018ff41c378ead09565becf36f77ab20c06341627c4610a1bf8f3"
B2_RECEIPT_PIN = sha256(b"fixture-b2-receipt").hexdigest()
B2_PLAN_PIN = sha256(b"fixture-b2-plan").hexdigest()
COMPONENT = "components/video-rea"
FACTORY = "factory/re_factory"
WORKSPACE = "/home/OPERATOR/.local/state/rea-retention"
FIXTURE_WORKTREE = "/fixture/worktree"
EXTENSION_PIN = sha256(b"fixture-rea-extension").hexdigest()
RECOGNIZE_SELECTIONS = (
    "binary.recognize.test_inventory",
    "contracts.ext.tests.ExtensionTests.test_source_routes_and_opaque_round_trip",
    "contracts.ext.tests.ExtensionTests.test_record_and_route_contrasts",
)
DISCOVERY_IDS = [
    "fixture.Replay.test_admitted",
    "fixture.Replay.test_evidence_absent",
    "fixture.Rules.test_owner_pending",
]
SKIP_POLICY = {
    "fixture.Replay.test_evidence_absent": "RF_V_PUBLIC_EVIDENCE is unset",
    "fixture.Rules.test_owner_pending": "owner-pending: T06",
}

BRANCH_RECEIPTS = """
.
binary
binary/recognize
demo/owned_workflow
factory/re_factory/actuation
factory/re_factory/capsule
factory/re_factory/codefacts
factory/re_factory/exchange_candidate
factory/re_factory/gates
factory/re_factory/integration_readiness
factory/re_factory/kernel
factory/re_factory/live_observe
factory/re_factory/live_observe/fixture_build
factory/re_factory/live_observe/fixture_diff
factory/re_factory/live_observe/fixture_spec
factory/re_factory/measure_contract
factory/re_factory/measure_pilot
factory/re_factory/measure_pilot2
factory/re_factory/playbox
factory/re_factory/toro_bridge
factory/re_factory/trials
game
game/fit
game/fit/tests
game/qualify
game/replay
game/scene
game/track
segment
slot_host
slot_host/adapters/craft-anything
slot_host/adapters/rea
slot_host/projections
slot_host/projections/tests
slot_host/retention_fixture
slot_host/runtime
slot_host/runtime/tests
source
tests
video_rea/expose
workflow_graph
""".split()

BATCH_CHECKS = {
    "factory1128": """
        B3U_Q1_CODEFACTS SLOT_EXACT_BINDING SLOT_REFUSAL_READBACK OWNED_WORKFLOW
        RFJ_FIXTURE_SPEC RFR_FIXTURE_BUILD RFR_INDEPENDENT_DIFF
    """,
    "batch2": """
        B3U_Q1_CODEFACTS_B2 SLOT_EXACT_BINDING_B2 SLOT_REFUSAL_READBACK_B2
        RFR_INDEPENDENT_DIFF_B2
    """,
    "batchL3": """
        B3U_Q1_CODEFACTS_B3 LOINTAKE_COMMITTED_GRAPH_B3 LOINTAKE_SEMANTIC_REFUSALS_B3
        WITHHELD_BRANCH_READBACK_B3 SLOT_RUN_RECEIPTS_B3 LOCAL_INTEGRATION_READINESS_B3
    """,
    "batchL4": """
        PRIVATE_CLIP_PREFLIGHT_B4 Q1_EXPORT_READ_FAILURE_B4 SLOT_ATTEMPT_WINDOW_B4
        SLOT_COMMAND_SELECTION_B4 DIFF_HISTORICAL_READBACK_B4 LOCAL_INTEGRATION_READINESS_B4
    """,
    "batchL5": """
        LOINTAKE_ANNOTATION_FREEZE_B5 LOINTAKE_TIMELINE_READBACK_B5 B3U_Q1_OWNER_READBACK_B5
        SLOT_INDEPENDENT_WINDOWS_B5 SLOT_COMMAND_SELECTION_B5 REPLAY_DISCOVERY_ACCOUNTING_B5
        LOCAL_INTEGRATION_READINESS_B5
    """,
    "batchL6": """
        LOINTAKE_ANNOTATION_ENDPOINTS_B6 LOINTAKE_TIMELINE_READBACK_B6 SLOT_FOREIGN_TREE_CREDIT_B6
        SLOT_RUNTIME_PUBLIC_READBACK_B6 RULE_REPLAY_DISCOVERY_ACCOUNTING_B6 LOCAL_INTEGRATION_READINESS_B6
    """,
    "batchL7": """
        LOINTAKE_REQUIRED_MEMBERS_B7 LOINTAKE_TIMELINE_READBACK_B7 SLOT_RUNTIME_TRACE_BYTES_B7
        SLOT_RUNTIME_PUBLIC_VERIFY_B7 READINESS_COMMAND_INVENTORY_B7 LOCAL_INTEGRATION_READINESS_B7
    """,
}


def _encode(body):
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _stage(stage_id, *env):
    return {"id": stage_id, "requires_env": list(env)}


def _argv(*args):
    return {"argv": list(args)}


def _shell(script):
    return {"shell_argv": ["bash", "-c"], "script": script}


def _entry(entry_id, group, source, command, *stages, cwd=".", workspace=None,
           discovery_ids=(), skip_policy=None):
    return {
        "id": entry_id,
        "group": group,
        "source": source,
        "cwd": cwd,
        "protected_workspace": workspace,
        "command": command,
        "required_stages": list(stages) or [_stage("test")],
        "discovery_ids": list(discovery_ids),
        "skip_policy": {} if skip_policy is None else dict(skip_policy),
    }


def _historical_diff_command():
    return _shell('env -u B3_BUNDLE fixture-diff-suite && '
                  'fixture-verify --out "${B2_BUNDLE:?custodian handoff required}" '
                  f'--receipt-sha256 {B2_RECEIPT_PIN} --plan-sha256 {B2_PLAN_PIN} && '
                  'B3_BUNDLE="${B3_BUNDLE:?original B3 handoff required}" fixture-b3-readback')


def _reviewed_selector_commands():
    """Represent the remaining selector receipts with synthetic input paths."""
    factory = f"{COMPONENT}/{FACTORY}"
    pythonpath = f"PYTHONPATH={COMPONENT}"
    scoped_retention = "REA_RETENTION_SRC=/fixture/retention-source"
    fixture_evidence = "RF_V_PUBLIC_EVIDENCE=/fixture/public-evidence"
    offline = "env -u RF_V_PUBLIC_EVIDENCE"
    public_tests = (f"env {pythonpath}:{COMPONENT}/game/scene/tests {fixture_evidence} "
                    "python3 -B -m run_public_evidence_tests")
    return {
        "binary": f"unshare --user --map-root-user --net env {pythonpath} "
                  "python3 -B -m unittest -q binary.electron.test_package",
        "binary/recognize": f"env -u REA_CHECK_STAGED {pythonpath} REA_EXTENSION_SHA256={EXTENSION_PIN} "
                            f"python3 -B -m unittest -v {' '.join(RECOGNIZE_SELECTIONS)}",
        "demo/owned_workflow": f"bash {COMPONENT}/demo/owned_workflow/run_scoped.sh",
        f"{FACTORY}/capsule":
            "-p AllowedCPUs=0-15 -p CPUQuota=400% -p TasksMax=512 -p RuntimeMaxSec=300 -- "
            f"env {pythonpath} python3 -B -S -m unittest discover -s {factory}/capsule/tests -v",
        f"{FACTORY}/codefacts": f"{offline} python3 -IB {factory}/codefacts/run_offline.py",
        f"{FACTORY}/exchange_candidate":
            f"-- env {pythonpath} {scoped_retention} TMPDIR={FIXTURE_WORKTREE}/{factory}/exchange_candidate "
            f"python3 -B -m unittest discover -s {factory}/exchange_candidate/tests -v",
        f"{FACTORY}/gates": f"-- env {pythonpath} python3 -B -m unittest factory.re_factory.gates.test_gates",
        f"{FACTORY}/integration_readiness":
            f"{offline} python3 -B -m unittest discover -s {factory}/integration_readiness "
            "-p test_slot_receipts.py -v",
        f"{FACTORY}/live_observe": f"-- bash {factory}/live_observe/run_scoped.sh",
        f"{FACTORY}/live_observe/fixture_build": f"bash {factory}/live_observe/fixture_build/run_scoped.sh",
        f"{FACTORY}/live_observe/fixture_spec": f"bash {factory}/live_observe/fixture_spec/run_scoped.sh",
        f"{FACTORY}/measure_contract":
            f"env {pythonpath}:/fixture/medicion:/fixture/asset-factory MEDICION_OPT1R=/fixture/opt1r "
            "python3 -B -m unittest factory.re_factory.measure_contract.tests.test_measure_contract "
            "factory.re_factory.measure_contract.tests.test_opt1r",
        f"{FACTORY}/measure_pilot":
            f"-- env -u DISPLAY TMPDIR={FIXTURE_WORKTREE}/{factory}/measure_pilot {scoped_retention} "
            f"PYTHONPATH={FIXTURE_WORKTREE}/{COMPONENT}:/fixture/medicion python3 -B -m unittest "
            "factory.re_factory.measure_pilot.test_measure_pilot factory.re_factory.measure_pilot2.test_measure_pilot2",
        f"{FACTORY}/measure_pilot2":
            "-p AllowedCPUs=0-4,10-14 -p CPUQuota=400% -p TasksMax=512 -p RuntimeMaxSec=300 -- "
            f"env -u DISPLAY {scoped_retention} {pythonpath}:/fixture/medicion "
            "python3 -B -S -m unittest -v factory.re_factory.measure_pilot2.test_measure_pilot2",
        f"{FACTORY}/trials":
            f"-- env -u DISPLAY {pythonpath}:/fixture/medicion {fixture_evidence} "
            "python3 -B -m unittest factory.re_factory.trials.test_video_guard",
        "game": f"{public_tests} game.qualify.test_critical_oracle_readback "
                "game.qualify.test_indexed_occurrence_readback",
        "game/replay": f"{public_tests} game.qualify.test_replay_coverage "
                       "game.fit.tests.test_v2.ReplayTests game.fit.tests.test_v2.MeasurementTests",
        "game/track":
            f"env {pythonpath} {fixture_evidence} TMPDIR={FIXTURE_WORKTREE}/{COMPONENT}/game/scene "
            f"python3 -B -m unittest discover -s {COMPONENT}/game/scene/tests",
        "slot_host/adapters/craft-anything":
            f"env {pythonpath} python3 -B -m unittest -q slot_host.adapters.craft-anything.tests.test_adapter_gate "
            "slot_host.adapters.craft-anything.tests.test_fixture_format "
            "slot_host.adapters.craft-anything.tests.test_equal_content "
            "binary.recognize.test_inventory factory.re_factory.codefacts.test_codefacts",
        "slot_host/adapters/rea":
            "bwrap --ro-bind / / --dev /dev --unshare-net --tmpfs /tmp "
            f"--ro-bind {FIXTURE_WORKTREE} {FIXTURE_WORKTREE} "
            f"--bind {FIXTURE_WORKTREE}/{COMPONENT}/slot_host/adapters/rea/tests "
            f"{FIXTURE_WORKTREE}/{COMPONENT}/slot_host/adapters/rea/tests "
            f"--chdir {FIXTURE_WORKTREE} --setenv TMPDIR /tmp --setenv PYTHONPATH {COMPONENT} "
            "python3 -B -m unittest -q slot_host.adapters.rea.tests.test_strict_portable_matrix "
            "slot_host.adapters.rea.tests.test_parked_evidence_origin slot_host.projections.tests.test_q1_exchange",
        "source": f"bash {COMPONENT}/source/tests/run_scoped.sh",
        "tests": f"env -u DISPLAY PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover "
                 f"-s {COMPONENT}/tests -p test_w5_headless_parity_readback.py -v",
        "video_rea/expose": f"-- bash {COMPONENT}/video_rea/expose/tests/run_scoped.sh",
        "workflow_graph": f"{offline} bash {COMPONENT}/workflow_graph/tests/run_scoped.sh",
    }


def _branch_entries():
    entries = {}

    def bind(path, command, *stages, workspace=None):
        directory = f"{COMPONENT}/{path}" if path != "." else COMPONENT
        entries[path] = _entry(f"branch:{path}", "branch", f"{directory}/UNIT_RESULT.json@1545d96a5",
                               command, *stages, workspace=workspace)

    for path, command in _reviewed_selector_commands().items():
        bind(path, _argv("fixture-scope", *split(command)))

    # Preserve receipt command boundaries inside each wrapper. Executable
    # placeholders and external inputs are synthetic.
    slot_checks = (
        f"cd {COMPONENT} && "
        'export TMPDIR="$PWD/slot_host" PYTHONDONTWRITEBYTECODE=1 && '
        "fixture-rea-adapter-tests && fixture-projection-tests && fixture-external-adapter-tests"
    )
    slot_stages = (_stage("rea_adapters"), _stage("projections"), _stage("external_adapters"))
    bind(
        ".", _shell(
            "bash <<'FIXTURE_BRANCH_TESTS'\n"
            "set -euo pipefail\n"
            'component=$PWD/components/video-rea\n'
            "export RF_V_PUBLIC_EVIDENCE=/fixture/public-evidence\n"
            "export REA_K1_AF_ROOT=/fixture/asset-factory\n"
            'export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$component" GIT_OPTIONAL_LOCKS=0\n'
            "unset REA_RETENTION_SRC REA_K1_REFERENCE_EXPECTED PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX\n"
            f"fixture-offline-scope bash -c '{slot_checks}'\n"
            "fixture-offline-scope env -u DISPLAY REA_RETENTION_SRC=/fixture/retention-source "
            f"PYTHONPATH={COMPONENT}:/fixture/medicion fixture-measure-pilot2-tests\n"
            'fixture-offline-scope env PYTHONPATH="$component:$component/factory/re_factory/kernel/tests:'
            '/fixture/medicion" fixture-kernel-gates-and-trial-tests\n'
            "FIXTURE_BRANCH_TESTS\n"
        ), *slot_stages, _stage("measure_pilot2"), _stage("kernel_gates_and_trials", "RF_V_PUBLIC_EVIDENCE"),
    )
    bind("slot_host", _shell(f"fixture-scope bash -c '{slot_checks}'"), *deepcopy(slot_stages))
    for name in ("actuation", "playbox"):
        bind(
            f"{FACTORY}/{name}",
            _shell("fixture-scope env -u PYTHONPATH -u PYTHONHOME -u PYTHONPYCACHEPREFIX "
                   f"PYTHONNOUSERSITE=1 bash -c 'cd {COMPONENT} && exec fixture-{name}-tests'"),
            _stage("component_cwd"), _stage(f"{name}_tests"),
        )
    bind(
        f"{FACTORY}/kernel",
        _shell("fixture-scope sh -ec 'fixture-kernel-tests; exec fixture-offline-kill-publication-test'"),
        _stage("kernel_tests"), _stage("kill_publication"),
    )
    bind(
        f"{FACTORY}/live_observe/fixture_diff", _historical_diff_command(),
        _stage("scoped_suite"), _stage("b2_verify", "B2_BUNDLE"), _stage("b3_readback", "B3_BUNDLE"),
    )
    bind(
        f"{FACTORY}/toro_bridge", _shell("fixture-scope fixture-toro-bridge-tests </dev/null"),
        _stage("test"),
    )
    fit_checks = (
        f'fixture-scope env TMPDIR="$PWD/{COMPONENT}/game/fit" PYTHONPATH={COMPONENT} '
        "bash -c 'fixture-fit-discovery && fixture-replay-coverage'"
    )
    bind("game/fit", _shell(fit_checks), _stage("fit_discovery"), _stage("replay_coverage"))
    bind(
        "game/fit/tests", _shell(f"RF_V_PUBLIC_EVIDENCE=/fixture/public-evidence {fit_checks}"),
        _stage("fit_discovery", "RF_V_PUBLIC_EVIDENCE"), _stage("replay_coverage", "RF_V_PUBLIC_EVIDENCE"),
    )
    bind(
        "game/scene",
        _shell(f"fixture-scope env PYTHONPATH={COMPONENT} RF_V_PUBLIC_EVIDENCE=/fixture/public-evidence "
               f'TMPDIR="$PWD/{COMPONENT}/game/scene" '
               "bash -c 'fixture-scene-discovery && fixture-qualify-discovery'"),
        _stage("scene_discovery", "RF_V_PUBLIC_EVIDENCE"),
        _stage("qualify_discovery", "RF_V_PUBLIC_EVIDENCE"),
    )
    bind(
        "segment", _shell("fixture-scope bash -c 'exec 9</proc; exec fixture-pidns-ui-tests'"),
        _stage("proc_handle"), _stage("ui_states"),
    )

    runner = f"{COMPONENT}/slot_host/retention_fixture/run.py"
    protected_args = (runner, "--workspace", WORKSPACE)
    retention = f"fixture-scope python3 -IB {' '.join(protected_args)}"
    offline_args = ("env", "-u", "RF_V_PUBLIC_EVIDENCE")
    bind(
        "game/qualify",
        _argv("fixture-scope", *offline_args, "python3", "-IB", *protected_args, "--discover", "."),
        _stage("retained_discovery"), workspace=WORKSPACE,
    )
    bind(
        "slot_host/projections",
        _argv("fixture-scope", *offline_args, "fixture-offline-socket-filter", *protected_args,
              "slot_host.projections.tests.test_projected_refusal_readback",
              "slot_host.projections.tests.test_fix_code"),
        _stage("offline_socket_filter"), _stage("retained_projection_tests"), workspace=WORKSPACE,
    )
    bind(
        "slot_host/projections/tests",
        _argv("fixture-scope", "python3", "-IB", *protected_args,
              "slot_host.projections.tests.test_post_persist_reply_loss"),
        _stage("retained_reply_loss"), workspace=WORKSPACE,
    )
    bind(
        "slot_host/retention_fixture",
        _argv("fixture-scope", "env", f"PYTHONPATH={COMPONENT}", "python3", "-B",
              *protected_args, "--self-test"),
        _stage("retention_self_test"), workspace=WORKSPACE,
    )
    scoped_offline = f"fixture-scope {' '.join(offline_args)} python3 -IB"
    bind(
        "slot_host/runtime",
        _shell(f"{scoped_offline} {COMPONENT}/{FACTORY}/codefacts/run_offline.py && "
               f"{scoped_offline} {runner} --workspace {WORKSPACE} "
               "slot_host.runtime.tests.test_q1_export_read_failure"),
        _stage("codefacts_offline"), _stage("q1_export_read_failure"), workspace=WORKSPACE,
    )
    bind(
        "slot_host/runtime/tests",
        _shell(f"{retention} slot_host.runtime.tests.test_retention_source_auth "
               "slot_host.runtime.tests.test_retfix_regressions slot_host.runtime.tests.test_retention_service_e2e "
               "slot_host.runtime.tests.test_local_open_qualification slot_host.runtime.tests.test_retention_integration"
               f" && {retention} --discover slot_host/runtime"
               f" && {retention} tests.retention_store.test_store"),
        _stage("retention_runtime_tests"), _stage("retained_runtime_discovery"),
        _stage("retention_store_tests"), workspace=WORKSPACE,
    )
    return [entries[path] for path in BRANCH_RECEIPTS]


def _fixture():
    entries = _branch_entries()
    entries.append(_entry(
        "BRANCH_PLAIN_DISCOVERY", "branch", "BRANCH_GREEN",
        _argv("fixture-discover", "-s", ".", "-t", ".", "-p", "test_*.py"),
        cwd=COMPONENT, discovery_ids=DISCOVERY_IDS, skip_policy=SKIP_POLICY,
    ))
    for batch, units in BATCH_CHECKS.items():
        entries.extend(
            _entry(f"{batch}:{unit}", "batch", f"{batch}/chains.sh.json",
                   _argv("fixture-batch-check", unit)) for unit in units.split()
        )
    discovery = _argv("env", "-u", "RF_V_PUBLIC_EVIDENCE", "fixture-retention",
                      "--workspace", WORKSPACE, "--discover", ".")
    entries.extend([
        _entry("PROTECTED_DISCOVERY", "protected_discovery", "branch-check/suite.sh",
               deepcopy(discovery), _stage("assigned"), _stage("started"), _stage("terminal"),
               workspace=WORKSPACE, discovery_ids=DISCOVERY_IDS, skip_policy=SKIP_POLICY),
        _entry("RULE_REPLAY_DISCOVERY_ACCOUNTING_B6", "rule_replay",
               f"{COMPONENT}/game/qualify/UNIT_RESULT.json@d27812b26",
               discovery, _stage("assigned"), _stage("started"), _stage("terminal"),
               workspace=WORKSPACE, discovery_ids=DISCOVERY_IDS, skip_policy=SKIP_POLICY),
        _entry("LV_OBS_INGEST", "lv", f"{COMPONENT}/source/UNIT_RESULT.json@563e62cc7",
               _shell(f"fixture-ingest && cd {COMPONENT} && fixture-obs-cases"),
               _stage("scoped_suite"), _stage("obs_fixture_cases")),
        _entry("LV_ELECTRON_STATIC", "lv", f"{COMPONENT}/binary/UNIT_RESULT.json@78ec7b896",
               _argv("fixture-unshare", "--net", "fixture-electron-test", "argument with spaces", ""),
               _stage("static_package")),
        _entry("LV_UI_STATES", "lv", f"{COMPONENT}/segment/UNIT_RESULT.json@ba709b1e9",
               _shell('fixture-namespace --env="DIR=$PWD" -- fixture-ui-test'),
               _stage("ui_states")),
        _entry("LV_WORKFLOW_JOIN", "lv",
               f"{COMPONENT}/{FACTORY}/live_observe/UNIT_RESULT.json@89441703b",
               _argv("bash", "fixture-scoped-workflow.sh"), _stage("workflow_join")),
        _entry("Q1_EXPORT_READ_FAILURE_B4", "q1",
               f"{COMPONENT}/slot_host/runtime/UNIT_RESULT.json@7e4816434",
               _shell(f"fixture-codefacts && fixture-runtime --workspace {WORKSPACE}"),
               _stage("binary_model/model:output"), _stage("binary_model/emit:input"),
               workspace=WORKSPACE),
        _entry("B3U_Q1_OWNER_READBACK_B5", "q1",
               f"{COMPONENT}/{FACTORY}/codefacts/UNIT_RESULT.json@3021706b7",
               _argv("fixture-codefacts"), _stage("binary_model/model:output"),
               _stage("binary_model/emit:input")),
        _entry("DIFF_HISTORICAL_READBACK_B4", "fixture_diff",
               f"{COMPONENT}/{FACTORY}/live_observe/fixture_diff/UNIT_RESULT.json@5ecadc321",
               _historical_diff_command(),
               _stage("scoped_suite"), _stage("b2_verify", "B2_BUNDLE"),
               _stage("b3_readback", "B3_BUNDLE")),
    ])
    return {"schema": "rea.readiness.command_inventory/v1", "scope": "fixture", "entries": entries}


# Receipt history. Each predecessor's complete receipt stays in the current
# document under its unit ID and is compared with the git object that published
# it. Review verdicts are recorded beside the receipts, never inside them.
READINESS = f"{COMPONENT}/{FACTORY}/readiness"
RECEIPT = f"{READINESS}/UNIT_RESULT.json"
TEST_FILE = f"{READINESS}/test_inventory.py"
B7 = "READINESS_COMMAND_INVENTORY_B7"
B8 = "READINESS_BRANCH_COMMAND_STAGES_B8"
B9 = "READINESS_RECEIPT_HISTORY_B9"
CONSUMER_FIELDS = {"unit": str, "tests_cmd": str, "files": list, "oracles": dict,
                   "negatives": dict, "notes": list}
RECEIPT_TESTS_CMD = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 "
    "env -u RF_V_PUBLIC_EVIDENCE python3 -B -m unittest discover -s "
    f"{READINESS} -p test_inventory.py -v"
)
# unit -> publishing commit and git blob of its receipt.
PRESERVED_RECEIPTS = {
    B7: ("5ed00bcf6e00770587980af65aba39cc4fee278a",
         "ad193be1f23cf0bb06f843dbfd8bceeb1f300964"),
    B8: ("35df00605267b55098085a5e8ec4e9b71fa678e1",
         "2e39e82a5566f2e5a1ec69724647c42c08c47e9b"),
}
PRESERVED_NEGATIVES = {B7: ["B7-FIXTURE-PIN", "B7-DIFF-COMMAND"],
                       B8: ["B7-BRANCH-COMPOUND", "regression_control"]}
# E/ is the strategy-evidence root named in OVERNIGHT_STRATEGY_REA.md.
PRESERVED_REVIEWS = {
    B7: {"revision": "5ed00bcf6", "verdict": "revise", "seat": "astra-read",
         "blocking": ["B7-BRANCH-COMPOUND", "B7-LV-UI-STAGES"],
         "review": f"E/night-1125/rev/{B7}-fix/REVIEW.json",
         "review_sha256": "bb4486f81b5b13fd35695483173199e79c4b0e066416cb20e3f84a94d25325c2"},
    B8: {"revision": "35df00605", "verdict": "revise", "seat": "astra-read",
         "blocking": ["B8-BRANCH-PREREQUISITES", "B8-SEGMENT-PROC-HANDOFF", "B8-RECEIPT-APPEND"],
         "review": f"E/night-1125/rev/{B8}/REVIEW.json",
         "review_sha256": "e6d0c51b974b0ba020dfa2c78456e4b929c20e7bfa1250c7c4fd1d5882f59644"},
}


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)


def _render(body):
    return (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


@cache
def _git_object(revision, path):
    """Return one committed blob, without optional locks or working-tree reads."""
    root = Path(__file__).resolve().parents[5]
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(root), "show",
                             f"{revision}:{path}"], capture_output=True)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace").strip()
    return result.stdout


def _differences(expected, actual, path=""):
    """Yield `path: detail` for each typed difference; list order counts and bool is not int."""
    if type(expected) is not type(actual):
        yield f"{path}: {type(actual).__name__} is not {type(expected).__name__}"
    elif isinstance(expected, dict):
        for key in sorted(expected.keys() | actual.keys()):
            if key not in actual:
                yield f"{path}.{key}: missing"
            elif key not in expected:
                yield f"{path}.{key}: unexpected"
            else:
                yield from _differences(expected[key], actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            yield f"{path}: {len(actual)} of {len(expected)} items"
        for index, (want, have) in enumerate(zip(expected, actual)):
            yield from _differences(want, have, f"{path}[{index}]")
    elif expected != actual:
        yield f"{path}: {actual!r} is not {expected!r}"


def _receipt_problems(data):
    """List why the receipt document fails to preserve its history; empty when intact."""
    try:
        document = _parse(data)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        return [f"document: invalid JSON ({error})"]
    if not isinstance(document, dict):
        return ["document: expected one JSON object"]
    problems = [f"document.{field}: missing or not a {kind.__name__}"
                for field, kind in CONSUMER_FIELDS.items() if type(document.get(field)) is not kind]
    if problems:
        return problems
    history, reviews = document.get("prior_receipts"), document.get("prior_reviews")
    if not isinstance(history, dict):
        problems.append("prior_receipts: missing or not an object")
        history = {}
    records = {document["unit"]: document}
    for unit, record in history.items():
        if unit == document["unit"]:
            problems.append(f"{unit}: also the top-level record")
        elif not isinstance(record, dict) or record.get("unit") != unit:
            problems.append(f"{unit}: not a receipt record for this unit")
        else:
            records[unit] = record
    for unit, (revision, blob_id) in PRESERVED_RECEIPTS.items():
        if unit not in records:
            problems.append(f"{unit}: not retrievable from prior_receipts")
            continue
        blob = _git_object(revision, RECEIPT)
        problems.extend(f"{unit}{difference}"
                        for difference in _differences(_parse(blob), records[unit]))
        if _render(records[unit]) != blob:
            problems.append(f"{unit}: bytes differ from git object {blob_id}")
        review = reviews.get(unit) if isinstance(reviews, dict) else None
        if not isinstance(review, dict):
            problems.append(f"{unit}: original review disposition is not recorded")
        else:
            problems.extend(f"{unit}: original review disposition {difference}"
                            for difference in _differences(PRESERVED_REVIEWS[unit], review))
    if B9 not in records:
        problems.append(f"{B9}: not retrievable from prior_receipts")
    if not isinstance(reviews, dict):
        problems.append("prior_reviews: missing or not an object")
    for unit, record in records.items():
        lacking = [field for field, kind in CONSUMER_FIELDS.items() if type(record.get(field)) is not kind]
        if lacking:
            problems.append(f"{unit}: receipt record lacks {', '.join(lacking)}")
        oracles = record.get("oracles")
        oracles = oracles if isinstance(oracles, dict) else {}
        live = oracles.get("live")
        if not isinstance(live, dict) or (live.get("status"), live.get("reason")) != (
                "HOLD", "LIVE_EXECUTION_PARKED"):
            problems.append(f"{unit}: live oracle is not HOLD with LIVE_EXECUTION_PARKED")
        problems.extend(f"{unit}: oracle {name} promotes" for name, oracle in oracles.items()
                        if isinstance(oracle, dict) and "promotion" in oracle
                        and oracle["promotion"] is not False)
    return problems


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.actual = _fixture()
        self.manifest = _encode(self.actual)

    def _entry(self, entry_id):
        return next(entry for entry in self.actual["entries"] if entry["id"] == entry_id)

    def _verify(self):
        return verify_inventory(self.manifest, _encode(self.actual), scope="fixture",
                                trusted_manifest_sha256=FIXTURE_PIN)

    def _hold(self, result, reason):
        self.assertEqual(result, {
            "status": "HOLD", "reason": reason, "promotion": False, "manifest_sha256": None,
        })

    def test_full_inventory_matches_the_independent_fixture_pin(self):
        result = verify_inventory(self.manifest, json.dumps(self.actual, indent=2).encode(),
                                  scope="fixture", trusted_manifest_sha256=FIXTURE_PIN)
        self.assertEqual(result, {
            "status": "MATCH", "reason": "OK", "promotion": False, "manifest_sha256": FIXTURE_PIN,
        })

    def test_former_default_selectors_preserve_the_cited_setup_and_selections(self):
        # Compare the reviewed fixture with the historical command as data.
        # The shared scope wrapper and nonportable values use synthetic stand-ins.
        common_scope = split(RECEIPT_TESTS_CMD.split(" env ", 1)[0])
        synthetic_values = {
            "REA_EXTENSION_SHA256": EXTENSION_PIN,
            "REA_RETENTION_SRC": "/fixture/retention-source",
            "RF_V_PUBLIC_EVIDENCE": "/fixture/public-evidence",
            "MEDICION_OPT1R": "/fixture/opt1r",
        }
        pythonpath_roots = {
            "engine-repo": "/fixture/medicion",
            "asset-factory": "/fixture/asset-factory",
        }
        paths = _reviewed_selector_commands()
        self.assertEqual(len(paths), 24)
        for path in paths:
            with self.subTest(path=path):
                entry = self._entry(f"branch:{path}")
                source, revision = entry["source"].split("@")
                self.assertEqual(revision, "1545d96a5")
                receipt = _parse(_git_object(revision, source))
                cited = split(receipt["tests_cmd"])
                self.assertEqual(cited[:len(common_scope)], common_scope)
                expected = ["fixture-scope"]
                for token in cited[len(common_scope):]:
                    token = token.replace("$PWD", FIXTURE_WORKTREE)
                    variable, assignment, value = token.partition("=")
                    if assignment and variable == "PYTHONPATH":
                        value = ":".join(pythonpath_roots.get(Path(item).name, item) for item in value.split(":"))
                        token = f"{variable}={value}"
                    elif assignment and variable in synthetic_values:
                        self.assertTrue(value)
                        token = f"{variable}={synthetic_values[variable]}"
                    expected.append(token)
                self.assertEqual(entry["command"], _argv(*expected))

    def test_binary_recognize_prerequisites_are_independently_required(self):
        command = self._entry("branch:binary/recognize")["command"]
        argv = command["argv"]
        self.assertIn("REA_CHECK_STAGED", argv)
        unset = argv.index("REA_CHECK_STAGED") - 1
        self.assertEqual(argv[unset:unset + 2], ["-u", "REA_CHECK_STAGED"])
        digest = argv.index(f"REA_EXTENSION_SHA256={EXTENSION_PIN}")
        replacement = sha256(b"other-fixture-rea-extension").hexdigest()
        self.assertNotEqual(replacement, EXTENSION_PIN)
        changes = [
            ("unset", argv[:unset] + argv[unset + 2:]),
            ("missing digest", argv[:digest] + argv[digest + 1:]),
            ("different digest", argv[:digest] + [f"REA_EXTENSION_SHA256={replacement}"] + argv[digest + 1:]),
        ]
        for argument in (f"PYTHONPATH={COMPONENT}", *RECOGNIZE_SELECTIONS):
            index = argv.index(argument)
            changes.append((argument, argv[:index] + argv[index + 1:]))
        for change, modified in changes:
            with self.subTest(change=change):
                self.assertNotEqual(argv, modified)
                command["argv"] = modified
                self._hold(self._verify(), "INVENTORY_MISMATCH")
        command["argv"] = argv
        self.assertEqual(self._verify()["status"], "MATCH")

    def test_branch_runtime_binds_the_two_receipt_stages(self):
        branch = self._entry("branch:slot_host/runtime")
        self.assertEqual(branch["source"], f"{COMPONENT}/slot_host/runtime/UNIT_RESULT.json@1545d96a5")
        self.assertEqual(branch["command"], {
            "shell_argv": ["bash", "-c"],
            "script": (
                "fixture-scope env -u RF_V_PUBLIC_EVIDENCE python3 -IB "
                "components/video-rea/factory/re_factory/codefacts/run_offline.py && "
                "fixture-scope env -u RF_V_PUBLIC_EVIDENCE python3 -IB "
                "components/video-rea/slot_host/retention_fixture/run.py "
                "--workspace /home/OPERATOR/.local/state/rea-retention "
                "slot_host.runtime.tests.test_q1_export_read_failure"
            ),
        })
        self.assertEqual(branch["required_stages"], [
            _stage("codefacts_offline"), _stage("q1_export_read_failure"),
        ])
        self.assertEqual(branch["protected_workspace"], WORKSPACE)
        owner = self._entry("Q1_EXPORT_READ_FAILURE_B4")
        self.assertEqual(owner["source"], f"{COMPONENT}/slot_host/runtime/UNIT_RESULT.json@7e4816434")
        self.assertEqual(owner["group"], "q1")
        self.assertEqual(self._verify()["status"], "MATCH")

    def test_branch_runtime_script_changes_hold_with_the_q1_owner_intact(self):
        command = self._entry("branch:slot_host/runtime")["command"]
        self.assertIn("script", command)
        script = command["script"]
        codefacts, retention = script.split(" && ")
        for change, modified in {
            "missing suffix": codefacts,
            "unconditional sequence": f"{codefacts}; {retention}",
            "missing workspace argument": script.replace(f" --workspace {WORKSPACE}", "", 1),
            "reversed commands": f"{retention} && {codefacts}",
        }.items():
            with self.subTest(change=change):
                self.assertNotEqual(script, modified)
                command["script"] = modified
                self._hold(self._verify(), "INVENTORY_MISMATCH")

    def test_branch_runtime_workspace_and_stage_order_are_bound(self):
        branch = self._entry("branch:slot_host/runtime")
        self.assertEqual(branch["protected_workspace"], WORKSPACE)
        self.assertEqual(len(branch["required_stages"]), 2)
        for field, value in {
            "protected_workspace": None,
            "required_stages": list(reversed(branch["required_stages"])),
        }.items():
            with self.subTest(field=field):
                original = branch[field]
                branch[field] = value
                result = self._verify()
                branch[field] = original
                self._hold(result, "INVENTORY_MISMATCH")

    def test_each_q1_owner_command_is_required(self):
        for entry_id in ("Q1_EXPORT_READ_FAILURE_B4", "B3U_Q1_OWNER_READBACK_B5"):
            with self.subTest(entry=entry_id):
                entry = self._entry(entry_id)
                index = self.actual["entries"].index(entry)
                self.actual["entries"].pop(index)
                result = self._verify()
                self.actual["entries"].insert(index, entry)
                self._hold(result, "INVENTORY_MISMATCH")

    def test_each_q1_face_is_required_in_each_owner_command(self):
        for entry_id in ("Q1_EXPORT_READ_FAILURE_B4", "B3U_Q1_OWNER_READBACK_B5"):
            stages = self._entry(entry_id)["required_stages"]
            for index, stage in enumerate(stages[:]):
                with self.subTest(entry=entry_id, stage=stage["id"]):
                    stages.pop(index)
                    result = self._verify()
                    stages.insert(index, stage)
                    self._hold(result, "INVENTORY_INVALID")

    def test_each_lv_command_and_stage_is_required(self):
        for entry in [entry for entry in self.actual["entries"] if entry["group"] == "lv"]:
            with self.subTest(entry=entry["id"]):
                index = self.actual["entries"].index(entry)
                self.actual["entries"].pop(index)
                result = self._verify()
                self.actual["entries"].insert(index, entry)
                self._hold(result, "INVENTORY_MISMATCH")
        self._entry("LV_OBS_INGEST")["required_stages"].pop()
        self._hold(self._verify(), "INVENTORY_MISMATCH")

    def test_compound_commands_retain_their_suffixes(self):
        for entry_id in ("DIFF_HISTORICAL_READBACK_B4", "LV_OBS_INGEST", "Q1_EXPORT_READ_FAILURE_B4"):
            with self.subTest(entry=entry_id):
                command = self._entry(entry_id)["command"]
                script = command["script"]
                command["script"] = script.rsplit(" && ", 1)[0]
                result = self._verify()
                replacement = _encode(self.actual)
                command["script"] = script
                self._hold(result, "INVENTORY_MISMATCH")
                self._hold(verify_inventory(replacement, replacement, scope="fixture",
                                            trusted_manifest_sha256=sha256(replacement).hexdigest()),
                           "FIXTURE_MANIFEST_PIN_MISMATCH")

    def test_b2_verification_requires_both_digest_arguments(self):
        command = self._entry("DIFF_HISTORICAL_READBACK_B4")["command"]
        script = command["script"]
        for option, digest in (("--receipt-sha256", B2_RECEIPT_PIN), ("--plan-sha256", B2_PLAN_PIN)):
            with self.subTest(option=option):
                command["script"] = script.replace(f" {option} {digest}", "", 1)
                result = self._verify()
                command["script"] = script
                self._hold(result, "INVENTORY_MISMATCH")

    def test_both_historical_bundle_prerequisites_are_required(self):
        stages = self._entry("DIFF_HISTORICAL_READBACK_B4")["required_stages"]
        for stage in stages[1:]:
            with self.subTest(stage=stage["id"]):
                env, = stage["requires_env"]
                stage["requires_env"].clear()
                result = self._verify()
                stage["requires_env"].append(env)
                self._hold(result, "INVENTORY_INVALID")

    def test_branch_and_batch_commands_and_protected_discoveries_are_required(self):
        for entry_id in ("branch:source", "BRANCH_PLAIN_DISCOVERY", "PROTECTED_DISCOVERY",
                         "RULE_REPLAY_DISCOVERY_ACCOUNTING_B6",
                         "batchL3:WITHHELD_BRANCH_READBACK_B3",
                         "batchL6:LOINTAKE_ANNOTATION_ENDPOINTS_B6"):
            with self.subTest(entry=entry_id):
                entry = self._entry(entry_id)
                index = self.actual["entries"].index(entry)
                self.actual["entries"].pop(index)
                result = self._verify()
                self.actual["entries"].insert(index, entry)
                self._hold(result, "INVENTORY_MISMATCH")

    def test_command_context_ids_order_and_skip_policy_are_bound(self):
        discover = self._entry("RULE_REPLAY_DISCOVERY_ACCOUNTING_B6")
        for field, value in {
            "cwd": COMPONENT,
            "protected_workspace": "/fixture/foreign-workspace",
            "required_stages": list(reversed(discover["required_stages"])),
            "discovery_ids": list(reversed(DISCOVERY_IDS)),
            "skip_policy": {"fixture.Rules.test_owner_pending": "owner-pending: T03"},
        }.items():
            with self.subTest(field=field):
                original = discover[field]
                discover[field] = value
                result = self._verify()
                discover[field] = original
                self._hold(result, "INVENTORY_MISMATCH")

    def test_argv_and_shell_script_are_distinct(self):
        entry = self._entry("LV_UI_STATES")
        entry["command"] = _argv(*entry["command"]["shell_argv"], entry["command"]["script"])
        self._hold(self._verify(), "INVENTORY_MISMATCH")

    def test_argv_preserves_literal_spaces_and_the_empty_argument(self):
        command = self._entry("LV_ELECTRON_STATIC")["command"]
        command["argv"].pop()
        self._hold(self._verify(), "INVENTORY_MISMATCH")
        command["argv"][-1:] = ["argument", "with", "spaces", ""]
        self._hold(self._verify(), "INVENTORY_MISMATCH")

    def test_multiline_shell_and_quoting_are_bound(self):
        command = self._entry("branch:.")["command"]
        script = command["script"]
        for changed in (script.rstrip("\n"), script.replace("'", '"')):
            with self.subTest(changed=changed):
                command["script"] = changed
                self._hold(self._verify(), "INVENTORY_MISMATCH")

    def test_replaced_manifest_and_matching_inventory_cannot_self_rehash(self):
        self._entry("LV_OBS_INGEST")["required_stages"].pop()
        replacement = _encode(self.actual)
        claimed_digest = sha256(replacement).hexdigest()
        self.assertNotEqual(claimed_digest, FIXTURE_PIN)
        self.actual["manifest_sha256"] = claimed_digest
        self._hold(verify_inventory(_encode(self.actual), replacement, scope="fixture",
                                    trusted_manifest_sha256=FIXTURE_PIN),
                   "MANIFEST_PIN_MISMATCH")
        self._hold(verify_inventory(replacement, replacement, scope="fixture",
                                    trusted_manifest_sha256=FIXTURE_PIN),
                   "MANIFEST_PIN_MISMATCH")
        self._hold(verify_inventory(replacement, replacement, scope="fixture",
                                    trusted_manifest_sha256=claimed_digest),
                   "FIXTURE_MANIFEST_PIN_MISMATCH")

    def test_independent_pin_is_required(self):
        self._hold(verify_inventory(self.manifest, self.manifest, scope="fixture"),
                   "INDEPENDENT_PIN_REQUIRED")
        self._hold(verify_inventory(self.manifest, self.manifest, scope="fixture",
                                    trusted_manifest_sha256="0"),
                   "INDEPENDENT_PIN_REQUIRED")

    def test_self_rehashed_manifest_missing_a_q1_owner_command_holds(self):
        self.actual["entries"].remove(self._entry("Q1_EXPORT_READ_FAILURE_B4"))
        data = _encode(self.actual)
        self._hold(verify_inventory(data, data, scope="fixture",
                                    trusted_manifest_sha256=sha256(data).hexdigest()),
                   "FIXTURE_MANIFEST_PIN_MISMATCH")

    def test_duplicate_json_keys_and_command_ids_hold(self):
        duplicate = self.manifest.replace(b'"scope":"fixture"', b'"scope":"branch","scope":"fixture"')
        self.assertNotEqual(self.manifest, duplicate)
        self._hold(verify_inventory(self.manifest, duplicate, scope="fixture",
                                    trusted_manifest_sha256=FIXTURE_PIN), "INVENTORY_INVALID")
        self.actual["entries"].append(deepcopy(self.actual["entries"][0]))
        self._hold(self._verify(), "INVENTORY_INVALID")

    def test_missing_owner_pin_holds_even_with_an_independent_fixture_pin(self):
        self._hold(verify_inventory(self.manifest, self.manifest, scope="branch",
                                    trusted_manifest_sha256=FIXTURE_PIN), "OWNER_MANIFEST_PIN_ABSENT")

    def test_live_scope_stays_parked_before_manifest_access(self):
        self._hold(verify_inventory(object(), object(), scope="live",
                                    trusted_manifest_sha256=FIXTURE_PIN), "LIVE_EXECUTION_PARKED")


class ReceiptHistoryTests(unittest.TestCase):
    """The current receipt keeps each predecessor's complete record under its unit ID."""

    def setUp(self):
        self.here = Path(__file__).resolve().parent
        self.data = (self.here / "UNIT_RESULT.json").read_bytes()
        self.document = _parse(self.data)
        self.assertEqual(_receipt_problems(self.data), [])

    def units(self):
        return {self.document["unit"]: self.document, **self.document["prior_receipts"]}

    def _rejects(self, document, unit, *differences):
        """A changed copy is rejected, and only `unit` is blamed, at the listed paths."""
        problems = _receipt_problems(_render(document))
        self.assertEqual([p for p in problems if not p.startswith((unit + ":", unit + "."))], [])
        for difference in differences:
            self.assertTrue(any(p.startswith(unit + difference) for p in problems), problems)

    def test_each_predecessor_receipt_is_retrievable_and_equals_its_git_object(self):
        self.assertEqual(self.here.parents[4] / RECEIPT, self.here / "UNIT_RESULT.json")
        for unit, (revision, blob_id) in PRESERVED_RECEIPTS.items():
            with self.subTest(unit=unit):
                record = self.document["prior_receipts"][unit]
                blob = _git_object(revision, RECEIPT)
                self.assertEqual(sha1(b"blob %d\0" % len(blob) + blob).hexdigest(), blob_id)
                self.assertEqual(_parse(blob), record)
                self.assertEqual(_render(record), blob)

    def test_each_record_is_retrievable_without_the_other(self):
        for unit, other in ((B7, B8), (B8, B7)):
            with self.subTest(unit=unit):
                document = deepcopy(self.document)
                del document["prior_receipts"][other]
                self._rejects(document, other, ": not retrievable from prior_receipts")
                self.assertEqual(_render(document["prior_receipts"][unit]),
                                 _git_object(PRESERVED_RECEIPTS[unit][0], RECEIPT))

    def test_a_later_append_under_its_unit_id_keeps_the_history_valid(self):
        current = {field: self.document[field] for field in CONSUMER_FIELDS}
        top = self.document["unit"]
        # The synthetic unit differs from every unit already in the document.
        later_unit = "READINESS_" + sha256(self.data).hexdigest()[:16].upper()
        self.assertNotIn(later_unit, self.units())
        later = {"unit": later_unit, "tests_cmd": RECEIPT_TESTS_CMD, "files": [RECEIPT],
                 "oracles": {"live": {"status": "HOLD", "reason": "LIVE_EXECUTION_PARKED",
                                      "promotion": False}},
                 "negatives": {}, "notes": [], "prior_reviews": deepcopy(self.document["prior_reviews"]),
                 "prior_receipts": {top: current, **self.document["prior_receipts"]}}
        self.assertEqual(_receipt_problems(_render(later)), [])
        del later["prior_receipts"][top]["notes"]
        self.assertIn(f"{top}: receipt record lacks notes", _receipt_problems(_render(later)))
        later["prior_receipts"][top]["notes"] = self.document["notes"]
        del later["prior_receipts"][B9]
        self.assertIn(f"{B9}: not retrievable from prior_receipts", _receipt_problems(_render(later)))

    def test_b7_receipt_keeps_the_fixture_pin_and_diff_command_negatives(self):
        negatives = self.document["prior_receipts"][B7]["negatives"]
        self.assertEqual(list(negatives), [
            "B7-FIXTURE-PIN", "B7-DIFF-COMMAND", "missing_required_command",
            "missing_stage_or_suffix", "altered_entry", "unauthenticated_manifest", "regression_control",
        ])
        self.assertTrue(negatives["B7-FIXTURE-PIN"].startswith(
            "HOLD with FIXTURE_MANIFEST_PIN_MISMATCH when "))
        self.assertTrue(negatives["B7-DIFF-COMMAND"].startswith("HOLD with INVENTORY_MISMATCH when "))

    def test_b8_receipt_keeps_its_original_outcomes(self):
        record = self.document["prior_receipts"][B8]
        self.assertEqual({name: oracle["status"] for name, oracle in record["oracles"].items()}, {
            "tests": "PASS", "branch_receipt_audit": "PASS", "full_pinned_inventory": "MATCH",
            "branch_runtime": "MATCH", "branch": "HOLD", "live": "HOLD",
        })
        self.assertEqual(record["oracles"]["full_pinned_inventory"], {
            "status": "MATCH", "reason": "OK", "scope": "fixture", "promotion": False,
            "evidence": "[MEASURED]", "entries": 93,
            "fixture_manifest_sha256": "5b965805b22e1bbb2847bc9afc5a88a88eadbdda8b47fe6576172b4d3c2f3547",
        })
        self.assertEqual(record["oracles"]["branch"]["reason"], "OWNER_MANIFEST_PIN_ABSENT")
        self.assertEqual(record["oracles"]["live"]["reason"], "LIVE_EXECUTION_PARKED")
        compound = record["negatives"]["B7-BRANCH-COMPOUND"]
        self.assertEqual((compound["status"], compound["reason"]), ("HOLD", "INVENTORY_MISMATCH"))
        self.assertEqual(len(compound["controls"]), 6)
        self.assertEqual(compound["independent_owner"], "Q1_EXPORT_READ_FAILURE_B4")
        control = record["negatives"]["regression_control"]
        self.assertEqual({key: control[key] for key in (
            "status", "base_revision", "tests_run", "assertion_failures", "exit_code")},
            {"status": "EXPECTED_FAILURE", "base_revision": "5ed00bcf6", "tests_run": 3,
             "assertion_failures": 3, "exit_code": 1})

    def test_removing_only_one_old_negative_fails(self):
        for unit, negatives in PRESERVED_NEGATIVES.items():
            for negative in negatives:
                with self.subTest(unit=unit, negative=negative):
                    document = deepcopy(self.document)
                    del document["prior_receipts"][unit]["negatives"][negative]
                    self._rejects(document, unit, f".negatives.{negative}: missing")

    def test_replacing_a_record_with_its_git_coordinate_fails(self):
        not_a_record = ": not a receipt record for this unit"
        for unit, (revision, blob_id) in PRESERVED_RECEIPTS.items():
            for label, coordinate, difference in (
                    ("path@revision", f"{RECEIPT}@{revision[:9]}", not_a_record),
                    ("revision:path", f"{revision}:{RECEIPT}", not_a_record),
                    ("blob id", blob_id, not_a_record),
                    ("unit and blob id only", {"unit": unit, "git_object": blob_id},
                     ".oracles: missing")):
                with self.subTest(unit=unit, replacement=label):
                    document = deepcopy(self.document)
                    document["prior_receipts"][unit] = coordinate
                    self._rejects(document, unit, difference)

    def test_mutating_or_removing_a_preserved_oracle_fails(self):
        for unit, oracle, field, value in (
                (B7, "full_pinned_inventory", "status", "HOLD"),
                (B7, "full_pinned_inventory", "promotion", True),
                (B7, "tests", "tests_passed", 17),
                (B8, "tests", "tests_passed", 20),
                (B8, "branch", "reason", "OK"),
                (B8, "live", "status", "PASS")):
            with self.subTest(unit=unit, oracle=oracle, field=field):
                document = deepcopy(self.document)
                document["prior_receipts"][unit]["oracles"][oracle][field] = value
                self._rejects(document, unit, f".oracles.{oracle}.{field}:")
        for unit, oracle in ((B7, "real_readiness"), (B8, "branch_receipt_audit")):
            with self.subTest(unit=unit, oracle=oracle):
                document = deepcopy(self.document)
                del document["prior_receipts"][unit]["oracles"][oracle]
                self._rejects(document, unit, f".oracles.{oracle}: missing")

    def test_a_record_from_another_revision_or_unit_fails(self):
        # 2b2d296f5 is the first B7 commit, before its fix round.
        original = _parse(_git_object("2b2d296f535c20d255b5c5ae0ca8110aa1daa302", RECEIPT))
        self.assertEqual(original["unit"], B7)
        document = deepcopy(self.document)
        document["prior_receipts"][B7] = original
        self._rejects(document, B7, ".negatives.B7-FIXTURE-PIN: missing",
                      ".negatives.B7-DIFF-COMMAND: missing", ": bytes differ from git object")
        document = deepcopy(self.document)
        history = document["prior_receipts"]
        history[B7], history[B8] = deepcopy(history[B8]), deepcopy(history[B7])
        self.assertEqual(sorted(_receipt_problems(_render(document))), sorted([
            f"{B7}: not a receipt record for this unit", f"{B8}: not a receipt record for this unit",
            f"{B7}: not retrievable from prior_receipts", f"{B8}: not retrievable from prior_receipts",
        ]))

    def test_reordered_retyped_or_shortened_content_inside_a_record_fails(self):
        record = self.document["prior_receipts"][B8]
        document = deepcopy(self.document)
        document["prior_receipts"][B8] = dict(reversed(list(record.items())))
        self._rejects(document, B8, ": bytes differ from git object")
        document = deepcopy(self.document)
        document["prior_receipts"][B8]["oracles"]["branch"]["promotion"] = 0
        self._rejects(document, B8, ".oracles.branch.promotion: int is not bool",
                      ": oracle branch promotes")
        document = deepcopy(self.document)
        document["prior_receipts"][B8]["files"].pop()
        self._rejects(document, B8, ".files: 2 of 3 items")

    def test_each_document_that_carries_only_one_of_them_is_rejected(self):
        for revision, missing in ((PRESERVED_RECEIPTS[B7][0], B8), (PRESERVED_RECEIPTS[B8][0], B7)):
            with self.subTest(document=revision[:9]):
                problems = _receipt_problems(_git_object(revision, RECEIPT))
                self.assertIn(f"{missing}: not retrievable from prior_receipts", problems)

    def test_a_document_without_a_history_keyed_by_unit_is_rejected(self):
        for label, history in (
                ("absent", None), ("list", [self.document["prior_receipts"][B7]]),
                ("unitless", {B7: {"git": "5ed00bcf6"}})):
            with self.subTest(history=label):
                document = deepcopy(self.document)
                if history is None:
                    del document["prior_receipts"]
                else:
                    document["prior_receipts"] = deepcopy(history)
                problems = _receipt_problems(_render(document))
                self.assertIn(f"{B8}: not retrievable from prior_receipts", problems)

    def test_document_keeps_the_consumer_fields_and_one_record_per_unit(self):
        self.assertTrue({B7, B8, B9} <= self.units().keys())
        for unit, record in self.units().items():
            with self.subTest(unit=unit):
                self.assertEqual({field: type(record[field]) for field in CONSUMER_FIELDS},
                                 CONSUMER_FIELDS)
        self.assertEqual(self.units()[B9]["tests_cmd"], RECEIPT_TESTS_CMD)
        self.assertEqual(self.units()[B9]["files"], [TEST_FILE, RECEIPT])
        for field, kind in CONSUMER_FIELDS.items():
            with self.subTest(field=field):
                document = deepcopy(self.document)
                del document[field]
                self.assertIn(f"document.{field}: missing or not a {kind.__name__}",
                              _receipt_problems(_render(document)))
        document = deepcopy(self.document)
        document["prior_receipts"][document["unit"]] = deepcopy(document)
        self.assertIn(f"{document['unit']}: also the top-level record",
                      _receipt_problems(_render(document)))

    def test_both_original_review_dispositions_are_preserved_beside_the_records(self):
        for unit, review in PRESERVED_REVIEWS.items():
            with self.subTest(unit=unit):
                self.assertEqual(self.document["prior_reviews"][unit], review)
                self.assertTrue(PRESERVED_RECEIPTS[unit][0].startswith(review["revision"]))
                self.assertNotIn("verdict", self.document["prior_receipts"][unit])
        document = deepcopy(self.document)
        document["prior_reviews"][B7]["verdict"] = "accept"
        self._rejects(document, B7, ": original review disposition .verdict:")
        document = deepcopy(self.document)
        document["prior_reviews"][B8]["blocking"].remove("B8-RECEIPT-APPEND")
        self._rejects(document, B8, ": original review disposition .blocking: 2 of 3 items")
        document = deepcopy(self.document)
        del document["prior_reviews"][B8]
        self._rejects(document, B8, ": original review disposition is not recorded")
        document = deepcopy(self.document)
        document["prior_receipts"][B8]["review"] = document["prior_reviews"].pop(B8)
        self._rejects(document, B8, ".review: unexpected",
                      ": original review disposition is not recorded")

    def test_no_receipt_in_the_history_claims_a_live_or_promoted_pass(self):
        for scope, reason in (("live", "LIVE_EXECUTION_PARKED"), ("branch", "OWNER_MANIFEST_PIN_ABSENT")):
            with self.subTest(scope=scope):
                result = verify_inventory(object(), object(), scope=scope,
                                          trusted_manifest_sha256=FIXTURE_PIN)
                self.assertEqual((result["status"], result["reason"], result["promotion"]),
                                 ("HOLD", reason, False))
        for unit, field, value, difference in (
                (B7, "status", "PASS", ": live oracle is not HOLD"),
                (B8, "status", "MATCH", ": live oracle is not HOLD"),
                (B9, "status", "PASS", ": live oracle is not HOLD"),
                (B9, "promotion", True, ": oracle live promotes")):
            with self.subTest(unit=unit, field=field):
                document = deepcopy(self.document)
                record = document if unit == document["unit"] else document["prior_receipts"][unit]
                record["oracles"]["live"][field] = value
                self._rejects(document, unit, difference)

    def test_a_duplicate_key_cannot_shadow_the_history(self):
        # A first-wins reader would see the empty history; the parser must refuse instead.
        rendered = _render(self.document)
        shadowed = rendered.replace(b"{\n", b'{\n  "prior_receipts": {},\n', 1)
        self.assertNotEqual(shadowed, rendered)
        self.assertEqual(_receipt_problems(shadowed), ["document: invalid JSON (Duplicate JSON key)"])


if __name__ == "__main__":
    unittest.main()
