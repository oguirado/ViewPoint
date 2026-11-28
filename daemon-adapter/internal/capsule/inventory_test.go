package capsule

import (
	"context"
	"errors"
	"slices"
	"testing"
)

type fakeInventory struct {
	pending, bound, closed, unknown          int
	refusePending, refuseBound, refuseClosed bool
	runner                                   *scriptRunner
	container                                string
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
	if f.refuseBound {
		return errors.New("wrong image")
	}
	return nil
}
func (f *fakeInventory) Closed(context.Context, string) error {
	f.closed++
	if f.refuseClosed {
		return errors.New("CID still live")
	}
	return nil
}
func (f *fakeInventory) Unknown(string) error { f.unknown++; return nil }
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
	f := &fakeInventory{runner: r, refuseBound: true}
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

func TestInventoryVMMismatchedTupleStaysUncertain(t *testing.T) {
	r := &scriptRunner{output: []byte(`{"kind":"vm","container":"srf-vm-other","run_id":"srf-vm-other","windows":[{"id":"w1","x":0,"y":0,"w":2,"h":1,"title":"","url":""}]}`)}
	m := testManager(t, r)
	profile := m.cfg.Profiles["demo"]
	profile.Kind, profile.NativeKind, profile.Program = "vm", "vm", "notepad-vm"
	m.cfg.Profiles["demo"] = profile
	inventory := &fakeInventory{runner: r, refuseBound: true}
	m.cfg.Inventory = inventory

	events, err := m.Handle(context.Background(), req("create", `{"kind":"vm","profile_id":"demo","geometry":{"w":2,"h":1}}`))
	if err == nil || len(events) != 0 || inventory.unknown != 1 || !m.quarantined["demo"] {
		t.Fatalf("mismatched native tuple lost uncertainty: %s, %v", events, err)
	}
	if len(r.calls) != 1 {
		t.Fatalf("attempted native cleanup outside the reserved container: %v", r.calls)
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
