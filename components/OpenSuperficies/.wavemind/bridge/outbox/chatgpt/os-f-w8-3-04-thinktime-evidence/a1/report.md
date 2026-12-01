# os-f-w8-3-04-thinktime-evidence a1 — builder report

## Source evidence
- Repository: oguirado/OpenSuperficies.
- All reads used the explicit GitHub ref bridge/integration. The GitHub refs API resolved it to observed commit 53df5672ba3b018db1c9ce5bc29317e5eee94676 before branch creation.
- Read the task card task.md and task.json at .wavemind/bridge/inbox/chatgpt/os-f-w8-3-04-thinktime-evidence/a1/ and all bound files: src/orchestratorbook/gobernador/gobernador.go, src/orchestratorbook/gobernador/estimador.go, docs/design/W8_WORKER_BANK.md, and src/w8seat/probes.go.
- Task metadata lists an older source commit 24bab9a46fe691224a81ace51c52b5fd2e20b1c2. This is different from the live integration ref; source answers below bind to the actual fetched bytes.
- PROMPT-ID os-f-w8-3-04-thinktime-evidence a1 afb22b2686de62bf

## Evidence answers
- E0, request_index 0, exact source SHA-256: e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50 (src/orchestratorbook/gobernador/gobernador.go).
- E1, request_index 1, exact source SHA-256: af4a7df2672460e68b4452e5d38bcf8da1cdda28f728b81a9242891e26509207 (src/orchestratorbook/gobernador/estimador.go).
- Computed over the GitHub connector-returned UTF-8 bytes without trimming; SHA-256 algorithm checked with the abc test vector.

## Changes
Everything is confined to src/w8evidence/thinkcapture/:
- parsers.go: parse aggregate proc stat, process stat with nested names, and cgroup cpu.stat; no host path reads.
- capture.go: explicit process start identity, measured tick frequency, engine/source pins, seed, requested/actual ticks, units, bounded supplied readers, fakeable monotonic clock, separate phase endpoints, preserved failed/censored markers.
- evaluate.go: overflow-checked deltas, exact CPU-time numerator and positive wall denominator for each phase; owned process, cgroup demand and host aggregate never summed; host background only as checked residual under explicit membership assertion.
- parsers_test.go: parser fixtures and fake-clock inputs.
- isolation_test.go: positive boot/step/THINK/collection fixtures; no cross-phase averaging.
- clock_test.go: missing frequency, nonpositive wall, PID reuse, stale sample and unit mismatch fixtures.
- counters_test.go: counter decreases, multiplication and addition overflow fixtures.
- retention_test.go: missing endpoints, failed/censored retention, bounded/partial readers, and invalid game capacity inference fixtures.
- The other two deliverables are report.md and result.json in the task outbox. No sealed files, module files, scripts, or CLI were edited.

## Test output observed
- Locally assembled an equivalent stdlib-only Go package with parser/recorder tests and executed go test -race -count=1 -v ./... using go1.23.2. Final observation: PASS, ok example.com/thinkcapture 1.046s. The local tests validate the implementation logic; they do NOT establish that the published split-file bytes or required GitHub target gate were executed.
- Positive cases observed PASS: aggregate host CPU parsing without counting guest fields twice, nested and spaced process names, cgroup microseconds, process identity, four independent phases, exact THINK ratios, host background residual when group membership is asserted, bounded readers, retained censored and failed interval reasons.
- Must-FAIL observations: absent frequency -> AUSENTE; missing endpoint -> AUSENTE; zero/nonpositive wall -> REFUSED; decreasing cgroup or host counters -> REFUSED; PID reuse -> REFUSED; stale sample -> REFUSED; mismatched units or source pins -> REFUSED; oversized multiply, sum, or wall interval -> REFUSED; truncated supplied host text -> REFUSED; bounded-reader input too large -> REFUSED; idle CPU and inference-seat count -> cannot establish game capacity.
- Earlier failures were observed and corrected: first local test run failed because a synthetic process-stat fixture placed starttime at the wrong index. Second run failed because a truncated nonempty host row was AUSENTE rather than REFUSED. After correcting those, the local race-enabled run passed.
- All eight published source/test files were fetched back explicitly from branch bridge/os-f-w8-3-04-thinktime-evidence/a1. No source matches for task-forbidden docker run/cp, quoted run, JournalCreate, or os/exec patterns were found.
- Required repository gate with taskset -c 10-14, go test -race -p 5 -count=1, and grep checks: NOT EXECUTED by the GitHub connector. No unobserved gate result is claimed.

## Limitations
- Caller supplies the source text, measured frequency and monotonic clock. Cgroup membership is a separately asserted provenance fact, not discovered here.
- The package cannot infer game throughput capacity from idle CPU or inference-seat counts; no live host measurements or workload benchmark were performed.
- No CLI/script was added, so exit-code mappings 0/2/3/4/5/6/7 are inapplicable to this unit package. The go test process status is only test-runner status.
- PR publication is collection, not acceptance.

## ABSENT
- Host measurement values, live source pins, measured game capacity, verified external cgroup membership and integration gate execution: AUSENTE.
- No claim is made about runtime orchestration or historical source-commit reconciliation beyond the ref explicitly observed.
