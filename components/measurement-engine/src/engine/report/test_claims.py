"""Exercise the claims gate and the Markdown report advisory."""

import io
import json
import sys

import pytest

from engine.report import decision
from engine.report.claims import MarkdownClaimIssue, scan_markdown_claims, validate_claim_rows
from engine.report.test_decision import QUESTION, SCOPE, Store


MEASURED = {"claim_id": "elapsed", "type": "MEASURED", "origin": "live", "receipt": "elapsed-receipt"}
CITED = {"claim_id": "baseline", "type": "CITED", "origin": "live", "coordinate": "runs/base.md:12"}
DERIVED = {
    "claim_id": "change", "type": "DERIVED", "origin": "live",
    "derivation": "difference", "operands": ["elapsed", "baseline"],
}
TARGET = {"claim_id": "goal", "type": "TARGET", "origin": "live"}
LIVE_EVIDENCE = {MEASURED["receipt"]: "live", CITED["coordinate"]: "live"}


def test_accepts_bound_derivation_with_forward_operands():
    validate_claim_rows([DERIVED, CITED, MEASURED, {**TARGET, "origin": "fixture"}],
                        evidence_origins=LIVE_EVIDENCE)


@pytest.mark.parametrize("leaf", [MEASURED, CITED], ids=["measured", "cited"])
def test_accepts_live_derivation_with_bound_leaf_and_targets(leaf):
    target = {**TARGET, "origin": "fixture"}
    inner = {**DERIVED, "claim_id": "inner", "operands": [leaf["claim_id"], "goal"]}
    outer = {**DERIVED, "operands": ["inner", "goal"]}
    validate_claim_rows([outer, inner, target, leaf], evidence_origins=LIVE_EVIDENCE)


def test_refuses_live_derivation_with_only_non_live_targets():
    with pytest.raises(ValueError, match="live derivation has no bound live evidence leaf"):
        validate_claim_rows(
            [{**DERIVED, "operands": ["goal"]}, {**TARGET, "origin": "fixture"}, MEASURED],
            evidence_origins=LIVE_EVIDENCE,
        )


def test_refuses_standalone_live_target():
    with pytest.raises(ValueError, match="live TARGET requires a non-live derivation"):
        validate_claim_rows([TARGET])


def test_refuses_live_target_as_live_operand_even_with_a_witness():
    derived = {**DERIVED, "operands": ["elapsed", "goal"]}
    replay = {**DERIVED, "claim_id": "replayed", "origin": "replay", "operands": ["goal"]}
    with pytest.raises(ValueError, match="live derivation uses live TARGET operand goal"):
        validate_claim_rows([replay, derived, MEASURED, TARGET], evidence_origins=LIVE_EVIDENCE)


def test_accepts_digest_and_preserves_offline_origin():
    measured = {"claim_id": "elapsed", "type": "MEASURED", "origin": "replay", "digest": "sha256:" + "a" * 64}
    derived = {**DERIVED, "origin": "replay", "operands": ["elapsed", "goal"]}
    validate_claim_rows([measured, derived, TARGET], evidence_origins={measured["digest"]: "replay"})


@pytest.mark.parametrize("reference_key", ["receipt", "digest"])
def test_accepts_either_live_binding_when_both_references_are_present(reference_key):
    measured = {**MEASURED, "digest": "sha256:" + "a" * 64}
    validate_claim_rows([measured], evidence_origins={measured[reference_key]: "live"})


def test_refuses_conflicting_second_binding_even_with_a_live_receipt():
    measured = {**MEASURED, "digest": "sha256:" + "a" * 64}
    evidence = {measured["receipt"]: "live", measured["digest"]: "fixture"}
    with pytest.raises(ValueError, match="evidence origin mismatch"):
        validate_claim_rows([measured], evidence_origins=evidence)


@pytest.mark.parametrize("coordinate", ["::12", ":::12", ": :12", "runs/base.md :12"])
def test_refuses_pathless_or_malformed_citation_coordinates(coordinate):
    row = {**CITED, "origin": "fixture", "coordinate": coordinate}
    with pytest.raises(ValueError, match="CITED requires a path:line coordinate"):
        validate_claim_rows([row])


def test_accepts_a_citation_with_a_colon_in_the_path():
    validate_claim_rows([{**CITED, "origin": "fixture", "coordinate": "runs/base:old.md:012"}])


@pytest.mark.parametrize("row", [
    [],
    {"type": "TARGET", "origin": "live"},
    {**TARGET, "claim_id": " "},
    {**TARGET, "claim_id": "first\nsecond"},
])
def test_refuses_invalid_claim_identity(row):
    with pytest.raises(ValueError, match="claim row requires a claim_id"):
        validate_claim_rows([row])


@pytest.mark.parametrize("key", ["receipt", "digest"])
@pytest.mark.parametrize("reference", [" ", "first\nsecond"])
def test_refuses_invalid_evidence_reference(key, reference):
    row = {**MEASURED, "origin": "fixture", key: reference}
    with pytest.raises(ValueError, match="MEASURED requires a receipt or digest reference"):
        validate_claim_rows([row])


@pytest.mark.parametrize(("row", "issue"), [
    ({"claim_id": "elapsed", "origin": "live"}, "missing or invalid claim type"),
    ({**TARGET, "origin": None}, "missing or invalid origin"),
    ({**CITED, "coordinate": None}, "CITED requires a path:line coordinate"),
    ({**CITED, "coordinate": "runs/base.md:0"}, "CITED requires a path:line coordinate"),
    ({**MEASURED, "receipt": None}, "MEASURED requires a receipt or digest reference"),
    ({**DERIVED, "derivation": ""}, "DERIVED requires a derivation name"),
    ({**DERIVED, "operands": []}, "DERIVED requires operand claim ids"),
])
def test_refuses_missing_claim_metadata(row, issue):
    with pytest.raises(ValueError, match=issue):
        validate_claim_rows([row])


def test_refuses_missing_operand():
    with pytest.raises(ValueError, match="change: missing operand baseline"):
        validate_claim_rows([MEASURED, DERIVED], evidence_origins=LIVE_EVIDENCE)


@pytest.mark.parametrize("origin", ["replay", "fixture"])
def test_refuses_live_derivation_from_offline_operand(origin):
    operand = {**MEASURED, "origin": origin}
    evidence = {**LIVE_EVIDENCE, operand["receipt"]: origin}
    with pytest.raises(ValueError, match=f"change: live derivation uses {origin} operand elapsed"):
        validate_claim_rows([DERIVED, CITED, operand], evidence_origins=evidence)


def test_refuses_live_derivation_from_offline_derived_operand():
    offline = {**DERIVED, "claim_id": "offline_sub", "origin": "fixture", "operands": ["goal"]}
    derived = {**DERIVED, "operands": ["elapsed", "offline_sub"]}
    with pytest.raises(ValueError, match="^change: live derivation uses fixture operand offline_sub$"):
        validate_claim_rows([derived, MEASURED, offline, TARGET], evidence_origins=LIVE_EVIDENCE)


@pytest.mark.parametrize(("row", "reference", "origin"), [
    (MEASURED, MEASURED["receipt"], "replay"),
    (CITED, CITED["coordinate"], "fixture"),
])
def test_refuses_live_label_on_offline_evidence(row, reference, origin):
    with pytest.raises(ValueError, match="evidence origin mismatch"):
        validate_claim_rows([row], evidence_origins={reference: origin})


@pytest.mark.parametrize(("row", "reference", "origin", "bound_origin"), [
    (MEASURED, MEASURED["receipt"], "replay", "fixture"),
    (CITED, CITED["coordinate"], "fixture", "replay"),
])
def test_refuses_mismatched_offline_evidence_binding(row, reference, origin, bound_origin):
    with pytest.raises(ValueError, match="evidence origin mismatch"):
        validate_claim_rows([{**row, "origin": origin}], evidence_origins={reference: bound_origin})


@pytest.mark.parametrize("row", [MEASURED, CITED, {**MEASURED, "digest": "sha256:" + "a" * 64}])
def test_refuses_live_evidence_without_origin_binding(row):
    with pytest.raises(ValueError, match="live evidence has no origin binding"):
        validate_claim_rows([row])


def test_refuses_cyclic_derivations():
    left = {**DERIVED, "claim_id": "left", "operands": ["right"]}
    right = {**DERIVED, "claim_id": "right", "operands": ["left"]}
    with pytest.raises(ValueError, match="cyclic claim derivation"):
        validate_claim_rows([left, right])


def test_refuses_duplicate_operand_identities():
    with pytest.raises(ValueError, match="elapsed: duplicate claim id"):
        validate_claim_rows([MEASURED, MEASURED], evidence_origins=LIVE_EVIDENCE)


def test_scans_only_table_numbers_without_their_own_tag():
    markdown = r"""Report for 3 fixtures

| Metric | Value | Notes |
| :--- | ---: | --- |
| `Q-TORO-3` | 0 [MEASURED] | **2.5 ms** [CITED] |
| Change | -1.2e-3 [DERIVED] | 10% [TARGET] |
| Coverage | 3 runs and 4 failures [MEASURED] | See [notes](runs/2026/report.md:12) |
| Latency \| gap | `120ms` | 1,200 |

~~~markdown
| Metric | Value |
| --- | --- |
| Example | 99 |
~~~
"""
    assert scan_markdown_claims(markdown) == [
        MarkdownClaimIssue(line=7, column=2, number="3"),
        MarkdownClaimIssue(line=8, column=2, number="120"),
        MarkdownClaimIssue(line=8, column=3, number="1,200"),
    ]


def test_scans_table_after_backtick_code_span_at_line_start():
    markdown = "```cmd``` output:\n\n| Metric | Value |\n| --- | --- |\n| Latency | 99 |\n"
    assert scan_markdown_claims(markdown) == [MarkdownClaimIssue(5, 2, "99")]


def test_scans_untagged_headers_and_resumes_after_closing_fence():
    markdown = """~~~info with a `backtick`
| Hidden 7 |
| --- |
~~~

| Metric | Value at 12 ms |
| --- | --- |
| Latency | 99 |
"""
    assert scan_markdown_claims(markdown) == [
        MarkdownClaimIssue(6, 2, "12"),
        MarkdownClaimIssue(8, 2, "99"),
    ]


@pytest.mark.parametrize(("value", "numbers"), [
    ("_120 ms_", ["120"]),
    ("_42_", ["42"]),
    ("_42_ [MEASURED]", []),
    ("45-60 min", ["45", "60"]),
    ("-4.5-6.5 ms", ["-4.5", "6.5"]),
    ("2x", ["2"]),
    ("2x [TARGET]", []),
    ("≤0.80× [TARGET]", []),
    ("≤0.80×", ["0.80"]),
])
def test_scans_formatted_values_ranges_and_multipliers(value, numbers):
    markdown = f"| Metric | Value |\n| --- | --- |\n| Example | {value} |\n"
    assert scan_markdown_claims(markdown) == [MarkdownClaimIssue(3, 2, n) for n in numbers]


@pytest.mark.parametrize("markdown", [
    "Metric | \n--- | ---\nLatency | 42\n",
    "Metric | Value\n--- | ---\n | 42\n",
    "Metric | Value\n--- | ---\n | 42|\n",
    "  | Metric | Value |  \n  | --- | --- |  \n  | Latency | 42 |  \n",
])
def test_preserves_empty_edge_cells_and_bordered_table_padding(markdown):
    assert scan_markdown_claims(markdown) == [MarkdownClaimIssue(3, 2, "42")]


@pytest.mark.parametrize("destination", ["docs/v2_(draft).md:12", "<docs/v2_)draft.md:12>"])
def test_ignores_link_destination_but_scans_its_label(destination):
    markdown = f"| Ref |\n| --- |\n| [Spec 4]({destination}) |\n"
    assert scan_markdown_claims(markdown) == [MarkdownClaimIssue(3, 1, "4")]


@pytest.mark.parametrize("quote", ["", "> ", "> > "], ids=["flat", "quote", "nested-quote"])
def test_scans_tagged_and_untagged_table_units(quote):
    markdown = "\n".join(quote + row for row in (
        "| Metric | Untagged | Tagged |",
        "| --- | --- | --- |",
        "| Spaced | 120 msec | 121 msec [MEASURED] |",
        "| Attached | 122msec | 123msec [MEASURED] |",
    ))
    assert scan_markdown_claims(markdown) == [
        MarkdownClaimIssue(3, 2, "120"),
        MarkdownClaimIssue(4, 2, "122"),
    ]


def test_scans_quoted_tables_outside_fences():
    markdown = """~~~markdown
> | Hidden | Value |
> | --- | --- |
> | Latency | 96 |
~~~

> ~~~markdown
> > ~~~
> | Hidden | Value |
> | --- | --- |
> | Latency | 97 |
> ~~~
>
> | Metric | Value |
> | --- | --- |
> | Latency | 98 |
>
> ~~~markdown

| Metric | Value |
| --- | --- |
| Latency | 99 |
"""
    assert scan_markdown_claims(markdown) == [
        MarkdownClaimIssue(16, 2, "98"),
        MarkdownClaimIssue(22, 2, "99"),
    ]


def test_does_not_join_table_lines_across_quote_levels():
    markdown = """| Metric | Value |
> | --- | --- |
> | Latency | 42 |
"""
    assert scan_markdown_claims(markdown) == []


@pytest.fixture
def published_paired_decision(tmp_path, monkeypatch, capsys, request):
    store = Store(tmp_path)
    cli = [
        "--archive", str(store.archive.root), "--reports", str(store.reports),
        "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1",
    ]
    publication = {"question_id": QUESTION, **SCOPE, "trial": store.trial()}
    with monkeypatch.context() as patch:
        if hasattr(request, "param"):
            patch.setattr(decision, "REDUCER", request.param)
        patch.setattr(sys, "stdin", io.StringIO(json.dumps(publication)))
        assert decision.main([*cli, "publish"]) == 0
    published = json.loads(capsys.readouterr().out)
    return store, cli, published


@pytest.mark.parametrize("change", ["omitted", "altered", "relabeled"])
@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason="DESIGN_GAP D06: replay does not bind displayed claims to the sealed decision",
)
def test_d06_replay_refuses_an_unbound_render(published_paired_decision, monkeypatch, capsys, change):
    _, cli, published = published_paired_decision
    original_render = decision.render

    def unbound_render(report):
        trial = report["result"]["trial"]
        candidate = trial["candidate"]
        grade = trial["grade"]
        anchor = f" → {candidate:.6g} [{grade}],"
        replacement = {
            "omitted": decision.MISSING,
            "altered": f"{candidate * 2:.6g} [{grade}]",
            "relabeled": f"{candidate:.6g} [MEASURED]",
        }[change]
        markdown = original_render(report)
        if trial["origin"] != "fixture" or grade == "MEASURED" or markdown.count(anchor) != 1:
            raise RuntimeError("expected exactly one fixture candidate in the rendered decision")
        return markdown.replace(anchor, f" → {replacement},", 1)

    monkeypatch.setattr(decision, "render", unbound_render)
    try:
        status = decision.main([*cli, "replay", published["value_id"]])
    except SystemExit as exc:
        status = exc.code
    assert (status, capsys.readouterr().out) == (2, "")


def test_d06_unchanged_decision_reopens(published_paired_decision, capsys):
    store, cli, published = published_paired_decision
    value_id = published["value_id"]
    reopened = store.decisions.replay(value_id)
    assert reopened["value_id"] == value_id
    assert reopened["question"]["id"] == QUESTION
    assert reopened["result"]["disposition"] == "OPTIMISE"

    assert decision.main([*cli, "replay", value_id, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == published
    assert decision.main([*cli, "replay", value_id]) == 0
    markdown = capsys.readouterr().out
    assert markdown == decision.render(reopened) + "\n"
    assert value_id in markdown


@pytest.mark.parametrize("published_paired_decision", ["viewpoint.decision.v4"], indirect=True)
def test_d07_bound_paired_result_and_typed_goal(published_paired_decision):
    store, _, published = published_paired_decision
    value_id = published["value_id"]
    assert published["reducer"] == "viewpoint.decision.v4"
    assert store.decisions.replay(value_id)["value_id"] == value_id
    path = store.reports / "values" / f"{value_id}.json"
    trial = json.loads(path.read_text(encoding="utf-8"))["result"]["trial"]
    coordinate = f"{path}:1"
    fixture = {"origin": "fixture", "unit": trial["unit"]}
    baseline, candidate = (
        {**fixture, "claim_id": arm, "type": "CITED", "coordinate": coordinate, "value": trial[arm]}
        for arm in ("baseline", "candidate")
    )
    result = {
        **fixture, "claim_id": "paired_effect", "type": "DERIVED",
        "derivation": "paired_difference", "operands": ["candidate", "baseline"],
        "value": trial["paired_effect"],
    }
    goal = {**TARGET, **fixture, "value": trial["minimum_worthwhile_ms"]}
    validate_claim_rows([result, baseline, candidate, goal], evidence_origins={coordinate: "fixture"})
    assert (trial["origin"], trial["unit"]) == ("fixture", "ms")
    assert result["value"] == pytest.approx(candidate["value"] - baseline["value"])
    assert result["value"] == pytest.approx(-0.01)
    assert goal["value"] == pytest.approx(0.02)


_D07_UNRESOLVED_EVIDENCE = pytest.mark.xfail(
    strict=True, raises=pytest.fail.Exception,
    reason="DESIGN_GAP D07: the provenance validator alone does not enforce result evidence policy",
)


@pytest.mark.parametrize(("rows", "evidence_origins"), [
    pytest.param([{**DERIVED, "operands": ["goal"]}, TARGET], {}, id="target-only-derivation"),
    pytest.param(
        [{**MEASURED, "digest": "sha256:" + "a" * 64}], {MEASURED["receipt"]: "live"},
        marks=_D07_UNRESOLVED_EVIDENCE, id="unresolved-digest",
    ),
    pytest.param(
        [{**CITED, "origin": "replay"}], {},
        marks=_D07_UNRESOLVED_EVIDENCE, id="unresolved-replay-coordinate",
    ),
])
def test_d07_result_policy_rejects_insufficient_evidence(rows, evidence_origins):
    # Exercise the available provenance gate until a result-publication gate exists.
    with pytest.raises(ValueError):
        validate_claim_rows(rows, evidence_origins=evidence_origins)
