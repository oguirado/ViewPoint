# SPDX-License-Identifier: AGPL-3.0-only
"""Issue and independently reopen a fixture-scoped ASAR package receipt."""

import posixpath
import re
from collections import defaultdict

from factory.re_factory.kernel.profiles import KernelError, MAX_JSON_BYTES, canonical_s, is_sha256

from .asar import PackageRefusal, digest, parse_archive, reopen_package, safe_member_id
from .source_maps import MAX_MAP_BYTES, SourceMapPin, generated_coordinates, read_map
from .static_js import (
    JS_SUFFIXES, MAX_SOURCE_BYTES, html, is_package_metadata, javascript, metadata, package_evidence,
)

MAX_WORKFLOW_MEMBERS = 64
MAX_WORKFLOW_BYTES = 4 * 2**20
MAX_FINDINGS = 4096
_SCOPE = {"origin": "private", "input_origin": "fixture", "profile": "offline_fixture", "promotion": False}
_PATH_CHARS = re.compile(r"[A-Za-z0-9._@+/-]{1,512}")


def _mode(mode):
    if type(mode) is not str or mode != "offline_fixture":
        raise PackageRefusal("LIVE_EXECUTION_PARKED")


def _scope(workflow_members, source_maps):
    if (type(workflow_members) not in (list, tuple)
            or not 1 <= len(workflow_members) <= MAX_WORKFLOW_MEMBERS
            or not all(safe_member_id(name) for name in workflow_members)):
        raise PackageRefusal("workflow_allowlist_required")
    selected = set(workflow_members)
    if len(selected) != len(workflow_members) or "package.json" not in selected:
        raise PackageRefusal("workflow_allowlist_required")
    if not all(is_package_metadata(name) or name.endswith((*JS_SUFFIXES, ".html", ".htm")) for name in selected):
        raise PackageRefusal("unsupported_workflow_member")
    if source_maps is None:
        return selected, {}
    if type(source_maps) is not dict or len(source_maps) > len(selected):
        raise PackageRefusal("invalid_source_map_pin")
    pins = source_maps.copy()
    total = 0
    for name, pin in pins.items():
        if (type(name) is not str or name not in selected or not name.endswith(JS_SUFFIXES)
                or type(pin) is not SourceMapPin or not safe_member_id(pin.reference)
                or not is_sha256(pin.sha256) or not is_sha256(pin.generated_sha256)
                or type(pin.data) is not bytes):
            raise PackageRefusal("invalid_source_map_pin")
        if not 0 < len(pin.data) <= MAX_MAP_BYTES:
            raise PackageRefusal("source_map_budget")
        total += len(pin.data)
    if total > MAX_WORKFLOW_BYTES:
        raise PackageRefusal("source_map_budget")
    return selected, pins


def _parse_member(name, source):
    if is_package_metadata(name):
        return metadata(source) if name == "package.json" else [], [], None
    try:
        text = source.decode("utf-8")
    except UnicodeError:
        if b"sourceMappingURL" in source:
            raise PackageRefusal("source_map_ambiguous") from None
        return [], [], "non_utf8_source"
    if name.endswith(JS_SUFFIXES):
        return javascript(source)
    return html(text), [], None


def _local_target(finding, source, members, selected):
    value = finding.value
    if type(value) is not str or not _PATH_CHARS.fullmatch(value) or value.startswith("/"):
        return None
    if finding.kind == "module" and not value.startswith(("./", "../")):
        return None
    # Electron resolves loadFile paths from the application root.
    base = "" if finding.kind == "renderer_load" else posixpath.dirname(source)
    target = posixpath.normpath(posixpath.join(base, value))
    if not safe_member_id(target):
        return None
    if target not in members and finding.operation == "require":
        if target + ".js" in members:
            target += ".js"
        elif not any(target + suffix in members for suffix in (".json", ".node", "/package.json")):
            target += "/index.js"
    suffixes = (".html", ".htm") if finding.kind == "renderer_load" else JS_SUFFIXES
    return target if target in selected and target.endswith(suffixes) else None


def _source_location(source, member, span, start, end):
    if not 0 <= start < end <= member.length:
        raise PackageRefusal("invalid_source_span")
    return {
        "member_id": member.name,
        "member_sha256": span["sha256"],
        "member_offset": start,
        "range": {
            "offset": member.offset + start,
            "length": end - start,
            "sha256": digest(memoryview(source)[start:end]),
        },
    }


def _project_finding(row, evidence, selected, members):
    evidence["kind"] = row.kind
    if row.operation is not None:
        evidence["operation"] = row.operation
    if row.kind.startswith("unresolved_"):
        evidence["reason"] = "nonliteral_or_unsupported"
        return False
    if row.kind in {"package_main", "module", "preload", "renderer_load", "renderer_script"}:
        target = _local_target(row, evidence["source"]["member_id"], members, selected)
        if target is None:
            evidence["reason"] = "target_outside_scope_or_unresolved"
            return False
        evidence["target_member"] = target
    elif row.kind in {"ipc", "bridge", "window_flag"}:
        evidence["value"] = row.value
    return True


def _inventory(archive, body, members, physical, spans, opaque):
    ranges = [{"range": archive.extent(0, body), "kind": "asar_header"}]
    residuals = []
    cursor = body
    for member in physical:
        if cursor != member.offset:
            gap = archive.extent(cursor, member.offset - cursor)
            ranges.append({"range": gap, "kind": "opaque"})
            residuals.append({"kind": "undecoded_range", "range": gap, "reason": "unindexed_bytes"})
        span = spans[member.name]
        kind = "opaque" if member.name in opaque else "selected"
        ranges.append({"range": span, "kind": kind, "member_id": member.name})
        cursor = member.offset + member.length
    if cursor != archive.size:
        gap = archive.extent(cursor, archive.size - cursor)
        ranges.append({"range": gap, "kind": "opaque"})
        residuals.append({"kind": "undecoded_range", "range": gap, "reason": "unindexed_bytes"})
    for member in members:
        if member.name in opaque:
            residuals.append({
                "kind": "undecoded_range", "range": spans[member.name],
                "reason": opaque[member.name], "member_id": member.name,
            })
    opaque_bytes = sum(row["range"]["length"] for row in residuals)
    return {
        "coverage": {
            "status": "partial" if residuals else "complete",
            "package_bytes": archive.size, "indexed_bytes": archive.size - opaque_bytes,
            "opaque_bytes": opaque_bytes,
        },
        "members": [
            {"member_id": member.name, "range": spans[member.name],
             "status": "opaque" if member.name in opaque else "selected"}
            for member in members
        ],
        "ranges": ranges,
        "residuals": residuals,
    }


def inspect_package(path, *, package_sha256, workflow_members, mode, source_maps=None):
    """Return the receipt for a caller-admitted, owned synthetic package.

    The caller supplies the fixture mode, package pin and exact workflow
    allowlist. Selected manifests, npm lockfiles and leading JavaScript
    package comments may provide package facts. External map bytes are
    supplied explicitly through source_maps.
    """
    _mode(mode)
    selected, pins = _scope(workflow_members, source_maps)
    with reopen_package(path, package_sha256) as archive:
        return _inspect_archive(archive, package_sha256, selected, pins)


def _inspect_archive(archive, package_sha256, selected, pins):
    body, members, physical, integrity = parse_archive(archive)
    by_name = {member.name: member for member in members}
    if not selected <= by_name.keys():
        raise PackageRefusal("workflow_member_missing")
    if (sum(by_name[name].length for name in selected) > MAX_WORKFLOW_BYTES
            or any(by_name[name].length > MAX_SOURCE_BYTES for name in selected)):
        raise PackageRefusal("workflow_byte_budget")
    spans = {member.name: member.extent(archive, integrity.get(member.name)) for member in members}
    opaque = {
        member.name: "native_addon" if member.name.endswith(".node") else "outside_workflow"
        for member in members if member.name not in selected
    }
    facts, unresolved, maps, package_facts = [], [], [], []
    versions = defaultdict(set)
    for member in members:
        if member.name not in selected:
            continue
        span = spans[member.name]
        source = archive.read(member.offset, member.length)
        if digest(source) != span["sha256"]:
            raise PackageRefusal("package_changed_during_read")
        findings, references, reason = _parse_member(member.name, source)
        finding_count = len(facts) + len(unresolved) + len(findings) + len(package_facts)
        if finding_count > MAX_FINDINGS:
            raise PackageRefusal("finding_budget")
        if reason:
            opaque[member.name] = reason
        if reason != "non_utf8_source":
            for row in package_evidence(member.name, source):
                finding_count += 1
                if finding_count > MAX_FINDINGS:
                    raise PackageRefusal("finding_budget")
                location = _source_location(source, member, span, row.start, row.end)
                package_facts.append({
                    "role": row.role, "name": row.name, "version": row.version, "kind": row.kind,
                    "package_sha256": package_sha256, "source": location,
                })
                if row.version != "AUSENTE":
                    versions[row.role, row.name].add(row.version)
        pin = pins.pop(member.name, None)
        positions, original, map_info = {}, {}, None
        if references:
            positions = generated_coordinates(source, (row.start for row in findings))
            map_info, original = read_map(references[0], pin, span["sha256"], set(positions.values()))
            maps.append(dict(map_info, member_id=member.name, generated_sha256=span["sha256"]))
        elif pin is not None:
            raise PackageRefusal("unused_source_map_pin")
        for row in findings:
            location = _source_location(source, member, span, row.start, row.end)
            evidence = {"package_sha256": package_sha256, "source": location, "original_location": "AUSENTE"}
            if row.start in positions:
                line, column = positions[row.start]
                evidence["generated_coordinate"] = {"line": line, "utf16_column": column}
                if (line, column) in original:
                    evidence["original_location"] = dict(original[line, column], map_sha256=map_info["sha256"])
            if _project_finding(row, evidence, selected, by_name):
                facts.append(evidence)
            else:
                unresolved.append(evidence)
    if not any(row["kind"] in {"module", "preload", "renderer_load", "renderer_script", "ipc", "bridge"}
               for row in facts):
        raise PackageRefusal("no_workflow_edge")
    absent = ["build_identity_attestation", "recording_build_binding", "runtime_execution", "process_roles"]
    if not any(row["kind"] == "package_main" for row in facts):
        absent.append("package_main")
    receipt = {
        "schema": "rea.electron.package_receipt/v1",
        **_SCOPE,
        "status": "OK",
        "rc": 0,
        "live_status": "LIVE_EXECUTION_PARKED",
        "reader": "binary.electron/v1",
        "package_sha256": package_sha256,
        "workflow_members": sorted(selected),
        "inventory": _inventory(archive, body, members, physical, spans, opaque),
        "static_facts": facts,
        "source_maps": maps,
        "unresolved": unresolved,
        "absent": absent,
        "fact_semantics": "syntactic_candidates",
        "graph_status": "partial",
    }
    if package_facts:
        for row in package_facts:
            row["version_conflict"] = len(versions[row["role"], row["name"]]) > 1
        receipt["package_facts"] = package_facts
    return receipt


def encode_package_receipt(receipt):
    """Serialize a receipt using the existing factory Profile S bytes."""
    try:
        return canonical_s(receipt)
    except KernelError:
        raise PackageRefusal("malformed_receipt") from None


def verify_package_receipt(
    path, *, package_sha256, workflow_members, mode, receipt_bytes, receipt_sha256, source_maps=None,
):
    """Reopen held inputs against independent pins and compare the entire receipt."""
    _mode(mode)
    if not is_sha256(receipt_sha256) or type(receipt_bytes) is not bytes:
        raise PackageRefusal("receipt_pin_required")
    if not 0 < len(receipt_bytes) <= MAX_JSON_BYTES or digest(receipt_bytes) != receipt_sha256:
        raise PackageRefusal("receipt_pin_mismatch")
    reference = inspect_package(
        path, package_sha256=package_sha256, workflow_members=workflow_members,
        mode=mode, source_maps=source_maps,
    )
    if encode_package_receipt(reference) != receipt_bytes:
        raise PackageRefusal("receipt_readback_mismatch")
    return reference
