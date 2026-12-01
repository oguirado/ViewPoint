package dockermanaged

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

func TestCapsuleCreateFlagsIntentAndBinding(t *testing.T) {
	h, mgr := newHarness(t, "")
	req := baseCreateReq(h)
	session, err := mgr.Create(t.Context(), req)
	if err != nil {
		t.Fatal(err)
	}
	create := readFakeCalls(t, h)[2]
	flags := map[string]string{
		"--memory": "67108864", "--memory-swap": "67108864", "--pids-limit": "64",
		"--restart": "no", "--network": "bridge", "--pull": "never",
	}
	for flag, want := range flags {
		i := slices.Index(create, flag)
		if i < 0 || i+1 >= len(create) || create[i+1] != want {
			t.Fatalf("create command did not set %s to %q: %v", flag, want, create)
		}
	}
	if session.Binding.Labels[dockercapsule.PerceptionLevelLabel] != "0" {
		t.Fatal("level-zero perception label missing")
	}
	if h.ledger.released || len(h.ledger.requests) != 1 ||
		h.ledger.requests[0].MemoryBytes != req.ResourceCaps.MemoryMaxBytes ||
		h.ledger.requests[0].Pids != req.ResourceCaps.PidsMax {
		t.Fatalf("full fenced hold missing: %+v", h.ledger)
	}
	state, err := os.ReadFile(session.StatePath)
	if err != nil {
		t.Fatal(err)
	}
	var binding struct {
		Container ContainerBinding             `json:"container"`
		CapProof  dockercapsule.KernelCapProof `json:"cap_proof"`
	}
	if err := json.Unmarshal(state, &binding); err != nil {
		t.Fatal(err)
	}
	if binding.Container.CID != session.Binding.CID || binding.CapProof.Mode != "kernel" ||
		binding.CapProof.CID != session.Binding.CID || binding.CapProof.ResourceCaps != req.ResourceCaps ||
		binding.CapProof.PID != session.Binding.NativePID.PID || binding.CapProof.StartTicks != session.Binding.NativePID.StartTicks {
		t.Fatalf("state lacks the bound kernel proof: %+v", binding)
	}
	if _, err := mgr.Teardown(t.Context(), req.CapsuleID); err != nil {
		t.Fatal(err)
	}
	intentPath := filepath.Join(h.stateDir, "native-state", session.Binding.ContainerName+".intent.json")
	intentData, err := os.ReadFile(intentPath)
	if err != nil {
		t.Fatal(err)
	}
	var intent dockercapsule.Intent
	if err := json.Unmarshal(intentData, &intent); err != nil {
		t.Fatal(err)
	}
	if intent.ReservationID != session.Reservation.ID || intent.BootID != binding.CapProof.BootID || h.ledger.released {
		t.Fatalf("teardown cleared the hold or lost the intent binding: %+v", intent)
	}
	req.AttemptID = strings.Repeat("b", 32)
	_, err = mgr.Create(t.Context(), req)
	requireCapsuleRefusal(t, err, CodeProfileQuarantined)
	if len(h.ledger.requests) != 1 {
		t.Fatal("pending witness allowed a second reservation")
	}
}

func TestCapsuleCompensatesOwnedInvalidConfiguredCapsBeforeStart(t *testing.T) {
	for _, fault := range []string{"uncapped", "swap_nonzero", "cap_max_literal", "missing_caps"} {
		t.Run(fault, func(t *testing.T) {
			h, mgr := newHarness(t, fault)
			_, err := mgr.Create(t.Context(), baseCreateReq(h))
			requireCapsuleRefusal(t, err, CodeMismatchedContainer)
			gotRemove := false
			for _, call := range readFakeCalls(t, h) {
				if call[0] == "start" || call[0] == "exec" {
					t.Fatalf("unproven configured caps reached %v", call)
				}
				gotRemove = gotRemove || (len(call) == 4 && slices.Equal(call[:3], []string{"rm", "-f", "-v"}))
			}
			raw, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if err != nil || !gotRemove || string(raw) != "{}" || h.ledger.released {
				t.Fatalf("identity-based compensation incomplete: remove=%v, inventory=%s, error=%v", gotRemove, raw, err)
			}
		})
	}
}

func TestCapsuleUnlabeledSameNameIsForeignAndPreserved(t *testing.T) {
	h, mgr := newHarness(t, "")
	req := baseCreateReq(h)
	cid := strings.Repeat("f", 64)
	foreign, err := json.Marshal(map[string]any{cid: map[string]any{
		"Id": cid, "Name": "/srf-dk-" + req.ProfileID, "Image": req.ImageID,
		"Running": false, "Pid": 0, "NetworkMode": "none", "ReadonlyRootfs": false,
		"User": "", "Workdir": "", "Labels": nil, "Mounts": nil,
	}})
	if err != nil {
		t.Fatal(err)
	}
	db := filepath.Join(h.fakeState, "containers.json")
	if err := os.WriteFile(db, foreign, 0600); err != nil {
		t.Fatal(err)
	}
	_, err = mgr.Create(t.Context(), req)
	requireCapsuleRefusal(t, err, CodeForeignContainer)
	for _, call := range readFakeCalls(t, h) {
		switch call[0] {
		case "start", "stop", "rm", "exec":
			t.Fatalf("foreign container was acted on: %v", call)
		}
	}
	after, err := os.ReadFile(db)
	if err != nil || !bytes.Equal(foreign, after) || !mgr.IsQuarantined(req.ProfileID) || h.ledger.released {
		t.Fatalf("foreign collision changed inventory or released custody: %v", err)
	}
}

func TestCapsuleRefusesBeforeDockerAllocation(t *testing.T) {
	for _, test := range []struct {
		name, fault, code string
		edit              func(*harness, *CreateRequest)
	}{
		{"missing-caps", "", CodeIncompatibleCapability, func(_ *harness, r *CreateRequest) {
			r.ResourceCaps = dockercapsule.ResourceCaps{}
		}},
		{"user-defined-network", "", CodeIncompatibleCapability, func(_ *harness, r *CreateRequest) {
			r.NetworkPolicy = "custom"
		}},
		{"host-network", "", CodeIncompatibleCapability, func(_ *harness, r *CreateRequest) { r.NetworkPolicy = "host" }},
		{"perception-one", "", "UNSUPPORTED", func(_ *harness, r *CreateRequest) { r.PerceptionLevel = 1 }},
		{"perception-two", "", "UNSUPPORTED", func(_ *harness, r *CreateRequest) { r.PerceptionLevel = 2 }},
		{"declared-volume", "image_volume", CodeIncompatibleCapability, func(*harness, *CreateRequest) {}},
		{"psi", "", "PSI_PRESSURE_EXCEEDED", func(h *harness, _ *CreateRequest) {
			h.ledger.psiErr = dockercapsule.ErrPSIPressureExceeded
		}},
	} {
		t.Run(test.name, func(t *testing.T) {
			h, mgr := newHarness(t, test.fault)
			req := baseCreateReq(h)
			test.edit(h, &req)
			_, err := mgr.Create(t.Context(), req)
			requireCapsuleRefusal(t, err, test.code)
			for _, call := range readFakeCalls(t, h) {
				if call[0] != "image" && call[0] != "info" {
					t.Fatalf("allocation preconditions reached %v", call)
				}
			}
			if len(h.ledger.requests) != 0 {
				t.Fatal("allocation refusal still reserved capacity")
			}
			state, err := os.ReadDir(filepath.Join(h.stateDir, "native-state"))
			if err != nil || len(state) != 0 {
				t.Fatalf("refused attempt emitted native state: %v, %v", state, err)
			}
		})
	}
}

func TestCapsuleBridgeAndKernelProofFailure(t *testing.T) {
	h, mgr := newHarness(t, "")
	mgr.proveCaps = func(dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) {
		return nil, dockercapsule.ErrMismatchedContainer
	}
	req := baseCreateReq(h)
	req.NetworkPolicy = dockercapsule.NetworkBridge
	_, err := mgr.Create(t.Context(), req)
	requireCapsuleRefusal(t, err, CodeMismatchedContainer)
	calls := readFakeCalls(t, h)
	create := calls[2]
	i := slices.Index(create, "--network")
	if i < 0 || i+1 >= len(create) || create[i+1] != "bridge" {
		t.Fatalf("bridge did not reach create: %v", create)
	}
	sawStart := false
	for _, call := range calls {
		sawStart = sawStart || call[0] == "start"
		if call[0] == "exec" {
			t.Fatal("missing kernel proof allowed work")
		}
	}
	path := filepath.Join(h.stateDir, "native-state", "srf-dk-"+req.ProfileID+".json")
	if _, err := os.Stat(path); !errors.Is(err, os.ErrNotExist) || !sawStart || h.ledger.released {
		t.Fatalf("kernel-proof refusal did not retain the hold without a binding: %v", err)
	}
}

func requireCapsuleRefusal(t *testing.T, err error, code string) {
	t.Helper()
	var refusal *RefusalError
	if !errors.As(err, &refusal) || refusal.Code != code {
		t.Fatalf("expected %s, got %v", code, err)
	}
}

func TestCapsulePreservesPreexistingBindingFromEarlierContract(t *testing.T) {
	h, mgr := newHarness(t, "")
	req := baseCreateReq(h)
	statePath := filepath.Join(h.stateDir, "native-state", "srf-dk-"+req.ProfileID+".json")
	prior := []byte(`{"capsule_id":"capsule-prior","generation":1}`)
	if err := os.WriteFile(statePath, prior, 0600); err != nil {
		t.Fatal(err)
	}
	_, err := mgr.Create(t.Context(), req)
	requireCapsuleRefusal(t, err, CodeProfileQuarantined)
	got, err := os.ReadFile(statePath)
	if err != nil || !bytes.Equal(got, prior) || len(h.ledger.requests) != 0 || len(readFakeCalls(t, h)) != 0 {
		t.Fatalf("prior binding was changed or allocation began: %v", err)
	}
}
