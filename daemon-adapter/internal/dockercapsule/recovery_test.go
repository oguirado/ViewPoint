package dockercapsule

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"syscall"
	"testing"
	"time"
)

type recoveryFixture struct {
	res       Reservation
	state     RecoveryState
	files     RecoveryFiles
	container *RecoveryContainer
	calls     []string
	receipt   RecoveredCommand

	failAt        string
	previewAction string
	neverCreated  bool
	leaveResidual bool
}

func (f *recoveryFixture) call(name string) error {
	f.calls = append(f.calls, name)
	if f.failAt == name {
		return errors.New("injected failure at " + name)
	}
	return nil
}
func (f *recoveryFixture) LockRecovery(context.Context, Reservation) (RecoveryState, func(), error) {
	return f.state, func() { _ = f.call("unlock") }, f.call("lock")
}
func (f *recoveryFixture) HoldRecovery(_ context.Context, r Reservation) error {
	if r != f.res {
		return errors.New("wrong hold fence")
	}
	f.state = RecoveryHeldUnknown
	return f.call("hold")
}
func (f *recoveryFixture) ReadRecoveryFiles(context.Context, Reservation) (RecoveryFiles, error) {
	return f.files, f.call("files")
}
func (f *recoveryFixture) ListContainers(_ context.Context, filter string) ([]RecoveryContainer, error) {
	err := f.call(filter)
	if f.container == nil ||
		(strings.HasPrefix(filter, "label=") && f.container.Labels["metaviewer.attempt_id"] != f.res.AttemptID) {
		return nil, err
	}
	return []RecoveryContainer{*f.container}, err
}
func (f *recoveryFixture) PreviewPreDispatchReclaim(context.Context, Reservation) (string, error) {
	return f.previewAction, f.call("preview")
}
func (f *recoveryFixture) ProveNeverAllocated(context.Context, Reservation) (bool, error) {
	return f.neverCreated, f.call("never-allocated")
}
func (f *recoveryFixture) RetireContainer(_ context.Context, r Reservation, c RecoveryContainer) error {
	if r != f.res || f.container == nil || c.CID != f.container.CID {
		return errors.New("wrong retirement target")
	}
	if !f.leaveResidual {
		f.container = nil
	}
	return f.call("retire")
}
func (f *recoveryFixture) CancelCommand(_ context.Context, r Reservation, receipt RecoveredCommand) error {
	if r != f.res {
		return errors.New("wrong command fence")
	}
	f.receipt = receipt
	return f.call("cancel")
}
func (f *recoveryFixture) RemoveLocalFiles(context.Context, Reservation) error {
	f.files.StatePresent, f.files.RAMMarkerPresent = false, false
	return f.call("local")
}
func (f *recoveryFixture) RemoveIntent(_ context.Context, r Reservation, i Intent) error {
	if r != f.res || f.files.Intent == nil || i != *f.files.Intent {
		return errors.New("wrong intent")
	}
	f.files.Intent = nil
	return f.call("intent")
}
func (f *recoveryFixture) VerifyCleanupWithIntent(_ context.Context, r Reservation, i Intent) (*WitnessVerdict, error) {
	clean := f.files.Intent != nil && *f.files.Intent == i && f.container == nil &&
		!f.files.StatePresent && !f.files.RAMMarkerPresent
	return &WitnessVerdict{Reservation: r, CleanupProven: clean}, f.call("witness-intent")
}
func (f *recoveryFixture) VerifyCleanup(_ context.Context, r Reservation) (*WitnessVerdict, error) {
	clean := f.files.Intent == nil && f.container == nil && !f.files.StatePresent && !f.files.RAMMarkerPresent
	return &WitnessVerdict{Reservation: r, CleanupProven: clean}, f.call("witness")
}
func (f *recoveryFixture) CheckPSI(context.Context) error {
	return f.call("unexpected PSI check")
}
func (f *recoveryFixture) Reserve(context.Context, ReservationRequest) (Reservation, error) {
	return Reservation{}, f.call("unexpected reserve")
}
func (f *recoveryFixture) Release(_ context.Context, r Reservation) error {
	if r != f.res {
		return errors.New("wrong release fence")
	}
	return f.call("release")
}

func newRecoveryFixture(boundary RecoveryBoundary) (RecoveryRequest, *recoveryFixture) {
	boot := "5bbb3779-9249-4056-923f-111d301d121e"
	cid := strings.Repeat("a", 64)
	r := Reservation{ID: "lease-d6", ReservationRequest: ReservationRequest{
		AttemptID: strings.Repeat("b", 32), ProfileID: "test-profile", SurfaceID: "surface-test",
		CapsuleID: "capsule-test", Generation: 9, MemoryBytes: 1 << 30, Pids: 30,
	}}
	caps := ResourceCaps{MemoryMaxBytes: r.MemoryBytes, PidsMax: r.Pids}
	f := &recoveryFixture{res: r, previewAction: "would_remove"}
	req := RecoveryRequest{Boundary: boundary, Reservation: r}
	if boundary >= BoundaryB2 && boundary <= BoundaryB7 {
		name, img := "srf-dk-"+r.ProfileID, "sha256:"+strings.Repeat("c", 64)
		f.files = RecoveryFiles{Intent: &Intent{
			AttemptID: r.AttemptID, CapsuleID: r.CapsuleID, SurfaceID: r.SurfaceID, ProfileID: r.ProfileID,
			OwnerID: "actor-test", Generation: r.Generation, ContainerName: name, ImageID: img,
			ResourceCaps: caps, NetworkPolicy: NetworkNone, ReservationID: r.ID, BootID: boot,
			OwnerPID: IntentPID{PID: 42, StartTicks: 60},
		}, RAMMarkerPresent: true, StatePresent: boundary >= BoundaryB5}
		if boundary >= BoundaryB3 {
			f.container = &RecoveryContainer{CID: cid, Name: name, ImageID: img, Labels: map[string]string{
				"metaviewer.managed": "true", "metaviewer.capsule_id": r.CapsuleID,
				"metaviewer.surface_id": r.SurfaceID, "metaviewer.profile_id": r.ProfileID,
				"metaviewer.attempt_id": r.AttemptID, "metaviewer.owner_id": "actor-test",
				"metaviewer.run_id": name, "metaviewer.generation": "9",
			}}
			if boundary >= BoundaryB4 && boundary <= BoundaryB6 {
				f.container.Running, f.container.PID = true, 53
				f.container.StartTicks, f.container.BootID = 70, boot
			}
		}
	}
	if boundary == BoundaryB4 {
		req.IssuedCID = cid
	}
	if boundary >= BoundaryB5 {
		req.Binding = &KernelCapProof{CID: cid, PID: 53, StartTicks: 70, BootID: boot, ResourceCaps: caps}
	}
	if boundary == BoundaryB6 {
		req.JobID = "job-interrupted"
	}
	return req, f
}

func TestRecoveryCrashBoundaries(t *testing.T) {
	for _, tc := range []struct {
		boundary RecoveryBoundary
		want     RecoveryState
		effects  []string
	}{
		{BoundaryB1, RecoveryReleasedNeverAllocated, []string{"preview", "witness", "release"}},
		{BoundaryB2, RecoveryReleasedNeverAllocated, []string{"local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB3, RecoveryRetired, []string{"retire", "local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB4, RecoveryRetired, []string{"retire", "local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB5, RecoveryRetired, []string{"retire", "local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB6, RecoveryRetired, []string{"cancel", "retire", "local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB7, RecoveryRetired, []string{"retire", "local", "witness-intent", "intent", "witness", "release"}},
		{BoundaryB8, RecoveryRetired, []string{"witness", "release"}},
	} {
		t.Run(string(tc.boundary), func(t *testing.T) {
			req, f := newRecoveryFixture(tc.boundary)
			got, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
			if err != nil || got.State != tc.want || got.Boundary != tc.boundary {
				t.Fatalf("recovery = %+v, %v", got, err)
			}
			if tc.want == RecoveryRetired && got.InitialState != RecoveryAllocated {
				t.Fatalf("no allocated-to-retired transition: %+v", got)
			}
			if !reflect.DeepEqual(recoveryEffects(f.calls), tc.effects) {
				t.Fatalf("effects out of order: %v", f.calls)
			}
			if tc.boundary == BoundaryB6 && f.receipt != (RecoveredCommand{JobID: req.JobID, Cause: "recovered"}) {
				t.Fatalf("crash receipt = %+v", f.receipt)
			}
			if !got.CanRetry(0) || !got.CanRetry(1) || got.CanRetry(2) {
				t.Fatalf("incorrect retry budget: %+v", got)
			}
		})
	}
}

func recoveryEffects(calls []string) []string {
	var effects []string
	for _, call := range calls {
		switch {
		case call == "lock", call == "unlock", call == "files", call == "hold",
			strings.HasPrefix(call, "label="), strings.HasPrefix(call, "name="), strings.HasPrefix(call, "id="):
		default:
			effects = append(effects, call)
		}
	}
	return effects
}

func TestRecoveryHoldsOnUnknown(t *testing.T) {
	for _, tc := range []struct {
		name     string
		boundary RecoveryBoundary
		fault    func(*RecoveryRequest, *recoveryFixture)
		effects  []string
	}{
		{"prior hold", BoundaryB3, func(r *RecoveryRequest, _ *recoveryFixture) { r.PriorState = RecoveryHeldUnknown }, nil},
		{"persisted hold", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) { f.state = RecoveryHeldUnknown }, nil},
		{"stale fence", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) { f.failAt = "lock" }, nil},
		{"RAM marker before intent", BoundaryB1, func(_ *RecoveryRequest, f *recoveryFixture) { f.files.RAMMarkerPresent = true }, nil},
		{"non-proving dry run", BoundaryB1, func(_ *RecoveryRequest, f *recoveryFixture) { f.previewAction = "held" }, []string{"preview"}},
		{"incorrect intent fence", BoundaryB2, func(_ *RecoveryRequest, f *recoveryFixture) { f.files.Intent.Generation++ }, nil},
		{"unlabeled same name", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) { f.container.Labels = nil }, nil},
		{"foreign owner", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) {
			f.container.Labels["metaviewer.owner_id"] = "actor-foreign"
		}, nil},
		{"failed name inventory", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) { f.failAt = "name=^/srf-dk-test-profile$" }, nil},
		{"unknown create outcome", BoundaryB3, func(_ *RecoveryRequest, f *recoveryFixture) { f.container = nil }, []string{"never-allocated"}},
		{"missing allocation evidence", BoundaryB4, func(r *RecoveryRequest, f *recoveryFixture) { r.IssuedCID, f.container = "", nil }, nil},
		{"unproven running PID", BoundaryB4, func(_ *RecoveryRequest, f *recoveryFixture) { f.container.StartTicks = 0 }, nil},
		{"drifted running PID", BoundaryB5, func(_ *RecoveryRequest, f *recoveryFixture) { f.container.PID++ }, nil},
		{"port cancellation failed", BoundaryB6, func(_ *RecoveryRequest, f *recoveryFixture) { f.failAt = "cancel" }, []string{"cancel"}},
		{"rm success with residual", BoundaryB7, func(_ *RecoveryRequest, f *recoveryFixture) { f.leaveResidual = true }, []string{"retire"}},
		{"witness fails before intent removal", BoundaryB7, func(_ *RecoveryRequest, f *recoveryFixture) { f.failAt = "witness-intent" }, []string{"retire", "local", "witness-intent"}},
		{"witness fails on replay", BoundaryB8, func(_ *RecoveryRequest, f *recoveryFixture) { f.failAt = "witness" }, []string{"witness"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, f := newRecoveryFixture(tc.boundary)
			tc.fault(&req, f)
			got, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
			if !errors.Is(err, ErrRecoveryHeld) || got.State != RecoveryHeldUnknown || got.CanRetry(0) {
				t.Fatalf("unsafe recovery: %+v, %v", got, err)
			}
			if effects := recoveryEffects(f.calls); !reflect.DeepEqual(effects, tc.effects) {
				t.Fatalf("unexpected effects: %v, want %v", effects, tc.effects)
			}
			if tc.name == "persisted hold" && !reflect.DeepEqual(f.calls, []string{"lock", "unlock"}) {
				t.Fatalf("persisted hold touched the backend: %v", f.calls)
			}
			if tc.name == "rm success with residual" {
				if f.state != RecoveryHeldUnknown || f.calls[len(f.calls)-2] != "hold" {
					t.Fatalf("unknown result was not persisted before unlock: %v", f.calls)
				}
				f.calls = nil
				_, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
				if !errors.Is(err, ErrRecoveryHeld) || !reflect.DeepEqual(f.calls, []string{"lock", "unlock"}) {
					t.Fatalf("persisted unknown retired on a second invocation: %v, %v", f.calls, err)
				}
			}
			if tc.name == "prior hold" && len(f.calls) != 0 {
				t.Fatalf("held reservation touched the backend: %v", f.calls)
			}
		})
	}
}

func TestRecoveryAbsenceCases(t *testing.T) {
	t.Run("B3 never allocated only with proof", func(t *testing.T) {
		req, f := newRecoveryFixture(BoundaryB3)
		f.container, f.neverCreated = nil, true
		got, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
		if err != nil || got.State != RecoveryReleasedNeverAllocated {
			t.Fatalf("recovery = %+v, %v", got, err)
		}
	})
	t.Run("B7 already removed", func(t *testing.T) {
		req, f := newRecoveryFixture(BoundaryB7)
		f.container = nil
		got, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
		want := []string{"local", "witness-intent", "intent", "witness", "release"}
		if err != nil || got.State != RecoveryRetired || !reflect.DeepEqual(recoveryEffects(f.calls), want) {
			t.Fatalf("recovery = %+v, %v, calls %v", got, err, f.calls)
		}
	})
	t.Run("B5 persisted boot is historical", func(t *testing.T) {
		req, f := newRecoveryFixture(BoundaryB5)
		f.container.BootID = "6bbb3779-9249-4056-923f-111d301d121e"
		f.container.PID++
		got, err := RecoverDockerCapsule(t.Context(), req, f, f, f)
		if err != nil || got.State != RecoveryRetired {
			t.Fatalf("recovery = %+v, %v", got, err)
		}
	})
}

func TestRecoverySIGKILLAtBoundaries(t *testing.T) {
	const (
		modeKey = "MV_D6_RECOVERY_CHILD"
		testRun = "-test.run=^TestRecoverySIGKILLAtBoundaries$"
	)
	type checkpoint struct {
		Request   RecoveryRequest
		Files     RecoveryFiles
		Container *RecoveryContainer
	}
	mode := os.Getenv(modeKey)
	switch mode {
	case "":
		cmd := exec.Command("unshare", "-Urpf", "--mount-proc", os.Args[0], testRun, "-test.v")
		cmd.Env = []string{modeKey + "=supervisor"}
		out, err := cmd.CombinedOutput()
		t.Logf("%s", out)
		if err != nil {
			t.Fatalf("isolated crash replay: %v", err)
		}
	case "supervisor":
		if os.Getpid() != 1 {
			t.Fatal("crash supervisor must run as PID 1 in its own namespace")
		}
		for _, boundary := range []RecoveryBoundary{BoundaryB1, BoundaryB2, BoundaryB3, BoundaryB4, BoundaryB5, BoundaryB6, BoundaryB7, BoundaryB8} {
			t.Run(string(boundary), func(t *testing.T) {
				path := filepath.Join(t.TempDir(), "checkpoint.json")
				writer := exec.Command(os.Args[0], testRun)
				writer.Env = []string{modeKey + "=writer",
					"MV_D6_CHECKPOINT=" + path, "MV_D6_BOUNDARY=" + string(boundary)}
				writer.Stderr = os.Stderr
				stdout, err := writer.StdoutPipe()
				if err != nil {
					t.Fatal(err)
				}
				if err := writer.Start(); err != nil {
					t.Fatal(err)
				}
				line, readErr := bufio.NewReader(stdout).ReadString('\n')
				if err := writer.Process.Kill(); err != nil {
					t.Fatal(err)
				}
				var killed *exec.ExitError
				if err := writer.Wait(); !errors.As(err, &killed) ||
					killed.Sys().(syscall.WaitStatus).Signal() != syscall.SIGKILL ||
					readErr != nil || line != "checkpoint synced\n" {
					t.Fatalf("crash was not injected after the durable checkpoint: %v, %q, %v", err, line, readErr)
				}
				data, err := os.ReadFile(path)
				if err != nil {
					t.Fatal(err)
				}
				var saved checkpoint
				if err := json.Unmarshal(data, &saved); err != nil {
					t.Fatal(err)
				}
				f := &recoveryFixture{res: saved.Request.Reservation, files: saved.Files,
					container: saved.Container, previewAction: "would_remove"}
				result, err := RecoverDockerCapsule(t.Context(), saved.Request, f, f, f)
				want := RecoveryRetired
				if boundary == BoundaryB1 || boundary == BoundaryB2 {
					want = RecoveryReleasedNeverAllocated
				}
				if err != nil || result.State != want || result.Boundary != boundary {
					t.Fatalf("recovery after SIGKILL = %+v, %v, want %s", result, err, want)
				}
			})
		}
	case "writer":
		req, f := newRecoveryFixture(RecoveryBoundary(os.Getenv("MV_D6_BOUNDARY")))
		file, err := os.OpenFile(os.Getenv("MV_D6_CHECKPOINT"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			t.Fatal(err)
		}
		if err := errors.Join(json.NewEncoder(file).Encode(checkpoint{req, f.files, f.container}), file.Sync(), file.Close()); err != nil {
			t.Fatal(err)
		}
		fmt.Println("checkpoint synced")
		// The supervisor sends SIGKILL after reading the checkpoint receipt.
		time.Sleep(time.Minute)
	default:
		t.Fatalf("unknown crash replay mode %q", mode)
	}
}
