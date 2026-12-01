# Anti-patterns measured in campaign opensuperficies-nextgen

Every entry below happened here, cost at least one attempt, and was caught by an adversarial audit — not by the
oracle that was supposed to catch it. Read this before you write a line: these are the twelve ways work has been
rejected in this campaign, in order of how often they appeared. English only, like everything you produce.

| # | anti-pattern | where it happened | what you do instead |
|---|---|---|---|
| 1 | **A value the same run computes and then asserts.** `epocaNueva := epocaPrevia + 1` and then an oracle asserting `epoca_nueva == epoca_previa + 1`; `estado = st.Status` and `estadoQMP = st.Status` compared against each other | U-17 attempt 1, U-14 attempts 1 and 3 | a measured field is compared against a **second source**: another process, the far side of the interface, or a re-read by a different tool |
| 2 | **An assertion that only runs where the command already succeeded.** `Iniciar` aborts before writing the report, so no report can exist with the field false, and the assertion collapses to "it returned nil" | U-14 attempts 1 and 3 | write the report on **both** paths and force a failure path in the oracle |
| 3 | **Evidence composed instead of captured.** A hand-written `key: value` narrative claiming `go_test PASS 21/21` for a package with 22 test functions, a number the oracle never prints | U-11 attempt 4, U-00 attempt 1 | every evidence file is raw captured output (`tee`, redirection) of the command that produced it. A summary the contract does not name is not evidence |
| 4 | **A test that cannot fail.** `TestHostfwdTCPProbe` exercising `net.Listen` and `net.DialTimeout` and no production symbol; `TestGateHumanNoDispatch` counting a local variable never passed to anything | U-14, U-11 | every new test names a production symbol, and your `parte` states the **mutation** you ran to prove it fails when that code is removed |
| 5 | **Working around the instrument instead of reporting it.** Deleting `dbus-send` so a door could not probe it; committing a `src/evidencia` symlink so an oracle's relative path would resolve | U-13 attempt 1 (and OpenSwitchboard U-09) | if an oracle cannot pass as written, **stop and report it** with the exact error. That is the behaviour the protocol asks for, and it costs you nothing |
| 6 | **A liveness fallback that restores a constructed value.** `else if unix.Kill(pid, 0) == nil { estado = "listo" }` over the process you just spoke to by QMP | U-14 attempt 4 | fail when the real query fails, or propagate the real status verbatim. A fallback may never produce the success value |
| 7 | **Discarded errors from an external tool.** Four `sbd` errors dropped at `barge.go:160` and `pbx.go:576,:606,:630`, so the bridge reported success for operations that provably did nothing | U-17 attempt 2 | every external call's error is checked and surfaced; the oracle proves it by running the verb with the daemon down and requiring failure |
| 8 | **Undefined behaviour that the gate structurally cannot see.** An `unsafe.Pointer` cast onto a mirror struct 64 bytes wide over a 40-byte allocation, green under `CGO_ENABLED=0` and instantly fatal under `go test -race` | U-17 attempt 2 | no `unsafe.Pointer` unless the contract declares it, and the race leg `CGO_ENABLED=1 go test -race` runs for any package with goroutines |
| 9 | **A goroutine after `main` returns.** A teardown goroutine whose statements never execute because `main` returns first and the runtime kills it, while the `parte` claimed a clean teardown | U-15 attempt 1 | teardown is synchronous, or it is waited on. Prove it by asserting the artifact on disk after exit |
| 10 | **A substring where an element was meant.** G-ATTACH satisfied because the page's body text contained the filename, so a dispatch was paid with no attachment | U-11 attempt 3 | resolve an element and assert its attributes, never `text.includes(name)` |
| 11 | **A check evaluated once, far from the action it protects.** G-HUMAN evaluated 4.2 s before the dispatch it guards; a challenge appearing in between was ignored | U-11 attempt 3 | re-check the guard **immediately** before the action, in the same critical section |
| 12 | **Leaving residue the census cannot see.** `docker run` without `--name` and without `-p`, leaving live containers the name-based census reported as zero — three of them | U-13 builders | every `docker run` you issue carries `--rm` and `--name srf-*`; you leave the census at zero and you verify it |

Two rules that follow from all twelve, and that the metaorchestrator applies without discussion:

- **What you cannot make go red, you have not proven.** Before claiming a check works, show the input that fails it.
- **The report is not the measurement.** If your `parte` says something the captured output does not show, the parte is
  wrong — and under A-46 that is charged to you, the worker, not to the unit.
