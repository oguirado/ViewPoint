# w8u-ve-wire / a1 — IMPLEMENTED, PREPARED; contract acceptance pending

## Source evidence

- Repository: `oguirado/vision-engine`; the GitHub connector resolved requested `bridge/integration` to **`5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`**. That live ref differs from historical task metadata's `143a14de13ed523121c74553beb4fbd94fa79e4e`; do not claim the source matched the historical commit.
- Explicit GitHub connector `fetch_file(ref="bridge/integration")` reads: `.wavemind/bridge/inbox/chatgpt/w8u-ve-wire/a1/task.md`, `.wavemind/bridge/inbox/chatgpt/w8u-ve-wire/a1/task.json`, `vadapt/xfb.py` (blob `b8a92fc11ab27489bcd51447dc96a33c791613c6`) and `tests/test_xfb.py` (blob `0e5cf2a419b72eff602c8f08d7dd8644f860097f`). `xfb.py` SHA-256 is calculated over the **10,007 UTF-8 bytes** returned by GitHub, not the Git SHA-1 blob id. SHA-256 computation was checked independently against the standard `abc` digest.
- Cross-repository prerequisite: `oguirado/OpenSuperficies` `bridge/integration` at **`f4d479e789f16b643201ad839654ce916bd0450e`**. Its `w8u-os-contract` task exists, but exact integration-ref reads for `contracts/w8ui/w8u.ui.v1.schema.json`, `tools/test_w8u_contract.py`, `.wavemind/bridge/outbox/jules/w8u-os-contract/a1/report.md` and `result.json` returned GitHub **404**. No accepted, revision-bound contract evidence was observed.
- Implementation commits were confined to branch `bridge/w8u-ve-wire/a1`, existing PR #263 against `bridge/integration`. GitHub readback blob hashes matched independently prepared local files.

## Evidence answers

- **E0 (request_index 0):** SHA-256 of `vadapt/xfb.py` at `bridge/integration`: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- **E1 (request_index 1):** verbatim line 70 of that file (without line terminator): `def validate_frame(buf, width=None, height=None):`

## Changes

- `vadapt/w8u_wire.py`: implements a bounded, stateful `decode_record(reader, *, binding, limits, session) -> PairRecord | None`, with 128-byte W8UF header validation, strict geometry/digest/sequence/tick rules, no resync, fragment/coalescence buffering, u64 inner lengths and XWD subset checks *before* frame-body allocation, native `xfb.validate_frame` / `xfb.rgb24` and both canonical RGB24 SHA-256 comparisons. Control parser handles W8UC HELLO/ACK/STOP; W8UH confirmation and W8UE END **require injected accepted numeric constants and verification callbacks**. Binding validation requires externally supplied literal schema ID and native error translation map. `CreditWindow` rejects absent/overgranted credit and supports idempotent exact ACKs; noninitial ACKs require independently verified publication/release. No sibling W8U imports.
- `tests/test_w8u_ve_wire_unit.py`: 36 mandatory, non-skipped public-path unittest methods. Independently packed `struct` vectors test each frame/control split, coalesced successors, empty/partial EOF, length overflow and early cap checks, no magic resync, malformed outer/inner XWD, byte orders, hashes, geometry, sequence, tick, closed binding/root, HELLO authentication, conditional W8UH/END, credits and STOP. It contains **test-only synthetic numeric control values**, not purported production constants. Frames exist in RAM bytes only.
- `docs/spec/w8u_ve_wire.md`: source coordinates, trust boundary, API, caps, explicit refusal behavior, missing authoritative constants and acceptance limits.
- `.wavemind/bridge/outbox/chatgpt/w8u-ve-wire/a1/report.md`: this updated evidence and gate report.
- `.wavemind/bridge/outbox/chatgpt/w8u-ve-wire/a1/result.json`: machine-readable source binding, exact evidence answers, all five changed file paths and `READY_FOR_COLLECTION` (which means collectable, **not accepted**).

## Test output observed

- **VM local seam run**, repository-like test root `/mnt/data/w8u-dev`: `python3 -m unittest tests.test_w8u_ve_wire_unit && python3 -c '<exact mandate from task.md checking MANDATORY_CASES and running the suite without skip/xfail>'` completed with **exit 0**.
- First run: `Ran 36 tests in 0.231s — OK` (VM). Second checked manifest run: `Ran 36 tests in 0.267s — OK` (VM); zero failures, errors, skips, expected failures or unexpected successes. The recorded command's output ordering from stdout/stderr interleaving may differ; both reports say OK.
- **Important scope:** The local VM copy included only the confirmed relevant `xfb.py` header/validator/RGB24 seams transcribed from the observed GitHub source. It was **not** an actual full private `bridge/integration` checkout, and no GitHub CI test result was observed. These 36 local passes are valid preliminary implementation evidence, **not an authoritative integration gate OK or cross-language contract acceptance**. No host timings, X server, network, live capsule, or launched reader were used.
- All three new implementation files were read back from GitHub **at the feature branch**; resulting blob SHA-1s match independently prepared local Git blob hashes exactly:
  - `vadapt/w8u_wire.py`: `69be80c1909fc023b84ebfe9fc629780fb06fc4c`
  - `tests/test_w8u_ve_wire_unit.py`: `2160bd677ce1b33cf9dfe65c78fad48ad83c035e`
  - `docs/spec/w8u_ve_wire.md`: `169a9b45dd8fe9e4de9eb049b90a3d3c112f7167`

## Limitations

- Despite the operator's authorization to continue implementation, there is **no observed accepted revision-bound w8u-os-contract**. Accordingly, the decoder's well-defined bounded paths are implemented and tested as PREPARED; **protocol acceptance remains blocked**. The module refuses to interpret W8UH/END without externally supplied contract facts. No literal production binding schema ID, END numeric error map or native error translation was invented.
- Control/framing owners must supply trusted external validation of HELLO grant/capability, W8UH semantics, ACK record-consumer release and terminal EOF/join; this module neither launches processes nor performs X11 grabs/ungrabs or publishes frames.
- Only the actual accepted cross-language wire fixtures and mandatory re-run against the merged owner/real integration checkout may advance this PR to accepted. Pull-request collection is not acceptance or permission to merge.
- The branch and PR must remain **draft/PREPARED** until those external conditions hold.

## ABSENT

- Authoritative, accepted literal binding and action-result schema IDs; exact W8UH kind/body semantics; all W8UE END kind/numeric error codes (including normal completion); exact digest byte domains frozen by contract; independent accepted/rejected cross-language vectors; and accepted native error translation.
- Authoritative CI/VM gate executed from a complete, current `bridge/integration` repository checkout at merged owner revisions; host measurements; live producer/capsule/capture evidence.
- No acceptance of these missing prerequisites has been independently established merely from a user assertion that the task is accepted.

**Disposition:** implementation published and tested locally; PREPARED — WAIT_FOR_ACCEPTED_W8U_OS_CONTRACT and authoritative integration gate.
