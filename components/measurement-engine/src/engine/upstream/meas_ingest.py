"""Admit a sealed vp.meas.row.v0 run and project its measurement evidence."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import time_ns

from engine.contract.events import _canonical, _digest, _validate_projection, make_event
from engine.custody.archive import ArchiveError, _open_export, _safe_path
from engine.upstream.adapters import Ingestion, SourceBinding


_CHECKER = Path(__file__).resolve().parents[3] / "tools" / "sink_check.py"


class SinkRefusal(ValueError):
    """The whole run was refused. Findings are those returned by sink_check."""

    def __init__(self, reason, findings=()):
        super().__init__(reason)
        self.findings = tuple(findings)
        self.codes = tuple(dict.fromkeys(finding["code"] for finding in self.findings))


def _check_run(root, manifest):
    command = [sys.executable, "-I", "-B", str(_CHECKER), "--json", str(root)]
    if manifest is not None:
        command.extend(("--manifest", str(manifest)))
    try:
        result = subprocess.run(command, capture_output=True, check=False)
        report = json.loads(result.stdout)
    except (OSError, ValueError, RecursionError):
        raise SinkRefusal("sink_check_result_unavailable") from None

    findings = report.get("findings") if isinstance(report, dict) else None
    if not isinstance(findings, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("code"), str) for item in findings
    ):
        raise SinkRefusal("sink_check_result_invalid")
    if result.returncode != 0 or report.get("ok") is not True or findings:
        raise SinkRefusal("sink_check_refused", findings)


def _file_stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _admitted_manifest(root, manifest):
    # Keep a reference to the original seal while the checker opens by path.
    # Bind the bytes used for projection to that checked seal and its stream hashes.
    with ExitStack() as stack:
        try:
            if manifest is None:
                candidates = [path for path in root.iterdir() if path.name.endswith(".manifest.json")]
                if len(candidates) != 1:
                    _check_run(root, None)
                    raise SinkRefusal("manifest_selection_changed")
                seal_path, = candidates
            else:
                seal_path = manifest
            _safe_path(seal_path)
        except OSError:
            _check_run(root, manifest)
            raise

        try:
            original, initial = stack.enter_context(_open_export(seal_path))
        except (ArchiveError, OSError):
            _check_run(root, manifest)
            raise
        _check_run(root, manifest)
        with _open_export(seal_path) as (handle, current):
            encoded = handle.read()
            stamp = _file_stamp(initial)
            if any(_file_stamp(info) != stamp for info in (
                current, os.fstat(handle.fileno()), os.fstat(original.fileno()),
            )):
                raise SinkRefusal("manifest_changed_during_admission")
    return encoded


def _resolve_parent(path):
    path = Path(path)
    _safe_path(Path(os.path.abspath(path)))
    # Resolve symlinks before interpreting ".." and preserve ordinary leaf names.
    parent = path.parent.resolve()
    return _safe_path(parent.parent if path.name == ".." else parent / path.name)


def _measurement_event(row, digest, line_no, offset, length, ingested_at_utc):
    binding = SourceBinding(row["build"])
    missing_corr = row["kind"] == "span" and "corr" not in row
    event = make_event(
        kind="tool_observed", producer=row["component"], producer_version=binding.producer_version,
        native_schema=row["schema"],
        native_key=(row["run_id"], row["component"], row["seq"]), native_row=row,
        closed=True, attribution_grade="partial" if missing_corr else "exact",
        attribution_reason="missing_sink_correlation" if missing_corr else None,
        ingested_at_utc=ingested_at_utc, source_digest=digest, source_line=line_no,
        source_byte_range=(offset, offset + length),
    )
    # The common envelope has a fixed projection allowlist. Extend only sink
    # events, keeping native names, types and units together with their origin.
    envelope = event.as_dict()
    del envelope["ingested_at_utc"]
    fields = {"measurement": row}
    origins = {**envelope["field_origins"], "measurement": {"grade": "observed"}}
    observed = envelope["observed_at_utc"]
    _validate_projection({"observed_at_utc": observed, **fields}, origins)
    return replace(
        event, claim_digest=_digest(_canonical((envelope["kind"], observed, fields))),
        _evidence_envelope=_canonical({**envelope, **fields, "field_origins": origins}),
    )


def _span_summary(durations):
    durations.sort()
    count = len(durations)
    return {
        "count": count,
        "p50_ns": durations[(50 * count + 99) // 100 - 1],
        "p95_ns": durations[(95 * count + 99) // 100 - 1],
        "max_ns": durations[-1],
    }


def ingest_run(run_dir, *, manifest=None, ingested_at_utc=None) -> tuple[Ingestion, dict]:
    """Return engine events and a deterministic summary, or raise SinkRefusal.

    Stream order is lexical by manifest-relative path, then native sequence.
    The fixture digest binds the manifest digest and relative stream digests
    using canonical JSON, so the input directory's location is immaterial.
    """
    try:
        root = _resolve_parent(run_dir)
        manifest_path = None if manifest is None else _resolve_parent(manifest)
        if root.is_symlink():
            _check_run(_safe_path(root.resolve()), manifest_path)
            raise SinkRefusal("run_directory_symlink")
        encoded = _admitted_manifest(root, manifest_path)
        if ingested_at_utc is None:
            ingested_at_utc = time_ns() // 1_000_000
        seal = json.loads(encoded)
        manifest_digest = sha256(encoded).hexdigest()
        events, components, stream_digests = [], [], {}
        for relative, pin in sorted(seal["files"].items()):
            path = root / relative
            with _open_export(path) as (handle, _):
                data = handle.read()
            digest = sha256(data).hexdigest()
            if digest != pin["sha256"].lower():
                raise SinkRefusal("stream_changed_after_admission")
            stream_digests[relative] = digest

            counts, spans, unjoined = Counter(), defaultdict(list), Counter()
            component = None
            offset = 0
            for line_no, raw in enumerate(BytesIO(data), 1):
                row = json.loads(raw)
                if component is None:
                    component = row["component"]
                elif row["component"] != component:
                    raise SinkRefusal("stream_component_changed")
                kind = row["kind"]
                counts[kind] += 1
                if kind == "span":
                    spans[row["name"]].append(row["dur_ns"])
                    if "corr" not in row:
                        unjoined[row["name"]] += 1
                events.append(_measurement_event(row, digest, line_no, offset, len(raw), ingested_at_utc))
                offset += len(raw)
            if component is None:
                raise SinkRefusal("empty_stream")
            components.append({
                "component": component,
                "row_counts": dict(counts),
                "spans": {name: _span_summary(values) for name, values in spans.items()},
                "unjoined_spans": dict(unjoined),
            })
        if not events:
            raise SinkRefusal("empty_run")
        run_id = events[0].as_dict()["native_key"][0]
    except SinkRefusal:
        raise
    except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError):
        raise SinkRefusal("sink_input_unavailable_or_unprojectable") from None

    return Ingestion(tuple(events), ()), {
        "run_id": run_id,
        "manifest_sha256": manifest_digest,
        "fixture_sha256": _digest(_canonical({"manifest_sha256": manifest_digest, "streams": stream_digests})),
        "components": components,
    }


def _write_summary(out, summary):
    encoded = (_canonical(summary) + "\n").encode("utf-8")
    with NamedTemporaryFile(dir=out.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(encoded)
            handle.close()
            temporary.replace(out)
        finally:
            temporary.unlink(missing_ok=True)


def _refusal_payload(reason, findings=(), *, next_argv=None, retry_on="sealed_input_changed"):
    payload = {
        "ok": False,
        "reason": reason,
        "retry_after": None,
        "retry_on": retry_on,
        "next_command": (
            {"argv": [str(part) for part in next_argv], "scope": "after_required_evidence"}
            if next_argv else None
        ),
        "findings": [dict(finding) for finding in findings],
    }
    return payload


def _emit_refusal(payload):
    try:
        print(_canonical(payload), file=sys.stderr)
        sys.stderr.flush()
    except (OSError, ValueError):
        # The refusal is already decided; never turn an unwritable stderr
        # into a traceback or a lost exit-code signal. Point the interpreter
        # at devnull so its shutdown flush cannot mask the refusal with 120.
        try:
            sys.stderr = open(os.devnull, "w")
        except OSError:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--manifest", type=Path, help="override the seal path relative to cwd")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    next_argv = [sys.executable, "-B", "-m", "engine.upstream.meas_ingest", str(args.run_dir)]
    if args.manifest is not None:
        next_argv += ["--manifest", str(args.manifest)]
    next_argv += ["--out", str(args.out)]
    try:
        if args.out.name in {"", ".."}:
            raise SinkRefusal("summary_output_unavailable")
        out = _resolve_parent(args.out)
        run = _resolve_parent(args.run_dir)
        root = run.resolve()
        manifest = None if args.manifest is None else _resolve_parent(args.manifest)
        if out.is_relative_to(root) or root.is_relative_to(out) or (
            manifest is not None and out == manifest.resolve()
        ):
            raise SinkRefusal("summary_output_overlaps_input")
        _, summary = ingest_run(run, manifest=manifest)
        try:
            mode = out.lstat().st_mode
        except FileNotFoundError:
            pass
        else:
            if stat.S_ISLNK(mode) or stat.S_ISDIR(mode):
                raise SinkRefusal("summary_output_unavailable")
        _write_summary(out, summary)
    except SinkRefusal as exc:
        _emit_refusal(_refusal_payload(
            str(exc), exc.findings, next_argv=next_argv,
            retry_on=(
                "output_path_changed" if str(exc) == "summary_output_unavailable"
                else "sealed_input_changed"
            ),
        ))
        return 1
    except (OSError, RuntimeError, ValueError):
        _emit_refusal(_refusal_payload(
            "summary_output_unavailable", next_argv=next_argv, retry_on="output_path_changed",
        ))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
