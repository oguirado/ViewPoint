package capsule

import (
	"context"
	"errors"
	"slices"
	"testing"

	"metaviewer/daemon-adapter/internal/cli"
)

type fakeInventory struct {
	pending, bound, closed, unknown int
	refusePending, refuseClosed     bool
	bindErr                         error
	runner                          *scriptRunner
	container                       string
}

func (f *fakeInventory) Pending(_, _, _, container string) error {
	f.pending++
	f.container = container
	if len(f.runner.calls) != 0 {
		panic("effect preceded pending")
	}
	if f.refusePending {
		return errors.New("pending fsync")
	}
	return nil
}
func (f *fakeInventory) Bound(context.Context, string, string, string) error {
	f.bound++
	if len(f.runner.calls) == 0 {
		panic("no native effect")
	}
	return f.bindErr
}
func (f *fakeInventory) Closed(context.Context, string) error {
	f.closed++
	if f.refuseClosed {
		return errors.New("CID still live")
	}
	return nil
}
func (f *fakeInventory) Unknown(string) error { f.unknown++; return nil }

func (f *fakeInventory) DeskPresent(context.Context, string, string) (bool, error) {
	return true, nil
}

func (f *fakeInventory) VerifyDeskRelay(string, string) error { return f.bindErr }
func TestInventoryPendingPrecedesNativeEffect(t *testing.T) {
	r := &scriptRunner{output: []byte(startOK)}
	m := testManager(t, r)
	f := &fakeInventory{runner: r, refusePending: true}
	m.cfg.Inventory = f
	if _, e := m.Handle(context.Background(), req("create", createDemo)); e == nil {
		t.Fatal("pending refused but created")
	}
	if len(r.calls) != 0 || f.pending != 1 || f.bound != 0 {
		t.Fatal("effect before durable reservation")
	}
}
func TestInventoryBindingRefusalNeverPublishesReady(t *testing.T) {
	r := &scriptRunner{output: []byte(startOK)}
	m := testManager(t, r)
	f := &fakeInventory{runner: r, bindErr: errors.New("wrong image")}
	m.cfg.Inventory = f
	if out, e := m.Handle(context.Background(), req("create", createDemo)); e == nil || len(out) != 0 {
		t.Fatal("wrong image readiness")
	}
	if f.bound != 1 || f.unknown == 0 || len(m.bindings) != 0 {
		t.Fatal("binding not retained uncertain")
	}
}
func TestInventoryVMStartUsesReservedNativeContainer(t *testing.T) {
	r := &scriptRunner{output: []byte(`{"kind":"vm","container":"srf-vm-demo","run_id":"srf-vm-demo","windows":[{"id":"w1","x":0,"y":0,"w":2,"h":1,"title":"","url":""}]}`)}
	m := testManager(t, r)
	profile := m.cfg.Profiles["demo"]
	profile.Kind, profile.NativeKind, profile.Program = "vm", "vm", "notepad-vm"
	m.cfg.Profiles["demo"] = profile
	inventory := &fakeInventory{runner: r}
	m.cfg.Inventory = inventory

	events, err := m.Handle(context.Background(), req("create", `{"kind":"vm","profile_id":"demo","geometry":{"w":2,"h":1}}`))
	if err != nil || len(events) != 1 || inventory.bound != 1 || inventory.unknown != 0 {
		t.Fatalf("ledger-backed VM did not become ready: %s, %v", events, err)
	}
	argv := r.calls[0]
	i := slices.Index(argv, "--capsule")
	if i < 0 || i+1 >= len(argv) || argv[i+1] != inventory.container {
		t.Fatalf("native start must use the durably reserved container %q: %v", inventory.container, argv)
	}
}

func TestInventoryRelayChangeRetainsOnlyCleanupBinding(t *testing.T) {
	r := &scriptRunner{output: []byte(`{"kind":"vm","container":"srf-vm-demo","run_id":"srf-vm-demo","windows":[{"id":"w1","x":0,"y":0,"w":2,"h":1,"title":"","url":""}]}`)}
	m := testManager(t, r)
	p := m.cfg.Profiles["demo"]
	p.Kind, p.NativeKind, p.Program = "vm", "vm", "notepad-vm"
	m.cfg.Profiles["demo"] = p
	inventory := &fakeInventory{runner: r, bindErr: cli.ErrDeskRelayChanged}
	m.cfg.Inventory = inventory
	create := req("create", `{"kind":"vm","profile_id":"demo","geometry":{"w":2,"h":1}}`)

	events, err := m.Handle(context.Background(), create)
	requireFault(t, err, "uncertain")
	if WireCode(err) != "DESK_RELAY_CHANGED" || len(events) != 0 {
		t.Fatalf("relay refusal lost or readiness published: %s, %v", events, err)
	}
	if inventory.bound != 1 || inventory.closed != 0 || inventory.unknown == 0 || len(m.bindings) != 1 {
		t.Fatal("relay refusal lost unresolved custody")
	}
	var id string
	for id = range m.bindings {
		if m.bindings[id].Surface.State != "lost" {
			t.Fatal("cleanup binding admitted as active")
		}
	}
	listed, err := m.Handle(context.Background(), req("list", "{}"))
	if err != nil || len(listed) != 1 {
		t.Fatal("native list did not expose cleanup binding")
	}
	before := len(r.calls)
	if _, err := m.Handle(context.Background(), create); err == nil || len(r.calls) != before {
		t.Fatal("lost desk was started again")
	}
	r.output = []byte(`{"stopped":"srf-vm-demo","removed_verified":true}`)
	if _, err := m.Handle(context.Background(), req("destroy", `{"surface_id":"`+id+`"}`)); err != nil {
		t.Fatal(err)
	}
	if inventory.closed != 1 || m.bindings[id].Surface.State != "destroyed" {
		t.Fatal("verified retry left the desk allocated")
	}
}

func TestInventoryChangedRelayRefusesInputBeforeDispatch(t *testing.T) {
	r := &scriptRunner{}
	m := testManager(t, r)
	m.cfg.Inventory = &fakeInventory{runner: r, bindErr: cli.ErrDeskRelayChanged}
	m.bindings["desk"] = Binding{InventoryID: "desk", NativeKind: "vm", Container: "srf-vm-demo",
		Surface: Surface{SurfaceID: "desk", ProfileID: "demo", State: "active", Control: "agent"}}
	_, err := m.Handle(context.Background(), req("input", `{"surface_id":"desk","proposal_id":"p","action":{"type":"key","keys":["a"]}}`))
	if !errors.Is(err, cli.ErrDeskRelayChanged) || len(r.calls) != 0 {
		t.Fatalf("changed relay reached input dispatcher: %v, %v", err, r.calls)
	}
}

func TestInventoryClosureGatePreventsDestroyedRelease(t *testing.T) {
	r := &scriptRunner{output: []byte(startOK)}
	m := testManager(t, r)
	f := &fakeInventory{runner: r}
	m.cfg.Inventory = f
	id := createID(t, m)
	r.output = []byte(`{"stopped":"srf-id-demo","removed_verified":true}`)
	f.refuseClosed = true
	if out, e := m.Handle(context.Background(), req("destroy", `{"surface_id":"`+id+`"}`)); e == nil || len(out) != 0 {
		t.Fatal("unverified closure released")
	}
	if f.closed != 1 {
		t.Fatal("closure missing")
	}
}
