// Package hostres derives per-capsule host resource flags from the host itself
// instead of constants tuned for one machine (U-DEC-0146 D1, W-J1).
//
// CPU pinning: by default capsules are NOT pinned (no --cpuset-cpus; every CPU the
// container runtime allows is usable). An operator pins explicitly with SRF_CPUSET
// (for example SRF_CPUSET=10-14 on the GB10 host); the value is validated against
// the CPUs this host actually allows and refused with a typed *Error otherwise.
package hostres

import (
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"

	"golang.org/x/sys/unix"
)

// EnvCPUSet is the explicit, opt-in cpuset override (docker --cpuset-cpus syntax).
const EnvCPUSet = "SRF_CPUSET"

// Typed refusal reasons.
const (
	CPUSetSyntax      = "CPUSET_SYNTAX"       // not a canonical cpu list
	CPUSetNotAllowed  = "CPUSET_NOT_ALLOWED"  // names CPUs outside the host's allowed set
	CPUSetHostUnknown = "CPUSET_HOST_UNKNOWN" // the host's allowed set cannot be read
)

// maxCPU bounds parsed CPU numbers (Linux NR_CPUS ceiling is 8192) and maxListLen
// the raw value, so a hostile value cannot allocate unbounded memory.
const (
	maxCPU     = 8191
	maxListLen = 256
)

// Error is a typed cpuset refusal. Exit is the CLI exit code (2 bad value, 3 host admission unreadable).
type Error struct {
	Reason string
	Value  string
	Detail string
	Exit   int
}

func (e *Error) Error() string {
	return fmt.Sprintf("%s: %s=%q %s", e.Reason, EnvCPUSet, e.Value, e.Detail)
}

// IsError reports whether err carries a *Error and returns it.
func IsError(err error) (*Error, bool) {
	var e *Error
	ok := errors.As(err, &e)
	return e, ok
}

// ParseCPUList parses a canonical cpu list ("3", "0-3", "0-3,8,10-14"): comma separated
// items N or N-M with N <= M, decimal without sign, spaces or leading zeros, strictly
// ascending and non-overlapping. It returns the CPUs in ascending order.
func ParseCPUList(s string) ([]int, error) {
	if s == "" || len(s) > maxListLen {
		return nil, errors.New("empty or longer than 256 bytes")
	}
	var out []int
	last := -1
	for _, item := range strings.Split(s, ",") {
		lo, hi, isRange := strings.Cut(item, "-")
		a, e := cpuNumber(lo)
		if e != nil {
			return nil, e
		}
		b := a
		if isRange {
			if b, e = cpuNumber(hi); e != nil {
				return nil, e
			}
			if b < a {
				return nil, fmt.Errorf("descending range %q", item)
			}
		}
		if a <= last {
			return nil, fmt.Errorf("item %q not ascending", item)
		}
		for c := a; c <= b; c++ {
			out = append(out, c)
		}
		last = b
	}
	return out, nil
}

func cpuNumber(s string) (int, error) {
	if s == "" || len(s) > 4 || (len(s) > 1 && s[0] == '0') {
		return 0, fmt.Errorf("bad cpu number %q", s)
	}
	for _, r := range s {
		if r < '0' || r > '9' {
			return 0, fmt.Errorf("bad cpu number %q", s)
		}
	}
	n, e := strconv.Atoi(s)
	if e != nil || n > maxCPU {
		return 0, fmt.Errorf("bad cpu number %q", s)
	}
	return n, nil
}

// cgroupEffective is the root cgroup v2 effective cpuset: the CPUs the container
// runtime may hand to a capsule (the client's own affinity, e.g. taskset in gates, is not).
const cgroupEffective = "/sys/fs/cgroup/cpuset.cpus.effective"

var (
	allowedMu sync.Mutex
	allowed   = hostAllowed
)

// hostAllowed reads cpuset.cpus.effective and falls back to sched_getaffinity.
func hostAllowed() ([]int, error) {
	if b, e := os.ReadFile(cgroupEffective); e == nil {
		if s := strings.TrimSpace(string(b)); s != "" {
			return ParseCPUList(s)
		}
	}
	var m unix.CPUSet
	if e := unix.SchedGetaffinity(0, &m); e != nil {
		return nil, e
	}
	var out []int
	for c := 0; c <= maxCPU && len(out) < m.Count(); c++ {
		if m.IsSet(c) {
			out = append(out, c)
		}
	}
	if len(out) == 0 {
		return nil, errors.New("empty affinity mask")
	}
	return out, nil
}

// SetAllowedCPUsForTest replaces the host allowed-CPU source with a fixed cpu list so
// argv goldens do not depend on the machine running the tests. It returns the restore
// function. Test-only: production never calls it.
func SetAllowedCPUsForTest(list string) (restore func()) {
	cpus, e := ParseCPUList(list)
	if e != nil {
		panic("hostres: bad test cpu list: " + e.Error())
	}
	allowedMu.Lock()
	prev := allowed
	allowed = func() ([]int, error) { return cpus, nil }
	allowedMu.Unlock()
	return func() {
		allowedMu.Lock()
		allowed = prev
		allowedMu.Unlock()
	}
}

// Resolve validates an explicit cpuset value. "" means no pinning and is returned as "".
// A non-empty value is returned byte-identical (never rewritten) once it parses and
// every CPU it names is in the host's allowed set.
func Resolve(value string) (string, error) {
	if value == "" {
		return "", nil
	}
	want, e := ParseCPUList(value)
	if e != nil {
		return "", &Error{Reason: CPUSetSyntax, Value: value, Detail: e.Error(), Exit: 2}
	}
	allowedMu.Lock()
	source := allowed
	allowedMu.Unlock()
	have, e := source()
	if e != nil {
		return "", &Error{Reason: CPUSetHostUnknown, Value: value, Detail: "host allowed CPUs unreadable: " + e.Error(), Exit: 3}
	}
	ok := make(map[int]bool, len(have))
	for _, c := range have {
		ok[c] = true
	}
	for _, c := range want {
		if !ok[c] {
			return "", &Error{Reason: CPUSetNotAllowed, Value: value, Detail: fmt.Sprintf("cpu %d is not in the host allowed set (%d CPUs allowed)", c, len(have)), Exit: 2}
		}
	}
	return value, nil
}

// CPUSet resolves SRF_CPUSET: "" (unset or empty) means no pinning.
func CPUSet() (string, error) { return Resolve(os.Getenv(EnvCPUSet)) }

// DockerArgs renders a resolved cpuset as docker run flags: none for "".
func DockerArgs(cpuset string) []string {
	if cpuset == "" {
		return nil
	}
	return []string{"--cpuset-cpus", cpuset}
}

// CPUSetArgs resolves SRF_CPUSET and renders it as docker run flags (nil = no pinning).
func CPUSetArgs() ([]string, error) {
	v, e := CPUSet()
	if e != nil {
		return nil, e
	}
	return DockerArgs(v), nil
}
