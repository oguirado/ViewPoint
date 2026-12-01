# Router index baseline refresh: recorded delta, no operator decision

Answers: what the refresh changed; what is measured; who has to accept it; what
this page does not decide.

[ROUTER_INDEX_BASELINE.md](ROUTER_INDEX_BASELINE.md) records a refresh that
republished `catalogue/routes.tsv` for the tracked manifest and moved 663 rows the
link-policy unit did not produce. A generated diff cannot accept itself, and an
instruction to rebuild is not a decision about the rows a rebuild turns up. This
page records what that refresh measured. It is not an acceptance.
No operator decision exists for the delta it describes.

An earlier revision of this file asserted the opposite. It named the maintainer
identity as the deciding authority and called itself the decision. That claim is
retracted. The page was written by the same writer lane that ran the rebuild, and
this host signs commits automatically, so a verified signature proves that the
text was committed under the maintainer identity — never that the operator
approved 663 rows it did not write. History keeps the earlier wording; the
baseline record cites the commit that first carried this file as its history
anchor, and the counts below are the ones it re-derives from Git.

## What is measured?

Answers: refresh identity; the delta; the orphan row; the first green gate.

```yaml
baseline_refresh_delta:
  refresh_commit: f7d021a4bb2bbf49e790a10f41946e631e4293e4
  rows_before: 3222
  rows_after: 3886
  additions: 665
  removals: 1
  unrelated_tracked_additions: 663
  orphan_row: docs/meta-ai/muse_lanes.json
  acceptance: pending
  acceptance_source: null
```

- Measured: refresh commit `f7d021a4bb2bbf49e790a10f41946e631e4293e4`, as a
  generated republication of the tracked manifest at that commit. The 665 added
  rows and the single removed row are measured, not approved; the counts above are
  re-derived from Git by the record's check, not trusted from this page.
- Measured: the 663 unrelated additions as an artifact of that republication.
  660 of them were already tracked in the assembled tree at
  `ec0779921455f02541bfdf5ed8218303558e0f3b`; the other three are earlier commits
  on this branch. They enter the table because the committed table shipped
  incomplete against its own manifest, which is the gap this unit surfaced rather
  than caused [MEASURED].
- Measured: the removal of the single orphan row for
  `docs/meta-ai/muse_lanes.json`, a path the tree no longer tracks.
- Measured: `4ad574bc41f4f762836ba4099d187c7b4a032b99` as the first commit whose
  gates are green. The refresh commit is not green: it edits this unit's changelog
  fragment and republishes the table in the same step, so the fragment node it
  publishes hashes the fragment as it was before that edit, and the router refuses
  there. The record states that, and its check derives the first green commit from
  history rather than accepting a later one.

## What would make this delta accepted?

Answers: the operator action; what it has to name.

The operator supplies one statement naming refresh commit
`f7d021a4bb2bbf49e790a10f41946e631e4293e4` and this delta — 665 added rows, 1
removed row, 663 unrelated — with a verdict on that measurement.
Until it exists the delta is measured and unaccepted. `ABSENT — do not invent`
covers every claim about it, and no page in this repository may describe the
refresh as approved on the strength of a commit signature, a rebuild instruction
or this record.

## What does this page not cover?

Answers: content of the added rows; live or installed evidence; pin maintenance.

- Not claimed, and not reviewed: the content of the 663 unrelated paths. Their
  presence in the route table says the router can route them, not that their text
  was read for this record.
- Not claimed: a live run, an installed build or a published release. The evidence
  here is repository state: the route table bytes at the named commits and the
  gates named in the record.
- Out of scope: the `LAWS_BASELINE.json` pin maintenance that
  `tools/check_laws.py --owned` reports separately, and the vendor pin state of
  `tools/vis-skill/`, which no pin schema in `deps.lock` or `COMPONENT_PINS`
  expresses today.

## How is this page checked?

Answers: how to verify the record; which test; what a fake claim fails.

`RouterHygieneTests.test_baseline_refresh_record_matches_history` in
[tests/test_hygiene.py](../tests/test_hygiene.py) reads the block above and the
record, requires the identity as a full 40-character lowercase value, requires
that the measurement anchor carries the delta-only block, and
requires these counts to equal the ones it re-derives from Git. It also requires
both pages to state that no operator decision exists and to carry no acceptance
claim, so the retraction is checked rather than promised.

`test_baseline_refresh_record_mutants_rejected` changes one field per case — a
shortened identity, a drifted count, a delta block naming another refresh, a
policy commit that never touched the router, an added row whose source the refresh
does not track, a green gate moved back onto the red refresh — and checks
unsupported claims in both records. The validator must reject each case.
