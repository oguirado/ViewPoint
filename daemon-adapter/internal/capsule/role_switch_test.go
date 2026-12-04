package capsule

import (
	"context"
	"errors"
	"testing"
)

func TestRoleSwitchKeepsNativeLifetimeAndFencesFrames(t *testing.T) {
	r := &scriptRunner{output: []byte(startOK)}
	m := testManager(t, r)
	id := createID(t, m)
	original := m.bindings[id]
	before := len(r.calls)
	for _, role := range []string{"human", "agent", "human", "agent"} {
		oldEpoch := m.inputEpochs[id]
		surface, err := m.SwitchRole(context.Background(), id, role, roleSwitchChannel)
		if err != nil {
			t.Fatal(err)
		}
		b := m.bindings[id]
		if surface.SurfaceID != id || b.Container != original.Container || b.RunID != original.RunID || b.Surface.ProfileID != original.Surface.ProfileID || b.Role != role || b.Surface.Control != role {
			t.Fatal("role switch replaced or misbound native surface")
		}
		if m.inputEpochs[id] <= oldEpoch {
			t.Fatal("role switch did not fence old input/capture")
		}
		if role == "agent" && !m.refresh[id] {
			t.Fatal("agent role did not require fresh capture")
		}
		if len(r.calls) != before {
			t.Fatal("role switch started or stopped native runtime")
		}
	}
}

func TestRoleSwitchRefusesBusyOrUnsupportedWithoutMutation(t *testing.T) {
	for _, refusal := range []string{"pending", "destroying", "lost", "host-window", "host-xpra", "bad-role"} {
		t.Run(refusal, func(t *testing.T) {
			r := &scriptRunner{output: []byte(startOK)}
			m := testManager(t, r)
			id := createID(t, m)
			role := "human"
			switch refusal {
			case "pending":
				m.pending["work"] = &pendingInput{surface: id}
			case "destroying":
				m.destroying[id] = true
			case "lost":
				b := m.bindings[id]
				b.Surface.State = "lost"
				m.bindings[id] = b
			case "host-window", "host-xpra":
				b := m.bindings[id]
				b.NativeKind = refusal
				m.bindings[id] = b
			case "bad-role":
				role = "shared"
			}
			old := m.bindings[id]
			epoch := m.inputEpochs[id]
			calls := len(r.calls)
			if _, err := m.SwitchRole(context.Background(), id, role, roleSwitchChannel); err == nil {
				t.Fatal("unsafe role switch accepted")
			}
			if m.bindings[id].Role != old.Role || m.bindings[id].Surface != old.Surface || m.inputEpochs[id] != epoch || len(r.calls) != calls {
				t.Fatal("refusal changed authority")
			}
		})
	}
}

type roleBindingRunner struct {
	scriptRunner
	fail      bool
	published []Binding
}

func (r *roleBindingRunner) PublishHumanBinding(b Binding, _ bool, _ uint64) error {
	if r.fail {
		return errors.New("export refused")
	}
	r.published = append(r.published, b)
	return nil
}
func TestRoleSwitchPublishesBindingBeforeCommitAndRollsBackFailure(t *testing.T) {
	r := &roleBindingRunner{scriptRunner: scriptRunner{output: []byte(startOK)}}
	m := testManager(t, &r.scriptRunner)
	m.runner = r
	id := createID(t, m)
	r.fail = true
	before := m.bindings[id]
	epoch := m.inputEpochs[id]
	if _, err := m.SwitchRole(context.Background(), id, "human", roleSwitchChannel); err == nil {
		t.Fatal("binding failure hidden")
	}
	if m.bindings[id].Role != before.Role || m.inputEpochs[id] != epoch {
		t.Fatal("failed binding export changed role")
	}
	r.fail = false
	if _, err := m.SwitchRole(context.Background(), id, "human", roleSwitchChannel); err != nil {
		t.Fatal(err)
	}
	if len(r.published) == 0 || r.published[len(r.published)-1].Role != "human" {
		t.Fatal("new host binding absent")
	}
	if _, err := m.Handle(context.Background(), req("release_control", `{"surface_id":"`+id+`"}`)); err == nil {
		t.Fatal("legacy human role became mutable")
	}
}

func TestVmRoleSwitchOnlyOnTheOperatorChannelAndFencesAgentInput(t *testing.T) {
	r := &scriptRunner{output: []byte(startOK)}
	m := testManager(t, r)
	id := createID(t, m)
	desk := m.bindings[id]
	desk.Surface.Kind, desk.NativeKind, desk.Program = "vm", "vm", "notepad-vm"
	m.bindings[id] = desk
	ctx := context.Background()
	input := func(proposal string) Request {
		return req("input", `{"surface_id":"`+id+`","proposal_id":"`+proposal+`","origin":"agent","action":{"type":"key","keys":["a"]}}`)
	}

	// No attachment except the operator relay may convert a desk.
	for _, sender := range []string{"agent", "ui", "vision", ""} {
		_, e := m.SwitchRole(ctx, id, "human", sender)
		requireFault(t, e, "POLICY")
	}
	if m.bindings[id].Surface != desk.Surface || m.bindings[id].Role != desk.Role {
		t.Fatal("refused operator channel mutated the desk")
	}

	// The operator takeover moves control without rewriting the opening role.
	if _, e := m.SwitchRole(ctx, id, "human", roleSwitchChannel); e != nil {
		t.Fatal(e)
	}
	if got := m.bindings[id]; got.Surface.Control != "human" || got.Role != desk.Role {
		t.Fatalf("takeover did not move control: role=%q control=%q", got.Role, got.Surface.Control)
	}
	r.output = []byte(`{"surface_id":"w1","kind":"key","input_mono_ns":200,"focus_verified":true,"result":"ok"}`)
	_, e := m.Handle(ctx, input("agent-under-takeover"))
	requireFault(t, e, "SURFACE_NOT_AGENT_CONTROLLED")
	// The operator's own input still reaches the desk under the takeover.
	human := req("input", `{"surface_id":"`+id+`","proposal_id":"operator-under-takeover","origin":"human","action":{"type":"key","keys":["Return"]}}`)
	if out, e := m.Handle(ctx, human); e != nil || len(out) != 1 {
		t.Fatalf("operator input refused under its own takeover: %v", e)
	}

	// Release restores agent control behind a fresh-frame requirement.
	if _, e = m.SwitchRole(ctx, id, "agent", roleSwitchChannel); e != nil {
		t.Fatal(e)
	}
	if got := m.bindings[id]; got.Role != "agent" || got.Surface.Control != "agent" {
		t.Fatalf("release did not restore the desk: role=%q control=%q", got.Role, got.Surface.Control)
	}
	if !m.refresh[id] {
		t.Fatal("agent release did not require a fresh frame")
	}
	_, e = m.Handle(ctx, input("stale-frame-after-release"))
	requireFault(t, e, "POLICY")
	delete(m.refresh, id)
	if out, e := m.Handle(ctx, input("restored-after-release")); e != nil || len(out) != 1 {
		t.Fatalf("released desk refused agent input: %v", e)
	}
}
