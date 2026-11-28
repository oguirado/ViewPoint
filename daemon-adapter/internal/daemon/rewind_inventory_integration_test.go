//go:build rewind_inventory_integration

package daemon

import (
	"context"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"syscall"
	"testing"
)

// Run with umask 077 in metaviewer-arm64-${MV_TEST_REWIND_RUN_ID}.scope under
// newton-ia.slice, with the production guardian limits. The controller exits
// on stdin EOF and uses no guest, images, or Docker.
func TestRewindRuntimeInventoryClosure(t *testing.T) {
	for _, name := range []string{"owner-shutdown", "graphical-seal-error"} {
		t.Run(name, func(t *testing.T) {
			bootstrapEnvironment(t)
			for _, key := range []string{"MV_GUEST_COMMAND_ONLY", "MV_HEADLESS_ONLY"} {
				t.Setenv(key, "")
				if err := os.Unsetenv(key); err != nil {
					t.Fatal(err)
				}
			}
			root, err := os.MkdirTemp("/dev/shm", "metaviewer-arm64-"+os.Getenv("MV_TEST_REWIND_RUN_ID")+"-")
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() {
				if err := os.RemoveAll(root); err != nil {
					t.Error(err)
				}
			})
			exe, err := os.Executable()
			if err != nil {
				t.Fatal(err)
			}
			fixture := func(action string) {
				t.Helper()
				cmd := exec.Command("python3", "-B", "testdata/rewind_inventory.py", action, root, exe)
				output, err := cmd.CombinedOutput()
				if err != nil {
					t.Fatalf("%s inventory fixture: %v\n%s", action, err, output)
				}
			}
			fixture("setup")
			t.Setenv("MV_ARM64_CAPSULES", "1")
			t.Setenv("MV_ARM64_INVENTORY_CONFIG", filepath.Join(root, "inventory-config.json"))
			t.Setenv("MV_REWIND_ENABLED", "1")
			t.Setenv("MV_REWIND_ONLY", "1")
			t.Setenv("MV_REWIND_PROFILE", filepath.Join(root, "guest-profile.json"))
			t.Setenv("MV_REWIND_GUARDIAN_UNIT", "metaviewer-arm64-"+os.Getenv("MV_TEST_REWIND_RUN_ID")+".scope")

			if name == "graphical-seal-error" {
				lock, err := os.OpenFile(filepath.Join(root, "allocations.lock"), os.O_RDWR, 0)
				if err != nil {
					t.Fatal(err)
				}
				defer lock.Close()
				if err := syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
					t.Fatal(err)
				}
				r, err := RuntimeFromEnv()
				if r.Close != nil {
					r.Close()
				}
				if err == nil || !strings.Contains(err.Error(), "shared inventory lock busy") || r.Handler != nil {
					t.Fatalf("graphical seal error did not prevent startup: handler=%t, err=%v", r.Handler != nil, err)
				}
				if _, err := os.Stat(filepath.Join(root, "producer-graphical.lock")); err != nil {
					t.Fatalf("graphical producer never reached the seal attempt: %v", err)
				}
				return
			}

			r, err := RuntimeFromEnv()
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(r.Close)
			stages := rewindInventoryStages(t, root)
			if !slices.Equal(stages, []string{"graphical:producer_sealed"}) {
				t.Errorf("graphical producer was not sealed before requests: %v", stages)
			}
			ctx := context.Background()
			if _, err := r.Handler(ctx, r.Registration); err != nil {
				t.Fatal(err)
			}
			request := r.Registration
			request.Body = json.RawMessage(`{"schema":"guest_command_request/v0.2","request_id":"request-unit","op":"create","params":{"profile_id":"guest-command-arm64-v1"}}`)
			ctx = context.WithValue(ctx, streamKey{}, streamSession{ctx: ctx, work: &sync.Mutex{}, emit: func(context.Context, json.RawMessage) error { return nil }})
			if events, err := r.Handler(ctx, request); err != nil || len(events) != 0 {
				t.Fatalf("create fixture: events=%s, err=%v", events, err)
			}
			stages = rewindInventoryStages(t, root)
			if !slices.Equal(stages, []string{"graphical:producer_sealed", "guestcommand:service_pending", "guestcommand:service_bound"}) {
				t.Errorf("guest-command allocation was not durably recorded: %v", stages)
			}
			r.Close()
			stages = rewindInventoryStages(t, root)
			if !slices.Equal(stages, []string{"graphical:producer_sealed", "guestcommand:service_pending", "guestcommand:service_bound", "guestcommand:service_closed", "guestcommand:producer_sealed"}) {
				t.Errorf("owner shutdown did not close and seal its allocation: %v", stages)
			}
			fixture("complete")
		})
	}
}

func rewindInventoryStages(t *testing.T, root string) []string {
	t.Helper()
	file, err := os.Open(filepath.Join(root, "allocations.jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	var stages []string
	rows := json.NewDecoder(file)
	for {
		var row struct{ Payload string }
		if err := rows.Decode(&row); err == io.EOF {
			return stages
		} else if err != nil {
			t.Fatal(err)
		}
		var payload struct{ Producer, Stage string }
		if err := json.Unmarshal([]byte(row.Payload), &payload); err != nil {
			t.Fatal(err)
		}
		if payload.Producer != "setup" {
			stages = append(stages, payload.Producer+":"+payload.Stage)
		}
	}
}
