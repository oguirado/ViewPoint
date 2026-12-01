# SPDX-License-Identifier: AGPL-3.0-only
"""Row provenance readback of the VE rows in the SDK native operation matrix.

The readback credits exactly two contract rows, ``VISION_SDK_CONTRACT.md:54`` and
``:56``, and nothing else. From those two rows alone it expands the native names
and aliases the contract states (``analyze`` / ``pipeline.analyze``,
``cite-check`` / ``verify-citations`` / ``cite.verify_dir``,
``describe`` / ``Describe``), derives each disposition and planned SDK mapping,
and compares the result in both directions with the sibling labelled
transcription (``expected_matrix.tsv``) and with the SDK catalogue
(``native_operations.json``). The other 123 matrix rows stay out of scope and
are never credited.

Both copies and the excerpt are read from their immutable blobs at
``12c74c8dbc4c8e7e8d49873d9b3cf8083d3cfe48``, verified by git object id and by
SHA-256 before any byte is used, so no readback depends on a working tree a peer
may still be editing.

An operation is credited only with the disposition the excerpt states: a literal
``unavailable / <reason>`` on the row, or, for a row that maps its groups to SDK
verbs with ``respectively``, the contract's rule that a mapped but unprobed
operation is ``unavailable`` with ``operation_probe_missing``
(``VISION_SDK_CONTRACT.md:50``). Every credit keeps a null route, because no
operation is ready. The live gates the row names, a pooled lease, a retained
native run and a per-operation probe, are recorded as ``AUSENTE``. The live path
is refused and nothing here runs a native call.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

PIN = "12c74c8dbc4c8e7e8d49873d9b3cf8083d3cfe48"

EXCERPT = (
    "components/video-rea/factory/re_factory/vision_sdk_units/U01/"
    "native_matrix/fixtures/contract_matrix.md"
)
TRANSCRIPTION = (
    "components/video-rea/factory/re_factory/vision_sdk_units/U01/"
    "native_matrix/fixtures/expected_matrix.tsv"
)
CATALOGUE = (
    "components/vision-sdk/viewpoint_vision/schemas/native_matrix/native_operations.json"
)

# Object id and content digest of each immutable blob at PIN, measured once and
# pinned here. The excerpt digest is the one the unit is required to verify.
EXCERPT_SHA256 = "b21afee636430a377ba892379b09c5ca2e28994eda16a94174753642266442f0"
TRANSCRIPTION_SHA256 = "472ce179ff04ad2eac2cee19d9264a0593a63370d02c35c0b4d8f7bf3e1b889f"
CATALOGUE_SHA256 = "f53156a548c8ff230cb111a5a3796cc6998f27f9c4af575d59b020ad3a25f99e"
PINS = {
    EXCERPT: ("b683d8078ac3b49cd2b1ef6be15b5f0eea0a0880", EXCERPT_SHA256),
    TRANSCRIPTION: ("ed7325ddfe954faca20ebdf6b1a7412276153504", TRANSCRIPTION_SHA256),
    CATALOGUE: ("26161c6d44baeccba93361f124447c1fe98651a5", CATALOGUE_SHA256),
}

FIRST_LINE = 54
SPAN_ROWS = 17
SCOPE_LINES = (54, 56)
SCOPE_PRODUCERS = ("ve.vcore", "ve.vserve")
CREDITED = 17
RECORDS = 140
OUT_OF_SCOPE = RECORDS - CREDITED

SCHEMA = "vp.vision.native_operations/v1"
AVAILABILITY = ("ready", "unavailable", "policy_denied")
# The two literals the credited rows can state. A literal from another row is not
# this readback's to credit.
SCOPE_REASONS = ("operation_probe_missing", "pooled_route_requires_in_process_ve")
DEFAULT_DISPOSITION = ("unavailable", "operation_probe_missing")
NO_ROUTE = "-"
CREDITED_LINES = {54: "ve.vcore", 56: "ve.vserve"}

TRANSCRIPTION_COLUMNS = (
    "contract_line",
    "producer",
    "native_name",
    "availability",
    "route_verb",
    "reason",
    "planned_sdk_verb",
)
RECORD_MEMBERS = ("producer", "native_name", "availability", "reason", "route")

REFUSAL = (
    "U01 matrix row readback is fixture-only: arguments are [] or --readback."
    " Live execution is AUSENTE."
)
LIMITS = (
    "U01 matrix row readback cgroup memory limits in bytes (high, max, swap max):"
    " 6442450944 8589934592 0"
)

BACKTICK = re.compile(r"`([^`]+)`")
SURFACE = re.compile(r"\A[a-z][a-z0-9_.]*\Z")
REASON = re.compile(r"\A[a-z][a-z0-9_]*\Z")

TEST_DIR = Path(__file__).resolve().parent
RUNNER = TEST_DIR / "run_scoped.sh"
_CACHE = {}


class PinMismatch(RuntimeError):
    """A materialised object is not the pinned commit content."""


class ExpansionError(RuntimeError):
    """A credited contract row the readback cannot expand as stated."""

    def __init__(self, code, member=None):
        super().__init__(f"{code}:{member}")
        self.code = code
        self.member = member


def checkout_root():
    value = os.environ.get("U01_CHECKOUT")
    if not value:
        raise AssertionError("U01_CHECKOUT is required")
    return Path(value).resolve()


def scratch_root():
    """One fresh private scratch tree, verified empty the first time it is used."""
    if "root" not in _CACHE:
        base = os.environ.get("U01_SCRATCH")
        if base is None:
            _CACHE["root"] = Path(tempfile.mkdtemp(prefix="u01-row-readback-"))
        else:
            root = Path(base)
            if not root.is_dir() or any(root.iterdir()):
                raise AssertionError("U01_SCRATCH is not a fresh empty directory")
            _CACHE["root"] = root
    return _CACHE["root"]


def git(*args):
    done = subprocess.run(["git", "-C", str(checkout_root()), *args], capture_output=True)
    if done.returncode:
        raise RuntimeError(done.stderr.decode("utf-8", "replace")[-500:])
    return done.stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def blob_id(data):
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def canonical_sha256(value):
    """The accepted U01 encoder's digest, imported read-only on first use."""
    if "canonical_sha256" not in _CACHE:
        sys.path.insert(0, str(checkout_root() / "components" / "vision-sdk"))
        from viewpoint_vision.wire.encoding import canonical_sha256 as accepted

        _CACHE["canonical_sha256"] = accepted
    return _CACHE["canonical_sha256"](value)


def materialise(target, pins=None):
    """Write each pinned blob under target, verifying object id and digest."""
    pins = PINS if pins is None else pins
    written = {}
    for path, pin in pins.items():
        object_id, digest = pin
        if git("rev-parse", f"{PIN}:{path}").decode().strip() != object_id:
            raise PinMismatch(f"{path} is not {object_id} at {PIN}")
        data = git("cat-file", "blob", f"{PIN}:{path}")
        if blob_id(data) != object_id:
            raise PinMismatch(f"{path} content is not {object_id}")
        if sha256(data) != digest:
            raise PinMismatch(f"{path} digest is not {digest}")
        destination = Path(target) / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        written[path] = destination
    return written


def finding(code, key=None, member=None, source=None):
    """One refused row, named by its (producer, native_name) key where it has one."""
    label = None
    if (
        isinstance(key, tuple)
        and len(key) == 2
        and all(isinstance(part, str) for part in key)
    ):
        label = f"{key[0]}/{key[1]}"
    return {"code": code, "key": key, "label": label, "member": member, "source": source}


def keys_of(findings):
    return {item["key"] for item in findings}


def codes_of(findings, key=None):
    return {
        item["code"]
        for item in findings
        if key is None or item["key"] == key
    }


def excerpt_rows(data):
    """Split excerpt bytes into rows, keeping a missing final newline visible."""
    rows = data.split(b"\n")
    return rows[:-1] if data.endswith(b"\n") else rows


def excerpt_findings(data):
    """Refuse excerpt bytes that do not reproduce the fixed excerpt pin."""
    found = []
    digest = sha256(data)
    if digest != EXCERPT_SHA256:
        found.append(finding("excerpt_digest_mismatch", digest, EXCERPT_SHA256))
    if b"\r" in data:
        found.append(finding("excerpt_not_lf_only", None, digest))
    if not data.endswith(b"\n"):
        found.append(finding("excerpt_not_newline_terminated", None, digest))
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        found.append(finding("excerpt_not_utf8", None, digest))
    rows = excerpt_rows(data)
    if len(rows) != SPAN_ROWS:
        found.append(finding("excerpt_span_mismatch", None, len(rows)))
    for offset, row in enumerate(rows):
        if not (row.startswith(b"| ") and row.endswith(b" |")):
            found.append(
                finding("excerpt_row_not_a_matrix_row", FIRST_LINE + offset, None)
            )
    return found


def cells_of(row):
    """Split one matrix row into its three cells."""
    text = row.decode("utf-8").strip()
    if not (text.startswith("|") and text.endswith("|")):
        raise ExpansionError("unexpanded_contract_row", "cells")
    cells = [cell.strip() for cell in text[1:-1].split(" | ")]
    if len(cells) != 3:
        raise ExpansionError("unexpanded_contract_row", "cells")
    return cells


def names_of(row_cell):
    """Return the surface and the comma-separated alias groups of a row's names."""
    if not row_cell.startswith("VE "):
        raise ExpansionError("unexpanded_contract_row", "surface")
    rest = row_cell[3:]
    prefix = rest.split("`", 1)[0].strip()
    groups = []
    for group in rest.split(","):
        tokens = BACKTICK.findall(group)
        if not tokens:
            raise ExpansionError("unexpanded_contract_row", "names")
        groups.append(tokens)
    names = [name for group in groups for name in group]
    surface = prefix if prefix else names[0].split()[0]
    if not SURFACE.match(surface):
        raise ExpansionError("unexpanded_contract_row", "surface")
    return surface, groups


def disposition_of(route_cell, groups):
    """Return the per-name disposition the row states, or refuse the row."""
    leading = BACKTICK.match(route_cell)
    if leading and " / " in leading.group(1):
        availability, reason = (part.strip() for part in leading.group(1).split(" / "))
        if availability not in AVAILABILITY:
            raise ExpansionError("unexpanded_contract_row", "availability")
        if not REASON.match(reason) or reason not in SCOPE_REASONS:
            raise ExpansionError("unexpanded_contract_row", "reason")
        return {
            name: {"availability": availability, "reason": reason, "planned_sdk_verb": NO_ROUTE}
            for group in groups
            for name in group
        }
    items = [item.strip() for item in route_cell.split(",")]
    if not items or items[-1] != "respectively":
        raise ExpansionError("unexpanded_contract_row", "respectively")
    items = items[:-1]
    if len(items) != len(groups):
        raise ExpansionError("unexpanded_contract_row", "respectively")
    availability, reason = DEFAULT_DISPOSITION
    disposition = {}
    for group, item in zip(groups, items):
        tokens = BACKTICK.findall(item)
        if len(tokens) > 1:
            raise ExpansionError("unexpanded_contract_row", "planned_route")
        verb = tokens[0] if tokens else NO_ROUTE
        for name in group:
            disposition[name] = {
                "availability": availability,
                "reason": reason,
                "planned_sdk_verb": verb,
            }
    return disposition


def expansion(rows):
    """Expand the credited rows into native operation records, independently."""
    expanded = []
    found = []
    for line, row in rows:
        if line not in SCOPE_LINES:
            continue
        try:
            names_cell, route_cell, _evidence = cells_of(row)
            surface, groups = names_of(names_cell)
            disposition = disposition_of(route_cell, groups)
        except ExpansionError as error:
            found.append(finding(error.code, line, error.member, "excerpt"))
            continue
        producer = "ve." + surface
        if producer != CREDITED_LINES[line]:
            found.append(finding("producer_mismatch", (producer, None), line, "excerpt"))
            continue
        for group in groups:
            for name in group:
                record = disposition[name]
                expanded.append(
                    {
                        "contract_line": line,
                        "producer": producer,
                        "native_name": name,
                        "availability": record["availability"],
                        "reason": record["reason"],
                        "route": None,
                        "planned_sdk_verb": record["planned_sdk_verb"],
                    }
                )
    if not found and len(expanded) != CREDITED:
        found.append(finding("expansion_count_mismatch", None, len(expanded)))
    return expanded, found


def transcription_rows(data):
    """Parse the labelled transcription, keeping each row's own coordinate."""
    lines = data.decode("utf-8").splitlines()
    if not lines:
        raise AssertionError("transcription is empty")
    header = tuple(lines[0].split("\t"))
    if header != TRANSCRIPTION_COLUMNS:
        raise AssertionError(f"unexpected transcription header {header}")
    rows = []
    for index, line in enumerate(lines[1:], start=1):
        if not line:
            raise AssertionError(f"blank transcription row at {index + 1}")
        cells = line.split("\t")
        if len(cells) != len(TRANSCRIPTION_COLUMNS):
            raise AssertionError(f"transcription row {index + 1} has {len(cells)} cells")
        row = dict(zip(TRANSCRIPTION_COLUMNS, cells))
        row["contract_line"] = int(row["contract_line"])
        row["row_index"] = index
        rows.append(row)
    return rows


def catalogue_of(data):
    document = json.loads(data.decode("utf-8"))
    if document.get("schema") != SCHEMA:
        raise AssertionError(f"unexpected catalogue schema {document.get('schema')!r}")
    if not isinstance(document.get("records"), list):
        raise AssertionError("catalogue has no record list")
    for index, record in enumerate(document["records"]):
        if not isinstance(record, dict) or any(
            member not in record for member in RECORD_MEMBERS
        ):
            raise AssertionError(f"catalogue record {index} is not a native operation")
        if record["availability"] not in AVAILABILITY:
            raise AssertionError(f"catalogue record {index} has no known availability")
    return document


def credit_findings(expanded, rows, document):
    """Compare both copies against the expansion; credit only the two rows."""
    found = []
    required = {}
    for row in expanded:
        key = (row["producer"], row["native_name"])
        if key in required:
            found.append(finding("duplicate_contract_row", key, row["contract_line"]))
            continue
        required[key] = row

    seen = {}
    for row in rows:
        key = (row["producer"], row["native_name"])
        expected = required.get(key)
        if expected is None:
            if row["producer"] in SCOPE_PRODUCERS:
                found.append(
                    finding("unexpected_native_operation", key, row["contract_line"], "transcription")
                )
            elif row["contract_line"] in SCOPE_LINES:
                found.append(
                    finding("producer_mismatch", key, row["contract_line"], "transcription")
                )
            continue
        if key in seen:
            found.append(
                finding("duplicate_native_operation", key, row["contract_line"], "transcription")
            )
            continue
        seen[key] = row
        if row["contract_line"] != expected["contract_line"]:
            found.append(
                finding("cited_line_mismatch", key, expected["contract_line"], "transcription")
            )
        for code, recorded, wanted in (
            ("availability_mismatch", row["availability"], expected["availability"]),
            ("reason_mismatch", row["reason"], expected["reason"]),
            ("route_mismatch", row["route_verb"], NO_ROUTE),
            ("planned_route_mismatch", row["planned_sdk_verb"], expected["planned_sdk_verb"]),
        ):
            if recorded != wanted:
                found.append(finding(code, key, wanted, "transcription"))
    for key, expected in required.items():
        if key not in seen:
            found.append(
                finding("missing_native_operation", key, expected["contract_line"], "transcription")
            )

    records = document["records"]
    found_by_key = {}
    for index, record in enumerate(records):
        key = (record["producer"], record["native_name"])
        expected = required.get(key)
        if expected is None:
            if record["producer"] in SCOPE_PRODUCERS:
                found.append(finding("unexpected_native_operation", key, None, "catalogue"))
            continue
        if key in found_by_key:
            found.append(finding("duplicate_native_operation", key, None, "catalogue"))
            continue
        found_by_key[key] = (index, record)
        if record["availability"] != expected["availability"]:
            found.append(
                finding("availability_mismatch", key, expected["availability"], "catalogue")
            )
        if record["reason"] != expected["reason"]:
            found.append(finding("reason_mismatch", key, expected["reason"], "catalogue"))
        if record["route"] is not None:
            found.append(finding("route_mismatch", key, None, "catalogue"))
    for key, expected in required.items():
        if key not in found_by_key:
            found.append(finding("missing_native_operation", key, expected["contract_line"], "catalogue"))

    if document.get("inventory_sha256") != canonical_sha256(records):
        found.append(finding("catalogue_digest_mismatch", None, None, "catalogue"))

    credits = []
    for key, expected in required.items():
        row = seen.get(key)
        entry = found_by_key.get(key)
        credits.append(
            {
                "contract_line": expected["contract_line"],
                "producer": key[0],
                "native_name": key[1],
                "availability": expected["availability"],
                "reason": expected["reason"],
                "route": None,
                "planned_sdk_verb": expected["planned_sdk_verb"],
                "transcription_row": None if row is None else row["row_index"],
                "catalogue_index": None if entry is None else entry[0],
            }
        )
    return found, credits


def readback(excerpt_path, transcription_path, catalogue_path):
    """Read one excerpt and both copies, and return the credited-row report."""
    excerpt = Path(excerpt_path).read_bytes()
    transcription = Path(transcription_path).read_bytes()
    catalogue_bytes = Path(catalogue_path).read_bytes()
    rows = excerpt_rows(excerpt)
    report = {
        "mode": "pinned",
        "commit": PIN,
        "excerpt": {
            "path": EXCERPT,
            "sha256": sha256(excerpt),
            "bytes": len(excerpt),
            "rows": len(rows),
            "first_line": FIRST_LINE,
            "last_line": FIRST_LINE + len(rows) - 1,
        },
        "scope": {
            "contract_lines": list(SCOPE_LINES),
            "producers": list(SCOPE_PRODUCERS),
            "credited": 0,
            "out_of_scope": OUT_OF_SCOPE,
        },
        # The row's own gates, stated as absent. Nothing below claims a live pass.
        "live": {
            "pooled_lease": "AUSENTE",
            "retained_native_run": "AUSENTE",
            "per_operation_probe": "AUSENTE",
            "pooled_route": "unavailable / pooled_route_requires_in_process_ve",
        },
        "transcription": {
            "path": TRANSCRIPTION,
            "sha256": sha256(transcription),
            "rows": 0,
            "credited": 0,
            "out_of_scope": 0,
        },
        "catalogue": {
            "path": CATALOGUE,
            "sha256": sha256(catalogue_bytes),
            "records": 0,
            "credited": 0,
            "out_of_scope": 0,
            "recorded_sha256": None,
            "recomputed_sha256": None,
        },
        "credits": [],
        "findings": [],
        "mismatch_count": 0,
        "readback_digest": canonical_sha256([]),
    }
    found = excerpt_findings(excerpt)
    if found:
        report["findings"] = found
        report["mismatch_count"] = len(found)
        return report

    numbered = [(FIRST_LINE + offset, row) for offset, row in enumerate(rows)]
    expanded, missing = expansion(numbered)
    if missing:
        report["findings"] = missing
        report["mismatch_count"] = len(missing)
        return report

    transcription_list = transcription_rows(transcription)
    document = catalogue_of(catalogue_bytes)
    found, credits = credit_findings(expanded, transcription_list, document)
    report["transcription"].update(
        rows=len(transcription_list),
        credited=sum(1 for row in transcription_list if row["contract_line"] in SCOPE_LINES),
        out_of_scope=sum(
            1 for row in transcription_list if row["contract_line"] not in SCOPE_LINES
        ),
    )
    report["catalogue"].update(
        records=len(document["records"]),
        credited=len(credits) - sum(1 for credit in credits if credit["catalogue_index"] is None),
        out_of_scope=len(document["records"])
        - (len(credits) - sum(1 for credit in credits if credit["catalogue_index"] is None)),
        recorded_sha256=document.get("inventory_sha256"),
        recomputed_sha256=canonical_sha256(document["records"]),
    )
    report["scope"]["credited"] = len(credits)
    report["credits"] = credits
    report["findings"] = found
    report["mismatch_count"] = len(found)
    report["readback_digest"] = canonical_sha256(credits)
    return report


def pinned():
    """The readback over the three pinned blobs, materialised once."""
    if "pinned" not in _CACHE:
        files = materialise(scratch_root() / "pinned")
        _CACHE["pinned"] = readback(files[EXCERPT], files[TRANSCRIPTION], files[CATALOGUE])
    return _CACHE["pinned"]


def disposable():
    """A fresh materialised copy of the three blobs, safe to edit."""
    _CACHE["copies"] = _CACHE.get("copies", 0) + 1
    target = scratch_root() / f"copies-{_CACHE['copies']}"
    return materialise(target)


def read_copies(files):
    return readback(files[EXCERPT], files[TRANSCRIPTION], files[CATALOGUE])


def write_rows(path, header, rows):
    lines = ["\t".join(header)] + ["\t".join(row) for row in rows]
    Path(path).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def transcription_cells(path):
    lines = Path(path).read_bytes().decode("utf-8").splitlines()
    header = lines[0].split("\t")
    rows = [line.split("\t") for line in lines[1:]]
    return header, rows


def changed_cells(before, after):
    """Cell coordinates that differ between two transcriptions, header included."""
    left = [before[0]] + before[1]
    right = [after[0]] + after[1]
    if len(left) != len(right):
        return {(index, None) for index in range(max(len(left), len(right)))}
    return {
        (index, column)
        for index, (one, other) in enumerate(zip(left, right))
        for column, (a, b) in enumerate(zip(one, other))
        if a != b
    }


def edit_cited_line(path, producer, name, line):
    """Change one transcription row's cited line and nothing else."""
    header, rows = transcription_cells(path)
    changed = 0
    for row in rows:
        if row[1] == producer and row[2] == name:
            row[0] = str(line)
            changed += 1
    if changed != 1:
        raise AssertionError(f"{producer}/{name} is not a single transcription row")
    write_rows(path, header, rows)


def drop_row(path, producer, name):
    """Remove one transcription row from a disposable copy."""
    header, rows = transcription_cells(path)
    kept = [row for row in rows if not (row[1] == producer and row[2] == name)]
    if len(kept) != len(rows) - 1:
        raise AssertionError(f"{producer}/{name} is not a single transcription row")
    write_rows(path, header, kept)


def edit_transcription(path, producer, name, column, value):
    header, rows = transcription_cells(path)
    index = header.index(column)
    changed = 0
    for row in rows:
        if row[1] == producer and row[2] == name:
            row[index] = value
            changed += 1
    if changed != 1:
        raise AssertionError(f"{producer}/{name} is not a single transcription row")
    write_rows(path, header, rows)


def duplicate_row(path, producer, name):
    """Repeat one transcription row in place, leaving every other row alone."""
    header, rows = transcription_cells(path)
    matches = [row for row in rows if (row[1], row[2]) == (producer, name)]
    if len(matches) != 1:
        raise AssertionError(f"{producer}/{name} is not a single transcription row")
    index = rows.index(matches[0])
    write_rows(path, header, rows[: index + 1] + [list(matches[0])] + rows[index + 1 :])


def add_row(path, cells):
    """Append one transcription row of the declared width."""
    header, rows = transcription_cells(path)
    if len(cells) != len(header):
        raise AssertionError("transcription row is not the declared width")
    write_rows(path, header, rows + [list(cells)])


def reseal(path, mutate):
    """Apply mutate to a disposable catalogue and reseal its own digest."""
    document = json.loads(Path(path).read_bytes().decode("utf-8"))
    document = mutate(document)
    document["inventory_sha256"] = canonical_sha256(document["records"])
    Path(path).write_bytes(json.dumps(document, indent=2, sort_keys=True).encode("utf-8"))
    return document


def drop_alias(producer, name):
    def mutate(document):
        kept = [
            record
            for record in document["records"]
            if (record["producer"], record["native_name"]) != (producer, name)
        ]
        if len(kept) != len(document["records"]) - 1:
            raise AssertionError(f"{producer}/{name} is not a single catalogue record")
        document["records"] = kept
        return document

    return mutate


def edit_record(producer, name, **changes):
    def mutate(document):
        changed = 0
        for record in document["records"]:
            if (record["producer"], record["native_name"]) == (producer, name):
                record.update(changes)
                changed += 1
        if changed != 1:
            raise AssertionError(f"{producer}/{name} is not a single catalogue record")
        return document

    return mutate


def add_record(record):
    def mutate(document):
        document["records"] = document["records"] + [dict(record)]
        return document

    return mutate


def folded(records):
    """The case-folded key map a case-insensitive readback would build."""
    index = {}
    for record in records:
        index.setdefault(
            (record["producer"], record["native_name"].lower()), []
        ).append(record["native_name"])
    return index


def run_wrapper(*args, env=None):
    return subprocess.run(
        ["bash", str(RUNNER), *args],
        cwd=str(checkout_root()),
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )


def run_module(*args, env=None):
    environment = dict(os.environ if env is None else env)
    return subprocess.run(
        [sys.executable, "-I", "-B", str(TEST_DIR / "test_row_readback.py"), *args],
        cwd=str(checkout_root()),
        capture_output=True,
        text=True,
        timeout=300,
        env=environment,
    )


class TestDeclaredScope(unittest.TestCase):
    def test_declared_memory_scope_is_enforced(self):
        hierarchy, controllers, scope = (
            Path("/proc/self/cgroup")
            .read_text(encoding="utf-8")
            .strip()
            .splitlines()[0]
            .split(":", 2)
        )
        self.assertEqual(hierarchy, "0")
        self.assertEqual(controllers, "")
        self.assertTrue(scope.endswith(".scope"), scope)
        cgroup = Path("/sys/fs/cgroup" + scope)
        self.assertEqual((cgroup / "memory.high").read_text().strip(), "6442450944")
        self.assertEqual((cgroup / "memory.max").read_text().strip(), "8589934592")
        self.assertEqual((cgroup / "memory.swap.max").read_text().strip(), "0")

    def test_wrapper_refuses_arguments_outside_the_fixture_grammar(self):
        for args in (["--live"], ["capture", "ve.vserve"], ["--readback", "--live"]):
            with self.subTest(args=args):
                done = run_wrapper(*args)
                self.assertEqual(done.returncode, 2, done.stderr[-500:])
                self.assertEqual(done.stderr.strip(), LIMITS + "\n" + REFUSAL)
                self.assertEqual(done.stdout, "")

    def test_module_refuses_a_live_argument(self):
        env = {"PATH": os.environ["PATH"], "U01_CHECKOUT": str(checkout_root())}
        for args in (["capture"], ["--live"], ["--worktree", "."], ["--readback", "now"]):
            with self.subTest(args=args):
                done = run_module(*args, env=env)
                self.assertEqual(done.returncode, 2, done.stderr[-500:])
                self.assertEqual(done.stderr.strip(), REFUSAL)
                self.assertEqual(done.stdout, "")

    def test_wrapper_readback_command_reproduces_the_pinned_record(self):
        done = run_wrapper("--readback")
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        self.assertIn(LIMITS, done.stderr)
        record = json.loads(done.stdout)
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(record["readback_digest"], pinned()["readback_digest"])
        self.assertEqual(len(record["credits"]), CREDITED)


class TestImmutableBlobs(unittest.TestCase):
    def test_the_three_blobs_are_the_pinned_objects(self):
        for path, (object_id, digest) in PINS.items():
            with self.subTest(path=path):
                self.assertEqual(
                    git("rev-parse", f"{PIN}:{path}").decode().strip(), object_id
                )
                data = git("cat-file", "blob", f"{PIN}:{path}")
                self.assertEqual(blob_id(data), object_id)
                self.assertEqual(sha256(data), digest)

    def test_the_excerpt_pin_is_verified_before_any_credit(self):
        files = disposable()
        self.assertEqual(sha256(Path(files[EXCERPT]).read_bytes()), EXCERPT_SHA256)
        self.assertEqual(pinned()["excerpt"]["sha256"], EXCERPT_SHA256)
        self.assertEqual(pinned()["excerpt"]["rows"], SPAN_ROWS)

    def test_materialised_bytes_match_the_pin_before_use(self):
        files = disposable()
        for path, (_, digest) in PINS.items():
            with self.subTest(path=path):
                self.assertEqual(sha256(Path(files[path]).read_bytes()), digest)

    def test_a_doctored_pin_refuses_before_anything_is_used(self):
        doctored = {
            EXCERPT: ("0" * 40, EXCERPT_SHA256),
        }
        with self.assertRaises(PinMismatch):
            materialise(scratch_root() / "doctored-object", doctored)
        doctored = {EXCERPT: (PINS[EXCERPT][0], "0" * 64)}
        with self.assertRaises(PinMismatch):
            materialise(scratch_root() / "doctored-digest", doctored)

    def test_a_poisoned_copy_does_not_change_the_pinned_readback(self):
        baseline = pinned()["readback_digest"]
        files = disposable()
        self.assertEqual(read_copies(files)["readback_digest"], baseline)
        drop_row(files[TRANSCRIPTION], "ve.vserve", "Describe")
        poisoned = read_copies(files)
        self.assertNotEqual(poisoned["readback_digest"], baseline)
        self.assertIn("missing_native_operation", codes_of(poisoned["findings"], ("ve.vserve", "Describe")))
        self.assertEqual(read_copies(disposable())["readback_digest"], baseline)
        self.assertEqual(pinned()["readback_digest"], baseline)


class TestExcerptPin(unittest.TestCase):
    def test_excerpt_reproduces_the_fixed_pin(self):
        files = disposable()
        data = Path(files[EXCERPT]).read_bytes()
        self.assertEqual(sha256(data), EXCERPT_SHA256)
        self.assertEqual(excerpt_findings(data), [])
        self.assertEqual(data.count(b"\n"), SPAN_ROWS)
        self.assertEqual(data.count(b"\r"), 0)
        self.assertTrue(data.endswith(b"\n"))

    def test_every_excerpt_row_is_a_matrix_row(self):
        data = git("cat-file", "blob", f"{PIN}:{EXCERPT}")
        self.assertEqual(len(excerpt_rows(data)), SPAN_ROWS)
        for row in excerpt_rows(data):
            self.assertTrue(row.startswith(b"| ") and row.endswith(b" |"), row[:32])

    def test_the_credited_lines_are_the_two_cited_rows(self):
        data = git("cat-file", "blob", f"{PIN}:{EXCERPT}")
        rows = excerpt_rows(data)
        first = rows[54 - FIRST_LINE].decode("utf-8")
        second = rows[56 - FIRST_LINE].decode("utf-8")
        self.assertIn("`vcore selftest`", first)
        self.assertIn("`describe` / `Describe`", second)
        self.assertIn("`unavailable / pooled_route_requires_in_process_ve`", second)
        self.assertNotEqual(54 - FIRST_LINE, 56 - FIRST_LINE)

    def test_a_one_byte_tamper_is_refused_before_credit(self):
        files = disposable()
        path = Path(files[EXCERPT])
        data = path.read_bytes()
        offset = data.index(b"| VE ") + 2
        tampered = bytearray(data)
        tampered[offset] = ord("W")
        path.write_bytes(bytes(tampered))
        record = read_copies(files)
        self.assertEqual(codes_of(record["findings"]), {"excerpt_digest_mismatch"})
        self.assertEqual(record["credits"], [])
        self.assertEqual(record["mismatch_count"], 1)


class TestIndependentExpansion(unittest.TestCase):
    def test_expansion_covers_exactly_the_two_rows(self):
        record = pinned()
        self.assertEqual(len(record["credits"]), CREDITED)
        self.assertEqual(
            sorted({credit["contract_line"] for credit in record["credits"]}), [54, 56]
        )
        self.assertEqual(
            [credit["contract_line"] for credit in record["credits"]],
            [54] * 8 + [56] * 9,
        )

    def test_expansion_preserves_every_alias_spelling(self):
        credits = pinned()["credits"]
        names = {(credit["producer"], credit["native_name"]) for credit in credits}
        self.assertEqual(
            {name for producer, name in names if producer == "ve.vcore"},
            {
                "vcore selftest",
                "analyze",
                "pipeline.analyze",
                "pack",
                "cite-check",
                "verify-citations",
                "cite.verify_dir",
                "rejudge",
            },
        )
        self.assertEqual(
            {name for producer, name in names if producer == "ve.vserve"},
            {
                "hello",
                "ping",
                "capabilities",
                "describe",
                "Describe",
                "open_session",
                "close_session",
                "reap",
                "status",
            },
        )
        self.assertIn(("ve.vserve", "describe"), names)
        self.assertIn(("ve.vserve", "Describe"), names)

    def test_expansion_reads_the_planned_mappings_from_the_row(self):
        planned = {
            (credit["producer"], credit["native_name"]): credit["planned_sdk_verb"]
            for credit in pinned()["credits"]
        }
        self.assertEqual(
            {key: verb for key, verb in planned.items() if key[0] == "ve.vcore"},
            {
                ("ve.vcore", "vcore selftest"): NO_ROUTE,
                ("ve.vcore", "analyze"): "ve.analyze",
                ("ve.vcore", "pipeline.analyze"): "ve.analyze",
                ("ve.vcore", "pack"): "ve.pack",
                ("ve.vcore", "cite-check"): "ve.cite",
                ("ve.vcore", "verify-citations"): "ve.cite",
                ("ve.vcore", "cite.verify_dir"): "ve.cite",
                ("ve.vcore", "rejudge"): "reopen",
            },
        )
        self.assertEqual(
            {verb for (producer, _), verb in planned.items() if producer == "ve.vserve"},
            {NO_ROUTE},
        )

    def test_expansion_derives_the_two_dispositions(self):
        reasons = {}
        for credit in pinned()["credits"]:
            reasons.setdefault(credit["reason"], set()).add(credit["contract_line"])
        self.assertEqual(
            reasons,
            {
                "operation_probe_missing": {54},
                "pooled_route_requires_in_process_ve": {56},
            },
        )
        for credit in pinned()["credits"]:
            self.assertEqual(credit["availability"], "unavailable")
            self.assertIsNone(credit["route"])

    def test_expansion_refuses_a_row_it_cannot_expand(self):
        rows = [
            (54, b"| VE `alpha`, `beta` | A probe without the marker | evidence |"),
            (56, b"| VE `alpha`, `beta` | `qualified / no_reason_here` | evidence |"),
            (54, b"| VE gamma | `ve.analyze`, respectively | evidence |"),
            (54, b"not a matrix row"),
            (56, b"| VE `alpha` | `ready` | evidence |"),
        ]
        for line, row in rows:
            with self.subTest(row=row[:40]):
                expanded, found = expansion([(line, row)])
                self.assertEqual(expanded, [])
                self.assertEqual(codes_of(found), {"unexpanded_contract_row"})
                self.assertEqual(keys_of(found), {line})
                self.assertEqual({item["source"] for item in found}, {"excerpt"})


class TestExpansionRefusal(unittest.TestCase):
    def test_a_credited_line_carrying_a_foreign_surface_is_refused(self):
        row = b"| VE vserve `hello` | `unavailable / operation_probe_missing` | evidence |"
        expanded, found = expansion([(54, row)])
        self.assertEqual(expanded, [])
        self.assertEqual(codes_of(found), {"producer_mismatch"})
        self.assertEqual(keys_of(found), {("ve.vserve", None)})
        self.assertEqual({item["member"] for item in found}, {54})
        self.assertEqual({item["source"] for item in found}, {"excerpt"})

    def test_a_sixteen_name_expansion_is_refused_by_the_count(self):
        names = ", ".join(f"`probe{index}`" for index in range(16))
        routes = ", ".join(["`ve.probe`"] * 16)
        row = f"| VE vcore {names} | {routes}, respectively | evidence |".encode("utf-8")
        expanded, found = expansion([(54, row)])
        self.assertEqual(len(expanded), 16)
        self.assertEqual(codes_of(found), {"expansion_count_mismatch"})
        self.assertEqual({item["member"] for item in found}, {16})

    def test_a_reason_outside_the_two_credited_literals_is_refused(self):
        row = b"| VE vcore `analyze` | `unavailable / unmapped_native_operation` | evidence |"
        expanded, found = expansion([(54, row)])
        self.assertEqual(expanded, [])
        self.assertEqual(codes_of(found), {"unexpanded_contract_row"})
        self.assertEqual({item["member"] for item in found}, {"reason"})


class TestTranscriptionCredit(unittest.TestCase):
    def test_credited_rows_cite_only_the_two_lines(self):
        record = pinned()
        self.assertEqual(record["transcription"]["rows"], RECORDS)
        self.assertEqual(record["transcription"]["credited"], CREDITED)
        self.assertEqual(record["transcription"]["out_of_scope"], OUT_OF_SCOPE)
        for credit in record["credits"]:
            self.assertIsNotNone(credit["transcription_row"])
            self.assertEqual(
                CREDITED_LINES[credit["contract_line"]], credit["producer"]
            )

    def test_coordinates_dispositions_and_mappings_match_the_expansion(self):
        record = pinned()
        self.assertEqual(record["findings"], [])
        self.assertEqual(record["mismatch_count"], 0)
        self.assertEqual(record["scope"]["credited"], CREDITED)
        self.assertEqual(record["scope"]["out_of_scope"], OUT_OF_SCOPE)

    def test_rows_outside_the_two_lines_are_not_credited(self):
        files = disposable()
        header, rows = transcription_cells(files[TRANSCRIPTION])
        outside = [row for row in rows if row[0] not in ("54", "56")]
        self.assertEqual(len(outside), OUT_OF_SCOPE)
        self.assertIn("55", {row[0] for row in outside})
        self.assertIn(
            ["ve.visioncore", "describe"], [row[1:3] for row in outside]
        )
        recorded = {credit["native_name"] for credit in pinned()["credits"]}
        self.assertNotIn("annotate_marks", recorded)
        self.assertNotIn("regions_of", recorded)


class TestTranscriptionColumns(unittest.TestCase):
    """Each TSV-only column edit must be named from the transcription alone."""

    def tsv_only(self, column, value, code):
        key = ("ve.vserve", "hello")
        files = disposable()
        edit_transcription(files[TRANSCRIPTION], *key, column, value)
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {key})
        self.assertEqual(codes_of(record["findings"]), {code})
        self.assertEqual({item["source"] for item in record["findings"]}, {"transcription"})
        self.assertEqual(record["mismatch_count"], 1)
        self.assertEqual(record["catalogue"]["sha256"], CATALOGUE_SHA256)

    def test_a_tsv_only_availability_flip_is_reported(self):
        self.tsv_only("availability", "ready", "availability_mismatch")

    def test_a_tsv_only_reason_change_is_reported(self):
        self.tsv_only("reason", "unmapped_native_operation", "reason_mismatch")

    def test_a_tsv_only_route_verb_is_reported(self):
        self.tsv_only("route_verb", "ve.status", "route_mismatch")

    def test_a_tsv_only_extra_row_is_reported_and_never_credited(self):
        files = disposable()
        add_row(
            files[TRANSCRIPTION],
            ["54", "ve.vcore", "selftest", "unavailable", NO_ROUTE, "operation_probe_missing", NO_ROUTE],
        )
        record = read_copies(files)
        key = ("ve.vcore", "selftest")
        self.assertEqual(keys_of(record["findings"]), {key})
        self.assertEqual(codes_of(record["findings"]), {"unexpected_native_operation"})
        self.assertEqual({item["source"] for item in record["findings"]}, {"transcription"})
        self.assertNotIn(
            key, {(credit["producer"], credit["native_name"]) for credit in record["credits"]}
        )

    def test_a_tsv_only_duplicate_row_is_reported(self):
        files = disposable()
        duplicate_row(files[TRANSCRIPTION], "ve.vserve", "hello")
        record = read_copies(files)
        key = ("ve.vserve", "hello")
        self.assertEqual(keys_of(record["findings"]), {key})
        self.assertEqual(codes_of(record["findings"]), {"duplicate_native_operation"})
        self.assertEqual({item["source"] for item in record["findings"]}, {"transcription"})


class TestCatalogueCredit(unittest.TestCase):
    def test_credited_records_carry_the_keys_reasons_and_null_routes(self):
        record = pinned()
        self.assertEqual(record["catalogue"]["records"], RECORDS)
        self.assertEqual(record["catalogue"]["out_of_scope"], OUT_OF_SCOPE)
        for credit in record["credits"]:
            self.assertIsNotNone(credit["catalogue_index"])
        self.assertEqual(record["catalogue"]["recorded_sha256"], record["catalogue"]["recomputed_sha256"])

    def test_the_catalogue_is_read_not_rewritten(self):
        files = disposable()
        before = Path(files[CATALOGUE]).read_bytes()
        read_copies(files)
        self.assertEqual(Path(files[CATALOGUE]).read_bytes(), before)
        self.assertEqual(sha256(before), CATALOGUE_SHA256)

    def test_catalogue_records_outside_the_two_lines_are_not_credited(self):
        document = catalogue_of(git("cat-file", "blob", f"{PIN}:{CATALOGUE}"))
        credited = {(credit["producer"], credit["native_name"]) for credit in pinned()["credits"]}
        foreign = {
            (record["producer"], record["native_name"])
            for record in document["records"]
            if record["producer"] not in SCOPE_PRODUCERS
        }
        self.assertEqual(len(foreign), OUT_OF_SCOPE)
        self.assertEqual(credited & foreign, set())
        self.assertIn(("ve.visioncore", "describe"), foreign)

    def test_a_duplicated_catalogue_record_is_reported(self):
        files = disposable()
        path = Path(files[CATALOGUE])
        document = json.loads(path.read_bytes().decode("utf-8"))
        repeated = next(
            entry
            for entry in document["records"]
            if (entry["producer"], entry["native_name"]) == ("ve.vserve", "hello")
        )
        reseal(path, add_record(repeated))
        record = read_copies(files)
        key = ("ve.vserve", "hello")
        self.assertEqual(keys_of(record["findings"]), {key})
        self.assertEqual(codes_of(record["findings"]), {"duplicate_native_operation"})
        self.assertEqual({item["source"] for item in record["findings"]}, {"catalogue"})

    def test_an_unsealed_catalogue_edit_is_reported(self):
        files = disposable()
        path = Path(files[CATALOGUE])
        document = json.loads(path.read_bytes().decode("utf-8"))
        document["records"] = drop_alias("ve.vserve", "Describe")(document)["records"]
        path.write_bytes(json.dumps(document, indent=2, sort_keys=True).encode("utf-8"))
        record = read_copies(files)
        self.assertIn("catalogue_digest_mismatch", codes_of(record["findings"]))
        self.assertIn("missing_native_operation", codes_of(record["findings"], ("ve.vserve", "Describe")))

    def test_a_malformed_catalogue_record_is_refused(self):
        files = disposable()
        path = Path(files[CATALOGUE])
        document = json.loads(path.read_bytes().decode("utf-8"))
        del document["records"][0]["route"]
        path.write_bytes(json.dumps(document, indent=2, sort_keys=True).encode("utf-8"))
        with self.assertRaises(AssertionError):
            read_copies(files)


class TestCitedLineContrast(unittest.TestCase):
    def test_changing_hello_s_cited_line_is_reported_under_that_key(self):
        key = ("ve.vserve", "hello")
        for line in (54, 56 - 1):
            with self.subTest(line=line):
                files = disposable()
                path = Path(files[TRANSCRIPTION])
                before = transcription_cells(path)
                edit_cited_line(path, *key, line)
                after = transcription_cells(path)
                self.assertEqual(len(changed_cells(before, after)), 1)
                record = read_copies(files)
                self.assertEqual(keys_of(record["findings"]), {key})
                self.assertIn("cited_line_mismatch", codes_of(record["findings"], key))
                self.assertEqual(
                    {item["label"] for item in record["findings"]}, {"ve.vserve/hello"}
                )
                self.assertEqual(record["mismatch_count"], 1)
                self.assertEqual(
                    {item["member"] for item in record["findings"]}, {56}
                )
                self.assertEqual(record["catalogue"]["recorded_sha256"], record["catalogue"]["recomputed_sha256"])

    def test_moving_a_credited_name_out_of_the_lines_is_reported_under_that_key(self):
        files = disposable()
        path = Path(files[TRANSCRIPTION])
        header, rows = transcription_cells(path)
        for row in rows:
            if row[1:3] == ["ve.vserve", "status"]:
                row[0] = "57"
        write_rows(path, header, rows)
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vserve", "status")})
        self.assertEqual(record["mismatch_count"], 1)


class TestAliasOmission(unittest.TestCase):
    def omission(self):
        files = disposable()
        drop_row(files[TRANSCRIPTION], "ve.vserve", "Describe")
        reseal(files[CATALOGUE], drop_alias("ve.vserve", "Describe"))
        return files

    def test_removing_describe_from_both_copies_is_exposed_by_the_excerpt(self):
        key = ("ve.vserve", "Describe")
        files = self.omission()
        document = json.loads(Path(files[CATALOGUE]).read_bytes().decode("utf-8"))
        self.assertEqual(
            document["inventory_sha256"], canonical_sha256(document["records"])
        )
        self.assertNotIn(key, {(r["producer"], r["native_name"]) for r in document["records"]})
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {key})
        self.assertEqual(
            codes_of(record["findings"], key), {"missing_native_operation"}
        )
        self.assertEqual(
            {item["source"] for item in record["findings"]}, {"transcription", "catalogue"}
        )
        self.assertEqual(
            {item["label"] for item in record["findings"]}, {"ve.vserve/Describe"}
        )
        self.assertEqual({item["member"] for item in record["findings"]}, {56})
        self.assertEqual(record["mismatch_count"], 2)
        self.assertNotIn(
            "catalogue_digest_mismatch", codes_of(record["findings"])
        )
        self.assertIn(("ve.vserve", "describe"), {
            (credit["producer"], credit["native_name"]) for credit in record["credits"]
        })
        credit = next(
            credit for credit in record["credits"] if credit["native_name"] == "Describe"
        )
        self.assertIsNone(credit["transcription_row"])
        self.assertIsNone(credit["catalogue_index"])

    def test_case_folding_would_hide_the_alias_omission(self):
        files = self.omission()
        record = read_copies(files)
        self.assertEqual(record["mismatch_count"], 2)
        document = json.loads(Path(files[CATALOGUE]).read_bytes().decode("utf-8"))
        catalogue_folded = folded(
            [
                {"producer": record["producer"], "native_name": record["native_name"]}
                for record in document["records"]
            ]
        )
        transcription_folded = folded(
            [
                {"producer": row[1], "native_name": row[2]}
                for row in transcription_cells(files[TRANSCRIPTION])[1]
            ]
        )
        self.assertEqual(catalogue_folded[("ve.vserve", "describe")], ["describe"])
        self.assertEqual(transcription_folded[("ve.vserve", "describe")], ["describe"])
        self.assertEqual(
            {name for name in catalogue_folded[("ve.vserve", "describe")] if name == "Describe"},
            set(),
        )
        self.assertEqual(
            sorted(
                credit["native_name"]
                for credit in record["credits"]
                if credit["native_name"].lower() == "describe"
            ),
            ["Describe", "describe"],
        )

    def test_removing_the_lowercase_spelling_is_reported_under_the_lowercase_key(self):
        files = disposable()
        drop_row(files[TRANSCRIPTION], "ve.vserve", "describe")
        reseal(files[CATALOGUE], drop_alias("ve.vserve", "describe"))
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vserve", "describe")})
        self.assertEqual(
            codes_of(record["findings"], ("ve.vserve", "describe")),
            {"missing_native_operation"},
        )
        self.assertIn(
            ("ve.vserve", "Describe"),
            {(credit["producer"], credit["native_name"]) for credit in record["credits"]},
        )


class TestDispositionContrast(unittest.TestCase):
    def test_a_promoted_row_is_reported_even_when_both_copies_agree(self):
        key = ("ve.vserve", "hello")
        for column, code in {
            "availability": "availability_mismatch",
            "reason": "reason_mismatch",
        }.items():
            with self.subTest(column=column):
                files = disposable()
                edit_transcription(files[TRANSCRIPTION], *key, column, "ready")
                reseal(
                    files[CATALOGUE],
                    edit_record("ve.vserve", "hello", availability="ready", reason=None),
                )
                record = read_copies(files)
                self.assertEqual(keys_of(record["findings"]), {key})
                self.assertEqual(
                    {
                        item["code"]
                        for item in record["findings"]
                        if item["source"] == "transcription"
                    },
                    {code},
                )
                self.assertEqual(
                    {
                        item["code"]
                        for item in record["findings"]
                        if item["source"] == "catalogue"
                    },
                    {"availability_mismatch", "reason_mismatch"},
                )
                self.assertEqual(record["mismatch_count"], 3)
                self.assertEqual(record["catalogue"]["recorded_sha256"], record["catalogue"]["recomputed_sha256"])

    def test_a_changed_reason_is_reported(self):
        files = disposable()
        reseal(files[CATALOGUE], edit_record(
            "ve.vserve", "ping", reason="operation_probe_missing"
        ))
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vserve", "ping")})
        self.assertEqual(
            codes_of(record["findings"]), {"reason_mismatch"}
        )

    def test_a_route_on_a_denied_row_is_reported(self):
        files = disposable()
        reseal(files[CATALOGUE], edit_record(
            "ve.vserve",
            "status",
            route={"verb": "ve.status", "mode": "live"},
        ))
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vserve", "status")})
        self.assertEqual(codes_of(record["findings"]), {"route_mismatch"})

    def test_a_changed_planned_mapping_is_reported(self):
        files = disposable()
        edit_transcription(
            files[TRANSCRIPTION], "ve.vcore", "pipeline.analyze", "planned_sdk_verb", "ve.pack"
        )
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vcore", "pipeline.analyze")})
        self.assertEqual(codes_of(record["findings"]), {"planned_route_mismatch"})
        self.assertEqual(
            {item["member"] for item in record["findings"]}, {"ve.analyze"}
        )

    def test_an_extra_credited_name_is_reported(self):
        files = disposable()
        reseal(files[CATALOGUE], add_record(
            {
                "producer": "ve.vcore",
                "native_name": "selftest",
                "availability": "unavailable",
                "reason": "operation_probe_missing",
                "route": None,
            }
        ))
        record = read_copies(files)
        self.assertEqual(keys_of(record["findings"]), {("ve.vcore", "selftest")})
        self.assertEqual(codes_of(record["findings"]), {"unexpected_native_operation"})

    def test_a_foreign_producer_on_a_credited_line_is_reported(self):
        files = disposable()
        edit_transcription(
            files[TRANSCRIPTION], "ve.vserve", "reap", "producer", "ve.memory"
        )
        record = read_copies(files)
        self.assertEqual(
            keys_of(record["findings"]), {("ve.memory", "reap"), ("ve.vserve", "reap")}
        )
        self.assertIn("producer_mismatch", codes_of(record["findings"]))
        self.assertIn("missing_native_operation", codes_of(record["findings"]))


class TestNoLiveCredit(unittest.TestCase):
    def test_the_live_gates_are_recorded_as_absent(self):
        self.assertEqual(
            pinned()["live"],
            {
                "pooled_lease": "AUSENTE",
                "retained_native_run": "AUSENTE",
                "per_operation_probe": "AUSENTE",
                "pooled_route": "unavailable / pooled_route_requires_in_process_ve",
            },
        )

    def test_no_credit_is_ready_and_no_credit_carries_a_route(self):
        record = pinned()
        self.assertEqual(
            {credit["availability"] for credit in record["credits"]}, {"unavailable"}
        )
        self.assertEqual({credit["route"] for credit in record["credits"]}, {None})
        self.assertNotIn("ready", {credit["availability"] for credit in record["credits"]})

    def test_the_catalogue_grants_no_live_route_within_the_two_rows(self):
        document = catalogue_of(git("cat-file", "blob", f"{PIN}:{CATALOGUE}"))
        scoped = [
            record
            for record in document["records"]
            if record["producer"] in SCOPE_PRODUCERS
        ]
        self.assertEqual(len(scoped), CREDITED)
        for record in scoped:
            self.assertIsNone(record["route"])
            self.assertEqual(record["availability"], "unavailable")

    def test_the_readback_digest_covers_only_the_credited_rows(self):
        record = pinned()
        self.assertEqual(record["readback_digest"], canonical_sha256(record["credits"]))
        self.assertEqual(len(record["credits"]), CREDITED)
        self.assertRegex(record["readback_digest"], r"\A[0-9a-f]{64}\Z")
        self.assertNotEqual(record["readback_digest"], CATALOGUE_SHA256)


def readback_command(argv):
    """The pinned readback, or None for a refused argument list."""
    if argv == ["--readback"]:
        return pinned()
    return None


def main(argv):
    if not argv:
        unittest.main(verbosity=2)
        return
    record = readback_command(argv)
    if record is None:
        print(REFUSAL, file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(record, indent=1, sort_keys=True))
    raise SystemExit(0 if record["mismatch_count"] == 0 else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
