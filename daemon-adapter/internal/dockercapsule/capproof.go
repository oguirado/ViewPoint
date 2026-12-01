package dockercapsule

import (
	"errors"
	"fmt"
	"os"
	"path"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

const (
	maxMemoryBytes = 8 << 30
	contractSchema = "metaviewer.docker_capsule_contract/v0.4"
)

var (
	// ErrMismatchedContainer lets the caller refuse work and compensate the
	// owned container when a kernel proof cannot be obtained.
	ErrMismatchedContainer = errors.New("MISMATCHED_CONTAINER")

	fullContainerID = regexp.MustCompile(`^[0-9a-f]{64}$`)
	kernelBootID    = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	systemdSlice    = regexp.MustCompile(`^[A-Za-z0-9_.]+(-[A-Za-z0-9_.]+)*\.slice$`)
)

// ResourceCaps describes the required cgroup v2 limits in the run spec.
type ResourceCaps struct {
	MemoryMaxBytes     uint64 `json:"memory_max_bytes"`
	MemorySwapMaxBytes uint64 `json:"memory_swap_max_bytes"`
	PidsMax            uint64 `json:"pids_max"`
}

// KernelCapRequest combines the requested limits with Docker's running state,
// full container ID, host PID and systemd placement.
type KernelCapRequest struct {
	ContainerID  string
	PID          uint64
	Running      bool
	CgroupDriver string
	CgroupParent string
	ResourceCaps ResourceCaps
}

// KernelCapProof binds observed limits to the PID, boot and expected scope.
type KernelCapProof struct {
	Schema       string       `json:"schema"`
	Kind         string       `json:"kind"`
	Mode         string       `json:"mode"`
	CID          string       `json:"cid"`
	ResourceCaps ResourceCaps `json:"resource_caps"`
	PID          uint64       `json:"pid"`
	StartTicks   uint64       `json:"start_ticks"`
	BootID       string       `json:"boot_id"`
	Scope        string       `json:"scope"`
}

// ProveKernelCaps takes a read-only sample after Docker reports running. The
// caller must treat a missing proof as a refusal before dispatching work.
func ProveKernelCaps(req KernelCapRequest) (*KernelCapProof, error) {
	proc, err := os.OpenRoot("/proc")
	if err != nil {
		return nil, fmt.Errorf("%w: open procfs: %v", ErrMismatchedContainer, err)
	}
	defer proc.Close()
	cgroups, err := os.OpenRoot("/sys/fs/cgroup")
	if err != nil {
		return nil, fmt.Errorf("%w: open cgroupfs: %v", ErrMismatchedContainer, err)
	}
	defer cgroups.Close()
	return proveKernelCaps(req, proc, cgroups)
}

type kernelFiles interface {
	ReadFile(string) ([]byte, error)
	Lstat(string) (os.FileInfo, error)
}

func proveKernelCaps(req KernelCapRequest, proc, cgroups kernelFiles) (*KernelCapProof, error) {
	if !req.Running || req.PID <= 1 {
		return nil, fmt.Errorf("%w: expected a running container with host PID greater than 1", ErrMismatchedContainer)
	}
	want := req.ResourceCaps
	if want.MemoryMaxBytes == 0 || want.MemoryMaxBytes > maxMemoryBytes ||
		want.MemorySwapMaxBytes != 0 || want.PidsMax == 0 {
		return nil, fmt.Errorf("%w: invalid requested caps", ErrMismatchedContainer)
	}
	scope, err := dockerSystemdScope(req)
	if err != nil {
		return nil, err
	}
	pid := strconv.FormatUint(req.PID, 10)
	boot, ticks, err := readKernelIdentity(proc, pid)
	if err != nil {
		return nil, err
	}
	before, err := statKernelScope(cgroups, scope)
	if err != nil {
		return nil, err
	}
	if err := checkKernelMembership(proc, cgroups, scope, pid); err != nil {
		return nil, err
	}

	for _, limit := range []struct {
		file string
		want uint64
	}{
		{"memory.max", want.MemoryMaxBytes},
		{"memory.swap.max", want.MemorySwapMaxBytes},
		{"pids.max", want.PidsMax},
	} {
		raw, err := cgroups.ReadFile(path.Join(scope, limit.file))
		if err != nil {
			return nil, fmt.Errorf("%w: read %s: %v", ErrMismatchedContainer, limit.file, err)
		}
		got, err := parseKernelUint(strings.TrimSuffix(string(raw), "\n"))
		if err != nil || got != limit.want {
			return nil, fmt.Errorf("%w: %s differs from requested numeric cap", ErrMismatchedContainer, limit.file)
		}
	}

	if err := checkKernelMembership(proc, cgroups, scope, pid); err != nil {
		return nil, err
	}
	latestBoot, latestTicks, err := readKernelIdentity(proc, pid)
	if err != nil {
		return nil, err
	}
	if latestBoot != boot || latestTicks != ticks {
		return nil, fmt.Errorf("%w: boot or PID identity changed during observation", ErrMismatchedContainer)
	}
	after, err := statKernelScope(cgroups, scope)
	if err != nil {
		return nil, err
	}
	if !os.SameFile(before, after) {
		return nil, fmt.Errorf("%w: cgroup scope changed during observation", ErrMismatchedContainer)
	}

	return &KernelCapProof{
		Schema: contractSchema, Kind: "cap_proof", Mode: "kernel",
		CID: req.ContainerID, ResourceCaps: want,
		PID: req.PID, StartTicks: ticks, BootID: boot, Scope: "/" + scope,
	}, nil
}

func dockerSystemdScope(req KernelCapRequest) (string, error) {
	if req.CgroupDriver != "systemd" || !fullContainerID.MatchString(req.ContainerID) {
		return "", fmt.Errorf("%w: expected systemd and a full Docker container ID", ErrMismatchedContainer)
	}
	parent := req.CgroupParent
	if parent == "" {
		parent = "system.slice"
	}
	scope := "docker-" + req.ContainerID + ".scope"
	if parent == "-.slice" {
		return scope, nil
	}
	if !systemdSlice.MatchString(parent) {
		return "", fmt.Errorf("%w: unsupported systemd cgroup parent", ErrMismatchedContainer)
	}

	// systemd expands a-b.slice to a.slice/a-b.slice.
	parts := strings.Split(strings.TrimSuffix(parent, ".slice"), "-")
	dirs := make([]string, 0, len(parts)+1)
	for i := range parts {
		dirs = append(dirs, strings.Join(parts[:i+1], "-")+".slice")
	}
	return path.Join(append(dirs, scope)...), nil
}

func statKernelScope(files kernelFiles, scope string) (os.FileInfo, error) {
	var info os.FileInfo
	var dir string
	for _, element := range strings.Split(scope, "/") {
		dir = path.Join(dir, element)
		var err error
		info, err = files.Lstat(dir)
		if err != nil {
			return nil, fmt.Errorf("%w: stat cgroup scope: %v", ErrMismatchedContainer, err)
		}
		if !info.IsDir() {
			return nil, fmt.Errorf("%w: cgroup scope path is not a physical directory", ErrMismatchedContainer)
		}
	}
	return info, nil
}

func checkKernelMembership(proc, cgroups kernelFiles, scope, pid string) error {
	groups, err := proc.ReadFile(path.Join(pid, "cgroup"))
	if err != nil {
		return fmt.Errorf("%w: read PID cgroup: %v", ErrMismatchedContainer, err)
	}
	if strings.TrimSuffix(string(groups), "\n") != "0::/"+scope {
		return fmt.Errorf("%w: PID is outside its expected cgroup v2 scope", ErrMismatchedContainer)
	}
	members, err := cgroups.ReadFile(path.Join(scope, "cgroup.procs"))
	if err != nil {
		return fmt.Errorf("%w: read cgroup.procs: %v", ErrMismatchedContainer, err)
	}
	if !slices.Contains(strings.Fields(string(members)), pid) {
		return fmt.Errorf("%w: cgroup.procs does not contain the bound PID", ErrMismatchedContainer)
	}
	return nil
}

func readKernelIdentity(proc kernelFiles, pid string) (boot string, ticks uint64, err error) {
	raw, err := proc.ReadFile("sys/kernel/random/boot_id")
	if err != nil {
		return "", 0, fmt.Errorf("%w: read boot_id: %v", ErrMismatchedContainer, err)
	}
	boot = strings.TrimSuffix(string(raw), "\n")
	if !kernelBootID.MatchString(boot) {
		return "", 0, fmt.Errorf("%w: malformed boot_id", ErrMismatchedContainer)
	}
	raw, err = proc.ReadFile(path.Join(pid, "stat"))
	if err != nil {
		return "", 0, fmt.Errorf("%w: read PID stat: %v", ErrMismatchedContainer, err)
	}

	// Read field 22 from the suffix after comm, which can contain spaces
	// and parentheses. Fields in the suffix start with state (field 3).
	stat := string(raw)
	end := strings.LastIndex(stat, ") ")
	if !strings.HasPrefix(stat, pid+" (") || end < len(pid)+2 {
		return "", 0, fmt.Errorf("%w: malformed PID stat", ErrMismatchedContainer)
	}
	fields := strings.Fields(stat[end+2:])
	if len(fields) < 20 || len(fields[0]) != 1 || strings.Contains("ZXx", fields[0]) {
		return "", 0, fmt.Errorf("%w: unavailable PID identity", ErrMismatchedContainer)
	}
	ticks, err = parseKernelUint(fields[19])
	if err != nil || ticks == 0 {
		return "", 0, fmt.Errorf("%w: invalid PID start_ticks", ErrMismatchedContainer)
	}
	return boot, ticks, nil
}

func parseKernelUint(text string) (uint64, error) {
	value, err := strconv.ParseUint(text, 10, 64)
	if err != nil || strconv.FormatUint(value, 10) != text {
		return 0, fmt.Errorf("invalid unsigned decimal")
	}
	return value, nil
}
