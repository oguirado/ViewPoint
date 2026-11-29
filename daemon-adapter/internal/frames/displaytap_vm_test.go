package frames

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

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
