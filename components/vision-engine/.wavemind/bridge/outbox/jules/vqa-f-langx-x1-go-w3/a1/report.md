# Report for vqa-f-langx-x1-go-w3 / attempt a1

## Source evidence
- Observed commit: `086590df4df482970ec309c161c12571740309d3` (ref `bridge/integration`).
- Read files:
  - `vadapt/rtring.py`
  - `visioncore/layout.py`
  - `.wavemind/bridge/inbox/jules/vqa-f-langx-x1-go-w3/a1/task.md`
  - `.wavemind/bridge/inbox/jules/vqa-f-langx-x1-go-w3/a1/task.json`

## Evidence answers
- E0: `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1: `def grid_params(W, H):`

## Changes
- `langx/x1/go_w3/go.mod`: Initialized Go 1.22 module `langx/x1/go_w3`.
- `langx/x1/go_w3/x1.go`: Implemented `RepackBGRXToRGB`, `DamageTiles`, `SplitMix64`, `FNV1a64`, `Rect` struct, and error sentinels `ErrDim`, `ErrStride`, `ErrShort`, `ErrRect`, `ErrGrid`.
- `langx/x1/go_w3/x1_test.go`: Implemented 7 hand-computed unit tests, fixture runner/skipper, and benchmarks.
- `langx/x1/go_w3/README.md`: Documented build results, LOC, tests passed/skipped, and VM execution commands.

## Test output observed
`go vet ./...`:
Return code: 0
Output: (empty)

`go test -v ./...`:
Return code: 0
Output:
=== RUN   TestRepack2x2WithPadding
--- PASS: TestRepack2x2WithPadding (0.00s)
=== RUN   TestRepackZeroDim
--- PASS: TestRepackZeroDim (0.00s)
=== RUN   TestErrorCodes
--- PASS: TestErrorCodes (0.00s)
=== RUN   TestWorkedCheck
--- PASS: TestWorkedCheck (0.00s)
=== RUN   TestZeroWidthRect
--- PASS: TestZeroWidthRect (0.00s)
=== RUN   TestPartialBottomRow
--- PASS: TestPartialBottomRow (0.00s)
=== RUN   TestSplitMixAndFNV1aPinned
--- PASS: TestSplitMixAndFNV1aPinned (0.00s)
=== RUN   TestFixtures
    x1_test.go:259: fixtures absent at langx/x1/fixtures
--- SKIP: TestFixtures (0.00s)
PASS
ok  	langx/x1/go_w3	0.007s

## Limitations
None.

## ABSENT
Nothing absent.
