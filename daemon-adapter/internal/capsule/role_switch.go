package capsule

import "context"

// roleSwitchChannel is the only component that relays an operator role switch
// into the daemon. Core admits metaviewer.role_switch/v0.3 only from the UI
// attachment (core/src/serve/mod.rs), so a request carrying any other sender
// never came from the operator channel.
const roleSwitchChannel = "core"

// SwitchRole transfers authority while keeping native lifetime and identity
// bound. Old input and capture work cannot cross the new authority epoch.
func (m *Manager) SwitchRole(ctx context.Context, id, role, sender string) (Surface, error) {
	if err := ctx.Err(); err != nil {
		return Surface{}, err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if role != "human" && role != "agent" {
		return Surface{}, fault("POLICY", "invalid opening role")
	}
	b, ok := m.bindings[id]
	if !ok || b.Surface.State != "active" || b.recoveryProbe != nil || m.destroying[id] || m.hasPending(id) {
		return Surface{}, fault("POLICY", "role switch requires active drained surface")
	}
	desk := b.Surface.Kind == "vm" && b.NativeKind == "vm"
	if b.Surface.Kind == "vm" || b.NativeKind == "vm" {
		// A desk converts both ways, but only through the operator relay: an
		// agent attachment never reaches this authority.
		if !desk || b.Role != "agent" || sender != roleSwitchChannel {
			return Surface{}, fault("POLICY", "vm role switch requires the operator channel")
		}
	} else if b.NativeKind != "browser" && !(b.NativeKind == "program" && b.Program == "host-exec") {
		return Surface{}, fault("POLICY", "native role switch unsupported")
	}
	if b.Role != "human" && b.Role != "agent" {
		return Surface{}, fault("POLICY", "opening role unproven")
	}
	if b.Surface.Control == role && (desk || b.Role == role) {
		return b.Surface, nil
	}
	oldEpoch := m.inputEpochs[id]
	if oldEpoch == ^uint64(0) || b.FrameRefreshEpoch == ^uint64(0) {
		return Surface{}, fault("POLICY", "role epoch exhausted")
	}
	b.Surface.Control = role
	// The VM keeps its agent opening role so its existing human input path
	// can use the operator's temporary control.
	if !desk {
		b.Role = role
	}
	b.FrameRefreshEpoch++
	m.inputEpochs[id] = oldEpoch + 1
	if err := m.publishHumanBinding(b); err != nil {
		m.inputEpochs[id] = oldEpoch
		return Surface{}, err
	}
	m.bindings[id] = b
	m.refresh[id] = true
	return b.Surface, nil
}
