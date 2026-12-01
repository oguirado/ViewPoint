# Task Report: vqa-f-langx-x1-go-w2 / attempt a1

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit**: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- **Binding evidence**: PROMPT-ID vqa-f-langx-x1-go-w2 a1 340fe8e251ff4121; nonce `340fe8e251ff4121`

## Evidence answers
- **E0 (index 0)**: `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8` (SHA-256 of `vadapt/rtring.py` at `bridge/integration`)
- **E1 (index 1)**: `def grid_params(W, H):` (Line 15 of `visioncore/layout.py` at `bridge/integration`)

## Changes
- `langx/x1/go_w2/go.mod`: Module definition for `langx/x1/go_w2` with Go version 1.22.
- `langx/x1/go_w2/x1.go`: Core Go implementation of Kernel K1 (`RepackBGRXToRGB`), Kernel K2 (`DamageTiles`), error sentinels (`ErrDim`, `ErrStride`, `ErrShort`, `ErrRect`, `ErrGrid`), `Rect` struct, and helpers (`SplitMix64`, `FNV1a64`).
- `langx/x1/go_w2/x1_test.go`: Unit tests for 2x2 padded repack, error sentinels, 1920x1080 worked check, zero-width rect, partial bottom row rect, pinned SplitMix64/FNV1a64 test vectors, fixture test runner, and benchmark.
- `langx/x1/go_w2/README.md`: Module documentation, build result, test metrics, line count, and VM benchmark performance statistics.

## Test output observed
- `go vet ./...`: Returned 0.
- `go test -v ./...`: Returned 0 (6 unit tests passed, 1 fixture test skipped when `../fixtures` absent).
- Benchmark: `go test -bench=. ./...` executed `BenchmarkRepackBGRXToRGB-4` at 1826.26 MB/s.

## Limitations
- Shared conformance fixtures in `langx/x1/fixtures` were absent at test time, so `TestFixtures` gracefully skipped as designed.

## ABSENT
- None. All requested evidence was successfully verified and reported.
