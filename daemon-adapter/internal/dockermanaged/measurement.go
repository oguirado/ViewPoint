package dockermanaged

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"unsafe"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const measurementPhase = "M6"

type capsuleMeasurement struct {
	dir, boot, attempt, capsule, network string
	log                                  *os.File
	err                                  error
}

func openMeasurement(root string, req CreateRequest) (*capsuleMeasurement, error) {
	if err := checkPrivateDir(root); err != nil {
		return nil, err
	}
	boot, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		return nil, err
	}
	dir := filepath.Join(root, req.CapsuleID)
	if err := os.Mkdir(dir, 0700); err != nil {
		return nil, err
	}
	log, err := os.OpenFile(filepath.Join(dir, "stages.jsonl"), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return nil, err
	}
	network := req.NetworkPolicy
	if network == "" {
		network = dockercapsule.NetworkBridge
	}
	return &capsuleMeasurement{dir: dir, boot: strings.TrimSpace(string(boot)), attempt: req.AttemptID,
		capsule: req.CapsuleID, network: network, log: log}, nil
}

func (m *capsuleMeasurement) mark(stage string) {
	if m == nil || m.err != nil {
		return
	}
	// Linux CLOCK_MONOTONIC, shared with time.monotonic_ns() in the slot runner.
	const clockMonotonic = 1
	var ts syscall.Timespec
	_, _, errno := syscall.Syscall(syscall.SYS_CLOCK_GETTIME, clockMonotonic, uintptr(unsafe.Pointer(&ts)), 0)
	if errno != 0 {
		m.err = errno
		return
	}
	m.err = json.NewEncoder(m.log).Encode(struct {
		Stage       string `json:"stage"`
		MonotonicNS int64  `json:"t_mono_ns"`
		BootID      string `json:"boot_id"`
		AttemptID   string `json:"attempt_id"`
		CapsuleID   string `json:"capsule_id"`
		Network     string `json:"network"`
	}{stage, ts.Nano(), m.boot, m.attempt, m.capsule, m.network})
}

func (m *capsuleMeasurement) span(name string) func() {
	m.mark("span:" + name + ":start")
	return func() { m.mark("span:" + name + ":end") }
}

func (m *capsuleMeasurement) write(name string, data any) {
	if m == nil {
		return
	}
	raw, err := json.Marshal(data)
	if err == nil {
		err = writeAtomicPrivate(filepath.Join(m.dir, name), append(raw, '\n'))
	}
	m.err = errors.Join(m.err, err)
}

func (m *capsuleMeasurement) pid(pid PIDIdentity) {
	if m != nil {
		m.write("pids.json", struct {
			PID       uint64 `json:"pid"`
			StartTime uint64 `json:"starttime"`
			BootID    string `json:"boot_id"`
		}{pid.PID, pid.StartTicks, m.boot})
	}
}

func (m *capsuleMeasurement) scope(proof dockercapsule.KernelCapProof) {
	m.write("units.json", struct {
		Unit       string                     `json:"unit"`
		Path       string                     `json:"path"`
		DockerID   string                     `json:"docker_id"`
		KernelCaps dockercapsule.ResourceCaps `json:"kernel_caps"`
	}{filepath.Base(proof.Scope), filepath.Join("/sys/fs/cgroup", proof.Scope), proof.CID, proof.ResourceCaps})
}

func (m *capsuleMeasurement) finish() error {
	return errors.Join(m.err, m.log.Sync(), m.log.Close(), syncDir(m.dir))
}
