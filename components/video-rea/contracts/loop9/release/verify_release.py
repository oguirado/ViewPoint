# SPDX-License-Identifier: AGPL-3.0-only
"""Bind a custody-pinned release review to the frozen contract manifest.

Scope is offline and fixture-only. Nothing here publishes, captures or boots.
The module answers one question: may the supplied review stand as the release
review of this combined revision, and does a reopened external receipt then
release the manifest? It never states a release it has not reopened, so the live
release path stays parked while its external receipt is AUSENTE.

Two accepted sources are reused unchanged: `contracts.loop9.verify` supplies
the JSON readback, the byte digest and the identity rule, and `contracts.pins`
supplies the canonical hash used by every pin in this tree.

Two runs are distinguished, because they are evidence for different trees:

* `FROZEN_RUN_COMMAND` is the scoped run of the frozen revision, exactly as that
  revision's own receipt records it. Revision 384252dbdb carries no release
  test, so its scoped run is the suite it does carry. Only this command, at this
  measured count, can stand as the release evidence.
* `IMPLEMENTATION_RUN_COMMAND` is the combined run of this later implementation.
  It verifies the code that reads the review; it is not evidence for the frozen
  tree and never satisfies the release binding.

The comparison and the authority are separate surfaces.
`verify_release_binding` compares a bundle with the coordinate and the policy it
is given, and it can only ever say whether the two agree. `release_decision` is
the only call that can return RELEASED, and it takes its coordinate and policy
from `FROZEN_AUTHORITY`: the revision, the tree, both manifest pins and the
frozen GLM-high/Astra policy are read from this module, so a caller can name
them but cannot replace them. A restated copy is a no-op, where a restatement
has to agree in type as well as in value: `18.0` does not restate the frozen
`18`, because the contract names a type for each field. Any other value, and any
edit to the module constants, is refused.

Order of the checks is part of the contract, because a mutation that changes one
field leaves neighbouring bindings stale. Each refusal names the field it
refused, so one coordinate cannot stand in for another:

0. the authority in force, before a decision may grant anything: the frozen
   coordinate and the frozen policy, or a refusal naming the one that was
   substituted
1. custody pin of the supplied bytes
2. bundle, coordinate, scoped-run and adjudication shape
3. revision, tree and both manifest digests against the frozen coordinate
4. scoped run: integer result, exact frozen command, green, measured count and
   the same candidate
5. release scope and the explicit manifest-release verdict
6. both frozen manifests reopened from disk against their pinned digests
7. the review validated against the schema pinned in the reopened manifest
8. the review's candidate, contract manifest, schema digest and assignment
9. review verdict, reviewer independence and pinned revisions
10. the nested manifest actually reopened by the review
11. the adjudication of that review
12. when custody is requested, require the independent receipt pin and validate
    the relative coordinate before opening the custody root. Anchor metadata
    lookup and the final open to that descriptor through Linux openat2. Refuse
    links that leave the root and read only a descriptor checked as regular
13. compare the receipt bytes with the pin, and bind the receipt to the reopened
    coordinate, frozen candidate, verified review and adjudication

With no custody arguments, the frozen manifests and review schema are still
reopened for the review binding. No receipt is opened and the record stays
BLOCKED.

The custody read is what makes a release evidence rather than an assertion. A
caller may still offer receipt bytes, but only as a claim: they are never
evidence, they have to agree with the file custody holds, and removing the file
leaves the record BLOCKED with a null digest however identical the claim is.
"""

from collections import deque
import ctypes
import errno
import os
from pathlib import Path, PurePosixPath
import stat
import sys
from types import MappingProxyType

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from contracts.loop9.verify import ContractError, decode_json, raw_digest, verify_review_independence
from contracts.pins import canonical_digest


# The combined revision this unit releases: revision and tree are [MEASURED]
# from git at the frozen checkout, the two manifest digests are reopened from
# the pinned bytes on disk.
FROZEN_COORDINATE = {
    "revision": "384252dbdb1685602bca57b8f44a8fea659116b2",
    "tree": "18da77fdcc17043a503d7ec1e9a1b9e8c5f09882",
    "nested_manifest_sha256": "6707421641f0a2d8b727a3027ba4a00037bb8a33b73fc863415036d68c271602",
    "root_manifest_sha256": "669125919ed4e5205e89429644405d53c8bb1eaed235def4db8e1bf5e1b4b247",
}

# The scoped run of that frozen revision, byte for byte as its receipt records
# it. The release review binds this command or nothing.
FROZEN_RUN_COMMAND = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- bash -c "
    "'cd components/video-rea && exec env PYTHONPATH=.:../vision-engine:../wender-agent "
    "python3 -B tests/test_l9_contracts.py -v'"
)

# The combined run of this later implementation. [MEASURED] more tests than the
# frozen suite, and a command the frozen checkout cannot execute at all.
IMPLEMENTATION_RUN_COMMAND = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- bash -c "
    "'cd components/video-rea && export PYTHONPATH=.:../vision-engine:../wender-agent && "
    "python3 -B tests/test_l9_contracts.py -v && exec python3 -B contracts/loop9/release/test_release.py -v'"
)

# [MEASURED] 18 `def test_` in tests/test_l9_contracts.py at 384252dbdb, which is
# the `18 passed` that revision's receipt records.
FROZEN_RUN_TESTS = 18

RELEASE_POLICY = {
    "scope": "combined_manifest",
    "reviewer_family": "glm-high",
    "adjudicator_id": "astra",
    "command_sha256": raw_digest(FROZEN_RUN_COMMAND.encode("utf-8")),
    "test_count": FROZEN_RUN_TESTS,
    "nested_coordinate": "contracts/loop9/PINS.json",
    "review_schema": "loop9_review.schema.json",
    "mutable_revisions": ("latest", "dynamic", "head", "main", "master", "tip", "floating", "auto"),
}

# The authority in force, captured here as read-only copies. The decision below
# reads this snapshot and never the mutable constants, so an edit of a constant
# after import is refused as drift instead of widening what may be released.
FROZEN_AUTHORITY = MappingProxyType({
    "coordinate": MappingProxyType(dict(FROZEN_COORDINATE)),
    "policy": MappingProxyType(dict(RELEASE_POLICY)),
})

REVIEW_SCHEMA = "rea.loop9.review/v1"
BUNDLE_SCHEMA = "rea.loop9.release_review/v1"
RECEIPT_SCHEMA = "rea.loop9.release_receipt/v1"
ADJUDICATION_SCHEMA = "rea.loop9.release_adjudication/v1"
NESTED_SCHEMA = "rea.loop9.contract_pins/v1"

BLOCKED_REASON = (
    "The external release receipt is AUSENTE. The frozen checkout and scoped run must reach "
    "independent GLM-high review and be adjudicated by Astra, and the receipt coordinate and "
    "digest may only be recorded after that receipt is independently reopened. Until then the "
    "release stays BLOCKED and released_sha256 is null."
)

COORDINATE_FIELDS = ("revision", "tree", "nested_manifest_sha256", "root_manifest_sha256")
RUN_FIELDS = ("command_sha256", "rc", "passed", "failed", "candidate_sha256")
RUN_COUNTERS = ("rc", "passed", "failed")
AUTHORITY_FIELDS = ("id", "family", "revision")
ADJUDICATION_FIELDS = ("id", "family", "revision", "disposition")
RECORD_FIELDS = ("schema", "sha256", "producer")
BUNDLE_FIELDS = ("schema", "assignment_id", "coordinate", "scoped_run", "release_scope",
                 "manifest_release_verdict", "review", "adjudication")
RECEIPT_FIELDS = ("schema", "coordinate", "review_sha256", "candidate_sha256",
                  "released_manifest_sha256", "adjudication")

# Each claim field refuses under its own code and names itself.
CLAIM_CHECKS = (
    ("revision", "release_candidate_revision"),
    ("tree", "release_candidate_tree"),
    ("nested_manifest_sha256", "release_candidate_nested"),
    ("root_manifest_sha256", "release_candidate_root"),
)

# The custody reader's own refusals. A receipt is one regular file beneath the
# custody root at a relative coordinate, so the root and the coordinate are
# validated before the file is opened, and each refusal names the root, the
# coordinate or the file that it refused.
CUSTODY_ROOT = "release_custody_root"
CUSTODY_COORDINATE = "release_custody_coordinate"
CUSTODY_NONREGULAR = "release_custody_nonregular"


def _exact(mapping, names, code, detail):
    if not isinstance(mapping, dict) or mapping.keys() != set(names):
        raise ContractError(code, detail)


def _same_value(supplied, frozen):
    """Whether two authority values agree in value *and* in type.

    Plain equality would read `18.0` as the frozen `18` and `True` as `1`, so a
    restated policy could change the type of a field the contract types. Both
    the restatement check and the drift check use this, so neither can be
    talked round by a type-only edit.
    """
    if type(supplied) is not type(frozen):
        return False
    if isinstance(frozen, dict):
        return supplied.keys() == frozen.keys() and all(
            _same_value(supplied[name], frozen[name]) for name in frozen)
    if isinstance(frozen, (list, tuple)):
        return len(supplied) == len(frozen) and all(
            _same_value(left, right) for left, right in zip(supplied, frozen))
    return supplied == frozen


def _restates(supplied, frozen):
    """Whether a supplied authority merely restates the frozen one."""
    if not isinstance(supplied, dict):
        return False
    return _same_value(supplied, dict(frozen))


def _authority_drift():
    """Name the declared constant that no longer matches the frozen authority."""
    if not _same_value(dict(FROZEN_COORDINATE), dict(FROZEN_AUTHORITY["coordinate"])):
        return "coordinate"
    if not _same_value(dict(RELEASE_POLICY), dict(FROZEN_AUTHORITY["policy"])):
        return "policy"
    return None


def _require_frozen_authority(coordinate, policy):
    """Refuse another tree or another policy, however it is offered.

    `release_decision` reads the authority from this module and never from its
    caller. These two keywords exist only so the attempt is refused by name:
    restating the frozen coordinate or the frozen policy is a no-op, while any
    other value, or an edit of the module constants after import, refuses.
    """
    drift = _authority_drift()
    if drift is not None:
        raise ContractError("release_authority_drift", drift)
    if coordinate is not None and not _restates(coordinate, FROZEN_AUTHORITY["coordinate"]):
        raise ContractError("release_authority_override", "coordinate")
    if policy is not None and not _restates(policy, FROZEN_AUTHORITY["policy"]):
        raise ContractError("release_authority_override", "policy")


def _require_pinned(role, policy):
    """Refuse a mutable revision alias: a release binds a pinned revision."""
    revision = role["revision"].strip()
    if not revision or revision.lower() in policy["mutable_revisions"]:
        raise ContractError("unpinned_revision", revision or "AUSENTE")


def _require_count(run, field):
    """Require an integer counter. `type(...) is int` excludes JSON booleans."""
    if type(run[field]) is not int:
        raise ContractError("release_scoped_run_type", f"{field}={type(run[field]).__name__}")


def _require_scoped_run(run, claimed, policy):
    for field in RUN_COUNTERS:
        _require_count(run, field)
    if run["command_sha256"] != policy["command_sha256"]:
        raise ContractError("release_scoped_run_command", "command_sha256")
    # A missing leg, a skipped check or empty coverage cannot pass.
    if run["rc"] != 0:
        raise ContractError("release_scoped_run_result", f"rc={run['rc']}")
    if run["failed"] != 0:
        raise ContractError("release_scoped_run_result", f"failed={run['failed']}")
    # The result has to be the one the frozen checkout produced, so the count is
    # part of the binding and a longer later suite cannot stand in for it.
    if run["passed"] != policy["test_count"]:
        raise ContractError("release_scoped_run_result", f"passed={run['passed']}")
    # The run must have executed the candidate the review claims.
    if run["candidate_sha256"] != canonical_digest(claimed):
        raise ContractError("release_scoped_run_candidate", "candidate_sha256")


def _require_nested_reopened(evidence, coordinate, policy):
    """Require the review to have reopened the nested manifest it binds."""
    if not isinstance(evidence, list):
        raise ContractError("release_reopened_evidence", policy["nested_coordinate"])
    for entry in evidence:
        artifact = entry.get("artifact") if isinstance(entry, dict) else None
        if (isinstance(artifact, dict) and artifact.get("schema") == NESTED_SCHEMA
                and artifact.get("sha256") == coordinate["nested_manifest_sha256"]
                and entry.get("coordinate") == policy["nested_coordinate"]):
            return
    raise ContractError("release_reopened_evidence", policy["nested_coordinate"])


def _reopen_manifest(root, relative, expected):
    """Confirm the claimed digest against the frozen bytes on disk."""
    try:
        data = (root / relative).read_bytes()
    except OSError as error:
        raise ContractError("release_manifest_reopen", relative) from error
    if raw_digest(data) != expected:
        raise ContractError("release_manifest_reopen", relative)
    return data


def _reopen_manifests(manifest_root, claimed):
    """Reopen both frozen manifests. Neither is optional for a release."""
    if manifest_root is None:
        raise ContractError("release_manifest_reopen", "AUSENTE")
    _reopen_manifest(manifest_root, "PINS.json", claimed["root_manifest_sha256"])
    nested = decode_json(_reopen_manifest(manifest_root, "loop9/PINS.json",
                                          claimed["nested_manifest_sha256"]))
    if (not isinstance(nested, dict) or nested.get("schema") != NESTED_SCHEMA
            or not isinstance(nested.get("files"), dict)):
        raise ContractError("release_manifest_reopen", "loop9/PINS.json")
    return nested


def _pinned_review_validator(manifest_root, nested, policy):
    """Compile the validator of the review schema this manifest pins."""
    name = policy["review_schema"]
    try:
        document = decode_json((manifest_root / "loop9" / name).read_bytes())
    except OSError as error:
        raise ContractError("release_review_schema", name) from error
    if canonical_digest(document) != nested["files"].get(name):
        raise ContractError("release_review_schema", name)
    try:
        return Draft202012Validator(document)
    except SchemaError as error:
        raise ContractError("release_review_schema", name) from error


def _validate_review(validator, review):
    """Refuse a review the pinned contract does not admit."""
    if not isinstance(review, dict):
        raise ContractError("release_review_schema", "(root)")
    error = next(iter(validator.iter_errors(review)), None)
    if error is not None:
        path = "/".join(str(step) for step in error.absolute_path) or "(root)"
        raise ContractError("release_review_schema", path)


def _require_review_bindings(review, bundle, claimed, nested, policy):
    """Bind the reviewed candidate, manifest, schema and assignment to this release."""
    expected = (
        ("candidate_sha256", canonical_digest(claimed)),
        ("contract_manifest_sha256", claimed["nested_manifest_sha256"]),
        ("schema_sha256", nested["files"][policy["review_schema"]]),
        ("assignment_id", bundle["assignment_id"]),
    )
    for field, value in expected:
        if review[field] != value:
            raise ContractError("release_review_binding", field)


def verify_release_binding(bundle_bytes, *, custody_sha256, manifest_root,
                           coordinate=None, policy=None):
    """Compare one custody-pinned review with a supplied coordinate and policy.

    This is the comparison, not the authority: it says whether a bundle agrees
    with the coordinate and policy it is given and never returns a release.
    Left at `None`, both default to the frozen authority.

    The custody pin is supplied separately from the bytes, so a bundle cannot
    carry its own digest. Both frozen manifests and the review schema pinned in
    them are reopened from `manifest_root`, so no digest is taken on trust.
    """
    coordinate = dict(FROZEN_AUTHORITY["coordinate"] if coordinate is None else coordinate)
    policy = dict(FROZEN_AUTHORITY["policy"] if policy is None else policy)
    if raw_digest(bundle_bytes) != custody_sha256:
        raise ContractError("release_review_custody_sha256", custody_sha256)
    bundle = decode_json(bundle_bytes)
    _exact(bundle, BUNDLE_FIELDS, "release_review_shape", "bundle")
    if bundle["schema"] != BUNDLE_SCHEMA:
        raise ContractError("release_review_shape", f"bundle.schema={bundle['schema']}")
    _exact(bundle["coordinate"], COORDINATE_FIELDS, "release_review_shape", "coordinate")
    _exact(bundle["scoped_run"], RUN_FIELDS, "release_review_shape", "scoped_run")
    _exact(bundle["adjudication"], ADJUDICATION_FIELDS, "release_review_shape", "adjudication")

    claimed = bundle["coordinate"]
    for field, code in CLAIM_CHECKS:
        if claimed[field] != coordinate[field]:
            raise ContractError(code, field)

    _require_scoped_run(bundle["scoped_run"], claimed, policy)

    if bundle["release_scope"] != policy["scope"]:
        raise ContractError("release_scope", bundle["release_scope"])
    if bundle["manifest_release_verdict"] != "release":
        raise ContractError("release_manifest_verdict", bundle["manifest_release_verdict"])

    nested = _reopen_manifests(manifest_root, claimed)
    validator = _pinned_review_validator(manifest_root, nested, policy)

    review = bundle["review"]
    _validate_review(validator, review)
    _require_review_bindings(review, bundle, claimed, nested, policy)

    if review["verdict"] != "accept":
        raise ContractError("release_review_verdict", review["verdict"])
    # Identity is one rule in this tree; reuse the accepted definition.
    verify_review_independence(review)
    for role in (review["author"], review["reviewer"], bundle["adjudication"]):
        _require_pinned(role, policy)
    if review["reviewer"]["family"] != policy["reviewer_family"]:
        raise ContractError("release_reviewer_seat", review["reviewer"]["family"])
    _require_nested_reopened(review["reopened_evidence"], claimed, policy)

    judgement = bundle["adjudication"]
    if judgement["disposition"] != "release":
        raise ContractError("release_adjudication", f"disposition={judgement['disposition']}")
    if judgement["id"] != policy["adjudicator_id"]:
        raise ContractError("release_adjudication", f"id={judgement['id']}")
    if judgement["id"] in (review["reviewer"]["id"], review["author"]["id"]):
        raise ContractError("release_adjudication", f"id={judgement['id']}")
    return bundle


def verify_external_receipt(data, *, sha256, coordinate, review_sha256, adjudication,
                            release_coordinate=None):
    """Reopen the external receipt the release depends on.

    The coordinate comes from the reopen operation, not from the receipt, so a
    recorded location has to match the one custody actually reopened. Its
    adjudication record has to be the verified adjudication of this review, not
    a policy record that merely carries a digest. The released coordinate is
    the frozen one unless a comparison passes another.
    """
    release_coordinate = dict(FROZEN_AUTHORITY["coordinate"] if release_coordinate is None
                              else release_coordinate)
    if data is None:
        raise ContractError("LIVE_RELEASE_PARKED", "external receipt AUSENTE — no inventar")
    if coordinate is None or not str(coordinate).strip():
        raise ContractError("release_external_receipt_coordinate", "AUSENTE")
    if sha256 is None or raw_digest(data) != sha256:
        raise ContractError("release_external_receipt_sha256", sha256 or "AUSENTE")
    receipt = decode_json(data)
    _exact(receipt, RECEIPT_FIELDS, "release_external_receipt_shape", "external receipt")
    if receipt["schema"] != RECEIPT_SCHEMA:
        raise ContractError("release_external_receipt_shape", f"schema={receipt['schema']}")
    if receipt["coordinate"] != coordinate:
        raise ContractError("release_external_receipt_coordinate", str(receipt["coordinate"]))
    if receipt["review_sha256"] != review_sha256:
        raise ContractError("release_external_receipt_review", "review_sha256")
    if receipt["candidate_sha256"] != canonical_digest(release_coordinate):
        raise ContractError("release_external_receipt_candidate", "candidate_sha256")
    if receipt["released_manifest_sha256"] != release_coordinate["nested_manifest_sha256"]:
        raise ContractError("release_external_receipt_manifest", "released_manifest_sha256")
    record = receipt["adjudication"]
    _exact(record, RECORD_FIELDS, "release_external_receipt_shape", "external receipt adjudication")
    if record["schema"] != ADJUDICATION_SCHEMA:
        raise ContractError("release_external_receipt_adjudication", f"schema={record['schema']}")
    if record["producer"] != adjudication["id"]:
        raise ContractError("release_external_receipt_adjudication",
                            f"producer={record['producer']}")
    if record["sha256"] != canonical_digest(adjudication):
        raise ContractError("release_external_receipt_adjudication", "sha256")
    return receipt


def _requires_directory(path):
    return path.endswith(("/", "/.", "/.."))


def relative_coordinate(candidate):
    """The receipt coordinate as a plain relative path, or a refusal naming why not.

    A boolean is refused by type rather than read as the text `False`, an
    absolute path is refused as absolute, and a `..` segment is refused as
    traversal. A NUL is also refused from the value alone, before custody
    lookup.
    """
    if candidate is None:
        raise ContractError(CUSTODY_COORDINATE, "AUSENTE")
    if not isinstance(candidate, str):
        raise ContractError(CUSTODY_COORDINATE, f"type={type(candidate).__name__}")
    relative = candidate.strip()
    if not relative:
        raise ContractError(CUSTODY_COORDINATE, "AUSENTE")
    if "\x00" in relative:
        raise ContractError(CUSTODY_COORDINATE, "nul")
    if os.path.isabs(relative):
        raise ContractError(CUSTODY_COORDINATE, "absolute")
    parts = PurePosixPath(relative).parts
    if ".." in parts:
        raise ContractError(CUSTODY_COORDINATE, "traversal")
    if _requires_directory(relative):
        raise ContractError(CUSTODY_COORDINATE, "directory")
    # A lone `.` collapses to no parts, and the coordinate has to name a file
    # beneath the root rather than the root itself.
    if not parts:
        raise ContractError(CUSTODY_COORDINATE, "beneath")
    return relative


def _custody_root(root):
    """Open the configured custody directory and retain its canonical name."""
    if root is None or (isinstance(root, str) and not root.strip()):
        raise ContractError(CUSTODY_ROOT, "AUSENTE")
    try:
        resolved = Path(root).resolve(strict=True)
        directory = os.open(resolved, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        raise ContractError(CUSTODY_ROOT, "not_a_directory") from error
    return resolved, directory


class _OpenHow(ctypes.Structure):
    """Linux UAPI struct open_how."""

    _fields_ = [("flags", ctypes.c_uint64), ("mode", ctypes.c_uint64),
                ("resolve", ctypes.c_uint64)]


_SYS_OPENAT2 = {"aarch64": 437, "x86_64": 437}
_RESOLVE_NO_SYMLINKS = 0x04
_RESOLVE_BENEATH = 0x08
_SYSCALL = (getattr(ctypes.CDLL(None, use_errno=True), "syscall", None)
            if sys.platform == "linux" else None)
if _SYSCALL is not None:
    _SYSCALL.restype = ctypes.c_long
    _SYSCALL.argtypes = [ctypes.c_long]


def _open_beneath(root_fd, path, flags):
    """Apply the custody boundary in the same syscall that opens the path."""
    number = _SYS_OPENAT2.get(os.uname().machine) if _SYSCALL is not None else None
    if number is None or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise ContractError(CUSTODY_COORDINATE, "containment_unavailable")
    how = _OpenHow(flags | os.O_CLOEXEC | os.O_NOFOLLOW, 0,
                   _RESOLVE_BENEATH | _RESOLVE_NO_SYMLINKS)
    fd = _SYSCALL(number, ctypes.c_int(root_fd), ctypes.c_char_p(os.fsencode(path)),
                  ctypes.byref(how), ctypes.c_size_t(ctypes.sizeof(how)))
    if fd >= 0:
        return fd
    failure = ctypes.get_errno()
    if failure in (errno.ENOSYS, errno.EINVAL):
        raise ContractError(CUSTODY_COORDINATE, "containment_unavailable")
    if failure in (errno.EXDEV, errno.ELOOP, errno.EAGAIN):
        raise ContractError(CUSTODY_COORDINATE, "containment")
    raise OSError(failure, os.strerror(failure), path)


def _resolve_custody_path(resolved_root, root_fd, relative):
    """Resolve in-root aliases from metadata descriptors anchored to root_fd."""
    if not hasattr(os, "O_PATH"):
        raise ContractError(CUSTODY_COORDINATE, "containment_unavailable")
    pending = deque(PurePosixPath(relative).parts)
    directories = []
    link_hops = 0
    while pending:
        name = pending.popleft()
        if name == "..":
            if not directories:
                raise ContractError(CUSTODY_COORDINATE, "escaping")
            directories.pop()
            continue

        path = "/".join([*directories, name])
        # O_PATH and O_NOFOLLOW let us inspect a terminal link without following
        # it. Every ancestor is resolved by openat2 from the custody descriptor.
        entry = _open_beneath(root_fd, path, os.O_PATH)
        try:
            try:
                target_text = os.readlink("", dir_fd=entry)
            except FileNotFoundError:
                # Linux readlinkat with an empty name reports ENOENT on a
                # descriptor that refers to an entry other than a symlink.
                if not pending:
                    return path
                if not stat.S_ISDIR(os.fstat(entry).st_mode):
                    raise ContractError(CUSTODY_NONREGULAR, relative)
                directories.append(name)
                continue
        finally:
            os.close(entry)

        link_hops += 1
        if link_hops > 40:  # Linux symlink resolution limit.
            raise ContractError(CUSTODY_NONREGULAR, relative)
        target = PurePosixPath(target_text)
        if target.is_absolute():
            if not target.is_relative_to(resolved_root):
                raise ContractError(CUSTODY_COORDINATE, "escaping")
            target = target.relative_to(resolved_root)
            directories.clear()
        if not pending and _requires_directory(target_text):
            raise ContractError(CUSTODY_COORDINATE, "directory")
        pending.extendleft(reversed(target.parts))

    if not directories:
        raise ContractError(CUSTODY_COORDINATE, "beneath")
    raise ContractError(CUSTODY_NONREGULAR, relative)


def _open_custody_receipt(root_fd, path):
    return _open_beneath(root_fd, path, os.O_RDONLY | os.O_NONBLOCK)


def _read_custody_file(resolved_root, root_fd, relative):
    """Open the resolved path beneath root_fd and read the validated descriptor."""
    try:
        path = _resolve_custody_path(resolved_root, root_fd, relative)
        try:
            fd = _open_custody_receipt(root_fd, path)
        except FileNotFoundError:
            parent = path.rpartition("/")[0]
            if parent:
                # A missing leaf is BLOCKED. If a parent observed during
                # resolution has vanished, the custody coordinate is stale.
                try:
                    os.close(_open_beneath(root_fd, parent, os.O_PATH | os.O_DIRECTORY))
                except FileNotFoundError as error:
                    raise ContractError(CUSTODY_COORDINATE, "stale") from error
            raise
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ContractError(CUSTODY_NONREGULAR, relative)
            with os.fdopen(fd, "rb", closefd=False) as receipt:
                return receipt.read()
        finally:
            os.close(fd)
    finally:
        os.close(root_fd)


def custodied_receipt(root, coordinate):
    """The receipt as one regular file beneath the custody root.

    Returns the validated relative coordinate and the bytes custody holds, or
    `None` for the bytes when the file has been removed: absence leaves the
    decision BLOCKED and is never filled in from anywhere else. A root that is
    not there, and a coordinate that resolves to something other than a regular
    file under that root, are refusals instead, because those name a broken
    custody arrangement rather than a missing receipt.
    """
    relative = relative_coordinate(coordinate)
    resolved_root, root_fd = _custody_root(root)
    try:
        return relative, _read_custody_file(resolved_root, root_fd, relative)
    except ContractError:
        raise
    except FileNotFoundError:
        return relative, None
    except (OSError, ValueError) as error:
        raise ContractError(CUSTODY_NONREGULAR, relative) from error


def release_decision(bundle_bytes, *, custody_sha256, manifest_root, custody_root=None,
                     external_receipt_coordinate=None, external_receipt_sha256=None,
                     external_receipt_bytes=None, coordinate=None, policy=None):
    """State whether the manifest is released, under the frozen authority only.

    This is the entry point that can return RELEASED, so it carries no authority
    of its own: the coordinate and the policy are read from `FROZEN_AUTHORITY`,
    never from the call. `coordinate` and `policy` are accepted only to be
    refused when they name anything else, which keeps an override attempt
    audible instead of silent.

    A verified review alone releases nothing. The receipt is read from custody:
    one regular file beneath `custody_root` at a relative coordinate, pinned by
    the digest `external_receipt_sha256` carries separately from the bytes. The
    `external_receipt_bytes` keyword keeps the older call shape, but it is a
    claim and not evidence: it has to agree with the file custody holds, and on
    its own it releases nothing, so removing the file leaves the record BLOCKED
    with a null digest however identical that claim is.

    A RELEASED record stays a fixture record: it names `origin=fixture` and
    `promotion=False`, so an offline file can never promote the manifest it
    reopens.
    """
    _require_frozen_authority(coordinate, policy)
    authority = dict(FROZEN_AUTHORITY["coordinate"])
    bundle = verify_release_binding(bundle_bytes, custody_sha256=custody_sha256,
                                    coordinate=authority,
                                    policy=dict(FROZEN_AUTHORITY["policy"]),
                                    manifest_root=manifest_root)
    record = {
        "state": "BLOCKED",
        "released_sha256": None,
        "external_receipt": None,
        "review_sha256": custody_sha256,
        "candidate_sha256": canonical_digest(authority),
        "release_scope": bundle["release_scope"],
        "origin": "fixture",
        "promotion": False,
        "reason": BLOCKED_REASON,
    }
    # The frozen input reads above validate the review even when no receipt is
    # requested. Receipt lookup requires a separately supplied byte pin.
    if (custody_root is None and external_receipt_coordinate is None
            and external_receipt_sha256 is None and external_receipt_bytes is None):
        return record
    if not external_receipt_sha256:
        raise ContractError("release_external_receipt_sha256", "AUSENTE")
    relative, data = custodied_receipt(custody_root, external_receipt_coordinate)
    if data is None:
        return record
    digest = raw_digest(data)
    if external_receipt_bytes is not None and raw_digest(external_receipt_bytes) != digest:
        raise ContractError("release_external_receipt_sha256", "caller bytes")
    receipt = verify_external_receipt(data, sha256=external_receipt_sha256,
                                      coordinate=relative,
                                      review_sha256=custody_sha256,
                                      adjudication=bundle["adjudication"],
                                      release_coordinate=authority)
    record.update(state="RELEASED",
                  released_sha256=receipt["released_manifest_sha256"],
                  reason="external receipt reopened from custody at its recorded coordinate and "
                         "bound to this review, candidate and adjudication",
                  external_receipt={"coordinate": relative, "sha256": digest})
    return record
