package dockercapsule

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

// Intent records the durable custody anchors written before native effects.
type Intent struct {
	AttemptID       string       `json:"attempt_id"`
	CapsuleID       string       `json:"capsule_id"`
	SurfaceID       string       `json:"surface_id"`
	ProfileID       string       `json:"profile_id"`
	OwnerID         string       `json:"owner_id"`
	Generation      uint64       `json:"generation"`
	ContainerName   string       `json:"container_name"`
	ImageID         string       `json:"image_id"`
	ResourceCaps    ResourceCaps `json:"resource_caps"`
	NetworkPolicy   string       `json:"network_policy"`
	PerceptionLabel string       `json:"perception_level_label,omitempty"`
	ReservationID   string       `json:"reservation_id"`
	BootID          string       `json:"boot_id"`
	OwnerPID        IntentPID    `json:"owner_pid"`
}

// IntentPID is the owner process identity within the recorded boot.
type IntentPID struct {
	PID        uint64 `json:"pid"`
	StartTicks uint64 `json:"start_ticks"`
}

// WriteIntent publishes a private intent in nativeStateDir. An earlier intent
// is never overwritten. The recovery or witness path owns any later removal.
func WriteIntent(nativeStateDir string, spec RunSpec, reservationID string) (Intent, error) {
	if err := ValidateRunSpec(spec); err != nil {
		return Intent{}, err
	}
	if err := ValidatePerceptionLevel(spec.PerceptionLevel); err != nil {
		return Intent{}, err
	}
	if strings.TrimSpace(reservationID) == "" {
		return Intent{}, errors.New("intent requires a reservation ID")
	}
	proc, err := os.OpenRoot("/proc")
	if err != nil {
		return Intent{}, err
	}
	defer proc.Close()
	pid := os.Getpid()
	boot, ticks, err := readKernelIdentity(proc, strconv.Itoa(pid))
	if err != nil {
		return Intent{}, err
	}
	network, _ := ResolveNetworkPolicy(spec.NetworkPolicy)
	intent := Intent{
		AttemptID: spec.AttemptID, CapsuleID: spec.CapsuleID, SurfaceID: spec.SurfaceID,
		ProfileID: spec.ProfileID, OwnerID: spec.OwnerID, Generation: spec.Generation,
		ContainerName: "srf-dk-" + spec.ProfileID, ImageID: spec.ImageID, ResourceCaps: spec.ResourceCaps,
		NetworkPolicy: network, PerceptionLabel: "0", ReservationID: reservationID, BootID: boot,
		OwnerPID: IntentPID{PID: uint64(pid), StartTicks: ticks},
	}
	data, err := json.Marshal(intent)
	if err != nil {
		return Intent{}, err
	}
	if err := publishIntent(nativeStateDir, intent.ContainerName+".intent.json", append(data, '\n')); err != nil {
		return intent, fmt.Errorf("publish Docker intent: %w", err)
	}
	return intent, nil
}

func publishIntent(dir, name string, data []byte) error {
	real, err := filepath.EvalSymlinks(dir)
	if err != nil || !validAbsolutePath(dir) || real != dir {
		return errors.New("native-state directory must be canonical and free of symlinks")
	}
	root, err := os.OpenRoot(dir)
	if err != nil {
		return err
	}
	defer root.Close()
	parent, err := root.Open(".")
	if err != nil {
		return err
	}
	defer parent.Close()
	info, err := parent.Stat()
	if err != nil {
		return err
	}
	if !info.IsDir() || info.Mode().Perm() != 0700 || info.Sys().(*syscall.Stat_t).Uid != uint32(os.Getuid()) {
		return errors.New("native-state directory must be owner-private (0700)")
	}
	tempName := ".intent-stage-" + rand.Text()
	temp, err := root.OpenFile(tempName, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	defer root.Remove(tempName)
	_, writeErr := temp.Write(data)
	syncErr := temp.Sync()
	if err := errors.Join(writeErr, syncErr, temp.Close()); err != nil {
		return err
	}
	if err := root.Link(tempName, name); err != nil {
		return err
	}
	return errors.Join(root.Remove(tempName), parent.Sync())
}
