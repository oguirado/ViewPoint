# Refresh architecture indexes

## Why is an architecture page missing from route search?

Answers: refresh architecture indexes; stage tracked Markdown; repair a stale route or router index.

Stage the reviewed inputs, rebuild the root-owned indexes, and require both checks to pass. Use `docs` and `show` to confirm that the result answers the question and that its cited source is current.

*Sources* `tools/route_docs.py:47`, `tools/rebuild_monorepo_indexes.py:206`, `tools/rebuild_monorepo_indexes.py:264`, `route/README.md:37`.

### Prerequisites and input provenance

Run from the root of the integration checkout with Git and Python. Use `REVIEWED_INPUTS`, a Bash array of repository-relative paths from the approved change, including the reviewed architecture Markdown and generated study rows when applicable. Check the cited source spans against the reviewed revision before generating the study rows. The builders discover inputs through the Git index and read file bytes from the checkout. Verify that the working copies agree with the staged inputs before building. Review the study directory for untracked JSONL because the manifest digests study files directly.

*Sources* `tools/route_docs.py:47`, `tools/route_docs.py:63`, `tools/route_docs.py:180`, `tools/route_docs.py:263`, `tools/router_index.py:11`.

### Stage and rebuild

Stop at the first failed command. Inspect the staged paths and diff before starting the rebuild. Stop if unreviewed content appears in the staged diff or untracked JSONL appears in the study directory.

```bash
git add -- "${REVIEWED_INPUTS[@]}"
git diff --cached --name-status
git diff --cached
git diff --exit-code
git ls-files --others -- route/study
```

```bash
python3 -B tools/rebuild_monorepo_indexes.py
python3 -B route/route_query.py check
python3 -B tools/router_index.py --check
```

Require `ROUTE_OK` and a successful router check that reports `METAVIEWER_ROUTER_COVERAGE 100% <file-count> files` [CITED]. The rebuild publishes `route/docs.jsonl`, `route/manifest.json`, `catalogue/nodes.jsonl`, `catalogue/routes.tsv`, `catalogue/router/` and `router/index/SHA256SUMS`. Review the generated diff before staging it.

*Sources* `tools/rebuild_monorepo_indexes.py:206`, `tools/rebuild_monorepo_indexes.py:222`, `tools/rebuild_monorepo_indexes.py:264`, `tools/route_docs.py:239`, `tools/router_index.py:17`, `tools/router_index.py:1416`, `route/route_query.py:732`.

### Verify that the rebuilt index answers the question

```bash
python3 -B route/route_query.py docs "unsettled private run" --k 3
```

Select the row whose `ref` points to the recovery section and whose `state` is `FRESH`. Bind `REF` to that exact `ref`, including its anchor, and open it.

```bash
python3 -B route/route_query.py show "$REF"
```

Expect `path`, `anchor`, `unit`, `start`, `end` and `code` for an anchored reference. The opened section should explain status, recovery against the original receipt, and status again to confirm settlement. Inspect the underlying study citation and confirm its source bytes and meaning. The Markdown index supplies `docs` results. `ask` ranks its own findings, including the separately maintained study rows.

*Sources* `route/route_query.py:131`, `route/route_query.py:223`, `route/route_query.py:387`, `route/route_query.py:493`, `route/README.md:37`.

### Refusal and recovery

Stop on a failed check, an abstention, a missing or wrong section, or evidence that fails to match its citation. If a reviewed page is missing, verify that Git tracks it, then stage it and rebuild. For `SHIFT`, locate the same bytes and correct the coordinates after review. For `STALE` or `UNKNOWN`, reopen the claim and update its reviewed witness before regenerating. When route check reports `E_STUDY_SPAN`, repair the study citation and rerun the rebuild, both checks, and the retrieval probe. A successful rebuild still requires the source-span check.

*Sources* `tools/route_docs.py:47`, `tools/route_docs.py:263`, `tools/route_docs.py:445`, `route/README.md:39`, `route/README.md:43`, `route/route_query.py:739`.

### Offline CI case

`test_refresh_architecture_indexes` [TARGET] runs the documented blocks in a disposable Git checkout with a tracked recovery section, a cited source span and its study row. Assert `ROUTE_OK`, successful router coverage, and a `FRESH` reference whose `show` output contains the expected recovery sequence. Add an untracked Markdown page and assert that it is absent from the rebuilt index. Stage it, rebuild and require its presence. After a successful build, edit the cited source span and require route check to fail with `E_STUDY_SPAN`.

*Sources* `tools/route_docs.py:47`, `tools/route_docs.py:159`, `tools/route_docs.py:445`, `tests/test_route_docs.py:131`, `tools/router_index.py:11`.

### Live qualification and stewardship

Run the checks and retrieval probe against the actual integrated tree. Record the selected reference, source span and verdict for that revision. MAIN’s index steward maintains this sequence alongside changes to parser flags, output, authority boundaries or recovery behavior.

*Sources* `tools/rebuild_monorepo_indexes.py:264`, `route/route_query.py:723`, `route/route_query.py:732`.
