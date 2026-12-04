"""Check vp.meas.row.v0 streams against their sealed run, without modifying them.

The manifest has status, files and env members. The files object maps paths
relative to the run directory to objects with sha256 and rows members.
Each row is compact, LF-terminated UTF-8 JSON with sorted object keys.
Integer tokens are exact and float tokens use JCS-style number formatting.
"""

import argparse
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys


SCHEMA = "vp.meas.row.v0"
COMMON = {
    "schema": str, "component": str, "run_id": str, "seq": int,
    "t_mono_ns": int, "clock": str, "pid": int, "build": str, "kind": str,
}
HARNESS = dict.fromkeys(("pair_id", "arm", "order", "block"), str)
KIND_FIELDS = {
    "run_open": {"argv_sha256": str, "config_sha256": str},
    "run_close": {"rows": int, "status": str},
    "span": {"name": str, "dur_ns": int},
    "counter": {"name": str, "value": (int, float)},
    "gauge": {"name": str, "value": (int, float), "unit": str},
    "censored": {"name": str, "reason": str},
}
SPAN_OPTIONAL = {"bytes": int, "items": int}
CORR_KEYS = {"capsule_id", "incarnation", "proposal_id", "desk_run_id", "lane"}
CORR_KINDS = {"span", "counter", "gauge", "censored"}
DERIVED = {"p50", "p95", "p99", "mean", "avg", "rate"}
SHA256 = re.compile(r"[0-9a-fA-F]{64}")
BUILD_HASH = re.compile(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?")
KEY_PREFIX = re.compile(r"(?<![A-Za-z0-9])(?:sk-|AKIA|ghp_)")
MIN_KEY_TOKEN = 32
BASE64_STANDARD = re.compile(r"[A-Za-z0-9+/]+={0,2}")
BASE64_URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")
INVALID_JSON = object()


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    code: str
    detail: str


class InputError(Exception):
    """A missing or ambiguous input for the checker."""


class NonFinite(ValueError):
    """A JSON number without a finite Python representation."""


def canonical_float(value):
    if value == 0:
        return "0"
    number = Decimal(repr(value))
    if -6 <= number.adjusted() < 21:
        fixed = format(number, "f")
        return fixed.rstrip("0").rstrip(".") if "." in fixed else fixed
    mantissa, exponent = format(number, "e").split("e")
    return f"{mantissa.rstrip('0').rstrip('.')}e{int(exponent):+d}"


def canonical_json(value):
    if isinstance(value, dict):
        return "{" + ",".join(
            canonical_json(key) + ":" + canonical_json(value[key]) for key in sorted(value)
        ) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(canonical_json, value)) + "]"
    if isinstance(value, float):
        return canonical_float(value)
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_nonfinite(_):
    raise NonFinite


def finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise NonFinite
    return value


def parse_json(raw, report, *, jsonl=False):
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_nonfinite,
            parse_float=finite_float,
        )
        encoded = canonical_json(value).encode("utf-8")
    except NonFinite:
        report("JSON_NONFINITE", "JSON numbers must be finite")
        return INVALID_JSON
    except (ValueError, RecursionError):
        report("JSON_INVALID", "invalid UTF-8 JSON or duplicate object member")
        return INVALID_JSON
    if jsonl and raw != encoded + b"\n":
        report("JSON_NONCANONICAL", "expected compact, LF-terminated canonical JSON")
    return value


def has_aligned_suffix(token, separators, last_marker):
    # Test only aligned starts that leave room for the minimum length and
    # retain the Base64 marker. Avoid copying suffixes of long strings.
    last_start = min(len(token) - MIN_KEY_TOKEN, last_marker)
    return any(
        start == 0 or token[start - 1] in separators
        for start in range(len(token) % 4, last_start + 1, 4)
    )


def has_key_like_value(value):
    """Scan URL-safe segments and explicitly marked standard Base64 separately."""
    if KEY_PREFIX.search(value):
        return True
    for match in BASE64_URL.finditer(value):
        token = match.group()
        if len(token) < MIN_KEY_TOKEN:
            continue
        if token.endswith("="):
            if has_aligned_suffix(token, "-_", len(token) - 1):
                return True
        elif (
            any(char.isupper() for char in token)
            and any(char.islower() for char in token)
            and any(char.isdigit() for char in token)
        ):
            return True

    # A slash may belong to Base64 or separate path components. Require
    # '+' or padding in the same aligned suffix before joining across it.
    for match in BASE64_STANDARD.finditer(value):
        token = match.group()
        last_marker = max(token.rfind("+"), token.rfind("="))
        if has_aligned_suffix(token, "/", last_marker):
            return True
    return False


def check_content(value, report, *, manifest=False):
    """Check all JSON member names and string values, with digest exemptions."""
    found = set()

    def check_string(item, *, digest=False, stream_path=False):
        if "/home/" in item:
            found.add("HOME_PATH")
        parts = item.split("/") if stream_path else (item,)
        if not digest and any(has_key_like_value(part) for part in parts):
            found.add("KEY_LIKE")

    pending = [((), value)]
    while pending:
        path, item = pending.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                if key in DERIVED:
                    found.add("DERIVED_FIELD")
                check_string(key, stream_path=manifest and path == ("files",))
                pending.append(((*path, key), child))
        elif isinstance(item, list):
            pending.extend(((*path, index), child) for index, child in enumerate(item))
        elif isinstance(item, str):
            if manifest:
                digest = (
                    len(path) == 3 and path[0] == "files" and path[2] == "sha256"
                    and SHA256.fullmatch(item)
                ) or (
                    len(path) == 2 and path[0] == "env" and path[1].startswith("VP_MEAS_")
                    and BUILD_HASH.fullmatch(item)
                )
            else:
                digest = (
                    path == ("build",) and BUILD_HASH.fullmatch(item)
                    or path in (("argv_sha256",), ("config_sha256",)) and SHA256.fullmatch(item)
                )
            check_string(item, digest=digest)

    details = {
        "DERIVED_FIELD": "derived metric member is forbidden",
        "HOME_PATH": "a string contains a private home path",
        "KEY_LIKE": "a string contains a key-like token",
    }
    for code in sorted(found):
        report(code, details[code])


def check_corr(corr, kind, report):
    if kind not in CORR_KINDS:
        report("CORR_POSITION", "corr is only allowed on span, counter, gauge and censored rows")
        return
    if not isinstance(corr, dict):
        report("CORR_TYPE", "corr must be an object")
        return
    if not corr:
        report("CORR_EMPTY", "omit corr when no correlation values are available")
        return
    if corr.keys() - CORR_KEYS - DERIVED:
        report("CORR_KEY", "corr contains an unknown member")
    for key in sorted(corr.keys() & CORR_KEYS):
        value = corr[key]
        if key == "incarnation":
            valid = type(value) is int and value >= 0
        else:
            valid = isinstance(value, str) and 1 <= len(value.encode("utf-8")) <= 128
        if not valid:
            report("CORR_VALUE", f"invalid {key} value")
        elif key == "lane" and value not in ("cli", "mcp"):
            report("CORR_LANE", "lane must be cli or mcp")


def check_fields(row, kind, component, run_id, report):
    required = COMMON | KIND_FIELDS.get(kind, {})
    optional = HARNESS | (SPAN_OPTIONAL if kind == "span" else {})
    missing = required.keys() - row.keys()
    extra = row.keys() - required.keys() - optional.keys() - {"corr"} - DERIVED
    if missing:
        report("ROW_FIELDS", "missing required members: " + ", ".join(sorted(missing)))
    # A kind without a known schema has no defined set of permitted extras.
    if kind in KIND_FIELDS and extra:
        report("ROW_FIELDS", "row contains unexpected members")
    for field, expected in (required | optional).items():
        types = expected if isinstance(expected, tuple) else (expected,)
        if field in row and type(row[field]) not in types:
            report("ROW_TYPE", f"invalid type for {field}")
    for field in ("component", "run_id", "name", "unit", *HARNESS):
        if row.get(field) == "":
            report("ROW_VALUE", f"{field} must not be empty")
    for field in ("pid", "t_mono_ns", "dur_ns", "bytes", "items"):
        value = row.get(field)
        minimum = 1 if field == "pid" else 0
        if type(value) is int and value < minimum:
            report("ROW_VALUE", f"{field} must be at least {minimum}")
    if isinstance(row.get("build"), str) and not BUILD_HASH.fullmatch(row["build"]):
        report("ROW_HASH", "build must be a full Git object ID")

    if isinstance(row.get("schema"), str) and row["schema"] != SCHEMA:
        report("ROW_SCHEMA", f"schema must be {SCHEMA}")
    for field, expected in (("component", component), ("run_id", run_id)):
        if isinstance(row.get(field), str) and row[field] != expected:
            report("ROW_IDENTITY", f"{field} must match the stream path")
    if isinstance(row.get("clock"), str) and row["clock"] != "monotonic":
        report("CLOCK_INVALID", "clock must be monotonic")

    if kind == "run_open":
        for field in ("argv_sha256", "config_sha256"):
            if isinstance(row.get(field), str) and not SHA256.fullmatch(row[field]):
                report("ROW_HASH", f"{field} must be a SHA-256 digest")
    if kind == "run_close" and isinstance(row.get("status"), str):
        if row["status"] not in ("ok", "error", "killed"):
            report("RUN_STATUS", "run_close status must be ok, error or killed")
    if kind == "censored" and isinstance(row.get("reason"), str):
        if row["reason"] not in ("timeout", "drop", "backpressure"):
            report("CENSORED_REASON", "reason must be timeout, drop or backpressure")
    if "corr" in row:
        check_corr(row["corr"], kind, report)


def open_regular(path):
    # Open only the selected artifacts. In particular, do not follow a link
    # or block waiting for a writer on a named pipe.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise InputError("expected a regular manifest or JSONL file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def check_stream(path, report):
    sha = hashlib.sha256()
    counters = {}
    last_time = None
    last_kind = None
    last_rows = None
    count = 0

    with open_regular(path) as stream:
        for line, raw in enumerate(stream, start=1):
            def at_line(code, detail):
                report(line, code, detail)

            count = line
            sha.update(raw)
            if last_kind == "run_close":
                report(line - 1, "RUN_CLOSE", "run_close must be the last row")
            last_kind = None
            last_rows = None
            row = parse_json(raw, at_line, jsonl=True)
            if row is INVALID_JSON:
                continue
            check_content(row, at_line)
            if not isinstance(row, dict):
                at_line("ROW_TYPE", "row must be an object")
                continue

            raw_kind = row.get("kind")
            kind = raw_kind if isinstance(raw_kind, str) else ""
            if isinstance(raw_kind, str) and kind not in KIND_FIELDS:
                at_line("KIND_UNKNOWN", "unknown row kind")
            last_kind = kind
            if kind != "run_open" and line == 1:
                at_line("RUN_OPEN", "first row must be run_open")
            if kind == "run_open" and line != 1:
                at_line("RUN_OPEN", "run_open must be the first row")
            if kind == "run_close":
                last_rows = row.get("rows")
            check_fields(row, kind, path.parent.name, path.stem, at_line)

            seq = row.get("seq")
            if type(seq) is int and seq != line - 1:
                at_line("SEQ_GAP", f"expected seq {line - 1}")
            monotonic_time = row.get("t_mono_ns")
            if type(monotonic_time) is int:
                if last_time is not None and monotonic_time < last_time:
                    at_line("TIME_DECREASE", "t_mono_ns decreased")
                last_time = monotonic_time

            if kind == "counter":
                pid, name, value = row.get("pid"), row.get("name"), row.get("value")
                if type(pid) is int and isinstance(name, str) and type(value) in (int, float):
                    key = (pid, name)
                    if key in counters and value < counters[key]:
                        at_line("COUNTER_DECREASE", "counter decreased for the same pid and name")
                    counters[key] = value

    if count == 0:
        report(1, "RUN_OPEN", "first row must be run_open")
    if count == 0 or last_kind not in (None, "run_close"):
        report(max(count, 1), "RUN_CLOSE", "last row must be run_close")
    if type(last_rows) is int and last_rows != count:
        report(count, "ROWS_MISMATCH", f"run_close.rows must equal the row count ({count})")
    return sha.hexdigest(), count


def check_manifest(path, streams, report, *, expected_run_id):
    with open_regular(path) as handle:
        manifest = parse_json(handle.read(), report)
    if manifest is INVALID_JSON:
        return
    check_content(manifest, report, manifest=True)
    if not isinstance(manifest, dict):
        report("MANIFEST_FIELDS", "manifest must be an object")
        return
    keys = {"status", "files", "env"}
    if keys - manifest.keys() or manifest.keys() - keys - DERIVED:
        report("MANIFEST_FIELDS", "manifest members must be status, files and env")
    if "status" in manifest and manifest["status"] != "CLOSED":
        report("MANIFEST_STATUS", "manifest status must be CLOSED")
    if "env" in manifest:
        env = manifest["env"]
        if not isinstance(env, dict) or any(
            not key.startswith("VP_MEAS_") or not isinstance(value, str)
            for key, value in env.items()
        ):
            report("MANIFEST_ENV", "env must map VP_MEAS_ keys to strings")
    if "files" not in manifest:
        return
    files = manifest["files"]
    run_ids = {Path(name).stem for name in streams}
    if not isinstance(files, dict) or not streams or files.keys() != streams.keys():
        report("MANIFEST_FILES", "files must list every component stream and no other paths")
    elif len(run_ids) != 1 or expected_run_id is not None and expected_run_id not in run_ids:
        report("MANIFEST_FILES", "component streams must belong to the same sealed run")
    if not isinstance(files, dict):
        return
    for name in sorted(files.keys() & streams.keys()):
        entry = files[name]
        if not isinstance(entry, dict) or entry.keys() - DERIVED != {"sha256", "rows"}:
            report("MANIFEST_FIELDS", f"invalid seal entry for {safe_label(name)}")
            continue
        expected, count = streams[name]
        digest, rows = entry["sha256"], entry["rows"]
        if not isinstance(digest, str) or digest.lower() != expected:
            report("MANIFEST_SHA", f"sha256 mismatch for {safe_label(name)}")
        if type(rows) is not int or rows != count:
            report("MANIFEST_ROWS", f"row count mismatch for {safe_label(name)}")


def safe_label(name):
    if "/home/" in name or any(has_key_like_value(part) for part in name.split("/")):
        return "<redacted>"
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in name)


def check_run(run_dir, manifest, findings):
    components = sorted(run_dir.iterdir())
    expected_run_id = None
    if manifest is None:
        candidates = [path for path in components if path.name.endswith(".manifest.json")]
        if len(candidates) != 1:
            raise InputError("expected one <run_id>.manifest.json or an explicit --manifest")
        manifest, = candidates
        expected_run_id = manifest.name.removesuffix(".manifest.json")

    streams = {}
    for component in components:
        if component.is_symlink():
            raise InputError("run directory entries must not be symbolic links")
        if not component.is_dir():
            continue
        for path in sorted(component.iterdir()):
            if path.is_symlink() or path.suffix != ".jsonl" or not path.is_file():
                raise InputError("component directories may contain only regular JSONL files")
            name = path.relative_to(run_dir).as_posix()
            label = safe_label(name)

            def report(line, code, detail):
                findings.append(Finding(label, line, code, detail))

            streams[name] = check_stream(path, report)

    def report_manifest(code, detail):
        findings.append(Finding(safe_label(manifest.name), 1, code, detail))

    check_manifest(manifest, streams, report_manifest, expected_run_id=expected_run_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--manifest", type=Path, help="override the seal path (relative to cwd)")
    parser.add_argument("--json", action="store_true", help="emit machine-readable findings")
    args = parser.parse_args(argv)
    findings = []
    try:
        check_run(args.run_dir, args.manifest, findings)
        exit_code = 1 if findings else 0
    except (InputError, OSError) as exc:
        detail = str(exc) if isinstance(exc, InputError) else exc.strerror
        print(f"sink_check: {detail}", file=sys.stderr)
        exit_code = 2
    if args.json:
        print(json.dumps({"ok": exit_code == 0, "findings": [asdict(item) for item in findings]}))
    else:
        for item in findings:
            print(f"{item.file}:{item.line}: {item.code} {item.detail}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
