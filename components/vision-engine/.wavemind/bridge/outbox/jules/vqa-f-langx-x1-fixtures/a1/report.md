# Source evidence

- Source read method: VM git clone of `oguirado/vision-engine` at ref `bridge/integration` (commit `eb6abfe0f85887c0396236d37ff9275ed91fd721` / cloned `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
- Evidence prompt line: `PROMPT-ID vqa-f-langx-x1-fixtures a1 4fa566230d8b6cfc`

# Evidence answers

- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def grid_params(W, H):`

# Changes

- `langx/x1/fixtures/README.md`: Created README documenting the layout, seed loading instructions, and full contracts for Kernels K1 and K2.
- `langx/x1/fixtures/gen_fixtures.py`: Created script using stdlib to deterministically generate `repack_cases.json`, `repack_src.bin`, `repack_dst.bin`, and `damage_cases.json`.
- `langx/x1/fixtures/check_fixtures.py`: Created verification script using stdlib to regenerate fixtures in memory, check byte-for-byte identity, validate JSON schema `langx.x1.fixtures/v1`, and recompute expected values with an independent reference implementation.
- `langx/x1/fixtures/test_gen_fixtures.py`: Created unit test suite verifying generation determinism, reference kernel worked check values, corrupted file detection (flipped byte), and wrong popcount detection.
- `langx/x1/fixtures/repack_cases.json`: Generated JSON metadata containing small, error, and large repack test cases.
- `langx/x1/fixtures/repack_src.bin`: Generated binary source data for small repack cases (~2.2 KiB).
- `langx/x1/fixtures/repack_dst.bin`: Generated binary expected destination data for small repack cases (~1.7 KiB).
- `langx/x1/fixtures/damage_cases.json`: Generated JSON metadata and bitset words / popcounts for damage test cases.

# Test output observed

- `python3 langx/x1/fixtures/gen_fixtures.py`:
  - Output: `Generated 38 repack cases, 41 damage cases.`
  - Output: `repack_src.bin size: 2216 bytes, repack_dst.bin size: 1682 bytes.`
  - Return code: `0`
- `python3 langx/x1/fixtures/check_fixtures.py`:
  - Output: `Verification SUCCESS: All fixtures verified byte-for-byte.`
  - Return code: `0`
- `python3 -m unittest discover -s langx/x1/fixtures -p test_gen_fixtures.py`:
  - Output: `Ran 4 tests ... OK` (timing labeled as VM timing: `200.795s VM`)
  - Return code: `0`

# Limitations

- None.

# ABSENT

- None.
