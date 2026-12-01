# Report for wa1-jules-state-budget (attempt a1)

## Source evidence
- Read repo `oguirado/wender-agent` at ref `bridge/integration` (commit `851e4cc3d9c5f9eae1f024425fe1703308f69262`).
- Checked bound source files: `llms.txt`, `AGENTS.md`, `docs/STATE.md`, `hyperbooks/HB-WA-a0-arch/book.md`, `wender/state/schema.py`, `tests/test_repo_conventions.py`, `tests/test_layers.py`, `tools/anchors.py`, `tests/test_state_schema.py`, `wender/state/wender.state.v1.schema.json`.

## Evidence answers
- E0: `The integration fixture page (27 raw AX nodes, 10 emitted) produces a 2148-byte STATE`
- E1: `| Q3 | Per-STATE token budget | TARGET, value AUSENTE |`

## Changes
- `tools/state_budget.py`: Built STATE size and token budget reporter and trimmer tool (`wa.tools.state_budget`, layer 0, owner ARCH, deps `wa.state.schema`, book `HB-WA-a0-arch`). Implemented `@anchor:wa.tools.state_budget.report`, `@anchor:wa.tools.state_budget.trim`, and `@anchor:wa.tools.state_budget.main`.
- `tests/test_state_budget.py`: Implemented unit tests verifying integer-only report metrics for 1, 50, and 2000 node STATEs, preservation of actionable nodes and emitted ancestors, deterministic trimming behavior, `validate_state` compliance, and `ValueError` for impossible budgets.

## Test output observed
```
................
----------------------------------------------------------------------
Ran 17 tests in 0.419s

OK
```

## Limitations
None.

## ABSENT
None.
