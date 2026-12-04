"""Validate report claim rows and flag untagged Markdown table numbers."""

from collections.abc import Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
import re


_CLAIM_TYPES = ("MEASURED", "CITED", "DERIVED", "TARGET")
_ORIGINS = ("live", "fixture", "replay")
_LINE_NUMBER = re.compile(r"0*[1-9][0-9]*")


def _named(value):
    return (
        isinstance(value, str) and bool(value)
        and value == value.strip() and len(value.splitlines()) == 1
    )


def validate_claim_rows(rows, *, evidence_origins=None):
    """Raise ValueError if any quantitative claim row has invalid provenance.

    Each mapping has a unique claim_id, type and origin. CITED takes a
    coordinate, MEASURED takes a receipt or digest, and DERIVED takes a
    derivation name and an ordered list or tuple of operand claim ids.
    Operands may be declared later in the same report.

    The caller supplies independently established evidence_origins keyed by
    coordinate, receipt or digest. A live row with evidence references
    requires at least one live binding. Every supplied binding for its
    references must agree with the row's origin. A live DERIVED row must
    reach a bound live MEASURED or CITED leaf. Its non-TARGET operands must
    be live. A live TARGET is allowed only as an operand of non-live
    derivations and cannot witness a live claim.
    """
    if evidence_origins is None:
        evidence_origins = {}
    claims = {}
    dependencies = {}

    for row in rows:
        if not isinstance(row, Mapping) or not _named(row.get("claim_id")):
            raise ValueError("claim row requires a claim_id")
        claim_id = row["claim_id"]
        if claim_id in claims:
            raise ValueError(f"{claim_id}: duplicate claim id")
        kind, origin = row.get("type"), row.get("origin")
        if kind not in _CLAIM_TYPES:
            raise ValueError(f"{claim_id}: missing or invalid claim type")
        if origin not in _ORIGINS:
            raise ValueError(f"{claim_id}: missing or invalid origin")
        claims[claim_id] = kind, origin

        if kind == "CITED":
            coordinate = row.get("coordinate")
            if not _named(coordinate):
                raise ValueError(f"{claim_id}: CITED requires a path:line coordinate")
            path, separator, line = coordinate.rpartition(":")
            if (
                not separator or not _named(path) or not re.search(r"[^:\s]", path)
                or not _LINE_NUMBER.fullmatch(line)
            ):
                raise ValueError(f"{claim_id}: CITED requires a path:line coordinate")
            _check_evidence_origin(claim_id, origin, (coordinate,), evidence_origins)
        elif kind == "MEASURED":
            references = [row[key] for key in ("receipt", "digest") if row.get(key) is not None]
            if not references or not all(map(_named, references)):
                raise ValueError(f"{claim_id}: MEASURED requires a receipt or digest reference")
            _check_evidence_origin(claim_id, origin, references, evidence_origins)
        elif kind == "DERIVED":
            if not _named(row.get("derivation")):
                raise ValueError(f"{claim_id}: DERIVED requires a derivation name")
            operands = row.get("operands")
            if not isinstance(operands, (list, tuple)) or not operands or not all(map(_named, operands)):
                raise ValueError(f"{claim_id}: DERIVED requires operand claim ids")
            dependencies[claim_id] = tuple(operands)

    non_live_operands = set()
    for claim_id, operands in dependencies.items():
        for operand in operands:
            if operand not in claims:
                raise ValueError(f"{claim_id}: missing operand {operand}")
            kind, origin = claims[operand]
            if claims[claim_id][1] != "live":
                non_live_operands.add(operand)
            elif kind == "TARGET":
                if origin == "live":
                    raise ValueError(f"{claim_id}: live derivation uses live TARGET operand {operand}")
            elif origin != "live":
                raise ValueError(f"{claim_id}: live derivation uses {origin} operand {operand}")

    try:
        graph = {claim_id: dependencies.get(claim_id, ()) for claim_id in claims}
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError(f"cyclic claim derivation: {' -> '.join(error.args[1])}") from error

    witnessed = set()
    for claim_id in order:
        kind, origin = claims[claim_id]
        if origin != "live":
            continue
        if kind == "TARGET":
            if claim_id not in non_live_operands:
                raise ValueError(f"{claim_id}: live TARGET requires a non-live derivation")
        elif kind != "DERIVED" or any(operand in witnessed for operand in dependencies[claim_id]):
            witnessed.add(claim_id)
        else:
            raise ValueError(f"{claim_id}: live derivation has no bound live evidence leaf")


def _check_evidence_origin(claim_id, origin, references, evidence_origins):
    bound = False
    for reference in references:
        if reference in evidence_origins:
            if evidence_origins[reference] != origin:
                raise ValueError(f"{claim_id}: evidence origin mismatch for {reference}")
            bound = True
    if origin == "live" and not bound:
        raise ValueError(f"{claim_id}: live evidence has no origin binding for {', '.join(references)}")


_TABLE_RULE = re.compile(r":?-{3,}:?")
_TABLE_PIPE = re.compile(r"(?<!\\)(?:\\\\)*\|")
_BLOCKQUOTE = re.compile(r"^(?: {0,3}>[ \t]?)+")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LINK_DESTINATION = re.compile(
    r"\]\((?:[ \t]*<[^<>]*>(?:[ \t][^()]*)?|(?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*)\)"
)
_ATTACHED_UNIT = r"(?:ns|[µμu]s|msec|ms|s|min|h|[KMGT]i?B|B|k?Hz|fps|ppm|pp|x|×)"
_NUMBER = re.compile(
    r"(?<![^\W_]|\.)"             # A hyphen between digits separates range bounds
    r"(?<![^\W\d_]-)(?<![^\W_]_)" # Keep identifier suffixes out of the scan
    r"[-+−]?"
    r"(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
    r"(?:[eE][+-]?\d+)?(?=" + _ATTACHED_UNIT + r"(?![^\W_])|(?![^\W_]|\.\d))"
)
_TAG = re.compile(
    r"[\s`*_%‰°×\])]*(?:[A-Za-zµμ][\w/µμ%-]*[\s`*_%‰°×\])]+)?"
    r"\[(?:" + "|".join(_CLAIM_TYPES) + r")\]"
)


@dataclass(frozen=True)
class MarkdownClaimIssue:
    line: int
    column: int
    number: str


def scan_markdown_claims(markdown):
    """Return advisory untagged numeric literals with one-based line and cell positions.

    Scan pipe tables with a header delimiter, including quoted tables and header cells.
    A tag follows the number it covers, optionally after formatting or a unit.
    Ignore fenced code blocks and inline link destinations.
    """
    issues = []
    previous = ""
    table_width = None
    fence = None
    quote_depth = 0
    for line_number, line in enumerate(markdown.splitlines(), start=1):
        quote = _BLOCKQUOTE.match(line)
        depth = quote[0].count(">") if quote else 0
        if fence is not None and depth > quote_depth:
            continue  # An extra quote marker is literal text inside the fence.
        if depth != quote_depth:
            previous, table_width, fence = "", None, None
            quote_depth = depth
        if quote:
            line = line[quote.end():]
        marker = _FENCE.match(line)
        if fence is not None:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
            continue
        if marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            previous, table_width = "", None
            continue

        cells = _table_cells(line, width=table_width)
        if previous and cells and all(_TABLE_RULE.fullmatch(cell) for cell in cells):
            header = _table_cells(previous, width=len(cells))
            if len(header) == len(cells):
                _scan_cells(header, line_number - 1, issues)
                previous, table_width = "", len(cells)
                continue
        if table_width is not None and cells:
            _scan_cells(cells, line_number, issues)
        else:
            previous, table_width = (line if cells else ""), None
    return issues


def _table_cells(line, *, width=None):
    cells = _TABLE_PIPE.split(line)
    if len(cells) == 1:
        return []
    start = 0 if cells[0] else 1
    end = len(cells) if cells[-1] else -1
    cells = [cell.strip() for cell in cells[start:end]]

    # A declared width distinguishes padding outside a pipe from an empty edge cell.
    minimum_width = width if width is not None else 0
    if len(cells) > minimum_width and not cells[0]:
        cells = cells[1:]
    if len(cells) > minimum_width and not cells[-1]:
        cells = cells[:-1]
    return cells


def _scan_cells(cells, line_number, issues):
    for column, cell in enumerate(cells, start=1):
        cell = _LINK_DESTINATION.sub("]", cell)
        for match in _NUMBER.finditer(cell):
            if not _TAG.match(cell, match.end()):
                issues.append(MarkdownClaimIssue(line_number, column, match[0]))
