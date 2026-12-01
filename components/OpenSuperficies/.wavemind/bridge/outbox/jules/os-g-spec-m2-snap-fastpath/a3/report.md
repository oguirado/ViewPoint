# Report for task `os-g-spec-m2-snap-fastpath` attempt `a3`

## Source evidence
Cloned repository at `bridge/integration` commit `7921973c89e307b785e7464ddc4036d919d9ee68`.
Bound source files verified at `bridge/integration`:
- `cmd/srf-cu-snap/main.go`
- `cmd/srf-cu-snap/main_test.go`
- `cmd/srf-cu-snap/main_w3_test.go`
- `src/cubook/capture/fbsrc.go`
- `src/cubook/capture/fbsrc_test.go`
- `src/cubook/capture/xwd.go`
- `src/cubook/capture/snap.go`
- `src/cubook/capture/guard.go`
- `src/cubook/capture/runargs.go`
- `contracts/cubook/schemas/os.cu.capture-receipt-v1.schema.json`
- `docs/CU_KNOWN_LIMITATIONS.md`

## Evidence answers
- **E0 (request_index 0)**: `99a2bdd58b9d2a0969b33434b061c1c535481a84678aceaefd9891aecb290cea`
- **E1 (request_index 1)**: `const CapsuleUID = 10001`

## Changes
- `docs/spec/M2_CAPTURE_SNAP_SPEC.md`: Wrote specification derived from Go codebase for single-frame capture fastpath. Fully specifies CLI flags, exit codes (0, 2..7, never 1), XWD header bounds checking, mmap/ReadAt access, BGRX to RGB conversion loop, det_sha256 computation, receipt fields, storage law, xshm KL-22 limitations, umask/file permissions, capsule run constraints, and includes full Invariants and Refusals tables. Every line citation verified against exact file line counts at `bridge/integration`.

## Test output observed
```
ok  	opensuperficies.local/srf/cmd/srf-cu-snap	0.021s
ok  	opensuperficies.local/srf/src/cubook/capture	2.556s
```

## Limitations
None.

## ABSENT
Nothing.
