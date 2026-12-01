package dockercapsule

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

func TestIntentWALSurvivesSIGKILL(t *testing.T) {
	const childEnv = "MV_INTENT_WAL_CHILD"
	switch os.Getenv(childEnv) {
	case "writer":
		if _, err := WriteIntent(os.Getenv("MV_INTENT_ROOT"), fixtureRunSpec(t), "lease-crash"); err != nil {
			t.Fatal(err)
		}
		fmt.Println("intent synced")
		time.Sleep(time.Minute)
	case "supervisor":
		writer := exec.Command(os.Args[0], "-test.run=^TestIntentWALSurvivesSIGKILL$")
		writer.Env = append(os.Environ(), childEnv+"=writer")
		writer.Stderr = os.Stderr
		ready, err := writer.StdoutPipe()
		if err != nil {
			t.Fatal(err)
		}
		if err := writer.Start(); err != nil {
			t.Fatal(err)
		}
		line, readErr := bufio.NewReader(ready).ReadString('\n')
		if err := writer.Process.Kill(); err != nil {
			t.Fatal(err)
		}
		var killed *exec.ExitError
		if err := writer.Wait(); !errors.As(err, &killed) ||
			killed.Sys().(syscall.WaitStatus).Signal() != syscall.SIGKILL {
			t.Fatalf("writer did not die by SIGKILL: %v", err)
		}
		if readErr != nil || line != "intent synced\n" {
			t.Fatalf("writer did not sync the intent before kill: %q, %v", line, readErr)
		}
	default:
		dir := filepath.Join(t.TempDir(), "native-state")
		if err := os.Mkdir(dir, 0700); err != nil {
			t.Fatal(err)
		}
		cmd := exec.Command("unshare", "-Urpf", "--mount-proc", os.Args[0], "-test.run=^TestIntentWALSurvivesSIGKILL$")
		cmd.Env = append(os.Environ(), childEnv+"=supervisor", "MV_INTENT_ROOT="+dir)
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("isolated crash control: %v\n%s", err, out)
		}
		spec := fixtureRunSpec(t)
		path := filepath.Join(dir, "srf-dk-"+spec.ProfileID+".intent.json")
		raw, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		var intent Intent
		if err := json.Unmarshal(raw, &intent); err != nil {
			t.Fatal(err)
		}
		if intent.AttemptID != spec.AttemptID || intent.CapsuleID != spec.CapsuleID ||
			intent.SurfaceID != spec.SurfaceID || intent.ProfileID != spec.ProfileID ||
			intent.OwnerID != spec.OwnerID || intent.Generation != spec.Generation ||
			intent.ContainerName != "srf-dk-"+spec.ProfileID || intent.ImageID != spec.ImageID ||
			intent.ResourceCaps != spec.ResourceCaps || intent.NetworkPolicy != NetworkNone ||
			intent.ReservationID != "lease-crash" || !kernelBootID.MatchString(intent.BootID) ||
			intent.OwnerPID.PID <= 1 || intent.OwnerPID.StartTicks == 0 {
			t.Fatalf("recovered intent is incomplete: %+v", intent)
		}
		info, err := os.Stat(path)
		if err != nil || info.Mode().Perm() != 0600 {
			t.Fatalf("intent is not private: %v, %v", info, err)
		}
		if _, err := WriteIntent(dir, spec, "lease-replacement"); !errors.Is(err, os.ErrExist) {
			t.Fatalf("unresolved intent must resist overwrite: %v", err)
		}
		after, err := os.ReadFile(path)
		if err != nil || !bytes.Equal(raw, after) {
			t.Fatalf("existing intent changed: %v", err)
		}
		entries, err := os.ReadDir(dir)
		if err != nil || len(entries) != 1 {
			t.Fatalf("unexpected WAL staging residue: %v, %v", entries, err)
		}
	}
}
