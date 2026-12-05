"""Check a sealed measurement run against its registered stream roster."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from engine.contract.events import _canonical
from engine.upstream.meas_ingest import (
    SinkRefusal,
    _check_run,
    _emit_refusal,
    _refusal_payload,
    _resolve_parent,
    _write_summary,
    ingest_run,
)


_REGISTRY = Path(__file__).with_name("registry.jsonl")


def _unique_object(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("duplicate JSON member")
        row[key] = value
    return row


def _read_registry(path):
    roster = {}
    try:
        with path.open(encoding="utf-8") as handle:
            lines = list(handle)
    except (OSError, ValueError):
        raise ValueError("cannot read registry") from None
    for line_no, line in enumerate(lines, 1):
        try:
            row = json.loads(line, object_pairs_hook=_unique_object)
            component = row["component"]
            runs = row["expected_in_runs"]
            if (
                not isinstance(component, str) or not component or component == "ABSENT"
                or component in roster or not isinstance(runs, list)
                or any(not isinstance(run, str) or not run or run == "ABSENT" for run in runs)
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            raise ValueError(f"invalid or duplicate registration on line {line_no}") from None
        roster[component] = set(runs)
    return roster


def _conformance(run_dir, manifest, registry):
    receipt = {
        "ok": False,
        "findings": [],
        "summary_sha256": None,
        "unregistered_streams": [],
        "missing_streams": [],
    }
    findings = receipt["findings"]
    try:
        root = _resolve_parent(run_dir)
        seal = None if manifest is None else _resolve_parent(manifest)
        _check_run(root, seal)
        _, summary = ingest_run(run_dir, manifest=manifest)
    except SinkRefusal as exc:
        findings.extend(exc.findings or ({"code": "SINK_REFUSED", "detail": str(exc)},))
        return receipt
    except (OSError, RuntimeError, ValueError):
        findings.append({"code": "SINK_REFUSED", "detail": "sink_input_unavailable"})
        return receipt

    receipt["summary_sha256"] = sha256((_canonical(summary) + "\n").encode("utf-8")).hexdigest()
    try:
        roster = _read_registry(registry)
    except ValueError as exc:
        findings.append({"code": "REGISTRY_INVALID", "detail": str(exc)})
        return receipt

    run_id = summary["run_id"]
    observed = {stream["component"] for stream in summary["components"]}
    expected = {component for component, runs in roster.items() if run_id in runs}
    unregistered = sorted(observed - roster.keys())
    missing = sorted(expected - observed)
    if not expected:
        findings.append({"code": "EXPECTED_ROSTER_ABSENT"})
    findings.extend({"code": "UNREGISTERED_STREAM", "stream": name} for name in unregistered)
    findings.extend({"code": "MISSING_STREAM", "stream": name} for name in missing)
    receipt.update(ok=not findings, unregistered_streams=unregistered, missing_streams=missing)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--registry", type=Path, default=_REGISTRY)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        out = args.out.parent.resolve(strict=True) / args.out.name
        root = args.run_dir.resolve()
        inputs = [path.resolve() for path in (args.manifest, args.registry) if path is not None]
        if (
            out.is_symlink() or out.is_dir()
            or out.is_relative_to(root) or root.is_relative_to(out) or out in inputs
        ):
            raise ValueError
        receipt = _conformance(args.run_dir, args.manifest, args.registry)
        _write_summary(out, receipt)
    except (OSError, RuntimeError, ValueError):
        next_argv = [sys.executable, "-B", "-m", "kit.conformance", str(args.run_dir)]
        if args.manifest is not None:
            next_argv += ["--manifest", str(args.manifest)]
        if str(args.registry) != str(_REGISTRY):
            next_argv += ["--registry", str(args.registry)]
        next_argv += ["--out", str(args.out)]
        _emit_refusal(_refusal_payload(
            "receipt_output_unavailable_or_overlaps_input",
            next_argv=next_argv, retry_on="output_path_changed",
        ))
        return 1
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
