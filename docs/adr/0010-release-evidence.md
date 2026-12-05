# Qualify a prerelease on the merged commit and named surface

## Which rc.3 prerelease gates remain after local checks pass?

Answers: v0.3.4-rc.3, release evidence, merged commit, private G02 CLI and MCP, installed app T20, exact-commit hosted CI, HP KEEP, NO-GO.

Publication requires every gate for the merged candidate, including private G02 on both lanes, green hosted CI on that exact commit, and verified HP KEEP immediately before push. The maintainer executes publication under the operator's conditional authorization for the `v0.3.4-rc.3` prerelease. [CITED] `LAWS.md:22`, `LAWS.md:30`, `docs/b5/G02_LIVE_SCRIPT.md:113`, `.github/workflows/ci.yml:5`, `.github/workflows/secrets.yml:42`.

### Decision and rationale

Record evidence by commit and surface. The operator’s prerelease ruling requires the following gates.

- Intake contains only accepted MAIN F1, LegacyVision `lv/rc3-integ-ve024-wa039` including `changes/unreleased/lv-ve024-wa039.md`, Medicion `medicion/measurement-engine-1203` and the REA scrubbed snapshot. Include F2-3A only with `muse-wonder` acceptance and proof that the included change is the reviewed one.
- Record live private G02 6/6 on CLI and 6/6 on MCP [CITED] on the merged tree, with separate lane receipts.
- Require clean gitleaks, zero new `check_public` findings against the reviewed `origin/main` [TARGET], and green laws, router and route checks. Triage pre-existing public findings separately.
- Require green hosted CI for the exact merged commit under the protected branch procedure. Verify KEEP on the HP immediately before the push.
- Publish only as the `v0.3.4-rc.3` prerelease. Record `NO-GO` if any gate fails or lacks evidence.

Evidence is bound to the code and execution path it exercised. [CITED] `changes/unreleased/lv-ve024-wa039.md:1`, `docs/b5/G02_LIVE_SCRIPT.md:113`, `tools/check_public.sh:16`, `LAWS.md:22`, `LAWS.md:27`, `.github/workflows/ci.yml:5`, `.github/workflows/secrets.yml:42`.

### Historical acceptance and current applicability

The documentation pin is `5a1e9b271265ff207ee3601c6547a4ec20a6af3e`. The prior review revision `d2b8190a28f74bf3b228b9d75b7ffdbde9b313da` has RC3-DELTA `PASS` and private G02 6/6 on each lane [CITED]. F2-3A guest `PASS_WITH_FIXES` [CITED] applies to `f421e904b74acb5e83771be75598d95696e9c46a`. Installed app G02 remains `STANDBY`, and authenticated-app T20 evidence is **ABSENT — do not invent**. The private UI sender was emulated. The named surface and revision of each acceptance bound its release use. A record proving all release gates on the merged candidate is **ABSENT — do not invent** in the evidence for this decision. [CITED] `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:171`, `components/vp-direct/control/adapters_core/__init__.py:727`, `.github/workflows/secrets.yml:42`.

### Stewardship and decision source

The MAIN release steward records the operator’s gate decision and the receipt for each gate. The maintainer applies the repository’s fast-forward and publication rules. Freeze this record upon acceptance. A changed decision gets a successor ADR with a `supersedes` link. Track current applicability in the citation index. [CITED] `LAWS.md:22`, `LAWS.md:30`, `.github/workflows/ci.yml:5`.
