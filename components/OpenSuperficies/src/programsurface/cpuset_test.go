package programsurface

import (
	"reflect"
	"slices"
	"testing"

	"opensuperficies.local/srf/src/internal/hostres"
)

// largeHostProfile pins SRF_CPUSET=10-14 on a fixed 20-CPU host set, so the pre-W-J1
// argv goldens stay byte-identical on any machine running the tests.
func largeHostProfile(t *testing.T) {
	t.Helper()
	t.Setenv(hostres.EnvCPUSet, "10-14")
	t.Cleanup(hostres.SetAllowedCPUsForTest("0-19"))
}

// W-J1: without SRF_CPUSET neither runtime pins CPUs, on any host size, and nothing else moves.
func TestRunArgsNoCPUPinningByDefault(t *testing.T) {
	t.Setenv("SRF_KVM_GID", "109")
	mv, err := Lookup("metaviewer-nested")
	if err != nil {
		t.Fatal(err)
	}
	for _, p := range []Program{mv, vmProgram()} {
		name := "srf-pg-test"
		if p.Runtime == RuntimeVM {
			name = "srf-vm-test"
		}
		tiles := []Tile{{"w1", 0, 0, 1280, 720}}
		largeHostProfile(t)
		pinned := RunArgs(name, "/p", "/v", p, tiles, "ignored")
		i := slices.Index(pinned, "--cpuset-cpus")
		if i < 0 || pinned[i+1] != "10-14" || pinned[i+2] != "--memory" {
			t.Fatalf("%s: large profile lost its pin: %q", p.ID, pinned)
		}
		for _, host := range []string{"0", "0-3", "0-19"} {
			restore := hostres.SetAllowedCPUsForTest(host)
			t.Setenv(hostres.EnvCPUSet, "")
			got := RunArgs(name, "/p", "/v", p, tiles, "ignored")
			restore()
			if want := slices.Delete(slices.Clone(pinned), i, i+2); !reflect.DeepEqual(got, want) || slices.Contains(got, "--cpuset-cpus") {
				t.Fatalf("%s host %s default\ngot  %q\nwant %q", p.ID, host, got, want)
			}
		}
	}
}

// An SRF_CPUSET the host cannot honour, or that is not a canonical cpu list, yields no argv.
func TestRunArgsRefusesInvalidCPUSet(t *testing.T) {
	t.Setenv("SRF_KVM_GID", "109")
	mv, err := Lookup("metaviewer-nested")
	if err != nil {
		t.Fatal(err)
	}
	defer hostres.SetAllowedCPUsForTest("0-3")()
	for _, p := range []Program{mv, vmProgram()} {
		name := "srf-pg-test"
		if p.Runtime == RuntimeVM {
			name = "srf-vm-test"
		}
		for _, v := range []string{"10-14", "3-4", "1-2-3", "0,0", " 1", "x"} {
			t.Setenv(hostres.EnvCPUSet, v)
			if got := RunArgs(name, "/p", "/v", p, []Tile{{"w1", 0, 0, 1280, 720}}, "ignored"); got != nil {
				t.Errorf("%s accepted SRF_CPUSET=%q: %q", p.ID, v, got)
			}
		}
		t.Setenv(hostres.EnvCPUSet, "0-3")
		if RunArgs(name, "/p", "/v", p, []Tile{{"w1", 0, 0, 1280, 720}}, "ignored") == nil {
			t.Errorf("%s refused a valid SRF_CPUSET", p.ID)
		}
	}
}
