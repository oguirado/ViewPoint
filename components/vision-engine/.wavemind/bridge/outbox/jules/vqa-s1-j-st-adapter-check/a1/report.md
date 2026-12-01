# Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9637587da02809d2600a8cef0dc99b596e36a046`
- Evidence: `PROMPT-ID vqa-s1-j-st-adapter-check a1 bbe3b9ac703abad7`

# Evidence answers
- E0 (request_index 0): `37e4074e73a5646a3cdc5700655d86c68ea0b8db495dc17ad807d724339d5707`
- E1 (request_index 1): `                            v = vector(module.subtile_motion(prev, cur, grid.s,`

# Changes
- `tools/st_adapter_check.py`: Implemented adversarial checker for sub-tile motion adapters against 9 stale-cache risk attack scenarios with JSON report output.
- `tests/test_st_adapter_check.py`: Implemented unit tests verifying reference self-passes and detection of mutant adapters.

# Test output observed
- `python3 -m unittest tests.test_st_adapter_check`:
  ```
  ....
  ----------------------------------------------------------------------
  Ran 4 tests in 0.807s

  OK
  ```

# Limitations
- None.

# ABSENT
- None.
