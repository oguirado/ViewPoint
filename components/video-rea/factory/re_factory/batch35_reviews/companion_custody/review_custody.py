#!/usr/bin/env python3
"""Digest-bound review evidence for B1 of L10_CONTRACT_FIXTURE_B34.

Unit L10_COMPANION_CUSTODY_REPLAY_B35 reviews the assembly-credit contract that
L10_CONTRACT_FIXTURE_B34 closed as B1: fixture-only custody, repins supplied independently
for every receipt, and `credit: false` on every path. The module measures the six input
pins, embeds the complete B34 record from Git, reopens that embedding, reopens the B1
cases on receipts it writes itself, and traces the preserved suite to find the calls no
test reaches.

Scope is offline and fixture-only. Nothing here reaches a capture, capsule, network or
provider, and no live gate is reported as passed.
"""

import argparse
import ast
import hashlib
import importlib
import json
import linecache
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

UNIT = "L10_COMPANION_CUSTODY_REPLAY_B35"
PRIOR_UNIT = "L10_CONTRACT_FIXTURE_B34"
SURFACE = PurePosixPath("components/video-rea/factory/re_factory/batch35_reviews/companion_custody")
CONTRACT_DIR = PurePosixPath("components/video-rea/contracts/reconstruction")
PRIOR_RECORD = "UNIT_RESULT.json"
RECEIPT_NAME = "UNIT_RESULT.json"
BASE_REVISION = "8905c3037a"
CHANGED_REVISION = "4670d69821"
REVIEW_REVISION = "d3651bc7368525840a324e426316f8c14b13f0bd"
TRANSCRIPT = "b34_full_suite.txt"
RUN_STATUS = "b34_full_suite.rc"
REVIEW_INPUT = "review_input.txt"
EVIDENCE = ("pins.json", "reopen.json", "coverage.json", "mutation.json", "trace.json",
            TRANSCRIPT, RUN_STATUS)
REVIEW_TESTS_CMD = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- "
    f"timeout 119s python3 -B {SURFACE}/review_custody.py replay-tests --repo ."
)
RESULT_FILES = (
    "review_custody.py", "test_custody_review.py", REVIEW_INPUT, RECEIPT_NAME,
    *(f"evidence/{name}" for name in EVIDENCE),
)
INPUT_ORDER = (
    "PINS.json",
    "request.schema.json",
    "case_bank.schema.json",
    "products.schema.json",
    "test_contract.py",
    "UNIT_RESULT.json",
)
# [MEASURED] stream SHA-256 over each whole file. Every pin is a literal; none is recomputed
# from the bytes it guards.
INPUT_PINS = {
    "PINS.json": "9ac7a389c4f387561e5e605a28f4b79e050d3618e7239f53ef94b656299a7b17",
    "request.schema.json": "e51e6a16c4ea0e738d846830a351f9520c23f3887ee8ba1e62cf95b3f4e60252",
    "case_bank.schema.json": "7a7c30f444e3040d3cca6707441f9306d3da46ba7e7bf0b3e5071f2d2edacfaa",
    "products.schema.json": "215ae9e5ca12b2291b1135f25ccf91fef39ffe9016456dda2ec36d3d08908e9e",
    "test_contract.py": "27aec47e567f2f43f15ed1b95f4efe8672ddcfc3380999343ca76b2e0c023d3e",
    "UNIT_RESULT.json": "5a90b692ec19135ef849ce150c746dcb3f18eeeb8dcde0d71eb19fe62229f262",
}
PRIOR_BLOB = "c1cf3950fd5e0a92b0feb1cd2d6bf51caf86ae68"
REVIEW_SPANS = ((849, 929), (1089, 1108), (1443, 1510))
CONTRACT_SPAN = (849, 927)
SOURCE_BYTES = 24804  # [MEASURED] four JSON files whole plus the three reviewed spans
INPUT_CAP_BYTES = 32000  # [TARGET]
POSITIVE_TEST = "test_assembly_reopens_and_repins_receipts"
# B1 as the plan states it: each item with the refusal codes it names and the lines of the
# positive test that carry its positive half.
B1_ITEMS = (
    ("fixture_only_custody", ("LIVE_GATE",), (1098, 1099, 1102)),
    ("fixture_receipt_schema", ("assembly_receipt_shape",), (1095,)),
    ("repins_for_every_receipt",
     ("assembly_repin_absent", "assembly_repin_mismatch"), (1101, 1103, 1107)),
    ("credit_false", (), (1104, 1105)),
    ("declared_receipts",
     ("assembly_receipt_coordinate_absent", "assembly_protocol_inventory",
      "assembly_receipt_absent", "assembly_receipt_not_accepted"), (1092,)),
)
LIVE_PATH_MODULES = frozenset((
    "aiohttp", "ftplib", "http", "httpx", "requests", "smtplib", "socket", "ssl",
    "telnetlib", "urllib", "websocket", "websockets", "xmlrpc",
))
EXEMPT_FROM_CLOSURE = (
    "test_evidence_files_match_a_fresh_measurement",
    "test_mutation_matrix_closes",
    "test_receipt_lists_every_surface_file",
    "test_receipt_review_section_is_digest_bound",
    "test_unrelated_baseline_failure",
)
_MODULE_CACHE = {}
_TRACE_CACHE = {}
_PRESERVED_CACHE = {}
_CLOSURE_CACHE = {}
_MATRIX_DEPTH = [0]


class ReviewError(ValueError):
    """A review refusal: the evidence does not match the pinned bytes."""

    def __init__(self, code, detail="", rc=None):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.rc = rc


def stream_sha256(path, chunk_size=65536):
    """SHA-256 over a file read in bounded chunks; the file is never held whole."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def serialize_record(record):
    """The bytes a record is stored as: UTF-8, two-space indent, key order kept, one newline."""
    return (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def git(repo, *args):
    process = subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, check=False)
    if process.returncode != 0:
        detail = process.stderr.decode("utf-8", "replace").strip()
        raise ReviewError("git_failed", f"git {' '.join(args)} rc={process.returncode}: {detail}",
                          rc=process.returncode)
    return process.stdout


def git_blob_id(raw):
    """The Git blob id of raw bytes, recomputed here rather than trusted from rev-parse."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def repo_root(start):
    """The worktree root above `start`: the first directory that owns a `.git` entry."""
    root = Path(start).resolve()
    while not (root / ".git").exists():
        if root.parent == root:
            raise ReviewError("repo_root_absent", f"no .git at or above {Path(start).resolve()}")
        root = root.parent
    return root


def require_contract_unchanged(repo, *, base=BASE_REVISION, head="HEAD"):
    """The plan's precondition: `git diff --quiet <base> <head> -- C` is silent."""
    process = subprocess.run(
        ["git", "-C", str(repo), "diff", "--quiet", base, head, "--", str(CONTRACT_DIR)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if process.returncode != 0:
        raise ReviewError("contract_tree_changed",
                          f"git diff --quiet {base} {head} -- {CONTRACT_DIR} "
                          f"rc={process.returncode}", rc=process.returncode)
    return 0


def measure_pins(repo):
    """Stream SHA-256 and size of each of the six inputs, compared with nothing."""
    measured = {}
    for name in INPUT_ORDER:
        path = repo / CONTRACT_DIR / name
        if not path.is_file():
            raise ReviewError("input_absent", f"{name} — AUSENTE, no inventar")
        measured[name] = {"sha256": stream_sha256(path), "bytes": path.stat().st_size}
    return measured


def check_pins(repo):
    """All six input pins, each measured byte stream against its literal."""
    measured = measure_pins(repo)
    for name in INPUT_ORDER:
        if measured[name]["sha256"] != INPUT_PINS[name]:
            raise ReviewError(
                "input_pin_mismatch",
                f"{name}: pinned {INPUT_PINS[name]} != bytes {measured[name]['sha256']}")
    return measured


def read_spans(path, spans=REVIEW_SPANS):
    """The bytes of the reviewed line spans, read one line at a time."""
    picked = []
    with open(path, "rb") as handle:
        for number, line in enumerate(handle, start=1):
            if any(start <= number <= end for start, end in spans):
                picked.append(line)
    return b"".join(picked)


def source_pack_bytes(repo):
    """The four JSON files whole plus the three reviewed spans: the bytes this review reads."""
    total = sum((repo / CONTRACT_DIR / name).stat().st_size for name in INPUT_ORDER[:4])
    return total + len(read_spans(repo / CONTRACT_DIR / "test_contract.py"))


def load_prior(repo, revision="HEAD"):
    """The prior record straight from Git: raw bytes, parsed record, blob id and raw SHA-256."""
    target = f"{revision}:{CONTRACT_DIR / PRIOR_RECORD}"
    raw = git(repo, "show", target)
    blob = git(repo, "rev-parse", target).decode("ascii").strip()
    return {"raw": raw, "record": json.loads(raw), "blob": blob,
            "sha256": hashlib.sha256(raw).hexdigest()}


def pinned_inputs(repo):
    """Freeze HEAD and verify the tree, working bytes and Git record before execution."""
    oid = git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    require_contract_unchanged(repo, head=oid)
    measured = check_pins(repo)
    prior = load_prior(repo, oid)
    _check_prior_pin(None, prior, repo)
    return oid, measured, prior


def build_unit_result(repo, authored, review, *, prior=None):
    """The fresh receipt: this unit, B34's tests_cmd verbatim, the complete B34 record from Git."""
    if prior is None:
        prior = load_prior(repo)
    return {
        "unit": UNIT,
        "tests_cmd": prior["record"]["tests_cmd"],
        "files": list(authored["files"]),
        "oracles": authored["oracles"],
        "negatives": authored["negatives"],
        "notes": list(authored["notes"]),
        "prior_unit_result_blob": prior["blob"],
        "prior_unit_result_sha256": prior["sha256"],
        "prior_unit_result": prior["record"],
        "review_tests_cmd": REVIEW_TESTS_CMD,
        "review": review,
    }


def _check_receipt_unit(receipt, prior, repo):
    if receipt.get("unit") != UNIT:
        raise ReviewError("receipt_unit", f"{receipt.get('unit')!r} is not {UNIT}")


def _check_prior_present(receipt, prior, repo):
    if not isinstance(receipt.get("prior_unit_result"), dict):
        raise ReviewError("prior_record_absent", "prior_unit_result is AUSENTE, no inventar")


def _check_prior_pin(receipt, prior, repo):
    if (prior["blob"] != PRIOR_BLOB or prior["sha256"] != INPUT_PINS[PRIOR_RECORD]
            or git_blob_id(prior["raw"]) != prior["blob"]
            or prior["record"].get("unit") != PRIOR_UNIT):
        raise ReviewError("prior_record_pin",
                          f"{prior['blob']} {prior['sha256']} is not the pinned {PRIOR_UNIT} record")


def _check_prior_bytes(receipt, prior, repo):
    if serialize_record(receipt["prior_unit_result"]) != prior["raw"]:
        raise ReviewError("prior_record_bytes",
                          "the embedded record does not re-serialize to the Git bytes")


def _check_prior_blob(receipt, prior, repo):
    if receipt.get("prior_unit_result_blob") != prior["blob"]:
        raise ReviewError("prior_record_blob",
                          f"{receipt.get('prior_unit_result_blob')!r} is not {prior['blob']}")


def _check_prior_sha256(receipt, prior, repo):
    if receipt.get("prior_unit_result_sha256") != prior["sha256"]:
        raise ReviewError("prior_record_sha256",
                          f"{receipt.get('prior_unit_result_sha256')!r} is not {prior['sha256']}")


def _check_tests_cmd(receipt, prior, repo):
    if receipt.get("tests_cmd") != prior["record"].get("tests_cmd"):
        raise ReviewError("tests_cmd_not_verbatim",
                          "tests_cmd is not the B34 command byte for byte")


REOPEN_CHECKS = (
    ("receipt_unit", _check_receipt_unit),
    ("prior_record_absent", _check_prior_present),
    ("prior_record_pin", _check_prior_pin),
    ("prior_record_bytes", _check_prior_bytes),
    ("prior_record_blob", _check_prior_blob),
    ("prior_record_sha256", _check_prior_sha256),
    ("tests_cmd_not_verbatim", _check_tests_cmd),
)


def reopen_embedded(receipt_path, repo, revision="HEAD"):
    """Reopen a receipt and prove its embedded prior record is the complete Git record."""
    receipt = json.loads(Path(receipt_path).read_bytes())
    prior = load_prior(repo, revision)
    for _code, check in REOPEN_CHECKS:
        check(receipt, prior, repo)
    embedded = receipt["prior_unit_result"]
    return {
        "unit": receipt["unit"],
        "prior_unit": embedded["unit"],
        "prior_keys": list(embedded),
        "prior_bytes": len(serialize_record(embedded)),
        "prior_blob": prior["blob"],
        "prior_sha256": prior["sha256"],
        "tests_cmd": receipt["tests_cmd"],
    }


def load_contract_module(repo):
    """Import the reviewed module read-only, on the path the preserved command gives it."""
    import importlib.util

    cache = _MODULE_CACHE.get(str(repo))
    if cache is not None:
        return cache
    sys.dont_write_bytecode = True
    package_root = repo / "components/video-rea"
    for entry in (package_root, package_root.parent / "vision-engine",
                  package_root.parent / "wender-agent"):
        if str(entry) not in sys.path:
            sys.path.insert(0, str(entry))
    path = repo / CONTRACT_DIR / "test_contract.py"
    spec = importlib.util.spec_from_file_location("contract_under_review", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _MODULE_CACHE[str(repo)] = module
    return module


def write_independent_receipts(directory, module, *, protocols=None, schema=None,
                               accepted=True, origin="fixture", promotion=False, overrides=None):
    """One receipt per protocol from this module's own bytes and layout, not the reviewed writer."""
    protocols = list(module.ASSEMBLY_PROTOCOLS if protocols is None else protocols)
    schema = module.RECEIPT_SCHEMA if schema is None else schema
    coordinates = {}
    for protocol in protocols:
        document = {"protocol": protocol, "schema": schema, "accepted": accepted,
                    "origin": origin, "promotion": promotion}
        document.update((overrides or {}).get(protocol, {}))
        relative = f"independent/{protocol.lower()}.json"
        path = Path(directory) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(serialize_record(document))
        coordinates[protocol] = relative
    return coordinates


def independent_repins(directory, coordinates):
    """The repins supplied to the contract: this module's own SHA-256 over the bytes on disk."""
    return {protocol: stream_sha256(Path(directory) / relative)
            for protocol, relative in coordinates.items()}


def outcome(module, call):
    """Run one case: a refusal is reported by its code, a return by its decision."""
    try:
        decision = call()
    except module.ContractError as error:
        return {"outcome": "REJECT", "code": error.code}
    return {**decision, "outcome": "RETURN"}


def decisions_agree(observed, expected):
    """Exact JSON values and types, including booleans within the returned receipts."""
    return json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True)


def probe_cases(module, pins):
    """Use refusal codes for adverse cases and independent oracles for the two returns."""
    protocols = list(module.ASSEMBLY_PROTOCOLS)
    last = protocols[-1]
    live = module.LIVE_GATE

    def credit(directory, coordinates, repins, pin_table=None):
        return outcome(module, lambda: module.assembly_credit(
            directory, pin_table or pins, coordinates=coordinates, repins=repins))

    def probe(directory, *, repins="complete", **flags):
        coordinates = write_independent_receipts(directory, module, **flags)
        measured = independent_repins(directory, coordinates)
        if repins == "empty":
            measured = {}
        elif repins == "list":
            measured = protocols
        elif repins == "partial":
            measured = {protocol: measured[protocol] for protocol in protocols[:2]}
        elif repins == "foreign_key":
            measured = {**measured, "L9-FOREIGN": "0" * 64}
        elif repins == "stale":
            measured = {**measured, last: "d" * 64}
        elif repins == "uppercase":
            measured = {**measured, last: measured[last].upper()}
        elif repins == "omitted":
            return outcome(module, lambda: module.assembly_credit(
                directory, pins, coordinates=coordinates))
        return credit(directory, coordinates, measured)

    def case(**options):
        def build(directory):
            return probe(directory, **options), {}
        return build

    def respaced(directory):
        coordinates = write_independent_receipts(directory, module)
        measured = independent_repins(directory, coordinates)
        path = Path(directory) / coordinates[last]
        before = path.read_bytes()
        after = (json.dumps(json.loads(before), indent=4) + "\n").encode("utf-8")
        path.write_bytes(after)
        facts = {
            "raw_moved": stream_sha256(path) != measured[last],
            "canonical_before": module.canonical_digest(json.loads(before)),
            "canonical_after": module.canonical_digest(json.loads(after)),
        }
        facts["canonical_stable"] = facts["canonical_before"] == facts["canonical_after"]
        return credit(directory, coordinates, measured), facts

    def canonical_not_raw(directory):
        coordinates = write_independent_receipts(directory, module)
        repins = {protocol: module.canonical_digest(
            json.loads((Path(directory) / relative).read_bytes()))
            for protocol, relative in coordinates.items()}
        return credit(directory, coordinates, repins), {"repins_differ_from_bytes": True}

    def absent(directory):
        coordinates = write_independent_receipts(directory, module)
        measured = independent_repins(directory, coordinates)
        (Path(directory) / coordinates[last]).unlink()
        return credit(directory, coordinates, measured), {}

    def declared_coordinates(mode):
        def build(directory):
            coordinates = write_independent_receipts(directory, module)
            measured = independent_repins(directory, coordinates)
            if mode == "partial":
                coordinates.pop(last)
            else:
                coordinates["L9-FOREIGN"] = "independent/l9-foreign.json"
            return credit(directory, coordinates, measured), {}
        return build

    def positive(*, pin_table=False):
        def build(directory):
            coordinates = write_independent_receipts(directory, module)
            repins = independent_repins(directory, coordinates)
            records = {
                protocol: {
                    "coordinate": relative, "schema": module.RECEIPT_SCHEMA,
                    "accepted": True, "origin": "fixture", "promotion": False,
                    "raw_sha256": repins[protocol],
                    "canonical_sha256": module.canonical_digest(
                        json.loads((directory / relative).read_bytes())),
                }
                for protocol, relative in coordinates.items()
            }
            expected = {"outcome": "RETURN", "credit": False, "reason": "fixture_origin_no_credit",
                        "fixture_receipts": sorted(protocols), "repins": dict(repins),
                        "receipts": records}
            if pin_table:
                table = json.loads(json.dumps(pins))
                table["assembly"]["receipts"] = coordinates
                observed = outcome(module, lambda: module.assembly_credit(
                    directory, table, repins=repins))
            else:
                observed = credit(directory, coordinates, repins)
            return observed, {"expected_decision": expected}
        return build

    def this_tree(_directory):
        return outcome(module, lambda: module.assembly_credit(module.ROOT, pins)), {}

    def inventory(_directory):
        table = json.loads(json.dumps(pins))
        table["assembly"]["protocols"] = protocols[:1]
        return outcome(module, lambda: module.assembly_credit(module.ROOT, table)), {}

    return (
        ("positive", None, positive()),
        ("receipts_declared_by_the_pin_table", None, positive(pin_table=True)),
        ("repin_omitted", "assembly_repin_absent", case(repins="omitted")),
        ("repin_empty_map", "assembly_repin_absent", case(repins="empty")),
        ("repin_not_a_map", "assembly_repin_absent", case(repins="list")),
        ("repin_partial_map", "assembly_repin_mismatch", case(repins="partial")),
        ("repin_foreign_key", "assembly_repin_mismatch", case(repins="foreign_key")),
        ("repin_stale_digest", "assembly_repin_mismatch", case(repins="stale")),
        ("repin_uppercase_digest", "assembly_repin_mismatch", case(repins="uppercase")),
        ("repin_respaced_bytes", "assembly_repin_mismatch", respaced),
        ("repin_canonical_digest_is_not_the_bytes", "assembly_repin_mismatch", canonical_not_raw),
        ("live_origin", live, case(origin="live")),
        ("promotion_true", live, case(promotion=True)),
        ("receiving_tree_origin", live, case(origin="receiving_tree")),
        ("reviewer_probe", live, case(origin="live", promotion=True)),
        ("live_before_the_accept_verdict", live, case(origin="live", accepted=False)),
        ("one_live_receipt_among_fixtures", live, case(overrides={last: {"origin": "live"}})),
        ("receipt_not_accepted", "assembly_receipt_not_accepted", case(accepted=False)),
        ("receipt_absent", "assembly_receipt_absent", absent),
        ("foreign_receipt_schema", "assembly_receipt_shape",
         case(schema="rea.reconstruction.assembly_receipt.live/v1")),
        ("protocol_field_names_another_protocol", "assembly_receipt_shape",
         case(overrides={protocols[1]: {"protocol": protocols[0]}})),
        ("accepted_not_a_verdict_type", "assembly_receipt_shape", case(accepted="yes")),
        ("promotion_not_a_verdict_type", "assembly_receipt_shape", case(promotion=0)),
        ("origin_not_text", "assembly_receipt_shape", case(origin=7)),
        ("coordinates_partial", "assembly_receipt_coordinate_absent", declared_coordinates("partial")),
        ("coordinates_foreign_protocol", "assembly_receipt_coordinate_absent",
         declared_coordinates("foreign")),
        ("this_tree_declares_no_receipt", "assembly_receipt_coordinate_absent", this_tree),
        ("protocol_inventory", "assembly_protocol_inventory", inventory),
    )


def run_probes(repo):
    """Reopen every B1 case on receipts this module writes; report what the contract answered."""
    module = load_contract_module(repo)
    pins = json.loads((repo / CONTRACT_DIR / "PINS.json").read_bytes())
    results = []
    for name, expected, build in probe_cases(module, pins):
        with tempfile.TemporaryDirectory() as directory:
            observed, facts = build(Path(directory))
        expected = (facts.pop("expected_decision") if expected is None
                    else {"outcome": "REJECT", "code": expected})
        results.append({
            "case": name,
            "expected": expected,
            "observed": observed,
            "agrees": decisions_agree(observed, expected),
            "facts": facts,
        })
    return results


def probe_lines(repo):
    """The contract lines each reopened case executes, traced the way the suite is traced."""
    module = load_contract_module(repo)
    pins = json.loads((repo / CONTRACT_DIR / "PINS.json").read_bytes())
    target = str(repo / CONTRACT_DIR / "test_contract.py")
    traced = {}
    for name, _expected, build in probe_cases(module, pins):
        seen = set()
        previous = sys.gettrace()
        sys.settrace(line_tracer(target, lambda: seen))
        try:
            with tempfile.TemporaryDirectory() as directory:
                build(Path(directory))
        finally:
            sys.settrace(previous)
        traced[name] = sorted(seen)
    return traced


def _by_source(function):
    """Remember a source analysis by the bytes it read; the module never changes during a run."""
    cache = {}

    def wrapper(source, *args):
        key = (source, args)
        if key not in cache:
            cache[key] = function(source, *args)
        return cache[key]
    return wrapper


@_by_source
def credit_literals(source):
    """Every `credit` key of a dict literal in the module, with the literal written beside it."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "credit":
                    found.append({"line": key.lineno,
                                  "value": value.value if isinstance(value, ast.Constant)
                                  else ast.dump(value)})
    return found


def _callee(node):
    if isinstance(node, ast.Attribute):
        return f"{_callee(node.value)}.{node.attr}"
    if isinstance(node, ast.Name):
        return node.id
    return type(node).__name__


@_by_source
def call_sites(source):
    """Each line that holds a call expression, with the callee names written on that line."""
    sites = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            sites.setdefault(node.lineno, set()).add(_callee(node.func))
    return {line: sorted(names) for line, names in sorted(sites.items())}


@_by_source
def code_sites(source):
    """Lines of each call that carries a refusal code as a positional argument: code -> lines."""
    sites = {}
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        for argument in node.args:
            code = argument.value if isinstance(argument, ast.Constant) else None
            if code is None and isinstance(argument, ast.Name):
                code = argument.id
            if isinstance(code, str):
                sites.setdefault(code, set()).add(node.lineno)
    return {code: sorted(lines) for code, lines in sorted(sites.items())}


@_by_source
def function_definitions(source, prefix=""):
    """Function definitions whose name starts with `prefix`: name -> first and last line."""
    found = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(prefix):
            found[node.name] = {"def_line": node.lineno, "end_line": node.end_lineno}
    return dict(sorted(found.items()))


@_by_source
def string_constants(source):
    """Top-level `NAME = "text"` assignments of the module: name -> text."""
    found = {}
    for node in ast.parse(source).body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found[target.id] = node.value.value
    return found


@_by_source
def live_path_imports(source):
    """Modules a source imports that could open a network path; empty for fixture-only code."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module.split(".")[0])
    return sorted(set(found) & LIVE_PATH_MODULES)


def parse_suite_log(log):
    """`Ran N tests` and the suite's own last verdict line from a unittest log."""
    ran = re.search(r"^Ran (\d+) tests? in ", log, re.MULTILINE)
    verdict = log.strip().splitlines()[-1].strip() if log.strip() else ""
    return {"ran": int(ran.group(1)) if ran else None, "ok": verdict == "OK"}


def run_preserved_command(repo, *, inputs=None):
    """Run B34's tests_cmd verbatim from the repo root and report what the suite printed."""
    oid, _measured, prior = pinned_inputs(repo) if inputs is None else inputs
    key = (repo.resolve(), oid)
    cache = _PRESERVED_CACHE.get(key)
    if cache is None:
        command = prior["record"]["tests_cmd"]
        process = subprocess.run(command, shell=True, cwd=str(repo), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, check=False)
        log = process.stdout.decode("utf-8", "replace")
        cache = {"command": command, "rc": process.returncode, **parse_suite_log(log), "log": log}
        _PRESERVED_CACHE[key] = cache
    return cache


def line_tracer(target, sink):
    """A sys.settrace function: each line executed in file `target` is added to the set `sink()` returns."""
    def local(frame, event, arg):
        if event == "line":
            sink().add(frame.f_lineno)
        return local

    def tracer(frame, event, arg):
        if event == "call" and frame.f_code.co_filename == target:
            return local
        return None

    return tracer


def _trace_main(repo):
    """Entry of the tracer subprocess: run the preserved suite once under a line tracer."""
    import runpy

    target = str(repo / CONTRACT_DIR / "test_contract.py")
    package_root = repo / "components/video-rea"
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(package_root.parent / "wender-agent"),
                    str(package_root.parent / "vision-engine"), str(package_root)]
    state = {"lines": set(), "outside": set(), "current": None, "tests": {}, "failed": set()}

    class TracingResult(unittest.runner.TextTestResult):

        def startTest(self, test):
            state["current"] = getattr(test, "_testMethodName", None)
            state["lines"] = set()
            super().startTest(test)

        def stopTest(self, test):
            if state["current"] is not None:
                state["tests"][state["current"]] = sorted(state["lines"])
            state["current"] = None
            super().stopTest(test)

        def addFailure(self, test, err):
            state["failed"].add(getattr(test, "_testMethodName", str(test)))
            super().addFailure(test, err)

        def addError(self, test, err):
            state["failed"].add(getattr(test, "_testMethodName", str(test)))
            super().addError(test, err)

    unittest.TextTestRunner.resultclass = TracingResult
    sys.argv = [target, "-v"]
    code = None
    sys.settrace(line_tracer(
        target, lambda: state["lines"] if state["current"] is not None else state["outside"]))
    try:
        runpy.run_path(target, run_name="__main__")
    except SystemExit as exit:
        code = exit.code
    finally:
        sys.settrace(None)
    json.dump({"rc": 0 if code in (None, False, 0) else code if isinstance(code, int) else 1,
               "ran": len(state["tests"]), "failed": sorted(state["failed"]),
               "tests": state["tests"], "outside_tests": sorted(state["outside"])},
              sys.stdout)


def trace_suite(repo):
    """Run the preserved suite under a line tracer: the lines each test executes in the module."""
    cache = _TRACE_CACHE.get(str(repo))
    if cache is None:
        process = subprocess.run(
            [sys.executable, "-B", __file__, "__trace__", "--repo", str(repo)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if process.returncode != 0:
            raise ReviewError("trace_failed", process.stderr.decode("utf-8", "replace")[-600:],
                              rc=process.returncode)
        cache = json.loads(process.stdout)
        _TRACE_CACHE[str(repo)] = cache
    return cache


def uncovered_sites(sites, executed, span=None):
    """Call lines that nothing executed, inside `span` when one is given."""
    return [{"line": line, "callee": names} for line, names in sites.items()
            if line not in executed and (span is None or span[0] <= line <= span[1])]


def everything_executed(trace):
    """Every line the suite run executed in the module: inside a test or outside one."""
    executed = set(trace["outside_tests"])
    for lines in trace["tests"].values():
        executed |= set(lines)
    return executed


def b1_report(source, trace, reached=None):
    """{item, positive_test_line, adverse_test_line, uncovered_call} for B1, by source digest.

    A refusal call is covered when at least one test of the preserved suite executes its line.
    Adverse test lines are reported inside the reviewed spans and, separately, outside them,
    because the plan limits this review to the three spans. `reached` names, for each line,
    the cases this review reopened that execute it.
    """
    sites = code_sites(source)
    constants = string_constants(source)
    definitions = function_definitions(source, "test_")
    executed = {name: set(lines) for name, lines in trace["tests"].items()}
    reached = reached or {}

    def reopened_by(line):
        return sorted(name for name, lines in reached.items() if line in lines)

    def executed_by(line):
        return sorted(name for name, lines in executed.items() if line in lines)

    def assertion_sites(codes, start, end):
        found = []
        for code in codes:
            for line in sites.get(code, []):
                if not start <= line <= end:
                    continue
                owner = next((name for name, span in definitions.items()
                              if span["def_line"] <= line <= span["end_line"]), None)
                if owner is not None and line in executed.get(owner, ()):
                    found.append({"line": line, "code": code, "code_value": constants.get(code, code),
                                  "test": owner, "def_line": definitions[owner]["def_line"]})
        return found

    items = []
    for item, codes, positive in B1_ITEMS:
        refusals = [{"line": line, "code": code, "code_value": constants.get(code, code),
                     "executed_by": executed_by(line), "reopened_by": reopened_by(line)}
                    for code in codes for line in sites.get(code, [])
                    if CONTRACT_SPAN[0] <= line <= CONTRACT_SPAN[1]]
        positive_lines = executed.get(POSITIVE_TEST, set())
        inside = assertion_sites(codes, *REVIEW_SPANS[1]) + assertion_sites(codes, *REVIEW_SPANS[2])
        entry = {
            "item": item,
            "digest": INPUT_PINS["test_contract.py"],
            "refusal_call": refusals,
            "positive_test": POSITIVE_TEST,
            "positive_test_line": [line for line in positive if line in positive_lines],
            "positive_test_line_unexecuted": [line for line in positive
                                              if line not in positive_lines],
            "adverse_test_line": inside,
            "adverse_test_line_outside_review_spans": assertion_sites(
                codes, REVIEW_SPANS[2][1] + 1, len(source.splitlines())),
            "uncovered_call": [{"line": refusal["line"], "code": refusal["code"],
                                "code_value": refusal["code_value"],
                                "reopened_by": refusal["reopened_by"]}
                               for refusal in refusals if not refusal["executed_by"]],
        }
        if codes and not inside:
            entry["adverse_test_line_note"] = (
                "AUSENTE inside the reviewed spans: no test line there asserts this refusal")
        if not codes:
            entry["static"] = credit_literals(source)
        items.append(entry)
    return items


def compile_review_input(repo, prior):
    """Assemble the entire bounded review input, with every separator included in the count."""
    root = repo / CONTRACT_DIR
    result = prior["record"]
    pointers = {
        "/oracles/assembly_reopen_and_repin": result["oracles"]["assembly_reopen_and_repin"],
        **{
            f"/negatives/{name}": result["negatives"][name]
            for name in ("assembly_repin_absent", "assembly_repin_mismatch",
                         "assembly_live_receipt_parked")
        },
    }
    inputs = {
        REVIEW_INPUT: (repo / SURFACE / REVIEW_INPUT).read_bytes(),
        f"{PRIOR_RECORD} (B1 pointers)": serialize_record(pointers),
        **{name: (root / name).read_bytes() for name in INPUT_ORDER[:4]},
        **{f"test_contract.py:{start}-{end}": read_spans(root / "test_contract.py", ((start, end),))
           for start, end in REVIEW_SPANS},
    }
    bundle = b"".join(f"\n--- {label} ---\n".encode("ascii") + data
                      for label, data in inputs.items())
    if len(bundle) > INPUT_CAP_BYTES:
        raise ReviewError("complete_input_over_cap", f"{len(bundle)} > {INPUT_CAP_BYTES} bytes")
    return bundle, {label: len(data) for label, data in inputs.items()}


def collect_pins(repo, inputs=None):
    """The six input pins and the byte count of the reviewed source, all measured now."""
    oid, pins, prior = pinned_inputs(repo) if inputs is None else inputs
    bundle, components = compile_review_input(repo, prior)
    spans = {f"{start}-{end}": len(read_spans(repo / CONTRACT_DIR / "test_contract.py",
                                              ((start, end),)))
             for start, end in REVIEW_SPANS}
    return {
        "schema": "rea.re_factory.batch35.companion_custody.pins/v1",
        "unit": UNIT,
        "contract_unchanged_since": {"base": BASE_REVISION, "oid": oid, "rc": 0},
        "pins": pins,
        "prior_record": {
            "path": str(CONTRACT_DIR / PRIOR_RECORD),
            "blob": prior["blob"],
            "blob_recomputed": git_blob_id(prior["raw"]),
            "sha256": prior["sha256"],
            "bytes": len(prior["raw"]),
            "top_level_keys": list(prior["record"]),
        },
        "source_pack_bytes": {
            "json_files": sum(pins[name]["bytes"] for name in INPUT_ORDER[:4]),
            "spans": spans,
            "total": source_pack_bytes(repo),
            "cap": INPUT_CAP_BYTES,
        },
        "complete_input_bytes": len(bundle),
        "complete_input_sha256": hashlib.sha256(bundle).hexdigest(),
        "input_components_bytes": components,
        "input_framing_bytes": len(bundle) - sum(components.values()),
    }


def collect_reopen(repo):
    """The reopened B1 cases and the static credit scan, bound to the digests read."""
    source = (repo / CONTRACT_DIR / "test_contract.py").read_bytes()
    cases = run_probes(repo)
    return {
        "schema": "rea.re_factory.batch35.companion_custody.reopen/v1",
        "unit": UNIT,
        "by_digest": {"test_contract.py": INPUT_PINS["test_contract.py"],
                      "PINS.json": INPUT_PINS["PINS.json"]},
        "receipt_writer": "review_custody.write_independent_receipts: own bytes and layout, "
                          "not the reviewed writer",
        "repin_source": "review_custody.stream_sha256 over the bytes on disk, not the "
                        "reviewed raw_digest",
        "credit_literals": credit_literals(source),
        "cases": cases,
        "all_agree": all(case["agrees"] for case in cases),
        "contract_lines_by_case": probe_lines(repo),
    }


def collect_coverage(repo, *, inputs=None):
    """The B1 report by digest, the calls no test reaches, and each assembly test's own lines."""
    _oid, _measured, prior = pinned_inputs(repo) if inputs is None else inputs
    path = repo / CONTRACT_DIR / "test_contract.py"
    source = path.read_bytes()
    trace = trace_suite(repo)
    executed = everything_executed(trace)
    calls = call_sites(source)
    functions = function_definitions(source)
    reached = probe_lines(repo)
    assembly_tests = {}
    for name, span in function_definitions(source, "test_assembly").items():
        assembly_tests[name] = {
            **span,
            "inside_review_spans": all(any(start <= line <= end for start, end in REVIEW_SPANS)
                                       for line in (span["def_line"], span["end_line"])),
            "contract_lines": [line for line in trace["tests"].get(name, [])
                               if CONTRACT_SPAN[0] <= line <= CONTRACT_SPAN[1]],
        }
    outside = []
    for entry in uncovered_sites(calls, executed):
        if CONTRACT_SPAN[0] <= entry["line"] <= CONTRACT_SPAN[1]:
            continue
        owner = next((name for name, span in functions.items()
                      if span["def_line"] <= entry["line"] <= span["end_line"]), "<module>")
        outside.append({**entry, "function": owner,
                        "text": linecache.getline(str(path), entry["line"]).strip()})
    in_span = []
    for entry in uncovered_sites(calls, executed, CONTRACT_SPAN):
        in_span.append({**entry, "text": linecache.getline(str(path), entry["line"]).strip(),
                        "reopened_by": sorted(name for name, lines in reached.items()
                                              if entry["line"] in lines)})
    return {
        "schema": "rea.re_factory.batch35.companion_custody.coverage/v1",
        "unit": UNIT,
        "by_digest": {"test_contract.py": INPUT_PINS["test_contract.py"]},
        "suite": {"command": prior["record"]["tests_cmd"], "ran": trace["ran"],
                  "rc": trace["rc"], "failed": trace["failed"]},
        "review_spans": [list(span) for span in REVIEW_SPANS],
        "contract_span": list(CONTRACT_SPAN),
        "items": b1_report(source, trace, reached),
        "uncovered_call_in_contract_span": in_span,
        "uncovered_call_outside_b1": outside,
        "assembly_tests": assembly_tests,
    }


def test_names(test_module):
    """The test method names a module defines, in loader order."""
    def flatten(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                yield from flatten(item)
            else:
                yield item.id().rsplit(".", 1)[-1]
    return sorted(set(flatten(unittest.defaultTestLoader.loadTestsFromModule(test_module))))


def mutations():
    """Each review function neutralised in turn: name -> {attribute: replacement}."""
    original_load_prior = load_prior
    original_build = build_unit_result
    empty_trace = {"rc": 1, "ran": 0, "failed": [], "tests": {}, "outside_tests": []}

    def truncated_prior(repo, revision="HEAD"):
        prior = original_load_prior(repo, revision)
        prior["record"] = {key: value for key, value in prior["record"].items() if key != "notes"}
        return prior

    def receipt_without_prior(repo, authored, review, **options):
        receipt = original_build(repo, authored, review, **options)
        del receipt["prior_unit_result"]
        return receipt

    def without_check(code):
        return {"REOPEN_CHECKS": tuple(check for check in REOPEN_CHECKS if check[0] != code)}

    def unfiltered_tracer(target, sink):
        def local(frame, event, arg):
            if event == "line":
                sink().add(frame.f_lineno)
            return local
        return lambda frame, event, arg: local if event == "call" else None

    return (
        ("stream_sha256_constant", {"stream_sha256": lambda path, chunk_size=65536: "0" * 64}),
        ("check_pins_without_compare", {"check_pins": lambda repo: measure_pins(repo)}),
        ("missing_input_ignored", {"measure_pins": lambda repo: {
            name: {"sha256": INPUT_PINS[name], "bytes": 0} for name in INPUT_ORDER}}),
        ("git_blob_id_constant", {"git_blob_id": lambda raw: PRIOR_BLOB}),
        ("contract_tree_unchecked", {"require_contract_unchanged": lambda repo, **options: 0}),
        ("prior_preflight_unchecked", {"_check_prior_pin": lambda receipt, prior, repo: None}),
        ("source_pack_constant", {"source_pack_bytes": lambda repo: SOURCE_BYTES}),
        ("prior_record_truncated", {"load_prior": truncated_prior}),
        ("receipt_without_prior", {"build_unit_result": receipt_without_prior}),
        ("reopen_accepts_anything",
         {"reopen_embedded": lambda path, repo, revision="HEAD": {}}),
        *[(f"reopen_without_{code}", without_check(code)) for code, _check in REOPEN_CHECKS],
        ("probes_empty", {"run_probes": lambda repo: []}),
        ("positive_accepts_any_return", {"decisions_agree": lambda observed, expected:
                                         observed["outcome"] == "RETURN"
                                         if expected["outcome"] == "RETURN" else observed == expected}),
        ("complete_input_cap_disabled", {"INPUT_CAP_BYTES": float("inf")}),
        ("receipts_from_the_reviewed_writer",
         {"write_independent_receipts": lambda directory, module, **options: module.write_receipts(directory)}),
        ("probe_lines_empty", {"probe_lines": lambda repo: {}}),
        ("code_sites_empty", {"code_sites": lambda source: {}}),
        ("uncovered_calls_hidden", {"uncovered_sites": lambda sites, executed, span=None: []}),
        ("line_tracer_unfiltered", {"line_tracer": unfiltered_tracer}),
        ("trace_ignored", {"trace_suite": lambda repo: dict(empty_trace)}),
        ("credit_literals_hidden", {"credit_literals": lambda source: []}),
        ("suite_log_always_green", {"parse_suite_log": lambda log: {"ran": None, "ok": True}}),
        ("preserved_command_not_run",
         {"run_preserved_command": lambda repo, **options: {
             "command": "", "rc": 1, "ran": 0, "ok": False, "log": ""}}),
        ("live_path_imports_hidden", {"live_path_imports": lambda source: []}),
        ("surface_files_empty", {"surface_files": lambda repo, receipt=True: []}),
    )


def review_module(test_module):
    """The module object the tests call as `rc`: the one the matrix has to patch."""
    return sys.modules[getattr(getattr(test_module, "rc", None), "__module__", __name__)]


def matrix_tests(test_module):
    """Load fresh functional tests, excluding checks of the published matrix and receipt."""
    loaded = unittest.defaultTestLoader.loadTestsFromModule(test_module)
    return unittest.TestSuite(test for group in loaded for test in group
                              if test.id().rsplit(".", 1)[-1] not in EXEMPT_FROM_CLOSURE)


def failed_tests(failures):
    return {getattr(test, "test_case", test).id().rsplit(".", 1)[-1]
            for test, _traceback in failures}


def mutation_matrix(test_module):
    """Require a green unmutated run before recording pass-to-fail transitions."""
    here = review_module(test_module)
    if here._MATRIX_DEPTH[0]:
        raise here.ReviewError("matrix_nested", "a mutation matrix is already running in this process")
    matrix = {}
    here._MATRIX_DEPTH[0] += 1
    try:
        tests = matrix_tests(test_module)
        eligible = {test.id().rsplit(".", 1)[-1] for test in tests}
        baseline = tests.run(unittest.TestResult())
        red = failed_tests(baseline.failures + baseline.errors + baseline.skipped
                           + baseline.expectedFailures)
        red.update(test.id().rsplit(".", 1)[-1] for test in baseline.unexpectedSuccesses)
        if not eligible or red or baseline.testsRun != len(eligible):
            raise here.ReviewError("baseline_failed", f"{baseline.testsRun}/{len(eligible)} ran; "
                                   f"non-passing tests: {sorted(red)}")
        baseline_passed = eligible - red
        for name, patches in here.mutations():
            saved = {attribute: getattr(here, attribute) for attribute in patches}
            try:
                for attribute, replacement in patches.items():
                    setattr(here, attribute, replacement)
                result = matrix_tests(test_module).run(unittest.TestResult())
            finally:
                for attribute, original in saved.items():
                    setattr(here, attribute, original)
            matrix[name] = sorted(baseline_passed & failed_tests(result.failures + result.errors))
    finally:
        here._MATRIX_DEPTH[0] -= 1
    return matrix


def mutation_closure(test_module):
    """The matrix and its closure: every mutation fails a test and every test fails a mutation."""
    key = getattr(test_module, "__file__", None)
    if key not in _CLOSURE_CACHE:
        matrix = mutation_matrix(test_module)
        names = test_names(test_module)
        killed = {name for failed in matrix.values() for name in failed}
        liable = sorted(set(names) - set(EXEMPT_FROM_CLOSURE))
        _CLOSURE_CACHE[key] = {
            "schema": "rea.re_factory.batch35.companion_custody.mutation/v1",
            "unit": UNIT,
            "matrix": matrix,
            "closure": {
                "exempt": list(EXEMPT_FROM_CLOSURE),
                "mutations": len(matrix),
                "tests": len(names),
                "baseline": {"eligible": len(liable), "passed": len(liable)},
                "every_mutation_fails_a_test": all(matrix.values()),
                "every_test_fails_a_mutation": set(liable) <= killed,
                "dead_mutations": sorted(name for name, failed in matrix.items() if not failed),
                "unkilled_tests": sorted(set(liable) - killed),
            },
        }
    return _CLOSURE_CACHE[key]


def surface_files(repo, *, receipt=True):
    """List Git's tracked paths. Ignored logs and other scratch files cannot enter a receipt."""
    names = git(repo, "ls-files", "-z", "--", str(SURFACE)).decode("utf-8").split("\0")
    receipt_path = str(SURFACE / RECEIPT_NAME)
    return [name for name in names if name and (receipt or name != receipt_path)]


def write_receipt(repo):
    """Embed the complete B34 record into the authored receipt, mechanically, and rewrite it."""
    inputs = pinned_inputs(repo)
    oid, _measured, prior = inputs
    pins = collect_pins(repo, inputs)
    files = surface_files(repo)
    expected = {str(SURFACE / name) for name in RESULT_FILES}
    if set(files) != expected:
        raise ReviewError("evidence_inventory", ", ".join(sorted(expected ^ set(files))))
    path = repo / SURFACE / RECEIPT_NAME
    authored = json.loads(path.read_bytes())
    coverage = collect_coverage(repo, inputs=inputs)
    preserved = run_preserved_command(repo, inputs=inputs)
    if preserved["rc"] != 0 or not preserved["ok"]:
        raise ReviewError("preserved_suite_failed", str(preserved["rc"]))
    reopened = collect_reopen(repo)
    if not reopened["all_agree"]:
        raise ReviewError("reopen_disagreed")
    closure = mutation_closure(importlib.import_module("test_custody_review"))["closure"]
    if not closure["every_mutation_fails_a_test"] or not closure["every_test_fails_a_mutation"]:
        raise ReviewError("mutation_survives", str(closure))
    review = {
        "schema": "rea.re_factory.batch35.companion_custody.review/v1",
        "by_digest": dict(INPUT_PINS),
        "oid": oid,
        "source_bytes": pins["source_pack_bytes"],
        "complete_input_bytes": pins["complete_input_bytes"],
        "complete_input_sha256": pins["complete_input_sha256"],
        "items": coverage["items"],
        "uncovered_call_in_contract_span": coverage["uncovered_call_in_contract_span"],
        "uncovered_call_outside_b1": coverage["uncovered_call_outside_b1"],
        "reopened_cases": [{key: case[key] for key in ("case", "expected", "observed", "agrees")}
                           for case in reopened["cases"]],
        "mutation": closure,
        "preserved_command": {key: preserved[key] for key in ("command", "rc", "ran", "ok")},
        "evidence_sha256": {name: stream_sha256(repo / SURFACE / "evidence" / name)
                            for name in EVIDENCE},
        "authored_files_sha256": {name: stream_sha256(repo / name)
                                  for name in files if name != str(SURFACE / RECEIPT_NAME)},
    }
    receipt = build_unit_result(repo, {**authored, "files": files}, review, prior=prior)
    path.write_bytes(serialize_record(receipt))
    return reopen_embedded(path, repo, oid)


def collect(repo):
    """Measure everything and write the evidence files under the surface."""
    inputs = pinned_inputs(repo)
    pins = collect_pins(repo, inputs)
    evidence = repo / SURFACE / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    documents = (
        ("pins.json", pins),
        ("reopen.json", collect_reopen(repo)),
        ("coverage.json", collect_coverage(repo, inputs=inputs)),
        ("trace.json", {"schema": "rea.re_factory.batch35.companion_custody.trace/v1",
                        "unit": UNIT, **trace_suite(repo)}),
        ("mutation.json", mutation_closure(importlib.import_module("test_custody_review"))),
    )
    written = {}
    for name, document in documents:
        (evidence / name).write_bytes(serialize_record(document))
        written[name] = stream_sha256(evidence / name)
    preserved = run_preserved_command(repo, inputs=inputs)
    (evidence / TRANSCRIPT).write_bytes(preserved["log"].encode("utf-8"))
    (evidence / RUN_STATUS).write_text(f"{preserved['rc']}\n", encoding="ascii")
    return written


def replay_tests(repo):
    """Run the review tests with today's B35 files and the frozen, verified B34 checkout."""
    require_contract_unchanged(repo, head=REVIEW_REVISION)
    review_surface = repo / SURFACE
    with tempfile.TemporaryDirectory(prefix=".b35-tests-", dir=review_surface) as directory:
        scratch = Path(directory)
        checkout = scratch / "repo"
        git(repo, "-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--shared",
            "--no-checkout", "--", str(repo), str(checkout))
        git(checkout, "-c", "core.hooksPath=/dev/null", "checkout", "--quiet", "--detach",
            REVIEW_REVISION)
        pinned_inputs(checkout)
        expected = {str(SURFACE / name) for name in RESULT_FILES}
        for name in set(surface_files(checkout)) - expected:
            (checkout / name).unlink()
        for name in sorted(expected):
            shutil.copyfile(repo / name, checkout / name)
        git(checkout, "add", "-A", "--", str(SURFACE))
        git(checkout, "diff", "--quiet")
        if git(checkout, "ls-files", "--others", "--exclude-standard"):
            raise ReviewError("replay_checkout_untracked")
        temp = scratch / "tmp"
        temp.mkdir()
        return subprocess.run(
            [sys.executable, "-B", str(SURFACE / "test_custody_review.py"), "-v"],
            cwd=checkout, env={**os.environ, "TMPDIR": str(temp)}, check=False).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("verb", choices=("collect", "receipt", "verify", "input", "replay-tests",
                                         "__trace__"))
    parser.add_argument("--repo", required=True)
    options = parser.parse_args(argv)
    repo = repo_root(options.repo)
    if options.verb == "__trace__":
        _trace_main(repo)
        return 0
    if options.verb == "replay-tests":
        return replay_tests(repo)
    if options.verb == "input":
        _oid, _measured, prior = pinned_inputs(repo)
        bundle, _components = compile_review_input(repo, prior)
        sys.stdout.buffer.write(bundle)
        return 0
    if options.verb == "collect":
        report = collect(repo)
    elif options.verb == "receipt":
        report = write_receipt(repo)
    else:
        report = reopen_embedded(repo / SURFACE / RECEIPT_NAME, repo)
    json.dump(report, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    # Run as the imported module, the same object the tests call: a mutation applied to a
    # second copy of this file would leave the tests unpatched.
    import review_custody

    sys.exit(review_custody.main())
