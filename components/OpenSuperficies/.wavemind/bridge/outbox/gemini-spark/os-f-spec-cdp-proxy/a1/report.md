# Builder Report: `os-f-spec-cdp-proxy` (`a1`)

## Source evidence

All task inbox files and bound source files were read from repository `oguirado/OpenSuperficies` at `ref="bridge/integration"` via the connected `gemini-spark-mcp` GitHub MCP server:

- **PROMPT-ID**: `PROMPT-ID os-f-spec-cdp-proxy a1 3d4f886b19d1cf01`
- **Requested ref**: `bridge/integration`
- **Observed `bridge/integration` HEAD commit**: `cdc8fd910cc2ca766779b629afb99cd85f8946d0` (initial read) / `538d404faed8d2b2a76eefa53f180a598a4edd7a` (branch creation base)
- **Task dispatch commit on `bridge/integration`**: `12fc2baa6830793786be66b487670bd629803bb6`
- **Source commit recorded in `task.json` (`observed_source_commit`)**: `d4a2047c115634dc97760d821fbd3145024e5d2e`
- **Inbox and bound source files read at `ref="bridge/integration"`**:
  - `.wavemind/bridge/inbox/gemini-spark/os-f-spec-cdp-proxy/a1/task.md` — Git blob SHA-1 `98d6e646abc9a013fa3000db2d94dc2d2d3e441c` (commit `12fc2baa6830793786be66b487670bd629803bb6`)
  - `.wavemind/bridge/inbox/gemini-spark/os-f-spec-cdp-proxy/a1/task.json` — Git blob SHA-1 `4a65e3ad7c56ab3c580def3d6a6760198b1191dc` (commit `12fc2baa6830793786be66b487670bd629803bb6`)
  - `docker/cu/oracle/cdp_proxy.py` — Git blob SHA-1 `ad89d9c959f1c8db4003d916c951f4d4611fc5d9`, 488 lines, SHA-256 `c39c0a79d5a36b5138b6b8c2f7e99c5ebfedd2f5f0fe97efbc3a20f7e94930d6` (commits `ff81d5419d0df173919ccab8c8b8e8297d879f08`, `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docker/cu/oracle/allowlist.json` — Git blob SHA-1 `d845ae841a22aefb49ff70bdd753ff479af8cd27`, 23 lines, SHA-256 `545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434` (commits `ff81d5419d0df173919ccab8c8b8e8297d879f08`, `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docker/cu/oracle/argv_policy.py` — Git blob SHA-1 `c31c4afbb5f9966dbde90565d604973589d8865b`, 19 lines, SHA-256 `1af7f6936775f9dcb141412b62799d7576f69f7949fadda75a871bad4370efed` (commit `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docker/cu/oracle/argv_refusal.json` — Git blob SHA-1 `769481a6681622a98ce328ba277a9d49f5e7febd`, 21 lines, SHA-256 `326b0a0582ecb7e051735e97acd484d03a07e00b627b0772cf0d5f008ca242da` (commit `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docker/cu/oracle/no_listener.py` — Git blob SHA-1 `55e8f7e4d016185f89f1c524d45a555541daeacd`, 86 lines, SHA-256 `56ffd1aa368e23c742062ed5abcac2e2104e44085ed25df232172e5fc3e0e0e0` (commits `ff81d5419d0df173919ccab8c8b8e8297d879f08`, `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docker/cu/oracle/launch-oracle-cu.sh` — Git blob SHA-1 `570bccc65e520f992ae958af91594bdce5eda8c6`, 17 lines, SHA-256 `b0234c29a2c63b4c85bba55a842d393cb3d7e3503741522ae32adcff1966d365` (commit `ff81d5419d0df173919ccab8c8b8e8297d879f08`)
  - `docker/cu/tests/test_cdp_proxy.py` — Git blob SHA-1 `70b186fb04d14e78ae1bd4874aca93a8d19210f1`, 543 lines, SHA-256 `801f4c63a39e389fa9cfff35bb197292ed038096c0a0fdb5fae1c0e891cb0419` (commits `ff81d5419d0df173919ccab8c8b8e8297d879f08`, `3b320f3d458a1ad2bfff0f89ce5776f9ef293c49`)
  - `docs/CU_W6A.md` — Git blob SHA-1 `146191af1f607e14141238da3de4366c19ec8dae`, 28 lines, SHA-256 `7f005575a669a52f95fafa2e27e215835ee2c3c4edf3f45c7605dfd4bf688625` (commits `79fc0a2d1ce31e8819be281a3ca6a1d8add6e40c`, `6a1de8d6c25ff16f510aeb06abb032f2380809d6`)

## Evidence answers

- **E0 (`request_index: 0`)**: `c39c0a79d5a36b5138b6b8c2f7e99c5ebfedd2f5f0fe97efbc3a20f7e94930d6`
- **E1 (`request_index: 1`)**: `DEFAULT_MAX = 100 * 1024 * 1024  # M, OS_DISTIL L14 (http_connection.cc 100 MiB)`

## Changes

- `docs/spec/CDP_PROXY_SPEC.md`: Wrote the complete code-derived specification of the W6a read-only CDP proxy with source SHAs at the top, `path:line` / `path:start-end` citations on every factual sentence, code quotes bounded to `<= 3` lines, no external URLs, no performance numbers, covering framing and the `lim = min(L, M+1)` rule, `max_frame_bytes` (`104857600` / 100 MiB), default-deny exact method matching for browser and session methods, params validation modes (`empty`, `exact`, `keys`, `scene_url`), session binding and candidate tracking on `Target.attachedToTarget` and `Target.targetInfoChanged`, the `refused_explicit` list, refusal rows (`os.cu.oracle-proxy/v1`) and exit codes (`0`, `2`, `5`, never `1`), the shim `argv` refusal policy (`argv_policy.py` and `argv_refusal.json`), the `no_listener.py` check and `BASELINE`, and a 58-row refusal path table mapping each refusal path to its covering test in `docker/cu/tests/test_cdp_proxy.py` or `AUSENTE`.
- `.wavemind/bridge/outbox/gemini-spark/os-f-spec-cdp-proxy/a1/result.json`: Created single-line canonical result envelope for `os-f-spec-cdp-proxy` attempt `a1`.
- `.wavemind/bridge/outbox/gemini-spark/os-f-spec-cdp-proxy/a1/report.md`: Created this builder report documenting source evidence, evidence answers, changes, observed VM test outputs, limitations, and `ABSENT` items.

## Test output observed

1. **Acceptance gate check (`VM`)**:
```text
$ test -s docs/spec/CDP_PROXY_SPEC.md
(rc=0)
```
2. **Fake-fixture unit test suite (`python3 -B docker/cu/tests/test_cdp_proxy.py -v`, `VM`)**:
```text
$ python3 -B docker/cu/tests/test_cdp_proxy.py -v
Ran 43 tests [VM]

OK (rc=0)
```

## Limitations

- The `gemini-spark-mcp` `get_file_contents` tool response surfaces the `TextContent` status line (`successfully downloaded text file (SHA: <blob_sha>)`) and omits the `EmbeddedResource` body; exact file bytes were reconstructed from the commit diffs on `bridge/integration` via `list_commits` and `get_commit(detail="full_patch")` and verified byte-for-byte via `git hash-object` against the Git blob SHA-1s returned by `get_file_contents(..., ref="bridge/integration")`.
- Per `docs/CU_W6A.md:3` and task rules, no live Chromium, Docker, X11, Xvfb, or network was run; all tests executed against the fake fixtures only.

## ABSENT

- Direct runtime lookup of `self.al["refused_explicit"]` in `docker/cu/oracle/cdp_proxy.py` (`AUSENTE`: `cdp_proxy.py:14` and `cdp_proxy.py:63` require the key in `allowlist.json`, and `cdp_proxy.py:133-137` refuses those methods via default-deny lookup in `browser_methods` / `session_methods`).
- Live capsule listener baseline measurement (`OD-2`) in `docker/cu/oracle/no_listener.py` (`AUSENTE` pending operator decision `OD-2`; `/tmp/.org.chromium.Chromium.XXXXXX/SingletonSocket` is refused with `rc 5` until `OD-2` is answered, per `docker/cu/oracle/no_listener.py:9`, `docker/cu/tests/test_cdp_proxy.py:530-536`, and `docs/CU_W6A.md:25,28`).
- Direct unit tests inside `docker/cu/tests/test_cdp_proxy.py` for refusal paths #5, #6, #16, #21, #24, #25, #27, #29, #31, #37, #39, #40, #41, #42, #43, #45, #53, and #58 (`AUSENTE` in `docker/cu/tests/test_cdp_proxy.py`, as tabulated in `docs/spec/CDP_PROXY_SPEC.md` Section 10).
