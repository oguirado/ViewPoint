# SPDX-License-Identifier: AGPL-3.0-only
"""Project and verify the provenance of admitted offline fixture facts."""

from hashlib import sha256

from factory.re_factory.kernel.profiles import canonical_s

from .validate import (
    _B2_OPERATIONS,
    _digest,
    _snapshot,
    FactAdmissionError,
    verify_fixture_admission_receipt,
)


def project_fixture_fact_lineage(family, sources, proposal, *, receipt_bytes, receipt_sha256):
    """Return a Profile S record after reopening the pinned admission receipt.

    Each B2UF operation is reopened against the same pinned archive.
    The archive digest is the sole evidence source. Each fact identity includes
    its exact byte extent. Occurrence identities also include archive order.
    """
    # Use the same inputs for verification and projection even if the caller
    # later changes its dictionaries.
    sources = _snapshot(sources, "malformed_sources")
    proposal = _snapshot(proposal, "malformed_proposal")
    receipt = verify_fixture_admission_receipt(
        family, sources, proposal, receipt_bytes=receipt_bytes, receipt_sha256=receipt_sha256,
    )
    artifact = receipt["artifact_sha256"]
    job_sha256 = receipt["job_sha256"]
    occurrences = []
    for occurrence in proposal["occurrences"]:
        bound = {**occurrence, "job_sha256": job_sha256, "artifact_sha256": artifact}
        occurrences.append({**bound, "occurrence_sha256": _digest(bound)})

    # Admission independently reopens each operation and compares the retained
    # receipt to that readback, then checks all three source and inventory pins.
    operation_receipts = {}
    if family == "b2uf":
        operation_receipts = {operation: sources[operation]["receipt"] for operation in _B2_OPERATIONS}

    return {
        "schema": "re.codefacts.fixture_fact_lineage/v1",
        "origin": receipt["origin"],
        "profile": receipt["profile"],
        "promotion": receipt["promotion"],
        "fixture_admission_sha256": receipt_sha256,
        "job": proposal["job"],
        "job_sha256": job_sha256,
        "evidence_sources": [artifact],
        "independent_evidence": "AUSENTE",
        "operation_receipts": operation_receipts,
        "typed_facts": [
            {**fact, "fact_sha256": _digest(fact)} for fact in proposal["typed_facts"]
        ],
        "occurrences": occurrences,
        "coverage": proposal["codefacts"]["coverage"],
        "residuals": proposal["codefacts"]["residuals"],
    }


def verify_fixture_fact_lineage(family, sources, proposal, *, receipt_bytes, receipt_sha256,
                                lineage_bytes, lineage_sha256):
    """Rebuild a retained lineage assertion from the admitted source bytes.

    The caller supplies the admission receipt and lineage pins. A digest match
    alone cannot establish a source, member, byte extent or occurrence.
    """
    if type(lineage_bytes) is not bytes:
        raise FactAdmissionError("fixture_lineage_bytes")
    if type(lineage_sha256) is not str or sha256(lineage_bytes).hexdigest() != lineage_sha256:
        raise FactAdmissionError("fixture_lineage_pin")
    expected = project_fixture_fact_lineage(
        family, sources, proposal, receipt_bytes=receipt_bytes, receipt_sha256=receipt_sha256,
    )
    if lineage_bytes != canonical_s(expected):
        raise FactAdmissionError("fixture_lineage_mismatch")
    return expected
