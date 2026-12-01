"""Recheck VP-MAIN-1's original X-LOCK exit from the frozen sources."""

import argparse
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


SCRIPT_DIR = Path(__file__).absolute().parent
CAMPAIGN = None
HERE = None
WORKTREE = None
REPO = None
BASE = "5944deea3300ab535dc91f5db5bc914ff21e25b2"
BRANCH = "vp-main-1/lock"
CONTRACT = "waves/LOCK/LOCK.md"
MANIFEST = "ctx/olas_vpmain1_r2.json"
NATIVE = "production-r2/.rumbo/campaign.json"
LEDGER = "production-r2/.rumbo/ledger.jsonl"
LEDGER_PREFIX_BYTES = 237633
SUPPORT = "production-r2/support/"
PACKET = SUPPORT + "LOCK-EXACT-LOCAL-PROOF/"
PROOF = PACKET + "LOCK-Proof-Candidate.json"
METADATA = PACKET + "Review-Metadata.json"
STATIC_REVIEW = "ctx/r1123/LOCK-REV-0629.md"
OUTPUTS = ("X-LOCK-Rejection-Evidence.json", "X-LOCK-Review-Room.json", "x_lock.py")
MIRRORED_OUTPUTS = (OUTPUTS[0], OUTPUTS[2])
CHANGELOG_FRAGMENT = "changes/unreleased/lock-admission.md"
REVIEW_ROOM_SHA256 = "566fb9ad9a8c80c29faf5d869b04aff4f62559bb077a5d0fac9919fc05b43553"
HISTORICAL_REVIEW_SHA256 = {
    "55ad5907d2bc28dd584150594c1b2188ff7667005d32411e5a8d5840500682e6",
    "45c9550aeb5cc7922602d88133a44eaf6b7d6139d27270e748a2fc6665e2a415",
}
CPU_TARGET = {16, 17, 18, 19}
REWIND = {"vp_checkpoint", "vp_list_checkpoints", "vp_diff_checkpoints", "vp_rewind"}
VP = "components/vp-direct/"
TORO = VP + "contracts/vp-toro-1/v1/"
GIT = "/usr/bin/git"
PINS = {
    CONTRACT: "535d39c35151ee1b1a207a2dd19d2d7b8156c3e6e905deb8c78a9740c48f73cd",
    MANIFEST: "a84826da386fccac1e3d23da85e758f340f35009a2da0a451087a335ce74f434",
    PROOF: "acac8e6a1c47cca45399170e1aba6789fca92934d8cb86acb20e7873073b4060",
    METADATA: "d911ca2857b00e4e3304e1ce6af6a44237ac879e670581ae7a14d1e678c6dd8b",
    STATIC_REVIEW: "62c3ca4331e40d54cca490f164b40de5edf2e98b5a4dd64b1fce992eaca9b178",
    "ctx/tasks/ctx_E-LOCK.md": "10160f1a54d3277342df82521524d2b785ab65e2288d0eb248b4b8ee5a39f510",
    "ctx/ASTRA_PLAN_1123.md": "a3cbc5820b5d926ce062e531dbb9779003a24dd95be1154bfa7c750c00f170a0",
    "waves/A0/A0_r3.md": "cfe8d9040ed045f96a0389230e522f5826e12d36c432a728eb452fa7c194e8f6",
    "approvals/D-REVIEWS-ROUTINE-1123.md": "623b2ce16538bbe83a33fd214be89681a3e52eef19b6ae0eb6cab6f5e11ee13c",
    "approvals/D-PR1-PROCESS-ISOLATION.md": "b5649a43d45dc1e41c3165725853a0efc57d009c973ff1d7d3c1d42696e85a9d",
    "approvals/D-PR1-ADAPT-GB10.md": "570cb7f1548de60766dfb79e3873f67369863eea80681fa00eace0090b7713d9",
    "approvals/D-TORO-UNDER-LOAD.md": "6d2e16c9c9507767731fa857a671b6bffdc889f48b1a8151e3570d2e2c4754f0",
    "approvals/D-AI-OUTSIDE-CAPSULES-r5.json": "1171626ec32b58adf5249425399081ce809e1947034cf73efc80e5cb3fa54aae",
    "approvals/D-AI-OUTSIDE-CAPSULES-r5.json.note": "99015add4d119afc2609b3e9865b44bfd48c3f9bc5b15ce7afc7cfefc963032d",
    "approvals/review-family.txt": "6eec458e8eace58fd42bd8f9de1f64ff51f3640f82aa81f91d7aae884a0c1958",
    "quotes/D-TORO-STANDBY-NO-CONNECTION.txt": "7866273d7abd0c53168b7dbcb16795b6aefbfcefda9243e70b0ba18a4dc599f3",
}


class Refused(ValueError):
    def __init__(self, reason, detail=None):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def require(condition, reason, detail=None):
    if not condition:
        raise Refused(reason, detail)


def digest(data):
    return sha256(data).hexdigest()


def configure_campaign(root):
    global CAMPAIGN, HERE, WORKTREE, REPO
    CAMPAIGN = root.absolute()
    HERE = CAMPAIGN / "waves/LOCK"
    WORKTREE = CAMPAIGN.parent / "vp-main-1-wt/LOCK"
    REPO = CAMPAIGN.parent / "vp-direct-comms"


def json_object(raw, label):
    value = json.loads(raw)
    require(isinstance(value, dict), "INPUT_AUSENTE_OR_INVALID", label)
    return value


def full_sha(value, digits=64):
    return isinstance(value, str) and re.fullmatch(f"[a-f0-9]{{{digits}}}", value) is not None


def verify_pin(data, expected, label):
    require(full_sha(expected), "PARTIAL_PIN", label)
    actual = digest(data)
    require(actual == expected, "PIN_MISMATCH", {"input": label, "expected": expected, "actual": actual})
    return data


def read_source(path):
    require(path.is_absolute() and path == path.resolve(strict=True) and path.is_file(),
            "NONCANONICAL_SOURCE", str(path))
    return path.read_bytes()


def git(*args):
    return subprocess.check_output(
        [GIT, "--no-optional-locks", "--no-replace-objects", "-C", str(WORKTREE), *args],
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"},
    )


@lru_cache(maxsize=None)
def blob(name):
    return git("cat-file", "blob", f"{BASE}:{name}")


def owned_file(path):
    require(path.is_absolute() and path.is_relative_to(HERE) and ".git" not in path.parts
            and path == path.resolve(), "NONCANONICAL_OUTPUT", str(path))
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid(),
            "UNOWNED_OUTPUT", str(path))
    return path.read_bytes()


def worktree_identity():
    require(WORKTREE.resolve(strict=True) == WORKTREE
            and git("rev-parse", "--show-toplevel").decode().strip() == str(WORKTREE)
            and git("symbolic-ref", "--short", "HEAD").decode().strip() == BRANCH, "WRONG_LOCK_WORKTREE")
    require(git("-c", "core.fsmonitor=false", "status", "--porcelain=v1", "-z",
                "--untracked-files=all", "--ignore-submodules=none") == b"", "NONEMPTY_PRODUCT_DELTA")
    head = git("rev-parse", "HEAD").decode().strip()
    if head != BASE:
        paths = [CHANGELOG_FRAGMENT, *(f"tools/lock/{name}" for name in MIRRORED_OUTPUTS)]
        expected = b"".join(f"A\0{path}\0".encode() for path in paths)
        require(git("rev-list", "--parents", "-n", "1", head).decode().split() == [head, BASE]
                and git("diff", "--name-status", "--no-renames", "-z", BASE, head) == expected,
                "UNEXPECTED_LOCK_VERIFICATION_COMMIT")
        for name in MIRRORED_OUTPUTS:
            path = f"tools/lock/{name}"
            require(git("ls-tree", head, "--", path).startswith(b"100644 blob ")
                    and git("cat-file", "blob", f"{head}:{path}") == owned_file(HERE / name),
                    "LOCK_VERIFICATION_MIRROR_DRIFT", path)
    oid = git("rev-parse", f"{BASE}^{{tree}}").decode().strip()
    return {"commit": BASE, "worktree_head": head, "tree_oid": oid,
            "tree_sha256": digest(git("cat-file", "tree", oid))}


def source_proof(raw):
    obj = json.loads(raw)
    require(obj.get("schema") == "vp.lock.local-proof-candidate.v1"
            and obj.get("proof_status") == "READY_FOR_SCOPED_REVIEW"
            and obj.get("original_wave") == "LOCK" and obj.get("original_exit") == "X-LOCK"
            and obj.get("product_repository_write_surface") == [], "SOURCE_PROOF_REQUIRED")
    verify_pin(raw, PINS[PROOF], PROOF)
    return obj


def verify_inventory(lines, proof_rows, metadata_rows):
    ledger = {}
    for line_no, line in enumerate(lines, 1):
        match = re.fullmatch(r"\| (.+) \| .+ \| \x60([^\x60]+)\x60 \((disk file|Git blob)\) \|", line)
        if match:
            path, expected, kind = match.groups()
            if kind == "Git blob":
                path = path.split("\x60", 2)[1]
            else:
                path = path.strip("\x60")
            ledger[line_no] = (path, kind, expected)
    counts = Counter(kind for _, kind, _ in ledger.values())
    proof_index = {row["coordinate"]: (row["path"], row["kind"], row["expected"]) for row in proof_rows}
    metadata_index = {row["inventory_line"]: (row["identity_kind"], row["expected"]) for row in metadata_rows}
    require(counts == {"disk file": 60, "Git blob": 63}
            and len(proof_rows) == len(metadata_rows) == len(ledger)
            and len({path for path, _, _ in ledger.values()}) == len(ledger)
            and proof_index == ledger
            and metadata_index == {line: (kind, pin) for line, (_, kind, pin) in ledger.items()},
            "INCOMPLETE_OR_STALE_INVENTORY")
    for path, kind, expected in ledger.values():
        data = blob(str(Path(path).relative_to(REPO))) if kind == "Git blob" else read_source(Path(path))
        verify_pin(data, expected, path)
    return dict(counts), {path for path, _, _ in ledger.values()}


def verify_layout(rows, ceilings):
    waves = {row["id"]: row for row in rows}
    require(len(waves) == len(rows) == 37 and waves.keys() == ceilings.keys(), "WAVE_SET_DRIFT")
    ancestors = {}
    roots = {}
    for wid, row in waves.items():
        pending = list(row["depende_de"])
        predecessors = set()
        while pending:
            dep = pending.pop()
            require(dep in waves and dep != wid, "INVALID_DEPENDENCY", [wid, dep])
            if dep not in predecessors:
                predecessors.add(dep)
                pending.extend(waves[dep]["depende_de"])
        ancestors[wid] = predecessors
        work = Path(row["worktree"])
        owner = Path(ceilings[wid]["evidence_ceiling"].removesuffix("/**"))
        if wid == "LOCK":
            owner = owner.parent  # Batch B grants the wave directory for these exact artifacts.
        roots[wid] = (work, owner)
    pairs = [(a, b) for a, b in combinations(sorted(waves), 2)
             if a not in ancestors[b] and b not in ancestors[a]]
    require(len(pairs) == 94, "CONCURRENT_PAIR_SET_DRIFT")
    resolved = {wid: tuple(p.resolve() for p in paths) for wid, paths in roots.items()}
    for a, b in pairs:
        for p in resolved[a]:
            for q in resolved[b]:
                require(not (p.is_relative_to(q) or q.is_relative_to(p)), "OVERLAPPING_ROOTS",
                        {"waves": [a, b], "paths": [str(p), str(q)]})
    for wid, paths in roots.items():
        require(paths == resolved[wid] and paths[0] == WORKTREE.parent / wid
                and paths[1] == HERE.parent / wid, "NONCANONICAL_WAVE_ROOT", wid)
    return pairs


def verify_preregistration(lines, arms):
    expected_arms = ["\x60OBS-ID\x60 / private X", "\x60OBS-ID\x60 / listener",
                     "\x60OBS-ID\x60 / CDP", "\x60OBS-PNG\x60", "\x60OBS-EPOCH\x60"]
    require([row["arm"] for row in arms] == expected_arms, "PREREGISTRATION_DRIFT")
    for row in arms:
        name, comparison, negative = (cell.strip() for cell in lines[row["line"] - 1].split("|")[1:-1])
        require(name == row["arm"] and comparison and negative and comparison != negative
                and digest(comparison.encode()) == row["comparison_sha256"]
                and digest(negative.encode()) == row["negative_control_sha256"],
                "PREREGISTRATION_DRIFT", name)


def vendor_identities():
    vendor = json.loads(blob(VP + "vendor/PINS_VENDOR.json"))["sources"]
    h23 = json.loads(blob(VP + "vendor/H23_RECEIPT.json"))
    commits = {row["name"]: row["commit"] for row in vendor}
    require(vendor == h23["h3"]["sources"] and len(vendor) == len(commits) == 3
            and commits.keys() == {"tasklight", "rewind", "broker"}, "VENDOR_IDENTITY_DRIFT")
    commits["memoryweb"] = h23["h2"]["commit"]
    require(all(full_sha(commit, 40) for commit in commits.values()), "PARTIAL_VENDOR_IDENTITY")
    return commits


def verify_rewind(schema, cli, mcp, native_rewind):
    legacy = {item["if"]["properties"]["op"]["const"]: item["then"]["properties"]["args"]
              for item in schema["allOf"]
              if item["if"]["properties"]["op"].get("const") in REWIND}
    empty = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    require(legacy == dict.fromkeys(REWIND, empty), "REWIND_LEGACY_ARGS_DRIFT")
    cli_ops = [verb["json_op"] for verb in cli["verbs"]]
    mcp_ops = [tool["name"] for tool in mcp["tools"]]
    registry = cli["registry_sha256"]
    require(full_sha(registry) and registry == mcp["registry_sha256"]
            and cli_ops == mcp_ops and len(set(cli_ops)) == len(cli_ops) == 14
            and not REWIND.intersection(cli_ops), "REWIND_MANIFEST_DRIFT")
    cases = native_rewind["rewind_negatives"]
    require(native_rewind["historical_revision"] == BASE and native_rewind["unexpected_rewind_handler_count"] == 0
            and native_rewind["ordinary_command_control"] == {
                "operation": "vp_window_summon", "mcp": "PASS", "cli": "PASS", "json_mailbox": "PASS"}
            and len(cases) == len(REWIND) and {row["operation"] for row in cases} == REWIND
            and all(row["legacy_wire"] == "PASS" and row["legacy_json_dispatch_error"] == -32601
                    and row["typed_json_dispatch_error"] == row["unknown_version_error"]
                    == row["missing_args_error"] == row["mcp_call_error"] == -32602
                    and row["cli_exit"] == 2 for row in cases), "REWIND_NATIVE_RECEIPT_DRIFT")
    for name in ("expose/cli/registration_manifest.json", "expose/mcp/registration_manifest.json",
                 "schemas/vp.control.req_v1.schema.json"):
        verify_pin(blob(VP + name), native_rewind["exact_file_pins"][name], name)
    return {"registry_sha256": registry, "legacy_empty_only": sorted(REWIND),
            "advertised_operations": cli_ops, "native_receipt": "PINNED_BASELINE"}


def verify_ssh(lines):
    section = "\n".join(lines[44:52])
    clauses = {
        "forced_command": ("pinned host key", "enrolled unprivileged forced-command principal",
                           "Disable shell, PTY, TCP/agent/X11 forwarding and file subsystems"),
        "stdio_framing": ("share authenticated forced-command stdin/stdout", "bounded length",
                         "monotonic ordering per stream", "Validate lengths before allocation"),
        "partial_write_and_ack": ("retain the unsent suffix on short writes",
                                  "preserve reserved control capacity",
                                  "only upon peer validation and delivery acknowledgement"),
        "custody_and_revocation": ("Keep \x60memfd\x60, descriptors, writable mappings and \x60ram_ref\x60 local",
                                   "Purge queued bytes on login, \x60END\x60, revoke or stale authority",
                                   "discard its incomplete or stale frame", "raw frame TCP"),
        "policy_and_effect": ("require pinned policy approval and are AUSENTE",
                              "independent effect readback", "false delivery on a partial write"),
    }
    for gate, phrases in clauses.items():
        require(all(phrase in section for phrase in phrases), "SSH_STDIO_CONTRACT_DRIFT", gate)
    return sorted(clauses)


def parse_cpu_mask(value):
    cpus = set()
    for field in value.split(",") if value else ():
        require(re.fullmatch(r"\d+(?:-\d+)?", field), "INVALID_CPU_MASK", value)
        bounds = [int(item) for item in field.split("-")]
        require(bounds[0] <= bounds[-1], "INVALID_CPU_MASK", value)
        cpus.update(range(bounds[0], bounds[-1] + 1))
    return cpus


def cpu_witness():
    entry, = [line.removeprefix("0::") for line in Path("/proc/self/cgroup").read_text().splitlines()
              if line.startswith("0::")]
    cgroup = Path("/sys/fs/cgroup") / entry.lstrip("/")
    for path in (cgroup, *cgroup.parents):
        if (path / "cpuset.cpus.effective").exists():
            break
    require(path.is_relative_to("/sys/fs/cgroup"), "CPUSET_EVIDENCE_AUSENTE")
    names = ("cpuset.cpus.effective", "cpuset.cpus.partition", "cpuset.cpus.exclusive.effective")
    values = {name: (path / name).read_text().strip() if (path / name).is_file() else None for name in names}
    return {
        "online": Path("/sys/devices/system/cpu/online").read_text().strip(),
        "affinity": sorted(os.sched_getaffinity(0)),
        "cpuset_path": str(path), "effective": values[names[0]],
        "partition": values[names[1]], "exclusive": values[names[2]],
    }


def verify_cpu(witness):
    require(witness["effective"] is not None, "CPUSET_EVIDENCE_AUSENTE")
    require(CPU_TARGET <= (parse_cpu_mask(witness["online"]) & set(witness["affinity"])
                           & parse_cpu_mask(witness["effective"])), "MEASUREMENT_CPUS_UNAVAILABLE")
    if witness["partition"] not in {"root", "isolated"} or (
        witness["exclusive"] is None or parse_cpu_mask(witness["exclusive"]) != CPU_TARGET
    ):
        return "HOLD_NO_MATCHING_EXCLUSIVE_LEASE"
    return "HOLD_NO_VERIFIED_LEASE_RECEIPT"


def require_timing(witness):
    raise Refused(verify_cpu(witness))


def inspect_sources():
    identity = worktree_identity()
    proof = source_proof(read_source(CAMPAIGN / PROOF))
    pinned = {name: verify_pin(read_source(CAMPAIGN / name), sha, name) for name, sha in PINS.items()}
    room = review_room()
    for row in room["retained_reviews"]:
        if row["sha256"] in HISTORICAL_REVIEW_SHA256:
            verify_pin(read_source(CAMPAIGN / row["path"]), row["sha256"], row["path"])
    vision = Path(room["vision_pool_contract"])
    verify_pin(read_source(vision), "d686a86eecff8715b4e4922436faa27319db555e85661dab3ad9ed7bc74253d1", vision.name)
    sources = {}
    for row in proof["sources"]:
        path = Path(row["path"])
        data = read_source(path)
        # The proof sealed the historical ledger. Subsequent native rows append to it.
        if path == CAMPAIGN / LEDGER:
            data = data[:LEDGER_PREFIX_BYTES]
        sources[str(path)] = verify_pin(data, row["sha256"], str(path))
    witnesses = proof["review"]["historical_witnesses"]
    for row in witnesses:
        verify_pin(read_source(Path(row["path"])), row["sha256"], row["path"])
    lines = pinned[CONTRACT].decode().splitlines()
    metadata = json.loads(pinned[METADATA])
    wave_rows = json.loads(pinned[MANIFEST])["olas"]
    lock, = [wave for wave in wave_rows if wave["id"] == "LOCK"]
    native_waves = json.loads(read_source(CAMPAIGN / NATIVE))["waves"]
    original, = [wave for wave in native_waves if wave["id"] == "LOCK"]
    a0, = [wave for wave in native_waves if wave["id"] == "A0"]
    require(original["exit"] == [{"id": "X-LOCK", "text": lock["puerta_aceptacion"]}]
            and original["type"] == "boot" and original["operator_gated"] is True
            and original["deps"] == lock["depende_de"] == [] and a0["deps"] == ["LOCK"]
            and lock["superficie"] == [] and lock["rama"] == BRANCH and full_sha(BASE, 40)
            and BASE.startswith(lock["base_ref"]) and lock["base_ref"] == "5944deea"
            and lock["puerta_aceptacion"] == proof["original_acceptance"] == metadata["criteria"]
            and metadata["local_proof_sha256"] == PINS[PROOF], "ORIGINAL_EXIT_DRIFT")
    proof_rows = proof["source_pins"]["rows"]
    metadata_rows = metadata["static_pin_rows"]
    counts, paths = verify_inventory(lines, proof_rows, metadata_rows)
    require(set(lock["entradas"]) <= paths, "DECLARED_INPUT_UNPINNED")
    projection = CAMPAIGN / (SUPPORT + "LOCK-STATIC-DISPATCH-CONTROL-REPLAY/LOCK-Dispatch-Overlay-Static-Proof.json")
    ceilings = json.loads(sources[str(projection)])["wave_path_ceilings"]
    pairs = verify_layout(wave_rows, ceilings)
    require(ceilings["LOCK"]["repository_write_ceiling"] == []
            and ceilings["SSH"]["repository_write_ceiling"] == ["components/vp-direct/remote/ssh/**"],
            "RESERVED_WRITE_SCOPE_DRIFT")
    arms = proof["original_static_cases"]["observation_preregistration"]
    require(arms == metadata["original_observation_preregistration"], "PREREGISTRATION_DRIFT")
    verify_preregistration(lines, arms)
    toro_members = json.loads(blob(TORO + "manifest.json"))["sha256"]
    require(len(toro_members) == 18 and len([key for key in toro_members if key.startswith("arms/")]) == 8,
            "TORO_MANIFEST_DRIFT")
    for path, expected in toro_members.items():
        verify_pin(blob(TORO + path), expected, path)
    native_rewind = json.loads(sources[proof["original_static_cases"]["native_rewind_file"]])
    schema, cli, mcp = (
        json.loads(blob(VP + name)) for name in ("schemas/vp.control.req_v1.schema.json",
            "expose/cli/registration_manifest.json", "expose/mcp/registration_manifest.json")
    )
    rewind = verify_rewind(schema, cli, mcp, native_rewind)
    ssh = verify_ssh(lines)
    witness = cpu_witness()
    timing = verify_cpu(witness)
    ctx = (lines, proof_rows, metadata_rows, wave_rows, ceilings, pairs, arms, schema, cli, mcp, native_rewind)
    report = {
        "wave": "LOCK", "exit": "X-LOCK", "verdict": "PASS_STATIC",
        "original_acceptance": lock["puerta_aceptacion"], "source": identity,
        "proof_sha256": PINS[PROOF], "contract_sha256": PINS[CONTRACT], "inventory": counts,
        "proof_source_count": len(sources), "root_pairs_checked": len(pairs), "overlapping_pairs": 0,
        "product_writes": [], "vendor_commits": vendor_identities(),
        "observation_preregistration": arms, "rewind": rewind,
        "ssh_stdio_contract_clauses": ssh, "ssh_live": "HOLD_UNQUALIFIED",
        "toro": "STANDBY_NO_CONNECTION_ATTEMPTED",
        "cpu_eligibility": "PASS", "cpu_measurement_target": sorted(CPU_TARGET),
        "cpu_witness": witness, "timing": timing, "timing_lease": "AUSENTE",
        "live_operation_grants": {name: (
            "PRESENT_UNVERIFIED" if os.path.lexists(CAMPAIGN / "approvals" / f"{name}.txt") else "AUSENTE"
        ) for name in ("SSH", "RESTORE", "LOGIN", "NIGHT")},
        "static_parent_review": {"path": str(CAMPAIGN / STATIC_REVIEW), "sha256": PINS[STATIC_REVIEW]},
        "historical_receipts": [{key: row[key] for key in ("path", "sha256", "lane", "verdict")} for row in witnesses],
    }
    return ctx, report


def review_room():
    name = OUTPUTS[1]
    return json_object(verify_pin(owned_file(HERE / name), REVIEW_ROOM_SHA256, name), name)


def controls(ctx):
    lines, proof_rows, metadata_rows, waves, ceilings, pairs, arms, schema, cli, mcp, native = ctx
    alias = deepcopy(waves)
    a, b = pairs[0]
    roots = {wave["id"]: wave for wave in alias}
    roots[b]["worktree"] = "/proc/self/root" + roots[a]["worktree"]
    protocol = blob(TORO + "protocol.json")
    pin = next(row["expected"] for row in proof_rows if row["path"] == str(REPO / (TORO + "protocol.json")))
    stale_rows = deepcopy(proof_rows)
    stale_rows[0]["expected"] = "0" * 64
    mutant_arms = lines.copy()
    mutant_arms[arms[0]["line"] - 1] = mutant_arms[arms[0]["line"] - 1].replace("xprop", "stale")
    mutant_schema = deepcopy(schema)
    for row in mutant_schema["allOf"]:
        if row["if"]["properties"]["op"].get("const") == "vp_rewind":
            row["then"]["properties"]["args"]["additionalProperties"] = True
    mutant_mcp = deepcopy(mcp)
    mutant_mcp["tools"].append({"name": "vp_rewind"})
    mutant_ssh = [line.replace("only upon peer validation and delivery acknowledgement",
                               "after queue acceptance") for line in lines]
    shared = {"online": "0-19", "affinity": list(range(20)), "effective": "0-19",
              "partition": "member", "exclusive": ""}
    synthetic = b'{"schema":"vp.lock.rehearsal-proof.v1","scope":"synthetic","rc":0}'
    binding = {"parent": BASE, "candidate": BASE, "contract_sha256": PINS[CONTRACT]}
    family = "fixture-review"
    review = {"wave": "LOCK", "exit": "X-LOCK", "binding": binding, "lineage": family,
              "scope": "original X-LOCK source-level wrapper", "reviewer": "fixture", "verdict": "PASS"}
    cases = [
        ("byte-mutated-protocol", "PIN_MISMATCH", verify_pin, (protocol + b"\n", pin, TORO + "protocol.json")),
        ("partial-digest", "PARTIAL_PIN", verify_pin, (protocol, pin[:7], TORO + "protocol.json")),
        ("missing-pin-row", "INCOMPLETE_OR_STALE_INVENTORY", verify_inventory, (lines, proof_rows[:-1], metadata_rows)),
        ("stale-pin-row", "INCOMPLETE_OR_STALE_INVENTORY", verify_inventory, (lines, stale_rows, metadata_rows)),
        ("aliased-concurrent-worktree", "OVERLAPPING_ROOTS", verify_layout, (alias, ceilings)),
        ("synthetic-command-only-proof", "SOURCE_PROOF_REQUIRED", source_proof, (synthetic,)),
        ("cpu-unavailable", "MEASUREMENT_CPUS_UNAVAILABLE", require_timing,
         ({**shared, "affinity": list(range(19))},)),
        ("shared-partition-as-lease", "HOLD_NO_MATCHING_EXCLUSIVE_LEASE", require_timing, (shared,)),
        ("exclusive-mask-without-lease", "HOLD_NO_VERIFIED_LEASE_RECEIPT", require_timing,
         ({**shared, "effective": "16-19", "partition": "isolated", "exclusive": "16-19"},)),
        ("changed-observation-comparator", "PREREGISTRATION_DRIFT", verify_preregistration, (mutant_arms, arms)),
        ("typed-rewind-in-legacy-version", "REWIND_LEGACY_ARGS_DRIFT", verify_rewind,
         (mutant_schema, cli, mcp, native)),
        ("rewind-advertised-by-mcp", "REWIND_MANIFEST_DRIFT", verify_rewind, (schema, cli, mutant_mcp, native)),
        ("ssh-queue-acceptance-as-delivery", "SSH_STDIO_CONTRACT_DRIFT", verify_ssh, (mutant_ssh,)),
        ("stale-review", "REVIEW_WRONG_CANDIDATE", check_review,
         (binding, {**review, "binding": {**binding, "candidate": "0" * 40}}, family)),
        ("writer-lineage-as-reviewer", "REVIEW_NOT_SUBSTANTIVE_PASS", check_review,
         (binding, {**review, "lineage": "fixture-writer"}, family)),
        ("pass-with-fixes", "REVIEW_NOT_SUBSTANTIVE_PASS", check_review,
         (binding, {**review, "verdict": "PASS-WITH-FIXES"}, family)),
        ("unrecorded-native-release", "NAMED_NATIVE_RELEASE_AUSENTE", release_sequence, (b"", "0" * 64)),
        ("non-object-admission", "INPUT_AUSENTE_OR_INVALID", json_object, (b"[]", "admission")),
        ("non-object-review", "INPUT_AUSENTE_OR_INVALID", json_object, (b"null", "review")),
    ]
    results = []
    for name, expected, check, args in cases:
        try:
            check(*args)
        except Refused as error:
            require(error.reason == expected, "WRONG_REJECTION", [name, expected, error.reason])
            detail = error.detail
            if error.reason == "OVERLAPPING_ROOTS":
                detail = {**detail, "paths": [str(Path(path).relative_to(CAMPAIGN.parent))
                                              for path in detail["paths"]]}
            results.append({"case": name, "expected": expected, "observed": error.reason, "detail": detail})
        else:
            raise Refused("MUTANT_ACCEPTED", name)
    return results


def rejection_record(ctx):
    return {
        "wave": "LOCK", "exit": "X-LOCK", "scope": "offline source-backed rejection controls",
        "provenance": "MEASURED", "replay": "x_lock.py controls",
        "parent_and_candidate": BASE, "contract_sha256": PINS[CONTRACT],
        "proof_sha256": PINS[PROOF], "wrapper_sha256": digest(owned_file(HERE / "x_lock.py")),
        "results": controls(ctx),
        "nominal_admission": nominal_admission_control(),
    }


def make_candidate(report):
    files = [{"path": name, "sha256": digest(owned_file(HERE / name))} for name in OUTPUTS]
    return {
        "parent": BASE, "candidate": BASE, "tree_sha256": report["source"]["tree_sha256"],
        "contract_sha256": PINS[CONTRACT], "proof_sha256": PINS[PROOF],
        "writer_lineage": review_room()["writer"]["lineage"],
        "touched_files": files, "product_delta": [],
    }


def check_review(binding, review, family):
    require(review.get("wave") == "LOCK" and review.get("exit") == "X-LOCK"
            and review.get("binding") == binding, "REVIEW_WRONG_CANDIDATE", family)
    reviewer = review.get("reviewer")
    require(review.get("verdict") == "PASS" and review.get("lineage") == family
            and isinstance(reviewer, str) and bool(reviewer.strip())
            and review.get("scope") == "original X-LOCK source-level wrapper",
            "REVIEW_NOT_SUBSTANTIVE_PASS", family)


def release_sequence(ledger, release_sha256):
    require(full_sha(release_sha256), "NAMED_NATIVE_RELEASE_AUSENTE")
    matching = [json.loads(line) for line in ledger.splitlines() if digest(line) == release_sha256]
    require(len(matching) == 1, "NAMED_NATIVE_RELEASE_AUSENTE")
    row = matching[0]
    require(isinstance(row, dict) and row.get("schema") == "rumbo.row.v1" and row.get("kind") == "decision"
            and row.get("action") == "operator_go" and row.get("wave") == "LOCK"
            and row.get("decision") == "launch" and type(row.get("seq")) is int and row["seq"] > 0,
            "NAMED_NATIVE_RELEASE_AUSENTE")
    return row["seq"]


def check_admission(binding, raw, ledger, families, read_receipt):
    admission = json_object(raw, "admission")
    require(admission.get("wave") == "LOCK" and admission.get("exit") == "X-LOCK"
            and admission.get("binding") == binding
            and admission.get("scope") == "static original X-LOCK", "ADMISSION_WRONG_CANDIDATE")
    after_release_seq = release_sequence(ledger, admission.get("native_release_sha256"))
    reviews = admission.get("reviews")
    require(isinstance(reviews, dict) and reviews.keys() == families, "REQUIRED_REVIEW_FAMILIES_AUSENTE")
    seen = set()
    for family, ref in reviews.items():
        require(isinstance(ref, dict) and isinstance(ref.get("path"), str),
                "INPUT_AUSENTE_OR_INVALID", "review reference")
        name = ref["path"]
        path = Path(name)
        require(path.parts and not path.is_absolute() and str(path) == name
                and ".." not in path.parts and ".git" not in path.parts and name not in seen,
                "NONCANONICAL_OUTPUT", name)
        seen.add(name)
        review = json_object(verify_pin(read_receipt(name), ref.get("sha256"), name), "review")
        check_review(binding, review, family)
    return after_release_seq, admission


def nominal_admission_control():
    binding = {"parent": BASE, "candidate": BASE, "writer_lineage": "fixture-writer"}
    reviews = {}
    receipts = {}
    for family in ("fixture-review-a", "fixture-review-b"):
        name = f"{family}.json"
        receipts[name] = json.dumps({
            "wave": "LOCK", "exit": "X-LOCK", "binding": binding, "lineage": family,
            "scope": "original X-LOCK source-level wrapper", "reviewer": family, "verdict": "PASS",
        }).encode()
        reviews[family] = {"path": name, "sha256": digest(receipts[name])}
    release = b'{"schema":"rumbo.row.v1","kind":"decision","action":"operator_go","wave":"LOCK","decision":"launch","seq":1}'
    admission = json.dumps({
        "wave": "LOCK", "exit": "X-LOCK", "binding": binding, "scope": "static original X-LOCK",
        "native_release_sha256": digest(release), "reviews": reviews,
    }).encode()
    seq, _ = check_admission(binding, admission, release + b"\n", reviews.keys(), receipts.__getitem__)
    require(seq == 1, "WRONG_SYNTHETIC_RELEASE_SEQUENCE")
    return {"case": "admitted-fixture", "scope": "synthetic admission validation", "observed": "ACCEPTED"}


def native_gate(ctx, report, admission_path, admission_sha256):
    require(admission_path is not None and admission_sha256 is not None, "NATIVE_ADMISSION_AUSENTE")
    path = admission_path.absolute()
    raw = verify_pin(owned_file(path), admission_sha256, str(path))
    binding = make_candidate(report)
    require(json.loads(owned_file(HERE / OUTPUTS[0])) == rejection_record(ctx), "REJECTION_EVIDENCE_DRIFT")
    after_release_seq, admission = check_admission(
        binding, raw, read_source(CAMPAIGN / LEDGER), review_room()["required_reviews"].keys(),
        lambda name: owned_file(HERE / name),
    )
    require(worktree_identity() == report["source"], "CANDIDATE_CHANGED_DURING_CHECK")
    return {
        "wave": "LOCK", "exit": "X-LOCK", "rc": 0, "met": True,
        "wrapper": {"path": str(HERE / "x_lock.py"), "sha256": binding["touched_files"][-1]["sha256"]},
        "tree_sha": binding["tree_sha256"], "interpreters": [sys.executable, GIT],
        "after_integration_seq": after_release_seq,
        "evidence": {"binding": binding, "trusted_admission_sha256": admission_sha256,
                     "named_release_sha256": admission["native_release_sha256"],
                      "reviews": admission["reviews"], "timing": report["timing"], "ssh_live": report["ssh_live"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("audit", "controls", "candidate", "gate"))
    parser.add_argument("--campaign-root", type=Path, help="Root of the pinned campaign inputs")
    parser.add_argument("--admission", type=Path)
    parser.add_argument("--admission-sha256", help="Expected digest from the trusted orchestrator record")
    args = parser.parse_args()
    campaign = args.campaign_root
    if campaign is None:
        if SCRIPT_DIR.parts[-2:] != ("waves", "LOCK"):
            parser.error("--campaign-root is required outside the campaign wave directory")
        campaign = SCRIPT_DIR.parents[1]
    configure_campaign(campaign)
    try:
        ctx, report = inspect_sources()
        if args.mode == "audit":
            result = report
        elif args.mode == "controls":
            result = rejection_record(ctx)
        elif args.mode == "candidate":
            result = make_candidate(report)
        else:
            result = native_gate(ctx, report, args.admission, args.admission_sha256)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
        return 0
    except Refused as error:
        print(json.dumps({"wave": "LOCK", "exit": "X-LOCK", "verdict": "HOLD", "rc": 1,
                          "reason": error.reason, "detail": error.detail}, sort_keys=True))
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(json.dumps({"wave": "LOCK", "exit": "X-LOCK", "verdict": "HOLD", "rc": 1,
                          "reason": "INPUT_AUSENTE_OR_INVALID", "detail": str(error)}, sort_keys=True))
        return 1


if SCRIPT_DIR.parts[-2:] == ("waves", "LOCK"):
    configure_campaign(SCRIPT_DIR.parents[1])

if __name__ == "__main__":
    sys.exit(main())
