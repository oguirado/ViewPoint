# Report: os-f-rd4-03-v3-rects / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `cdc8fd910cc2ca766779b629afb99cd85f8946d0`
- Evidence binding: `PROMPT-ID os-f-rd4-03-v3-rects a1 1264afe8db6e8a85; read source at commit cdc8fd910cc2ca766779b629afb99cd85f8946d0 at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `2039a2cb5c05c6b27eba3b83c24b44a77d46b2c6e1f9aa3ddd97048952f1921f`
- E1 (request_index 1): `\t\tif err := json.Unmarshal(b, &r); err != nil || len(r) != 4 {`

## Changes
- Created `src/cubook/exec/wlplan_v3_rd4_test.go` containing 3 unit tests:
  - `TestV3DivRect0OffScreenRefused`: verifies that a plan item with an off-screen `div_rect0` (`[1500,0,640,480]` on a 1920x1080 resolution) is refused with rc 5 (`E_GATE`).
  - `TestV3DragRectVerticalOffScreenRefused`: verifies that a drag step moving vertically to push the derived `div_rect` below y=1080 (e.g. from y=800 to y=900 with height 200) is refused with rc 5 (`E_GATE`) while x delta stays on-screen.
  - `TestV3RectLen3Schema`: verifies that a 3-integer rect array (e.g. `[100, 100, 200]`) fails schema validation with rc 2 (`E_SCHEMA`).

## Test output observed

### Clean codebase test run
Command: `env -u OS_CU_TEST go test -p 5 -count=1 ./src/cubook/exec/ -run TestV3` (rc: 0)
Output:
```
ok  	opensuperficies.local/srf/src/cubook/exec	0.026s
```

### Mutant 1 test run
Mutant: Dropping `div_rect0` append near line 151 of `src/cubook/exec/wlplan_v3.go`.
Command: `env -u OS_CU_TEST go test -p 5 -count=1 ./src/cubook/exec/ -run TestV3` (rc: 1)
Output:
```
--- FAIL: TestV3DivRect0OffScreenRefused (0.00s)
    wlplan_v3_rd4_test.go:31: expected off-screen div_rect0 to be refused, got nil error
FAIL
FAIL	opensuperficies.local/srf/src/cubook/exec	0.018s
```

### Mutant 2 test run
Mutant: Zeroing y drag delta at line 162 (`cur[1] + (ly - py)*0`) of `src/cubook/exec/wlplan_v3.go`.
Command: `env -u OS_CU_TEST go test -p 5 -count=1 ./src/cubook/exec/ -run TestV3` (rc: 1)
Output:
```
--- FAIL: TestV3DragRectVerticalOffScreenRefused (0.00s)
    wlplan_v3_rd4_test.go:65: expected vertically off-screen derived div_rect to be refused, got nil error
FAIL
FAIL	opensuperficies.local/srf/src/cubook/exec	0.014s
```

### Mutant 3 test run
Mutant: Changing `len(r) != 4` to `len(r) < 3` at line 137 of `src/cubook/exec/wlplan_v3.go`.
Command: `env -u OS_CU_TEST go test -p 5 -count=1 ./src/cubook/exec/ -run TestV3` (rc: 1)
Output:
```
--- FAIL: TestV3RectLen3Schema (0.00s)
    wlplan_v3_rd4_test.go:96: expected rc 2 (E_SCHEMA), got rc 5 (E_GATE: rect div_rect0 [100 100 200] outside the 1920x1080 screen)
FAIL
FAIL	opensuperficies.local/srf/src/cubook/exec	0.019s
```

## Limitations
None.

## ABSENT
None.
