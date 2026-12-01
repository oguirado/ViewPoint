package surface

import (
	"context"
	"reflect"
	"slices"
	"strings"
	"testing"

	"opensuperficies.local/srf/src/internal/hostres"
)

// W-J1: no --cpuset-cpus unless SRF_CPUSET pins it; the large-host profile (SRF_CPUSET=10-14)
// keeps the pre-W-J1 argv byte-identical.

func cpusetWindows() []Window { return []Window{{ID: "w1", X: 0, Y: 0, W: 1280, H: 900}} }

// largeProfileArgv is the identity capsule argv exactly as it was hard-coded before W-J1.
func largeProfileArgv() []string {
	return []string{"docker", "run", "-d", "--name", "srf-id-test", "--user", "10001:10001", "--read-only", "--cap-drop", "ALL", "--network", "srf-idnet", "--cpuset-cpus", "10-14", "--memory", "4g", "--memory-swap", "4g", "--pids-limit", "256", "--shm-size", "2g", "--tmpfs", "/run/vqa/fb:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m", "--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=256m", "--tmpfs", "/run/user/10001:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=16m", "--tmpfs", "/run/newton-tenant:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m", "--tmpfs", "/home/worker:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m", "--mount", "type=bind,src=/profiles/a,dst=/profile", "--mount", "type=bind,src=/views/a,dst=/srfview", "--env", "SRF_EGRESS_PROXY=http://172.30.80.2:3128", "--env", "SRF_WINDOWS=1", "--env", `SRF_TILES=[{"id":"w1","x":0,"y":0,"w":1280,"h":900}]`, Image}
}

func TestRunArgsCPUSetLargeProfileGolden(t *testing.T) {
	defer hostres.SetAllowedCPUsForTest("0-19")()
	t.Setenv(hostres.EnvCPUSet, "10-14")
	got := RunArgs("srf-id-test", "/profiles/a", "http://172.30.80.2:3128", cpusetWindows(), "/views/a")
	if want := largeProfileArgv(); !reflect.DeepEqual(got, want) {
		t.Fatalf("argv\ngot  %q\nwant %q", got, want)
	}
}

func TestRunArgsNoCPUPinningByDefault(t *testing.T) {
	defer hostres.SetAllowedCPUsForTest("0-3")() // a small host: the default must still launch
	t.Setenv(hostres.EnvCPUSet, "")
	got := RunArgs("srf-id-test", "/profiles/a", "http://172.30.80.2:3128", cpusetWindows(), "/views/a")
	want := largeProfileArgv()
	want = slices.Delete(want, 12, 14) // drop "--cpuset-cpus", "10-14"; nothing else moves
	if !reflect.DeepEqual(got, want) || slices.Contains(got, "--cpuset-cpus") {
		t.Fatalf("argv\ngot  %q\nwant %q", got, want)
	}
	t.Setenv(hostres.EnvCPUSet, "10-14")
	if RunArgs("srf-id-test", "/profiles/a", "http://172.30.80.2:3128", cpusetWindows(), "/views/a") != nil {
		t.Fatal("cpuset outside the host allowed set produced an argv")
	}
}

func TestStartCPUSet(t *testing.T) {
	t.Run("default unpinned", func(t *testing.T) {
		defer hostres.SetAllowedCPUsForTest("0-3")()
		t.Setenv(hostres.EnvCPUSet, "")
		tool, _, l, _ := setup(t)
		start(t, tool)
		if len(l.plans) != 1 || slices.Contains(l.plans[0].Argv, "--cpuset-cpus") {
			t.Fatalf("default start pinned CPUs: %q", l.plans)
		}
	})
	t.Run("explicit pinned", func(t *testing.T) {
		defer hostres.SetAllowedCPUsForTest("0-19")()
		t.Setenv(hostres.EnvCPUSet, "10-14")
		tool, _, l, _ := setup(t)
		start(t, tool)
		if len(l.plans) != 1 || !strings.Contains(strings.Join(l.plans[0].Argv, " "), "--network srf-idnet --cpuset-cpus 10-14 --memory 4g") {
			t.Fatalf("SRF_CPUSET=10-14 not honoured: %q", l.plans)
		}
	})
	for value, reason := range map[string]string{"10-14": hostres.CPUSetNotAllowed, "10 -14": hostres.CPUSetSyntax, "14-10": hostres.CPUSetSyntax} {
		t.Run("refused "+value, func(t *testing.T) {
			defer hostres.SetAllowedCPUsForTest("0-3")()
			t.Setenv(hostres.EnvCPUSet, value)
			tool, r, l, _ := setup(t)
			_, e := tool.Start(context.Background(), StartSpec{Identity: "identity-a", Capsule: "srf-id-test", Windows: 1})
			if Code(e) != 2 || !strings.Contains(e.Error(), reason) || !strings.Contains(e.Error(), hostres.EnvCPUSet) {
				t.Fatalf("want typed %s refusal, got %v", reason, e)
			}
			if len(r.calls) != 0 || len(l.plans) != 0 {
				t.Fatalf("refused cpuset reached docker: %q %q", r.calls, l.plans)
			}
			if _, e := tool.Store.Acquire("identity-a", "srf-id-other"); e != nil {
				t.Fatal("refused cpuset left the identity leased", e)
			}
		})
	}
}
