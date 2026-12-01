package hostres

import (
	"errors"
	"reflect"
	"strings"
	"testing"
)

func TestParseCPUList(t *testing.T) {
	good := map[string][]int{
		"0": {0}, "10-14": {10, 11, 12, 13, 14}, "0-1,3,8-9": {0, 1, 3, 8, 9}, "7-7": {7}, "8191": {8191},
	}
	for in, want := range good {
		if got, e := ParseCPUList(in); e != nil || !reflect.DeepEqual(got, want) {
			t.Errorf("%q: got %v %v want %v", in, got, e, want)
		}
	}
	for _, in := range []string{"", " 10-14", "10-14 ", "10-14\n", "10 -14", "-1", "+1", "1-", "-", ",", "1,", ",1", "1,,2",
		"14-10", "1-2-3", "3,1", "1-3,2", "1,1", "01", "00", "8192", "99999", "a", "1;2", "١", "0x1", strings.Repeat("1,", 200) + "1"} {
		if _, e := ParseCPUList(in); e == nil {
			t.Errorf("accepted %q", in)
		}
	}
}

func reason(t *testing.T, e error) string {
	t.Helper()
	he, ok := IsError(e)
	if !ok {
		t.Fatalf("untyped error %v", e)
	}
	return he.Reason
}

func TestDefaultIsNoPinning(t *testing.T) {
	t.Setenv(EnvCPUSet, "")
	defer SetAllowedCPUsForTest("0-19")()
	if a, e := CPUSetArgs(); e != nil || a != nil {
		t.Fatalf("default must not pin: %q %v", a, e)
	}
	// No host read is needed when nothing is pinned, even on a host whose set is unreadable.
	allowedMu.Lock()
	prev := allowed
	allowed = func() ([]int, error) { return nil, errors.New("unreadable") }
	allowedMu.Unlock()
	defer func() { allowedMu.Lock(); allowed = prev; allowedMu.Unlock() }()
	if v, e := CPUSet(); e != nil || v != "" {
		t.Fatalf("unset must not consult the host: %q %v", v, e)
	}
}

func TestExplicitOverrideIsByteIdentical(t *testing.T) {
	defer SetAllowedCPUsForTest("0-19")()
	t.Setenv(EnvCPUSet, "10-14")
	a, e := CPUSetArgs()
	if e != nil || !reflect.DeepEqual(a, []string{"--cpuset-cpus", "10-14"}) {
		t.Fatalf("got %q %v", a, e)
	}
	t.Setenv(EnvCPUSet, "0,2-3")
	if v, e := CPUSet(); e != nil || v != "0,2-3" {
		t.Fatalf("value rewritten: %q %v", v, e)
	}
}

func TestRefusalsAreTyped(t *testing.T) {
	defer SetAllowedCPUsForTest("0-3")()
	for in, want := range map[string]string{"10-14": CPUSetNotAllowed, "3-4": CPUSetNotAllowed, "4": CPUSetNotAllowed, "1-x": CPUSetSyntax, " 1": CPUSetSyntax} {
		t.Setenv(EnvCPUSet, in)
		a, e := CPUSetArgs()
		if a != nil || reason(t, e) != want {
			t.Errorf("%q: got %q %v want %s", in, a, e, want)
		}
		if he, _ := IsError(e); he.Exit != 2 || !strings.Contains(e.Error(), EnvCPUSet) {
			t.Errorf("%q: exit %d msg %q", in, he.Exit, e)
		}
	}
	t.Setenv(EnvCPUSet, "0-3")
	if v, e := CPUSet(); e != nil || v != "0-3" {
		t.Fatalf("full allowed set refused: %q %v", v, e)
	}
	allowedMu.Lock()
	allowed = func() ([]int, error) { return nil, errors.New("no cgroup") }
	allowedMu.Unlock()
	if _, e := CPUSet(); reason(t, e) != CPUSetHostUnknown {
		t.Fatal(e)
	} else if he, _ := IsError(e); he.Exit != 3 {
		t.Fatal(he.Exit)
	}
}

func TestHostAllowedReadsThisHost(t *testing.T) {
	cpus, e := hostAllowed()
	if e != nil || len(cpus) == 0 {
		t.Fatalf("host allowed set: %v %v", cpus, e)
	}
	for i := 1; i < len(cpus); i++ {
		if cpus[i] <= cpus[i-1] {
			t.Fatalf("not ascending: %v", cpus)
		}
	}
}

func TestDockerArgs(t *testing.T) {
	if DockerArgs("") != nil || !reflect.DeepEqual(DockerArgs("0-1"), []string{"--cpuset-cpus", "0-1"}) {
		t.Fatal("docker args")
	}
}
