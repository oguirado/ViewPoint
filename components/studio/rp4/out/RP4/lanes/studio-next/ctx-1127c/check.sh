#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
cd -P -- "$(dirname -- "$0")"
exec python3 -I -B - "$@" <<'PY'
import hashlib
import json
from pathlib import Path
import re
import sys


CITATION = re.compile(r"\]\(<?([^<>\n]+?)#L([1-9][0-9]*)>?\)")
REPORT = "CONTEXT_1127C.md"
PAYLOADS = {REPORT, "RESULT.md", "check.sh"}
SECTIONS = (
    "Mandate and current state",
    "Capability by production stage",
    "Incumbent evidence and acceptance",
    "Episode or short production",
    "Reuse and personal Drive delivery",
    "Costs, times and scheduling evidence",
    "Near-term sequencing for Astra",
    "Source boundaries",
)


class GateError(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise GateError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_report(data, expected, byte_limit):
    require(len(data) <= byte_limit, "report_byte_limit")
    require(digest(data) == expected, "report_digest_mismatch")
    report = data.decode("utf-8")
    headings = tuple(re.findall(r"^## (.+)$", report, re.M))
    require(headings == SECTIONS, "report_sections_missing_or_reordered")
    require("AUSENTE" in report and "[MEASURED]" in report, "missing_evidence_markers")
    return set(CITATION.findall(report))


def verify_manifest():
    manifest = json.loads(Path("MANIFEST.json").read_text())
    require(manifest["unit"] == "SN-CTX-1127C", "wrong_unit")
    require(manifest["report_byte_limit"] == 40_000, "wrong_byte_limit")
    require(set(manifest["files"]) == PAYLOADS, "wrong_payload_roster")

    report = Path(REPORT).read_bytes()
    citations = verify_report(report, manifest["files"][REPORT]["sha256"], 40_000)

    for name, pin in manifest["files"].items():
        path = Path(name)
        require(path.is_file() and not path.is_symlink(), f"invalid_payload:{name}")
        data = path.read_bytes()
        require(len(data) == pin["bytes"] and digest(data) == pin["sha256"],
                f"payload_pin_mismatch:{name}")

    pins = manifest["input_pins"]
    source_lines = {}
    for name, pin in pins.items():
        path = Path(name)
        require(str(path.resolve(strict=True)) == pin["realpath"],
                f"source_realpath_mismatch:{name}")
        data = path.read_bytes()
        require(len(data) == pin["bytes"] and digest(data) == pin["sha256"],
                f"source_pin_mismatch:{name}")
        source_lines[name] = data.count(b"\n") + bool(data and not data.endswith(b"\n"))

    require(citations, "empty_citation_set")
    require(len(citations) == manifest["unique_citation_count"], "citation_count_mismatch")
    for name, number in sorted(citations):
        require(name in source_lines and int(number) <= source_lines[name],
                f"invalid_citation:{name}:{number}")

    return report, manifest


def refusal(reason, retry_when, next_command, rc):
    print(json.dumps({"reason": reason, "retry_when": retry_when,
                      "next_command": next_command}, sort_keys=True))
    return rc


def main(args):
    if args not in (["positive"], ["negative"]):
        return refusal("invalid_mode", "when a valid mode is selected",
                       "./check.sh positive", 2)
    try:
        report, manifest = verify_manifest()
        if args == ["positive"]:
            print(json.dumps({
                "result": "PASS",
                "report_bytes": len(report),
                "unique_citations": manifest["unique_citation_count"],
                "input_pins": len(manifest["input_pins"]),
            }, sort_keys=True))
            return 0

        original = b"Studio replan context"
        require(report.count(original) == 1, "negative_fixture_anchor")
        changed = report.replace(original, b"Studio Replan context", 1)
        require(changed != report and len(changed) == len(report), "negative_fixture_invalid")
        try:
            verify_report(changed, manifest["files"][REPORT]["sha256"], 40_000)
        except GateError as exc:
            require(str(exc) == "report_digest_mismatch", "negative_wrong_rejection")
            return refusal("report_digest_mismatch", "with the original pinned report",
                           "./check.sh positive", 1)
        raise GateError("negative_accepted")
    except (GateError, OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        return refusal(f"harness:{exc}", "after repairing the input or manifest",
                       "./check.sh positive", 2)


sys.exit(main(sys.argv[1:]))
PY
