package frames

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/capsule"
)

func TestVMDisplayRefusesHostTransport(t *testing.T) {
	// Even a plausible host X11 binding cannot turn guest pixels into a host
	// window. Refuse before reading native state or choosing a capture command.
	b := capsule.Binding{
		NativeKind: "vm", Container: "srf-vm-demo", RunID: "vm-run",
		Window: "w1", HostXID: 42, HostWitness: "synthetic-witness",
		BinDir: "/synthetic/bin", HostDisplay: ":0",
		Surface: capsule.Surface{Display: ":100", Geometry: capsule.Geometry{W: 2, H: 1}},
	}
	got, err := ResolveDisplayTarget(b, t.TempDir())
	if !errors.Is(err, ErrDisplayUnsupported) || got != (DisplayTarget{}) {
		t.Fatalf("VM display admitted a host transport: %+v %v", got, err)
	}
}

func TestVMDisplayUsesProtectedContainerState(t *testing.T) {
	stateDir := t.TempDir()
	b := capsule.Binding{
		NativeKind: "vm", Container: "srf-vm-demo", RunID: "srf-vm-demo",
		Window:  "w1",
		Surface: capsule.Surface{Display: ":101", Geometry: capsule.Geometry{W: 1280, H: 900}},
	}
	path := filepath.Join(stateDir, b.Container+".json")
	state := map[string]any{
		"kind": "vm", "Ready": true,
		"Capsule": map[string]string{"kind": "vm", "container": b.Container, "run_id": b.RunID},
		"XIDs":    map[string]string{"w1": "42"},
	}
	write := func() {
		t.Helper()
		raw, err := json.Marshal(state)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write()
	got, err := ResolveDisplayTarget(b, stateDir)
	if err != nil || got.HostWindow || !got.vmRootPair || got.XID != 42 || got.Container != b.Container || got.Run != b.RunID {
		t.Fatalf("VM display target = %+v, err = %v", got, err)
	}
	cmd := displayVMPairCommand(context.Background(), got)
	want := []string{"docker", "exec", "-i", "-u", "10001:10001", "-e", "DISPLAY=:100", b.Container}
	if !slices.Equal(cmd.Args[:len(want)], want) || !strings.Contains(cmd.Args[len(cmd.Args)-1], "srf-fbread pair :100 0") {
		t.Fatalf("VM did not select the container X server: %v", cmd.Args)
	}
	other := b
	other.NativeKind = "program"
	if _, err := ResolveDisplayTarget(other, stateDir); err == nil {
		t.Fatal("VM state admitted through program binding")
	}
	state["Capsule"].(map[string]string)["run_id"] = "other-vm"
	write()
	if _, err := ResolveDisplayTarget(b, stateDir); err == nil {
		t.Fatal("foreign VM run admitted")
	}
	state["Capsule"].(map[string]string)["run_id"] = b.RunID
	state["kind"] = "program"
	write()
	if _, err := ResolveDisplayTarget(b, stateDir); err == nil {
		t.Fatal("non-VM state admitted")
	}
	state["kind"] = "vm"
	write()
	if err := os.Chmod(path, 0644); err != nil {
		t.Fatal(err)
	}
	if _, err := ResolveDisplayTarget(b, stateDir); err == nil {
		t.Fatal("public VM state admitted")
	}
}

func TestDisplayVMPairsRequireTwoBoundedLegs(t *testing.T) {
	target := displayTestTarget()
	leg := displayTestXWD(target, 33)
	frame := binary.BigEndian.AppendUint64(nil, uint64(len(leg)))
	frame = append(frame, leg...)
	pair := append(append([]byte(nil), frame...), frame...)
	for _, tc := range []struct {
		name string
		data []byte
		want int
	}{
		{"complete", pair, 1},
		{"one leg", frame, 0},
		{"truncated second leg", pair[:len(pair)-1], 0},
		{"oversized second leg", append(append([]byte(nil), frame...), binary.BigEndian.AppendUint64(nil, 1<<30)...), 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			published := 0
			err := displayDecodeVMPairs(bytes.NewReader(tc.data), target, func(rgb []byte, stamp uint64, out DisplayTarget) error {
				published++
				want, err := displayXWD(leg, target)
				if err != nil || !bytes.Equal(rgb, want) || stamp == 0 || out != target {
					t.Fatalf("invalid VM display output: %x %d %+v %v", rgb, stamp, out, err)
				}
				return nil
			})
			if published != tc.want || err == nil || (tc.want != 0 && !errors.Is(err, io.EOF)) {
				t.Fatalf("published %d frames: %v", published, err)
			}
		})
	}
}

// writeVMDisplayState writes a ready, private VM capsule state record that a
// container-backed VM leaves in the native state directory.
func writeVMDisplayState(t *testing.T, stateDir string, b capsule.Binding) {
	t.Helper()
	raw, err := json.Marshal(map[string]any{
		"kind": "vm", "Ready": true,
		"Capsule": map[string]string{"kind": "vm", "container": b.Container, "run_id": b.RunID},
		"XIDs":    map[string]string{"w1": "42"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(stateDir, b.Container+".json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
}

// runVMDisplayTap drives the production tap loop with the production resolver
// over stateDir and counts every capture command the loop would spawn. The
// command hook only stands in for `docker exec`; resolution is not mocked.
func runVMDisplayTap(t *testing.T, stateDir string, b capsule.Binding, wait time.Duration) (spawns int, finished bool, err error) {
	t.Helper()
	root, e := os.MkdirTemp("/dev/shm", "mv-display-vm-test-")
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { os.RemoveAll(root) })
	if e = os.Mkdir(filepath.Join(root, "metaviewer"), 0700); e != nil {
		t.Fatal(e)
	}
	var mu sync.Mutex
	tap := NewDisplayTaps(context.Background(), DisplayTapConfig{
		RuntimeDir: root,
		Admit:      func() error { return nil },
		Resolve:    func(string) (DisplayTarget, error) { return ResolveDisplayTarget(b, stateDir) },
		Command: func(ctx context.Context, _ DisplayTarget) *exec.Cmd {
			mu.Lock()
			spawns++
			mu.Unlock()
			return exec.CommandContext(ctx, "false")
		},
	})
	defer func() {
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		defer cancel()
		if e := tap.Close(ctx); e != nil {
			t.Error(e)
		}
	}()
	tap.Start("vmsurface")
	deadline := time.Now().Add(wait)
	for time.Now().Before(deadline) {
		tap.mu.Lock()
		finished = tap.tasks["vmsurface"] == nil
		tap.mu.Unlock()
		if finished {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	mu.Lock()
	defer mu.Unlock()
	return spawns, finished, tap.Err("vmsurface")
}

// A direct-QEMU desk has no srf-vm-* container: the guest runs under
// srf-vm-entry inside the desk scope. The DISPLAY tap must not start its
// container relay loop there, because every attempt is a failing `docker exec`
// child churning inside the frozen desk scope. The direct supervisor's resolved
// plan or instance record in the private state directory identifies such a desk.
func TestVMDisplayDirectQEMUStartsNoContainerLoop(t *testing.T) {
	b := capsule.Binding{
		NativeKind: "vm", Container: "srf-vm-desk", RunID: "srf-vm-desk",
		Window:  "w1",
		Surface: capsule.Surface{Display: ":101", Geometry: capsule.Geometry{W: 1280, H: 900}},
	}
	for _, marker := range []string{"direct-vm-plan.json", b.Container + ".vm-instance.json"} {
		t.Run(marker, func(t *testing.T) {
			stateDir := t.TempDir()
			writeVMDisplayState(t, stateDir, b)
			if err := os.WriteFile(filepath.Join(stateDir, marker), []byte("{}"), 0600); err != nil {
				t.Fatal(err)
			}
			spawns, finished, err := runVMDisplayTap(t, stateDir, b, 1500*time.Millisecond)
			var refusal *DisplayTapRefusal
			if spawns != 0 || !finished || !errors.As(err, &refusal) || refusal.Code != "DISPLAY_VM_NO_CONTAINER" {
				t.Fatalf("direct-QEMU VM display: spawns=%d finished=%v err=%v", spawns, finished, err)
			}
		})
	}
	// Control, one variable changed: without a direct marker the
	// container-backed VM relay of the ARM64 frame fix still starts.
	stateDir := t.TempDir()
	writeVMDisplayState(t, stateDir, b)
	if spawns, _, err := runVMDisplayTap(t, stateDir, b, 1500*time.Millisecond); spawns == 0 {
		t.Fatalf("container-backed VM display relay did not start: %v", err)
	}
}
