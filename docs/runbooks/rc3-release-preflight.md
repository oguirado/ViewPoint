# Release blockers and preflight for the v0.3.4-rc.3 prerelease

## Why is the rc.3 prerelease blocked after local checks pass?

Answers: rc.3 prerelease blockers after local tests; release preflight; approved intake; merged private G02; zero new privacy findings; exact-commit hosted CI; HP KEEP; NO-GO.

Require approved contents, merged-tree private G02, clean gitleaks, zero new privacy findings [TARGET], green laws and indexes, green hosted CI on the exact commit, and a verified HP KEEP immediately before the push. A missing or failed gate is `NO-GO`. The maintainer owns publication of the `v0.3.4-rc.3` prerelease.

*Sources* `LAWS.md:22`, `LAWS.md:30`, `.github/workflows/secrets.yml:42`.

### Prerequisites and input provenance

Use a clean checkout of the reviewed merged candidate with full Git history. From the repository root, supply `REVIEWED_BASE_SHA` from the reviewed `origin/main` and `REVIEWED_MERGED_SHA` from the approved merge record. Supply `GITLEAKS_BIN` as the absolute path to the checksum-verified gitleaks `v8.18.4` executable [CITED]. Verify each input before continuing. Record the resolved `BASE`, `CANDIDATE`, scanner provenance and gate results in the release evidence.

```bash
REPO=$(git rev-parse --show-toplevel) &&
BASE=$(git rev-parse --verify 'origin/main^{commit}') &&
CANDIDATE=$(git rev-parse --verify "${REVIEWED_MERGED_SHA:?supply the reviewed merged SHA}^{commit}") &&
test "$PWD" = "$REPO" &&
test "$BASE" = "${REVIEWED_BASE_SHA:?supply the reviewed origin/main SHA}" &&
test "$CANDIDATE" = "$REVIEWED_MERGED_SHA" &&
test "$(git rev-parse HEAD)" = "$CANDIDATE" &&
test "$(git rev-parse --is-shallow-repository)" = false &&
git merge-base --is-ancestor "$BASE" "$CANDIDATE" &&
release_status=$(git --no-optional-locks status --porcelain --untracked-files=all) &&
test -z "$release_status" &&
[[ "${GITLEAKS_BIN:?supply the verified scanner path}" = /* ]] &&
test -x "$GITLEAKS_BIN" &&
printf 'BASE=%s\nCANDIDATE=%s\n' "$BASE" "$CANDIDATE"
```

*Sources* `tools/check_public.sh:74`, `tools/check_public.sh:89`, `.github/workflows/secrets.yml:22`, `.github/workflows/secrets.yml:25`, `tests/fixtures/secrets/gate.py:466`.

### Verify the approved intake

Compare the immutable release range against the reviewed intake and account for every included change.

```bash
git log --oneline "$BASE..$CANDIDATE"
git diff --name-status "$BASE" "$CANDIDATE"
```

| Intake | Required evidence |
|---|---|
| MAIN F1 | Accepted MAIN F1 with private G02 `6/6` [CITED]. |
| LegacyVision | Accepted `lv/rc3-integ-ve024-wa039`, including `changes/unreleased/lv-ve024-wa039.md`. |
| Medicion | Accepted `medicion/measurement-engine-1203`. |
| REA | The reviewed scrubbed snapshot. |
| F2-3A, if included | `muse-wonder` acceptance and proof that the included change matches the reviewed graphical Firecracker guest change. Require a separate merged-tree private G02 receipt for each lane. |

The release steward supplies the intake and reviewer evidence along with the release authorization. Keep evidence for the original reviewed unit and evidence for the merged candidate tied to their respective revisions and surfaces.

*Sources* `changes/unreleased/lv-ve024-wa039.md:1`, `LAWS.md:22`, `LAWS.md:27`, `LAWS.md:30`.

### Run the local gates

Run the laws check, both privacy scans, the same secrets gate as hosted CI, and both index checks. Capture the full output and exit status of each command. Run the privacy commands separately so a findings status can be reviewed and classified.

```bash
python3 -B tools/check_laws.py --range "$BASE..$CANDIDATE"
```

```bash
bash tools/check_public.sh --no-history --candidate "$BASE"
```

```bash
bash tools/check_public.sh --base "$BASE" --candidate "$CANDIDATE"
```

```bash
python3 -I tests/fixtures/secrets/gate.py gate --gitleaks "$GITLEAKS_BIN" --repo "$REPO" --candidate "$CANDIDATE"
```

```bash
python3 -B route/route_query.py check
python3 -B tools/router_index.py --check
```

| Gate | Expected output and pass condition |
|---|---|
| Laws | `Laws check: OK`. |
| Public privacy | Record baseline and candidate separately. Inspect each tab-separated rule, location and masked detail and the finding summary. Status `0` means clean, `1` means findings, and `2` means error [CITED]. The candidate scan includes the full candidate tree and the release range. Account for each existing candidate finding against the reviewed baseline evidence, with coordinate shifts rechecked against the underlying bytes. Require zero new findings [TARGET], including in release-range history. Unexplained differences, incomplete history and scan errors block release. |
| Gitleaks | `gate: clean`, with clean candidate tree and history legs and detected runtime controls. Keep the workflow’s pinned public scan base for this command. |
| Route and router | `ROUTE_OK` and successful `METAVIEWER_ROUTER_COVERAGE 100% <file-count> files` [CITED]. |

*Sources* `tools/check_laws.py:318`, `tools/check_laws.py:335`, `tools/check_public.sh:6`, `tools/check_public.sh:32`, `tools/check_public.sh:220`, `tools/check_public.sh:237`, `tools/check_public.sh:260`, `tools/check_public.sh:267`, `.github/workflows/secrets.yml:36`, `.github/workflows/secrets.yml:42`, `tests/fixtures/secrets/gate.py:384`, `tests/fixtures/secrets/gate.py:419`, `tests/fixtures/secrets/gate.py:447`, `tests/fixtures/secrets/gate.py:516`, `route/route_query.py:732`, `tools/router_index.py:1418`.

### Verify live evidence and record the decision

- Require private G02 `6/6` on **CLI and MCP** [CITED] with receipts tied to the exact merged `CANDIDATE`. Use the qualification procedure in `docs/b5/G02_LIVE_SCRIPT.md`.
- Verify hosted CI is green on that exact SHA under the protected-main procedure.
- Verify KEEP on the HP immediately before the push and record its evidence in the release record.
- Record the gate results and confirm the authorized tag is `v0.3.4-rc.3`, with prerelease status. The maintainer performs publication once every gate passes.

After verifying the hosted CI receipt and the immediate HP KEEP observation,
set the fields below from those records. The command checks their scope and
presence. Apply the other release gates before recording the preflight result.

```bash
if [[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ &&
      "${HOSTED_CI_SHA:-}" == "$CANDIDATE" &&
      "${HOSTED_CI_VERDICT:-}" == PASS &&
      "${HP_KEEP_SHA:-}" == "$CANDIDATE" &&
      "${HP_KEEP_VERDICT:-}" == KEEP ]]; then
    printf '%s\n' 'HOSTED_CI_AND_HP_KEEP_VERIFIED'
else
    printf '%s\n' 'NO-GO'
    exit 1
fi
```

Record `NO-GO` if any gate fails or lacks evidence. Resolve release findings within the authorized intake. Preserve pre-existing public findings in the separate operator triage. If the merged revision changes, resolve the new SHA and rerun the preflight with evidence for that revision. If HP KEEP is missing or no longer immediate, verify it again before the maintainer pushes.

*Sources* `docs/b5/G02_LIVE_SCRIPT.md:113`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `LAWS.md:22`, `LAWS.md:26`, `LAWS.md:30`, `.github/workflows/secrets.yml:42`.

### Offline CI case

`test_rc3_release_preflight` executes the marked checks against disposable Git history. CI supplies the pinned scanner. A bare environment uses the existing scanner subprocess fixture to exercise the gate commands and checks that the live command refuses an unset `GITLEAKS_BIN`. The release gate requires the checksum-verified scanner. Seed the disposable history from the gate’s pinned public base and use synthetic release commits. Assert that the clean fixture satisfies the local gates and that a synthetic candidate finding fails the applicable privacy gate. With static gates green, omit exact-SHA hosted CI or HP KEEP evidence in separate controls and require `NO-GO` in both cases. Record command arguments, exits and semantic assertions. Live private G02, hosted CI and HP KEEP require the actual release evidence.

*Sources* `.github/workflows/secrets.yml:25`, `.github/workflows/secrets.yml:36`, `.github/workflows/secrets.yml:42`, `tests/fixtures/secrets/gate.py:115`, `tests/fixtures/secrets/gate.py:422`, `tests/fixtures/secrets/test_gate.py:1341`, `LAWS.md:22`, `LAWS.md:27`.

### Stewardship

MAIN’s release steward owns the gate record and maintains this procedure in the same change as parser flags, output, authority boundaries or recovery behavior.

*Sources* `tools/check_laws.py:315`, `tools/check_public.sh:6`, `tests/fixtures/secrets/gate.py:458`, `LAWS.md:30`.
