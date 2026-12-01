# Agents

Rules for coding agents: code in src/ cmd/ cockpit/ vision/ capsule/; gates scripts/cu/gates.sh + run_suite.sh must stay green; archived material lives in _sobrante/ (do not edit).

Hyperbook of the cubook code: `docs/HB_OS.md` (book `hyperbooks/HB-OS-cubook/`, gate `bash hyperbooks/_tools/os/hb_os_gates.sh HB-OS-cubook`, contracts `contracts/cubook/`). Never edit `hyperbooks/_tools/hbtools_v2/` or `hyperbooks/COMPANION_FORMAT.json`.

## External web agents (ChatGPT / Gemini / Jules)
- Work only on branch `web/<tool>/<task-id>`; open a PR; never push to `main`; never tag.
- Read first: this file, `QUICKSTART.md`, `llms.txt`, and the relevant HyperBook (`docs/HB_OS.md`, `hyperbooks/HB-OS-cubook/book.md`).
- Tests (exact commands, no network, no GPU): `bash scripts/cu/gates.sh` and `bash scripts/cu/run_suite.sh` (the hyperbook and contracts gates run inside; also `bash hyperbooks/_tools/os/hb_os_gates.sh HB-OS-cubook`). Both default to `taskset -c 10-14`; set `CU_CPUSET` if your VM has fewer cores. Do NOT run `make test` or `go test ./src/...` (it starts a host X server and moves the pointer).
- Performance numbers from your VM are NOT evidence: tag them `[VM]`, never `[MEASURED]`.
- No docker, capsule or image builds; no live X11/Xvfb/Chromium runs.
- The Chromium labelling oracle (`docker/cu/oracle/`, `bench/oracle/`) is read-only and never live for you: do not start Chromium or any CDP client, do not widen `docker/cu/oracle/allowlist.json`, `--remote-debugging-pipe` exists only in the oracle shim, never edit `bench/oracle/ORACLE_SPEC_v1.json` (journalled by the conductor); tests use fakes and hand-written payloads.
- Frames never touch disk (STORAGE LAW): `/dev/shm` only; `scripts/cu/g_disk_frames.py` must stay green.
- Do not touch sealed trees or pins: `contexto/LINEA-BASE-V1*`, `contexto/SELLO-FASE-0*`, `SELLO-FASE-0*`, `INVENTARIO-ARTEFACTOS*`, `eval/hb_os/{PREREG.md,dev,heldout,runs}`, `bench/wl/prereg_wl*.json`, `vision/VENDORED.json` and the vision wheel pin, `hyperbooks/_tools/hbtools_v2/`, `hyperbooks/COMPANION_FORMAT.json`, `_sobrante/`. Many files carry `.sha256` siblings: leave them alone.
- Exit codes in new code: 0, 2..7; never 1.
- Every PR body states: task id, files touched, commands run with rc, open questions.
- W8 exception (operator 2026-10-20 item 11): agents may create/destroy capsules only via the osworker seat socket; image builds still need builder_approval.json.
