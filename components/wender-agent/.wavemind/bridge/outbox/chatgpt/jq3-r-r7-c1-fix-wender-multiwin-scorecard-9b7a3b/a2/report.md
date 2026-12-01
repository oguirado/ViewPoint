# jq3-r-r7-c1-fix-wender-multiwin-scorecard-9b7a3b / a2

Status: **owned repair published on worker branch; BLOCKED on the required in-VM full-checkout gate.** Collection is not acceptance or a green test claim.

## Source evidence

- Repository: `oguirado/wender-agent`. Connector reads used explicit `ref="bridge/integration"` for task.md, task.json, all six bound source files, and session_registry.py. The ref was resolved before branch creation to commit `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. Task metadata had recorded `79a78b6a311ec9f5c7e9fd37c12a7fd1f1ece2c5`; the actual live ref, not that older recorded SHA or main, was used.
- Source blob IDs at the live ref: `wender/learn/multiwin_scorecard.py` `a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f`, `wender/learn/replay.py` `e1dc0968b5e347a98e8428a0dc38349831a037cb`, `wender/remember/skills.py` `8269e7b3c1bb1772ddfac0d5df9ea247c36ccf80`, original C1 `7d38eed43b308d3e90e985ec6daf463f7baf9bac`, original J2 `fc03b0142819fd89cb067f843aecd597b891b594`, and C11 test `622017ad32d0935851ea61fb65fd1f36f7800484`.
- Source source-binding nonce: `PROMPT-ID jq3-r-r7-c1-fix-wender-multiwin-scorecard-9b7a3b a2 031697967fce633d`. The source blob was fetched in this session and its returned exact UTF-8 bytes hashed with SHA-256.

## Evidence answers

- E0 (request_index 0): `23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef`
- E1 (request_index 1), verbatim line 1109 without terminator:

```python
    successful = sum(r.ops.get("admitted") is True and _terminal(r.terminal) in _SUCCESS
```

## Changes

1. `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py`: carried forward valid positive handle-generation fixtures, preserving all legacy test assertions. Repaired `FixtureStream.deliver` torn mode: create an otherwise strict, valid `FrameRef` copy with `dataclasses.replace(frame)`, *then* deliberately modify only the returned copy's digest using `object.__setattr__`. The pristine source frame retains its correct pixel digest. This simulates hostile post-construction transport corruption without loosening `FrameRef.__post_init__`. File SHA-256: `51eba7b194292043063f1454b9ee3cec24e5bb42b535f1c1c14f92fbbc500fc0`.
2. `tests/test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.py`: carried forward the reviewed strict typed scenario, RGB/claims constructors, complete handle-keyed adapters, shared trial manifest and authentic whole-trial reseals. No permissive scorecard substitutes.
3. `tests/test_jq3_r_r7_c1_fix_wender_multiwin_scorecard_9b7a3b.py`: retained original-method exact-ID inner `unittest.TestResult` runner for nine affected originals, file and method digests, unique source-anchored AST O/B/D/S harness, isolation, full-seal and missing-support controls, and two 64-case seeded targets. Updated C1 post-repair digest and added `test_torn_digest_is_post_constructor_corruption_and_fences_actor`, which checks intact source pixels, post-construction digest inconsistency, failing scorecard, `torn_frame` violation and no actor execute.
4. `docs/spec/jq3_r_r7_c1_fix_wender_multiwin_scorecard_9b7a3b.md`: updated observed integration SHA and C1 digest; added constructor/scorecard source coordinates, exact torn-fixture reproduction and proposed resolution. Retains complete 36-method pre-edit digest inventory and eight edited-method identities, with affected helper method included.
5. This `report.md`: bound evidence, changes, runtime status and limitations.
6. Sibling `result.json`: one-line bridge collection metadata, nonce, E0/E1 and all six artifact paths.

Only these exclusive write paths were changed on `bridge/jq3-r-r7-c1-fix-wender-multiwin-scorecard-9b7a3b/a2`, created directly from observed commit `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. No protected production module, inbox, protocol, main branch, or other worker outbox was changed.

## Test output observed

The **exact** required command was run in the ChatGPT VM from `/mnt/data`, after code publication:

```text
python3 -m unittest tests.test_jq3_r_r7_c1_fix_wender_multiwin_scorecard_9b7a3b
E
ERROR: tests (unittest.loader._FailedTest.tests)
ModuleNotFoundError: No module named 'tests'
Ran 1 test in 0.000s
FAILED (errors=1)
```

There is no repository checkout available in this VM, so this command failed at module discovery **before project code or any test assertion ran**. This is **not** an observed failure of the repaired code and **not** a green gate. Source/branch read-back verifies GitHub content and paths only. A separate local stdlib dataclass reproduction confirmed that an invalid digest is rejected by a constructor, while a validated detached frozen copy can be deliberately corrupted afterwards without affecting the source; this is not a substitute for running the actual repository test.

The a2 conductor note (external to this VM) reports that the preceding a1 host run failed the original torn-frame test because direct `replace(frame, digest="0" * 64)` raises `FrameValidationError`, producing a `component_stream_FrameValidationError` violation instead of `torn_frame`. That is the exact failure this repair addresses. `wender/perceive/session_registry.py:130-139` validates digest equality in construction; `wender/learn/multiwin_scorecard.py:502-516` emits `torn_frame` for a delivered frame with bad digest. The negative control must still fail and must not call execute.

## Seeds, fixtures and mutation dispositions

- O: catalogue `M-wender-learn-multiwin-scorecard-1`, `SEED_O=0xb150c4`, 64 generated-case **target**. Prior deterministic case 0 fixture: `xvfb_screen`, generation 3136, simulated elapsed 15919 ns, one expected SUCCESS plus one expected TIMEOUT. The proposed minimized valid witness keeps two manifest-sealed rows, admission and terminal distinctions.
- B: catalogue `M-wender-learn-multiwin-scorecard-2`, `SEED_B=0xb40017`, 64 generated-case **target**. Prior deterministic case 0 fixture: `godot_window` with RGB shape `(1, 0, 3)`; proposed minimal witness uses tag `f`, generation 1, RGB `(1,0,3)`, matching boolean truth and the canonical adapter key.
- Shrink budget: at most 32 validity-preserving attempts for each proved kill. The in-memory gate distinguishes real-control failures, semantic ASSERTION kills, survivors, compile/import errors, timeouts, missing anchors and equivalents. **Measured a2 kill/survivor/error counts, minimum actual witnessed cases, gate wall timings and total cases completed: ABSENT.** They cannot be inferred from the conductor's prior a1 result.

## Limitations

- Hard delivery condition still blocked: the exact gate has not reported `OK` in a full `bridge/integration` checkout in this VM. All nine original-method post-repair results are unmeasured here. Original method pre-repair outcomes were also not measured in this VM; their exact identities and digests are recorded in the owned design note.
- The source API has no per-step hash-chain or checkpoint seal. Row membership is a Counter identity check and reordering intact, correctly re-sealed rows is not categorically invalid. The replay verifier does not enforce new checkpoint dedup, unknown-positive-version refusal, mandatory `driver.reset`, or Store migration; such requirements remain for the externally owned verifier, not test-local shims.
- The optional J4 owned test path was absent. No live applications, network calls, native captures, persisted frames, production-code writes or unsupported sibling imports were introduced.
- PR collection is **not** a host acceptance assertion; an independent full-checkout green gate is required.

## ABSENT

- Full private repository checkout inside the ChatGPT VM; exact green unittest output.
- Measured 64-case mutation dispositions, shrinks, minimal actual case, and VM timing.
- Independently measured legacy pre/post outcomes for all nine exact IDs in a2.
- Proven production implementation defect beyond the reported invalid legacy torn fixture.
