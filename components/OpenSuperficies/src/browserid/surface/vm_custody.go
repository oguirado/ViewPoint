package surface

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"golang.org/x/sys/unix"
	"opensuperficies.local/srf/src/browserid/store"
)

const vmIncarnationLabel = "org.viewpoint.vm-incarnation"

var (
	vmIncarnationRE = regexp.MustCompile(`^[0-9a-f]{32}$`)
	vmContainerIDRE = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

type vmSession struct {
	Incarnation    string `json:"incarnation"`
	StartIssued    bool   `json:"start_issued,omitempty"`
	StartConfirmed bool   `json:"start_confirmed,omitempty"`
	ContainerID    string `json:"container_id,omitempty"`
	ExitVerified   bool   `json:"exit_verified,omitempty"`
	Reaped         bool   `json:"reaped,omitempty"`
	Retired        bool   `json:"retired,omitempty"`
}

func (v *vmSession) valid() bool {
	return v != nil && vmIncarnationRE.MatchString(v.Incarnation) &&
		(v.ContainerID == "" || vmContainerIDRE.MatchString(v.ContainerID)) &&
		(v.StartIssued || (!v.StartConfirmed && v.ContainerID == "")) &&
		(!v.ExitVerified || v.ContainerID != "") &&
		(!v.Retired || v.Reaped)
}

// Only an attempt with no recorded launch intent can be settled locally.
// Previous versions also marked reaped VMs retired without a Tools receipt.
func (v *vmSession) locallySettled() bool {
	return v != nil && v.Retired && !v.StartIssued
}

func (t Tool) vmImageID(ctx context.Context, image string) (string, error) {
	const format = "{{.Id}} {{.Os}} {{.Architecture}}"
	raw, err := t.R.Run(ctx, []string{"docker", "image", "inspect", "--format", format, image}, nil)
	fields := strings.Fields(string(raw))
	if err != nil || len(fields) != 3 || fields[1] != "linux" || fields[2] != "arm64" {
		return "", fail(3, "installed ARM64 VM image unavailable")
	}
	digest, ok := strings.CutPrefix(fields[0], "sha256:")
	if !ok || !vmContainerIDRE.MatchString(digest) {
		return "", fail(3, "installed VM image identity unavailable")
	}
	return fields[0], nil
}

// vmCapacity runs under the surface control lock, before the local launch
// record is created. Count the full cap for every outstanding local VM,
// including legacy or ambiguous sessions. The Tools ledger owns Scaler grants.
func (t Tool) vmCapacity(available uint64) error {
	const floorKiB = 20 << 20
	const chargeKiB = 8 << 20
	entries, err := os.ReadDir(t.root())
	if err != nil {
		return fail(3, "VM capacity inventory unavailable")
	}
	required := uint64(floorKiB + chargeKiB)
	for _, entry := range entries {
		if !strings.HasSuffix(entry.Name(), ".json") {
			continue
		}
		name := strings.TrimSuffix(entry.Name(), ".json")
		if !vmCapsuleRE.MatchString(name) {
			continue
		}
		s, err := t.loadSession(name)
		if err != nil {
			return fail(3, "VM capacity inventory unavailable")
		}
		if !s.VM.locallySettled() {
			required += chargeKiB
		}
	}
	if available < required {
		return fail(3, "VM memory headroom insufficient")
	}
	return nil
}

func (t Tool) vmInventory(ctx context.Context, s session) (string, error) {
	v := s.VM
	args := []string{"docker", "ps", "-a", "--no-trunc", "--format", "{{.ID}} {{.Names}}",
		"--filter", "label=" + vmIncarnationLabel + "=" + v.Incarnation}
	if v.ContainerID != "" {
		args = append(args, "--filter", "id="+v.ContainerID)
	}
	raw, err := t.R.Run(ctx, args, nil)
	if err != nil {
		return "", fail(6, "VM inventory unavailable; lease retained")
	}
	fields := strings.Fields(string(raw))
	if len(fields) == 0 {
		return "", nil
	}
	if len(fields) != 2 || !vmContainerIDRE.MatchString(fields[0]) || fields[1] != s.Capsule.Container ||
		(v.ContainerID != "" && fields[0] != v.ContainerID) {
		return "", fail(6, "VM inventory incarnation mismatch; lease retained")
	}
	return fields[0], nil
}

func (t Tool) stopVM(ctx context.Context, s session) error {
	v := s.VM
	if !v.valid() {
		return fail(6, "VM custody unavailable; lease retained")
	}
	if v.locallySettled() {
		return nil
	}
	if !v.Retired && (!v.Reaped || (v.StartIssued && !v.ExitVerified)) {
		if err := t.reapVM(ctx, s); err != nil {
			return err
		}
		v.Reaped = true
		if err := t.save(s); err != nil {
			return err
		}
	}
	// T-QEMU must supply authenticated settlement for every issued launch.
	// The frozen Tools contract cannot issue a QEMU receipt.
	if v.StartIssued {
		return fail(6, "VM retirement awaiting Tools signed release; capacity retained")
	}
	// Replaying after the store transaction must never release a newer lease.
	if err := t.Store.Release(s.Lease); err != nil && !errors.Is(err, store.ErrNotHeld) && !errors.Is(err, store.ErrLeaseMismatch) {
		return fail(6, "VM identity release indeterminate")
	}
	v.Retired = true
	s.Lease.Token = ""
	return t.save(s)
}

func (t Tool) reapVM(ctx context.Context, s session) error {
	v := s.VM
	if v.StartIssued {
		id, err := t.vmInventory(ctx, s)
		if err != nil {
			return err
		}
		if id == "" && !v.ExitVerified {
			return fail(6, "VM exit unverified; lease retained")
		}
		if id != "" {
			v.ContainerID = id
			if err := t.save(s); err != nil {
				return err
			}
			// Target the full immutable ID. Let PID 1 finish its own reap.
			// A timeout leaves custody charged and can be retried.
			_, _ = t.R.Run(ctx, []string{"docker", "stop", "--timeout", "-1", id}, nil)
			// When PID 1 in a private PID namespace exits, the kernel waits
			// for the namespace's remaining processes, including QEMU.
			// Persist that proof before removing Docker's state for this ID.
			const format = `{{.State.Status}} {{.State.Pid}} {{json .HostConfig.PidMode}} {{json .HostConfig.RestartPolicy.Name}}`
			raw, err := t.R.Run(ctx, []string{"docker", "inspect", "--type", "container", "--format", format, id}, nil)
			state := strings.Fields(string(raw))
			if err != nil || len(state) != 4 || state[0] != "exited" || state[1] != "0" ||
				(state[2] != `""` && state[2] != `"private"`) || (state[3] != `""` && state[3] != `"no"`) {
				return fail(6, "VM exit unverified; lease retained")
			}
			v.ExitVerified = true
			if err := t.save(s); err != nil {
				return err
			}
			_, _ = t.R.Run(ctx, []string{"docker", "rm", id}, nil)
			if id, err = t.vmInventory(ctx, s); err != nil || id != "" {
				return fail(6, "VM removal unverified; lease retained")
			}
		}
	}
	viewDir := filepath.Dir(t.viewSocket(s.Capsule.Container))
	for _, path := range []string{viewDir, filepath.Dir(viewDir)} {
		// rmdir can only remove an empty directory, even if the path is
		// replaced between inspection and removal.
		if err := unix.Rmdir(path); err != nil && !os.IsNotExist(err) {
			return fail(6, "VM view cleanup unverified; lease retained")
		}
	}
	return nil
}
