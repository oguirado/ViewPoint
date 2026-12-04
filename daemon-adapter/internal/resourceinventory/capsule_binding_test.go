package resourceinventory

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/capsule"
)

type vmReplyRunner struct {
	reply []byte
	calls [][]string
}

func (r *vmReplyRunner) Run(_ context.Context, args []string, _ []byte) ([]byte, error) {
	r.calls = append(r.calls, append([]string(nil), args...))
	return r.reply, nil
}

func TestInventoryVMMismatchedTupleStaysUncertain(t *testing.T) {
	for _, name := range []string{"matching", "foreign-container", "foreign-run"} {
		t.Run(name, func(t *testing.T) {
			c, _ := fixture(t)
			p := mustOpen(t, c, "graphical")
			profile := c.profile("vm")
			reserved := "srf-vm-" + profile
			payload := filepath.Join(c.Root, "store", "profiles", profile)
			statePath := filepath.Join(c.Root, "native-state", reserved+".json")
			for _, dir := range []string{payload, filepath.Dir(statePath)} {
				if err := os.MkdirAll(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			state := fmt.Sprintf(`{"kind":"vm","Capsule":{"kind":"vm","container":%q,"run_id":%q},"Lease":{"ProfileID":%q,"Holder":%q}}`, reserved, reserved, profile, reserved)
			if err := os.WriteFile(statePath, []byte(state), 0600); err != nil {
				t.Fatal(err)
			}
			view := filepath.Join(c.Root, "native-state", "view", reserved, "s")
			makeTestRelay(t, view)
			observer := &fakeObserver{
				snapshot: NativeSnapshot{
					CID: strings.Repeat("c", 64), Name: "/" + reserved, Image: c.Images["vm"],
					PID: 123, Running: true, Memory: 8 << 30, Swap: 8 << 30,
					Mounts: []Mount{{payload, "/profile"}, {view, "/srfview"}},
				},
				pid: &NativePID{123, 456},
			}
			inventory := &Graphical{producer: p, observer: observer, payloadStat: func(path string) (os.FileInfo, error) {
				info, err := os.Stat(path)
				if err != nil {
					return nil, err
				}
				stat := *info.Sys().(*syscall.Stat_t)
				stat.Uid, stat.Gid = 10001, 10001
				return ownerInfo{info, stat}, nil
			}}
			container, runID := reserved, reserved
			switch name {
			case "foreign-container":
				container, runID = "srf-vm-other", "srf-vm-other"
			case "foreign-run":
				runID = "srf-vm-other"
			}
			runner := &vmReplyRunner{reply: []byte(fmt.Sprintf(`{"kind":"vm","container":%q,"run_id":%q,"windows":[{"id":"w1","x":0,"y":0,"w":2,"h":1,"title":"","url":""}]}`, container, runID))}
			manager, err := capsule.NewManager(capsule.Config{
				BinDir: c.Root, Inventory: inventory, MaxSurfaces: 4, MaxOutputBytes: 4096,
				Timeout: time.Second, OriginNS: 100,
				Profiles: map[string]capsule.Profile{
					profile: {Kind: "vm", NativeKind: "vm", Program: "notepad-vm", Width: 2, Height: 1, Display: ":100", RAMRoot: "/dev/shm"},
				},
			}, runner, func() uint64 { return 200 })
			if err != nil {
				t.Fatal(err)
			}
			req := capsule.Request{Schema: "surface_request/v0.2", Op: "create",
				Params: json.RawMessage(fmt.Sprintf(`{"kind":"vm","profile_id":%q,"geometry":{"w":2,"h":1}}`, profile))}
			ctx := context.Background()
			events, err := manager.Handle(ctx, req)
			history, readErr := p.history()
			if readErr != nil {
				t.Fatal(readErr)
			}
			var pendingID string
			var bound bool
			for _, entry := range history.Resources {
				pending := object(entry["pending"])
				if text(pending, "container_name") == reserved {
					pendingID = text(pending, "id")
					bound = entry["bound"] != nil
				}
			}
			if pendingID == "" {
				t.Fatal("missing durable VM reservation")
			}
			if name == "matching" {
				if err != nil || len(events) != 1 || !bound || len(history.Resources) != 1 {
					t.Fatalf("matching reply did not bind and publish readiness: events=%s, err=%v, resources=%v", events, err, history.Resources)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), "returned native tuple") || len(events) != 0 || bound || observer.calls != 0 {
				t.Errorf("mismatched reply was not refused by the tuple gate before readiness or observation: events=%s, err=%v, bound=%t, observations=%d", events, err, bound, observer.calls)
			}
			var uncertain bool
			for _, entry := range history.Resources {
				unknown := object(entry["unknown"])
				uncertain = uncertain || (text(unknown, "id") == pendingID && text(unknown, "reason") == "allocation outcome uncertain")
			}
			if !uncertain {
				t.Error("mismatched reply lost durable uncertainty")
			}
			if len(runner.calls) != 1 {
				t.Errorf("expected only the native start call for a mismatched reply: %v", runner.calls)
			}
			callsBeforeRetry := len(runner.calls)
			if _, err := manager.Handle(ctx, req); err == nil || !strings.Contains(err.Error(), "unresolved native outcome") || len(runner.calls) != callsBeforeRetry {
				t.Errorf("mismatched reply released the profile for another start: err=%v, calls=%v", err, runner.calls)
			}
		})
	}
}
