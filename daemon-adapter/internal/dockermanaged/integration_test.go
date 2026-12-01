package dockermanaged

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

type recoveryLedgerFixture struct {
	*managerTestLedger
	locked, held bool
}

func (l *recoveryLedgerFixture) LockRecovery(_ context.Context, r dockercapsule.Reservation) (dockercapsule.RecoveryState, func(), error) {
	if l.locked || l.released || len(l.requests) != 1 || r.ReservationRequest != l.requests[0] || r.ID != "lease-"+r.AttemptID {
		return "", nil, errors.New("fixture reservation fence mismatch")
	}
	l.locked = true
	return "", func() { l.locked = false }, nil
}

func (l *recoveryLedgerFixture) HoldRecovery(context.Context, dockercapsule.Reservation) error {
	l.held = l.locked
	return nil
}

func (l *recoveryLedgerFixture) PreviewPreDispatchReclaim(context.Context, dockercapsule.Reservation) (string, error) {
	if !l.locked {
		return "", errors.New("fixture fence not held")
	}
	return "would_remove", nil
}

func (l *recoveryLedgerFixture) ProveNeverAllocated(context.Context, dockercapsule.Reservation) (bool, error) {
	return false, nil
}

func configureIntegratedWitness(t *testing.T, h *harness, m *Manager) {
	t.Helper()
	path, err := filepath.Abs("../../../tools/l3/w0-docker-witness/cleanup_witness.py")
	if err != nil {
		t.Fatal(err)
	}
	m.capsule.WitnessScript = path
	m.witnessHost = func(_ context.Context, inventory witnessInventory) error {
		boot, err := readBootID()
		if err != nil {
			return err
		}
		inventory["proc"] = append(inventory["proc"], witnessProcess{Boot: boot, Namespace: "pid:[fixture-host]", PID: 1, Ticks: 1})
		raw, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
		if errors.Is(err, os.ErrNotExist) {
			return nil
		}
		if err != nil {
			return err
		}
		var db map[string]struct {
			Running    bool
			Pid        uint64
			StartTicks uint64
		}
		if err := json.Unmarshal(raw, &db); err != nil {
			return err
		}
		for cid, rec := range db {
			if !rec.Running {
				continue
			}
			scope := "/system.slice/docker-" + cid + ".scope"
			inventory["scopes"] = append(inventory["scopes"], []string{scope, strings.Repeat("a", 32)})
			inventory["proc"] = append(inventory["proc"], witnessProcess{boot, "pid:[fixture-capsule]", rec.Pid, rec.StartTicks, &scope})
		}
		return nil
	}
}

func TestW0HostObservationUsesObserverNamespace(t *testing.T) {
	o := &cleanupObservation{manager: &Manager{timeout: 5 * time.Second}}
	inventory := witnessInventory{"proc": {}, "scopes": {}}
	// Exercise the real proc namespace with a scoped cgroup inventory. Host
	// Docker scopes can contain processes hidden from this test namespace.
	if err := o.collectHostWithPeers(t.Context(), inventory, nil, t.TempDir()); err != nil {
		t.Fatal(err)
	}
	namespace, err := os.Readlink("/proc/self/ns/pid")
	if err != nil {
		t.Fatal(err)
	}
	for _, row := range inventory["proc"] {
		process := row.(witnessProcess)
		if process.PID == 1 {
			control, err := ReadProcPID(1)
			if err != nil || control == nil || process.Namespace != namespace || process.Ticks != control.StartTicks || process.Scope != nil {
				t.Fatalf("invalid observer control: %+v", process)
			}
			return
		}
	}
	t.Fatal("missing persistent host control")
}

func TestDockerCapsuleConcurrentNonLIFORetirement(t *testing.T) {
	for name, order := range map[string][]int{"fifo": {0, 1, 2}, "interleaved": {1, 0, 2}} {
		t.Run(name, func(t *testing.T) {
			h, m := newHarness(t, "")
			configureIntegratedWitness(t, h, m)
			var sessions []*ManagedSession
			for i := range order {
				req := baseCreateReq(h)
				req.RequireRecording = false
				suffix := strconv.Itoa(i)
				req.AttemptID = strings.Repeat(suffix, 32)
				req.CapsuleID += suffix
				req.ProfileID += suffix
				req.ExchangeDir = filepath.Join(h.root, "profiles", req.ProfileID, "exchange")
				if err := os.MkdirAll(req.ExchangeDir, 0700); err != nil {
					t.Fatal(err)
				}
				sess, err := m.Create(t.Context(), req)
				if err != nil {
					t.Fatal(err)
				}
				sessions = append(sessions, sess)
			}
			for i, index := range order {
				s := sessions[index]
				td, err := m.Teardown(t.Context(), s.Binding.CapsuleID)
				if err != nil || td == nil || !td.Retired || !s.ledgerReleased || m.IsQuarantined(s.Binding.ProfileID) {
					t.Fatalf("capsule %d failed retirement at step %d: %+v, %v", index, i, td, err)
				}
				for _, later := range order[i+1:] {
					peer := sessions[later]
					insp, err := m.inspectContainer(t.Context(), peer.Binding.CID)
					if err != nil || !insp.Running || peer.ledgerReleased {
						t.Fatalf("peer capsule %d changed during retirement: %+v, %v", later, insp, err)
					}
				}
			}
			for _, call := range readFakeCalls(t, h) {
				if len(call) >= 2 && call[0] == "network" && call[1] == "ls" {
					t.Fatalf("scoped W0 sampled the shared network catalogue: %v", call)
				}
			}
		})
	}
}

func TestW0UnleasedDockerScopeHolds(t *testing.T) {
	h, m := newHarness(t, "")
	configureIntegratedWitness(t, h, m)
	req := baseCreateReq(h)
	sess, err := m.Create(t.Context(), req)
	if err != nil {
		t.Fatal(err)
	}
	observe := sess.witness.hostInventory
	sess.witness.hostInventory = func(ctx context.Context, inventory witnessInventory) error {
		inventory["scopes"] = append(inventory["scopes"], []string{fakeScope(strings.Repeat("d", 64)), strings.Repeat("a", 32)})
		return observe(ctx, inventory)
	}
	td, err := m.Teardown(t.Context(), req.CapsuleID)
	if err == nil || !strings.Contains(err.Error(), fakeScope(strings.Repeat("d", 64))) ||
		td.Retired || sess.ledgerReleased || !m.IsQuarantined(req.ProfileID) {
		t.Fatalf("unleased Docker scope did not hold: %+v, %v", td, err)
	}
	_, err = sess.witness.VerifyCleanupWithIntent(t.Context(), sess.Reservation, sess.intent)
	var residual *witnessResidualError
	if !errors.As(err, &residual) || len(residual.residuals) != 1 || residual.residuals[0][0] != "scope" {
		t.Fatalf("unleased Docker scope was not identified: %v", err)
	}
}

func TestCreateFailuresSettleOrRetainFence(t *testing.T) {
	for _, tc := range []struct {
		name  string
		fault string
		hold  bool
		wire  bool
	}{
		{name: "intent-publication"},
		{name: "ram-collision", hold: true},
		{name: "create-no-allocation", fault: "create_no_allocation", wire: true},
		{name: "create-partial-allocation", fault: "partial_crash"},
		{name: "invalid-create-id", fault: "invalid_returned_cid"},
		{name: "pre-start-inspect", fault: "inspect_fail", hold: true},
		{name: "configured-caps", fault: "uncapped", wire: true},
		{name: "start-rejected", fault: "start_fail"},
		{name: "start-partial", fault: "start_partial_running_fail"},
		{name: "invalid-start-id", fault: "wrong_start_cid"},
		{name: "post-start-posture", fault: "omit-running-1-CapDropAll"},
		{name: "pid-observation"},
		{name: "exchange-drift"},
		{name: "second-inspect", fault: "second_inspect_security_drift"},
		{name: "kernel-cap-proof", wire: true},
		{name: "loopback-proof"},
		{name: "state-publication", hold: true},
		{name: "post-bind-hook"},
		{name: "witness-bind"},
		{name: "recording"},
		{name: "missing-witness", hold: true},
		{name: "retained-witness", hold: true},
		{name: "final-witness", hold: true},
		{name: "release", hold: true, wire: true},
		{name: "unremovable-container", fault: "partial_unremovable", hold: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h, m := newHarness(t, tc.fault)
			if tc.name != "missing-witness" {
				configureIntegratedWitness(t, h, m)
			}
			req := baseCreateReq(h)
			req.NetworkPolicy = dockercapsule.NetworkNone
			denied := errors.New("injected create failure")
			name := "srf-dk-" + req.ProfileID
			nativeRoot := filepath.Join(h.stateDir, "native-state")
			intent := filepath.Join(nativeRoot, name+".intent.json")
			switch tc.name {
			case "intent-publication", "ram-collision", "state-publication":
				m.qualificationCheckpoint = func(checkpoint dockercapsule.RecoveryRequest) {
					var err error
					switch {
					case tc.name == "intent-publication" && checkpoint.Boundary == dockercapsule.BoundaryB1:
						err = os.Chmod(nativeRoot, 0755)
					case tc.name == "ram-collision" && checkpoint.Boundary == dockercapsule.BoundaryB2:
						err = os.Mkdir(filepath.Join(h.ramDir, name), 0700)
					case tc.name == "state-publication" && checkpoint.Boundary == dockercapsule.BoundaryB4:
						path := filepath.Join(nativeRoot, name+".json")
						if err = os.Mkdir(path, 0700); err == nil {
							err = os.WriteFile(filepath.Join(path, "plant"), []byte("keep"), 0600)
						}
					}
					if err != nil {
						t.Fatal(err)
					}
				}
			case "pid-observation", "exchange-drift":
				observe := m.pidObserver
				first := true
				m.pidObserver = func(pid uint64) (*PIDIdentity, error) {
					if first {
						first = false
						if tc.name == "pid-observation" {
							return nil, denied
						}
						if err := os.Chmod(req.ExchangeDir, 0755); err != nil {
							t.Fatal(err)
						}
					}
					return observe(pid)
				}
			case "kernel-cap-proof", "missing-witness":
				m.proveCaps = func(dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) { return nil, denied }
			case "loopback-proof":
				m.qualificationNetwork = func(dockercapsule.KernelCapProof) error { return denied }
			case "witness-bind":
				host := m.witnessHost
				observations := 0
				m.witnessHost = func(ctx context.Context, inventory witnessInventory) error {
					observations++
					if observations == 2 {
						return denied
					}
					return host(ctx, inventory)
				}
			case "post-bind-hook":
				m.PostBindHook = func() error { return denied }
			case "recording":
				m.TraceWriteHook = func(*os.File) error { return denied }
			case "retained-witness", "final-witness":
				host := m.witnessHost
				observations := 0
				m.witnessHost = func(ctx context.Context, inventory witnessInventory) error {
					observations++
					refusalSample := 2
					if tc.name == "final-witness" {
						refusalSample = 3
					}
					if observations == refusalSample {
						return denied
					}
					return host(ctx, inventory)
				}
				m.proveCaps = func(dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) { return nil, denied }
			case "release":
				m.PostBindHook = func() error { return denied }
				h.ledger.releaseErr = denied
				m.capsule.Ledger = &recoveryLedgerFixture{managerTestLedger: h.ledger}
			}
			var sess *ManagedSession
			var err error
			if tc.wire {
				wire, marshalErr := json.Marshal(req.runSpec())
				if marshalErr != nil {
					t.Fatal(marshalErr)
				}
				sess, err = m.CreateRunSpec(t.Context(), wire)
			} else {
				sess, err = m.Create(t.Context(), req)
			}
			if sess != nil || err == nil || len(h.ledger.requests) != 1 ||
				m.IsQuarantined(req.ProfileID) != tc.hold || h.ledger.released == tc.hold {
				t.Fatalf("inconsistent create refusal: session=%v reservations=%d released=%t quarantined=%t err=%v",
					sess, len(h.ledger.requests), h.ledger.released, m.IsQuarantined(req.ProfileID), err)
			}
			path := filepath.Join(nativeRoot, name+".rollback.json")
			if tc.hold {
				var record struct {
					Reservation   dockercapsule.Reservation `json:"reservation"`
					RunSpec       dockercapsule.RunSpec     `json:"run_spec"`
					Intent        dockercapsule.Intent      `json:"intent"`
					IssuedCID     string                    `json:"issued_cid"`
					Dispatched    bool                      `json:"dispatched"`
					NativeRetired bool                      `json:"native_retired"`
				}
				if err := readCustodyRecord(path, &record); err != nil || record.Reservation.AttemptID != req.AttemptID {
					t.Fatalf("missing fenced recovery record: %+v, %v", record, err)
				}
				if tc.name == "release" {
					h.ledger.releaseErr = nil
					result, err := m.Recover(t.Context(), dockercapsule.RecoveryRequest{
						Boundary: dockercapsule.BoundaryB4, Reservation: record.Reservation, IssuedCID: record.IssuedCID,
					}, req.runSpec())
					if err != nil || result.State != dockercapsule.RecoveryRetired ||
						!h.ledger.released || m.IsQuarantined(req.ProfileID) {
						t.Fatalf("same-manager recovery failed: %+v, %v", result, err)
					}
				}
				return
			}
			for _, p := range []string{intent, path, filepath.Join(h.ramDir, name), filepath.Join(nativeRoot, name+".json")} {
				if absent, err := isConfirmedAbsent(p); err != nil || !absent {
					t.Fatalf("custody path not retired: %s, %v", p, err)
				}
			}
			if ids, err := m.listMatchingContainers(t.Context(), "name=^/"+name+"$"); err != nil || len(ids) != 0 {
				t.Fatalf("container not retired: %v, %v", ids, err)
			}
		})
	}
}

func TestQualificationBaselinePSIRefusal(t *testing.T) {
	for _, tc := range []struct {
		code, cleanup string
		clear         bool
	}{
		{dockercapsule.ErrPSIPressureExceeded.Error(), "refused_before_reservation", true},
		{"INVALID_TELEMETRY", "held_unknown", false},
	} {
		t.Run(tc.code, func(t *testing.T) {
			root := t.TempDir()
			if err := os.Chmod(root, 0700); err != nil {
				t.Fatal(err)
			}
			profiles := filepath.Join(root, "profiles")
			ledger := filepath.Join(root, "ledger")
			for _, dir := range []string{profiles, ledger} {
				if err := os.Mkdir(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			script := filepath.Join(root, "ledger.py")
			body := "import sys\nassert sys.argv[1] == 'psi'\nprint(" +
				strconv.Quote(`{"code":"`+tc.code+`","detail":"test pressure gate"}`) + ")\n"
			if err := os.WriteFile(script, []byte(body), 0600); err != nil {
				t.Fatal(err)
			}
			cfg := QualificationConfig{
				Root: root, Docker: filepath.Join(root, "unused-docker"),
				LedgerRoot: ledger, LedgerScript: script, PIDBudget: 128,
			}
			req := QualificationRequest{
				Schema: QualificationSchema, QualificationID: strings.Repeat("a", 32),
				CaseID: strings.Repeat("b", 32), Phase: "L0", Case: "baseline",
				Profiles: 1, Pids: 64, Network: dockercapsule.NetworkNone,
			}
			report := RunQualificationCase(t.Context(), cfg, req, false)
			if report.Status != "stopped" || report.Cleanup != tc.cleanup || !strings.HasPrefix(report.Error, tc.code+":") {
				t.Fatalf("unexpected receipt: %+v", report)
			}
			if tc.clear {
				if report.Uncapped == nil || *report.Uncapped || report.Residuals == nil || *report.Residuals != 0 {
					t.Fatalf("known pre-reservation refusal reported unknown custody: %+v", report)
				}
			} else if report.Uncapped != nil || report.Residuals != nil {
				t.Fatalf("unknown refusal reported clear custody: %+v", report)
			}
			for _, dir := range []string{profiles, ledger} {
				entries, err := os.ReadDir(dir)
				if err != nil || len(entries) != 0 {
					t.Fatalf("PSI gate created qualification payload or ledger entries: %v, %v", entries, err)
				}
			}
		})
	}
}

func TestQualificationForeignPlantCleanupOnInspectFailure(t *testing.T) {
	for _, tc := range []struct {
		fault         string
		err, residual bool
	}{
		{fault: "inspect_fail", err: true},
		{fault: "inherited_labels"},
		{fault: "foreign_after_inspect", err: true},
		{fault: "foreign_rm_fail", err: true, residual: true},
	} {
		t.Run(tc.fault, func(t *testing.T) {
			h, m := newHarness(t, tc.fault)
			configureIntegratedWitness(t, h, m)
			req := baseCreateReq(h)
			q := &qualificationCase{manager: m, request: QualificationRequest{Case: "unlabelled_foreign"}}
			report := &QualificationReceipt{Checks: make(map[string]bool)}
			err := q.foreignControl(t.Context(), req, report)
			ids, invErr := m.listMatchingContainers(t.Context(), "name=^/srf-dk-"+req.ProfileID+"$")
			if (err != nil) != tc.err || invErr != nil || (len(ids) != 0) != tc.residual ||
				report.Checks["plant_removed"] == tc.residual || (report.Residuals != nil) != tc.residual {
				t.Fatalf("foreign control err=%v residuals=%v inventory=%v, %v", err, report.Residuals, ids, invErr)
			}
			if tc.residual && *report.Residuals != 1 {
				t.Fatalf("wrong residual count: %d", *report.Residuals)
			}
		})
	}
}

func TestDockerCapsuleOfflineLifecycle(t *testing.T) {
	for _, residual := range []bool{false, true} {
		name := "release"
		if residual {
			name = "planted-payload-holds"
		}
		t.Run(name, func(t *testing.T) {
			h, m := newHarness(t, "")
			configureIntegratedWitness(t, h, m)
			req := baseCreateReq(h)
			s, err := m.Create(t.Context(), req)
			if err != nil {
				t.Fatal(err)
			}
			if _, _, err := m.RunCommand(t.Context(), req.CapsuleID, CommandRequest{
				JobID: "job-capture", Cwd: "/profile/exchange", TimeoutMS: 5000, ExpectedArtifactRelpath: "capture.bin",
				Argv: []string{"/usr/bin/python3", "-c", "import sys; from pathlib import Path; Path('capture.bin').write_bytes(bytes([2,253])); sys.stdout.buffer.write(bytes([0,255])); sys.stderr.buffer.write(bytes([1,254]))"},
			}); err != nil {
				t.Fatal(err)
			}
			if len(s.receipts) != 1 || string(s.receipts[0].Stdout) != "\x00\xff" || string(s.receipts[0].Stderr) != "\x01\xfe" {
				t.Fatalf("raw capture mismatch: %+v", s.receipts)
			}
			before, err := m.SealAttempt(s)
			if err != nil || len(before.JSON) == 0 {
				t.Fatalf("command evidence: %v", err)
			}
			if residual {
				if err := os.WriteFile(filepath.Join(h.exchange, "unexpected"), []byte("plant"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			td, err := m.Teardown(t.Context(), req.CapsuleID)
			if residual {
				if err == nil || td.Retired || h.ledger.released || !m.IsQuarantined(req.ProfileID) {
					t.Fatalf("planted residual escaped W0: teardown=%+v release=%t err=%v", td, h.ledger.released, err)
				}
				return
			}
			if err != nil || !td.Retired || !h.ledger.released || m.IsQuarantined(req.ProfileID) {
				t.Fatalf("teardown=%+v release=%t err=%v", td, h.ledger.released, err)
			}
			final, err := m.SealAttempt(s)
			if err != nil || final.SHA256 != sha256Hex(final.JSON) || !strings.Contains(string(final.JSON), `"ledger_released":true`) {
				t.Fatalf("retired evidence: %s, %v", final.JSON, err)
			}
			if destination := os.Getenv("MV_DOCKER_E2E_EVIDENCE"); destination != "" {
				if err := os.WriteFile(destination, append(final.JSON, '\n'), 0600); err != nil {
					t.Fatal(err)
				}
			}
		})
	}
}

func TestDockerCapsuleOfflineRecoverEveryBoundary(t *testing.T) {
	for _, boundary := range []dockercapsule.RecoveryBoundary{
		dockercapsule.BoundaryB1, dockercapsule.BoundaryB2, dockercapsule.BoundaryB3, dockercapsule.BoundaryB4,
		dockercapsule.BoundaryB5, dockercapsule.BoundaryB6, dockercapsule.BoundaryB7, dockercapsule.BoundaryB8,
	} {
		t.Run(string(boundary), func(t *testing.T) {
			ctx := t.Context()
			h, old := newHarness(t, "")
			configureIntegratedWitness(t, h, old)
			ledger := &recoveryLedgerFixture{managerTestLedger: h.ledger}
			old.capsule.Ledger = ledger
			cr := baseCreateReq(h)
			cr.RequireRecording, cr.RecordingID, cr.TraceDestination = false, "", ""
			spec := cr.runSpec()
			r := dockercapsule.RecoveryRequest{Boundary: boundary}
			if boundary <= dockercapsule.BoundaryB2 {
				if _, err := old.beginCleanupObservation(ctx, spec); err != nil {
					t.Fatal(err)
				}
				var err error
				r.Reservation, err = dockercapsule.ReserveCapsule(ctx, ledger, spec)
				if err != nil {
					t.Fatal(err)
				}
				if boundary == dockercapsule.BoundaryB2 {
					if _, err := dockercapsule.WriteIntent(filepath.Join(h.stateDir, "native-state"), spec, r.Reservation.ID); err != nil {
						t.Fatal(err)
					}
				}
			} else {
				s, err := old.Create(ctx, cr)
				if err != nil {
					t.Fatal(err)
				}
				r.Reservation = s.Reservation
				switch boundary {
				case dockercapsule.BoundaryB3, dockercapsule.BoundaryB4:
					if err := os.Remove(s.StatePath); err != nil {
						t.Fatal(err)
					}
					if err := os.Remove(s.witness.evidencePath(".binding")); err != nil {
						t.Fatal(err)
					}
					if boundary == dockercapsule.BoundaryB3 {
						if _, _, err := old.runCLI(ctx, "stop", s.Binding.CID); err != nil {
							t.Fatal(err)
						}
					}
				case dockercapsule.BoundaryB6:
					r.JobID = "job-crash"
					wrapper := jobWrapper{r.Reservation, r.JobID, s.capProof.BootID, PIDIdentity{PID: 99999999, StartTicks: 1}}
					raw, err := json.Marshal(wrapper)
					if err != nil {
						t.Fatal(err)
					}
					if err := writeAtomicPrivate(s.witness.evidencePath(".wrapper-"+r.JobID), raw); err != nil {
						t.Fatal(err)
					}
				case dockercapsule.BoundaryB7, dockercapsule.BoundaryB8:
					if _, _, err := old.runCLI(ctx, "stop", s.Binding.CID); err != nil {
						t.Fatal(err)
					}
					if _, _, err := old.runCLI(ctx, "rm", "-f", "-v", s.Binding.CID); err != nil {
						t.Fatal(err)
					}
					if boundary == dockercapsule.BoundaryB8 {
						stateGone, ramGone := retireLocalPaths(s.StatePath, s.RAMRunDir, true)
						if !stateGone || !ramGone {
							t.Fatal("fixture leftovers")
						}
						if _, err := s.witness.VerifyCleanupWithIntent(ctx, r.Reservation, s.intent); err != nil {
							t.Fatal(err)
						}
						if err := removeVerifiedIntent(s.witness.path("intent"), s.intent); err != nil {
							t.Fatal(err)
						}
						if _, err := s.witness.VerifyCleanup(ctx, r.Reservation); err != nil {
							t.Fatal(err)
						}
					}
				}
			}
			fresh, err := NewManager(old.cap, h.cliPath, h.stateDir, h.ramDir, old.cliEnv, old.capsule)
			if err != nil {
				t.Fatal(err)
			}
			fresh.witnessHost, fresh.pidObserver = old.witnessHost, old.pidObserver
			result, err := fresh.Recover(ctx, r, spec)
			want := dockercapsule.RecoveryRetired
			if boundary <= dockercapsule.BoundaryB2 {
				want = dockercapsule.RecoveryReleasedNeverAllocated
			}
			if err != nil || result.State != want || !ledger.released || ledger.held || fresh.IsQuarantined(cr.ProfileID) {
				t.Fatalf("result=%+v release=%t held=%t err=%v", result, ledger.released, ledger.held, err)
			}
			if boundary == dockercapsule.BoundaryB6 {
				p := filepath.Join(h.stateDir, "docker-capsule-evidence", "srf-dk-"+cr.ProfileID+"."+cr.AttemptID+".recovered-"+r.JobID+".json")
				var receipt dockercapsule.RecoveredCommand
				if err := readCustodyRecord(p, &receipt); err != nil || receipt.Cause != "recovered" || receipt.OutputComplete {
					t.Fatalf("invalid recovered command receipt: %+v %v", receipt, err)
				}
			}
		})
	}
}
