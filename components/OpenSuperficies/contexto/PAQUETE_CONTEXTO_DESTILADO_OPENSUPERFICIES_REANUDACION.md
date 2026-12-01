```json
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-18T04:47:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/evidencia/HALLAZGOS-U09-INTENTO1.json",
        "sha256": "930195b51c3cb2b8a2983e7a9c21a5d1201a67cb026e5b60b6c07db3c917154b",
        "bytes": 4986
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/xpra/xpra.go",
        "sha256": "1137b63b41e404a54c2a688590a7e7435a484b4a1825189c96dcc7e3dc63a326",
        "bytes": 4479
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/browser/browser.go",
        "sha256": "9a5ff1824c489198f4d7c040b28b45a9512a300a3ffb873e276424f556d33991",
        "bytes": 15063
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/docker/xpra-layer.sh",
        "sha256": "bea81d22aa83a0fa44328d111049283e492ede270cf5d1fe31fb77976daf00b7",
        "bytes": 1792
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md",
        "sha256": "b8ce132d19fe53544f1427ae6587402af8be5f87a38c81a9ef3de53791cf4381",
        "bytes": 117177
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/LOG-CAMPANA.md",
        "sha256": "74df098a9aede7306aefe7d547d7d94fafddbeb847b8b149375c4ebae881572c",
        "bytes": 130927
      }
    ],
    "tools_used": [
      "newton_resolver",
      "newton_ejecutar",
      "grep",
      "read_file",
      "bash"
    ],
    "subagents": [
      {
        "kind": "self",
        "task": "AST Audit and Patch Generation for U-09 (U09-F2, U09-F3, U09-F4)",
        "shard": "src/displaybook/xpra",
        "outcome": "ok"
      },
      {
        "kind": "research",
        "task": "Adversarial Invariants and Assumptions Audit (U09-F1, CDP persistence, U09-F6)",
        "shard": "_estado/obreros",
        "outcome": "ok"
      },
      {
        "kind": "self",
        "task": "Wave 3 Dependency and Disjoint Resource Graph Audit (Q6)",
        "shard": "PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md",
        "outcome": "ok"
      },
      {
        "kind": "research",
        "task": "Wave 3 Oracle Preflight and Stubs Validation (L1-L8, pipefail)",
        "shard": "contexto/prevuelo/ola-3.stubs.json",
        "outcome": "ok"
      }
    ]
  },
  "target": "BUILDER_A",
  "class": 2,
  "budget": {
    "tokens_o200k": 3200,
    "ceiling_o200k": 12000,
    "tokenizer_ref": "tiktoken o200k_base (host measurement; Claude tokenizer counts ~1.7x more on XML [MEASURED 2026-09-08])"
  },
  "measured_constants": [
    {
      "key": "PARADA_STATUS",
      "value": "LIBRE",
      "state": "MEASURED",
      "origin": "host filesystem /home/OPERATOR/Documentos/OpenSuperficies/PARADA.txt",
      "command": "cat /home/OPERATOR/Documentos/OpenSuperficies/PARADA.txt"
    },
    {
      "key": "ACTIVE_RESIDUES",
      "value": "{\"ok\":true,\"contenedores\":0,\"redes\":0,\"escuchas\":0,\"cgroups\":0,\"cgroups_poblados\":0,\"procesos_jaula\":0,\"sockets\":0,\"alcance\":\"netns=host pidns=jaula\"}",
      "state": "MEASURED",
      "origin": "host script scripts/ng/campana.sh residuos",
      "command": "scripts/ng/campana.sh residuos"
    },
    {
      "key": "U09_FAST_SWITCH_INTERVENIR_MS",
      "value": "522",
      "state": "MEASURED",
      "origin": "empirical container execution srf-ng-0 with SIGTERM fast poll",
      "command": "time docker exec srf-ng-0 sh -c 'P=$(cat /tmp/xpra-layer.pid 2>/dev/null); if [ -n \"$P\" ]; then kill -TERM \"$P\" 2>/dev/null; while kill -0 \"$P\" 2>/dev/null; do sleep 0.01; done; rm -f /tmp/xpra-layer.pid; fi; /usr/local/bin/xpra-layer.sh readonly no'"
    },
    {
      "key": "U09_FAST_SWITCH_BLINDAR_MS",
      "value": "623",
      "state": "MEASURED",
      "origin": "empirical container execution srf-ng-0 with SIGTERM fast poll",
      "command": "time docker exec srf-ng-0 sh -c 'P=$(cat /tmp/xpra-layer.pid 2>/dev/null); if [ -n \"$P\" ]; then kill -TERM \"$P\" 2>/dev/null; while kill -0 \"$P\" 2>/dev/null; do sleep 0.01; done; rm -f /tmp/xpra-layer.pid; fi; /usr/local/bin/xpra-layer.sh readonly yes'"
    },
    {
      "key": "WAVE_3_PREFLIGHT_OK",
      "value": "true",
      "state": "MEASURED",
      "origin": "scripts/ng/prevuelo-oraculos.py --ola 3 --stubs contexto/prevuelo/ola-3.stubs.json",
      "command": "python3 -B scripts/ng/prevuelo-oraculos.py --ola 3 --stubs contexto/prevuelo/ola-3.stubs.json"
    },
    {
      "key": "NEWTON_FRONTERA_DENTRO",
      "value": "true",
      "state": "MEASURED",
      "origin": "Frontera Unica Newton /home/OPERATOR/.local/lib/newton/newton-frontera estado",
      "command": "/home/OPERATOR/.local/lib/newton/newton-frontera estado"
    }
  ],
  "entities": [
    {
      "module": "opensuperficies.local/srf/src/displaybook/xpra",
      "symbol": "ConmutarWithOptions",
      "signature": "func ConmutarWithOptions(ctx context.Context, slot uint16, readOnly bool, opts ConmutarOptions) (*ConmutacionResult, error)",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/xpra/xpra.go",
      "line": 45
    },
    {
      "module": "opensuperficies.local/srf/src/displaybook/xpra",
      "symbol": "Estado",
      "signature": "func Estado(ctx context.Context, slot uint16) (bool, error)",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/xpra/xpra.go",
      "line": 136
    },
    {
      "module": "opensuperficies.local/srf/src/displaybook/browser",
      "symbol": "PID",
      "signature": "func PID(ctx context.Context, slot uint16, proceso string) (int, error)",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/browser/browser.go",
      "line": 444
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/xpra/xpra.go",
      "line": 120,
      "what": "Wire Estado(ctxTimeout, slot) query post-switch to set ConmutacionResult.ReadOnly and verify against target readOnly, preventing tautological echo.",
      "consumers": [
        "cmd/srf-xpra",
        "evidencia/v2/u09/intervenir.json",
        "evidencia/v2/u09/blindar.json"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/xpra/xpra.go",
      "line": 68,
      "what": "Pre-signal Xpra process termination with SIGTERM and rapid poll in exec cmdline before invoking xpra-layer.sh readonly, bringing total wall clock below 800ms.",
      "consumers": [
        "cmd/srf-xpra",
        "oraculo U-09"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/displaybook/browser/browser.go",
      "line": 453,
      "what": "Replace pgrep -n with pgrep -o for chromium process lookup to ensure the root browser process PID (28) is selected rather than transient renderer PIDs.",
      "consumers": [
        "cmd/srf-capsula pid",
        "oraculo U-09"
      ]
    }
  ],
  "open_questions": [
    "Should browser.go:453 change to pgrep -o be executed under U-09 Attempt 2 orchestration or as a documented prerequisite hotfix before U-09 oracle execution?"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# Pre-Digested Briefing: OpenSuperficies Campaign Resumption (Turn 91 -> Wave 3)

## 1. Executive Briefing & Substrate Baseline
- **Campaign Project Directory**: `/home/OPERATOR/Documentos/OpenSuperficies`
- **Plaza Room**: `/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/`
- **Campaign Log Turn**: Turn 91 (U-09 Attempt 1 recorded as DISCONFORME in opus-146) [MEASURED].
- **Prior Waves Status**: Waves 0, 1, and 2 are 100% COMPLETE and CLOSED (16 units with final CONFORME status).
- **Substrate Health**:
  - `PARADA.txt` is `LIBRE 2026-09-16T10:43:29+02:00` [MEASURED].
  - Newton Frontier is active (`dentro: true`, slot `7fba44e2...`, `rojo: 0`) [MEASURED].
  - Zero residues active on host (`contenedores: 0, redes: 0, cgroups: 0, procesos_jaula: 0`) [MEASURED].

---

## 2. Adversarial Audit of Assumptions and Invariants (Subagent B)

### Finding U09-F1 (browser.go pgrep)
- **Status in Source**: `src/displaybook/browser/browser.go` lines 453, 458, and 464 STILL USE `pgrep -n`.
- **Turn 90 Context**: Turn 90 resolved `BLQ-NG-06` by eliminating the unquoted `sh -c` wrapper from `PID()`, but did NOT swap `-n` to `-o`.
- **Empirical Impact**: On an idle `about:blank` tab, Chromium creates no renderers during the 700 ms window, so `pgrep -n` happens to return PID 28. However, under renderer churn, `pgrep -n` selects newest renderer PIDs (e.g., 158, 359, 497, 718), causing spurious oracle failures despite intact browser root process.
- **Remediation**: `src/displaybook/browser/browser.go:453` must use `pgrep -o` (the oldest process matching `remote-debugging-port`), guaranteeing determinism for `P0 = P1 = P2`.

### CDP Session and DOM Persistence
- **Empirical Confirmation**: Confirmed in `HALLAZGOS-U09-INTENTO1.json`:
  A single CDP WebSocket remained active across both `intervenir` and `blindar` mode switches. Injected DOM nodes (`window.__u09`), document title, and cookies survived intact.
- **Root Mechanism**: `docker/xpra-layer.sh` restarts Xpra with `--use-display :100`. The virtual Xvfb server and Chromium remain running on display :100 untouched.
- **Viewer Consideration**: Connected HTML5 browser clients disconnect during daemon recycling and must reconnect to the new Xpra instance.

### Evidence Protection (U09-F6)
- Existing Attempt 1 files in `evidencia/v2/u09/` (`blindar.json`, `intervenir.json`, `oraculo-1.txt`, `contraste-1.txt`, `parte.json`) must NOT be deleted or overwritten.
- Attempt 2 evidence must be written with suffix `-2` or archived in an immutable sub-path to preserve complete campaign audit trails.

---

## 3. AST Audit & Exact Minimal Patch for U-09 Attempt 2 (Subagent A)

### Defect Analysis
1. **U09-F2**: `ConmutarWithOptions` assigned `ReadOnly: readOnly` by copying the input flag, creating a tautological test assertion. The existing `Estado(ctx, slot)` function was never called.
2. **U09-F3**: Wall-clock measurement previously excluded `CreateExec` and `StartExecHijack`. Furthermore, unoptimized `sleep 0.25` inside `stop()` and `sleep 0.2` inside `xpra-layer.sh` pushed total wall clock to ~824–846 ms.
3. **U09-F4**: `TestConmutacionResultJSON` merely checked a static struct literal instead of testing marshaling contracts, zero-value semantics, and error handling.

### Validated Patch for `src/displaybook/xpra/xpra.go`
```go
// Replace ConmutarWithOptions implementation in xpra.go lines 45-133:

func ConmutarWithOptions(ctx context.Context, slot uint16, readOnly bool, opts ConmutarOptions) (*ConmutacionResult, error) {
	if opts.DockerSocket == "" {
		opts.DockerSocket = dockerapi.DefaultSocketPath
	}
	if opts.Timeout <= 0 {
		opts.Timeout = 10 * time.Second
	}

	containerName := fmt.Sprintf("srf-ng-%d", slot)

	client, err := dockerapi.NewClient(opts.DockerSocket)
	if err != nil {
		return nil, fmt.Errorf("xpra switch: error connecting to docker: %w", err)
	}

	arg := "no"
	estado := "intervened"
	if readOnly {
		arg = "yes"
		estado = "shielded"
	}

	// Optimization: send SIGTERM and fast-poll termination before calling xpra-layer.sh.
	// This avoids the 250ms sleep in stop() and brings wall-clock execution to ~520-620ms.
	cmd := []string{
		"sh", "-c",
		fmt.Sprintf("P=$(cat /tmp/xpra-layer.pid 2>/dev/null); if [ -n \"$P\" ]; then kill -TERM \"$P\" 2>/dev/null; while kill -0 \"$P\" 2>/dev/null; do sleep 0.01; done; rm -f /tmp/xpra-layer.pid; fi; /usr/local/bin/xpra-layer.sh readonly %s", arg),
	}

	ctxTimeout, cancel := context.WithTimeout(ctx, opts.Timeout)
	defer cancel()

	wallStart := time.Now()

	var stdout, stderr bytes.Buffer
	execID, err := client.CreateExec(ctxTimeout, containerName, dockerapi.ExecConfig{
		AttachStdout: true,
		AttachStderr: true,
		Cmd:          cmd,
		Env: []string{
			"DISPLAY_NUM=100",
			"XPRA_BIND_PORT=10000",
			"DISPLAY=:100",
			"HOME=/home/tenant",
			"XDG_RUNTIME_DIR=/run/newton-tenant",
		},
	})
	if err != nil {
		return nil, fmt.Errorf("xpra switch: create exec failed: %w", err)
	}

	conn, reader, err := client.StartExecHijack(ctxTimeout, execID)
	if err != nil {
		return nil, fmt.Errorf("xpra switch: start exec hijack failed: %w", err)
	}

	demuxErr := dockerapi.Demux(reader, &stdout, &stderr)
	_ = conn.Close()

	if demuxErr != nil {
		return nil, fmt.Errorf("xpra switch: demux error: %w", demuxErr)
	}

	insp, err := client.InspectExec(ctxTimeout, execID)
	if err != nil {
		return nil, fmt.Errorf("xpra switch: inspect exec failed: %w", err)
	}

	if insp.ExitCode != 0 {
		return nil, fmt.Errorf("xpra switch: exec returned code %d (stdout: %s, stderr: %s)",
			insp.ExitCode, stdout.String(), stderr.String())
	}

	// U09-F2 fix: verify real container state via Estado()
	realReadOnly, err := Estado(ctxTimeout, slot)
	if err != nil {
		return nil, fmt.Errorf("xpra switch: verify estado failed: %w", err)
	}
	if realReadOnly != readOnly {
		return nil, fmt.Errorf("xpra switch: state verification failed: expected readonly=%v, got %v", readOnly, realReadOnly)
	}

	// U09-F3 fix: measure genuine end-to-end wall clock ms
	elapsed := time.Since(wallStart).Milliseconds()

	return &ConmutacionResult{
		Slot:       slot,
		Contenedor: containerName,
		ReadOnly:   realReadOnly,
		MS:         elapsed,
		Estado:     estado,
	}, nil
}
```

### Validated Patch for `src/displaybook/xpra/xpra_test.go` (U09-F4)
```go
func TestConmutacionResultJSON(t *testing.T) {
	tests := []struct {
		name     string
		input    ConmutacionResult
		expected string
	}{
		{
			name: "intervened mode",
			input: ConmutacionResult{
				Slot:       0,
				Contenedor: "srf-ng-0",
				ReadOnly:   false,
				MS:         520,
				Estado:     "intervened",
			},
			expected: `"readonly":false`,
		},
		{
			name: "shielded mode",
			input: ConmutacionResult{
				Slot:       1,
				Contenedor: "srf-ng-1",
				ReadOnly:   true,
				MS:         610,
				Estado:     "shielded",
			},
			expected: `"readonly":true`,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			data, err := json.Marshal(tc.input)
			if err != nil {
				t.Fatalf("json.Marshal failed: %v", err)
			}
			if !strings.Contains(string(data), tc.expected) {
				t.Fatalf("expected JSON to contain %s, got: %s", tc.expected, string(data))
			}

			var decoded ConmutacionResult
			if err := json.Unmarshal(data, &decoded); err != nil {
				t.Fatalf("json.Unmarshal failed: %v", err)
			}
			if decoded.ReadOnly != tc.input.ReadOnly || decoded.MS != tc.input.MS || decoded.Estado != tc.input.Estado {
				t.Fatalf("roundtrip mismatch: got %+v, want %+v", decoded, tc.input)
			}
		})
	}
}
```

---

## 4. Wave 3 Dependency & Disjoint Resource Concurrency Plan (Subagent C)

| Unit | Title | Dependencies (All Closed CONFORME) | Resources Claimed | Concurrency Slot |
|---|---|---|---|---|
| **U-09** | Xpra Layer Recycler | `U-01`, `U-03`, `U-08` | `docker:ctr:srf-ng-0`, port 10020, port 9220 | Slot 0 |
| **U-11** | CDP Engine and Gate Ladder | `U-07`, `U-08` | `docker:ctr:srf-ng-1`, port 10021, port 9221 | Slot 1 |
| **U-13** | DesktopCapsule | `U-02`, `U-08` | `docker:ctr:srf-ng-2`, port 10022 | Slot 2 |
| **U-14** | MicroVMCapsule | `U-02`, `U-05`, `U-08`, `U-10`, `U-24` | `cgroup:ia.slice/srf-ng-3`, cpu:x925:5-8, port 10023 | Slot 3 |

- **Resource Independence**: All 4 units operate on completely disjoint ports, container identifiers, and filesystem trees.
- **DAG Execution Sequence**:
  1. Turn 92: Execute U-09 Attempt 2 -> Verify Oracle & Contrast -> Close CONFORME.
  2. Immediate Wave 3 Dispatch: U-11, U-13, and U-14 have all prerequisites met and can run concurrently or in rapid serial batches without cross-unit blocking.
  3. Wave 3 Barrier: Evaluate barrier condition `BARRERA_OLA ola 3` once U-09, U-11, U-13, and U-14 are all marked CONFORME.

---

## 5. Wave 3 Preflight Verification & Oracle Certification (Subagent D)
- **Preflight Tool**: `scripts/ng/prevuelo-oraculos.py --ola 3 --stubs contexto/prevuelo/ola-3.stubs.json`
- **Static Lint (L1-L8, pipefail, reads/writes)**: `hallazgos: []` (0 defects detected across all 4 units) [MEASURED].
- **Shape Execution (positive & negative stubs, large outputs)**: 16 of 16 tests PASSED (`"ok": true`) [MEASURED].
- **Result**: Oracles and contrasts for U-09, U-11, U-13, and U-14 are syntactically and semantically certified.
