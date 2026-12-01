package holdingscap

import (
	"context"
	"reflect"
	"slices"
	"strings"
	"testing"

	"opensuperficies.local/srf/src/internal/hostres"
)

// W-J1: "" means no pinning; any other value keeps the pre-W-J1 argv byte-identical.
func TestRunArgsNoCPUPinWhenEmpty(t *testing.T) {
	pinned := RunArgs(cont, "/stage/app", "10-14")
	// The argv exactly as it was hard-coded before W-J1.
	golden := []string{"docker", "run", "-d", "--name", cont, "--label", "srf.holdingscap=1",
		"--user", "10001:0", "--memory", "4g", "--memory-swap", "4g", "--cpuset-cpus", "10-14",
		"--network", "none", "--shm-size", "2g",
		"--tmpfs", "/run/vqa/fb:rw,nosuid,nodev,noexec,mode=0700,uid=10001,size=5656576",
		"--tmpfs", "/workspace:rw,exec,nosuid,nodev,mode=0770,uid=10001,size=1g",
		"-v", "/stage/app:/opt/holdings:ro", Image}
	if !reflect.DeepEqual(pinned, golden) {
		t.Fatalf("large profile argv moved\ngot  %q\nwant %q", pinned, golden)
	}
	i := slices.Index(pinned, "--cpuset-cpus")
	got := RunArgs(cont, "/stage/app", "")
	if want := slices.Delete(slices.Clone(pinned), i, i+2); !reflect.DeepEqual(got, want) {
		t.Fatalf("got  %q\nwant %q", got, want)
	}
}

// dockerRun starts one slot against a fake that never reports ready and returns the docker run argv.
func dockerRun(t *testing.T, spec StartSpec) ([]string, error) {
	t.Helper()
	var run []string
	f := &fake{reply: func(a []string) ([]byte, error) {
		if len(a) > 2 && a[0] == "docker" && a[1] == "run" {
			run = a
		}
		if len(a) > 2 && a[0] == "sh" && strings.Contains(a[2], "docker logs") {
			return []byte("xpra layer up\n"), nil
		}
		return nil, nil
	}}
	spec.Slots, spec.AppDir, spec.Scenario, spec.Seed = 1, appDir(t, 0o755), "s", 1
	_, e := tool(f, t).Start(context.Background(), spec)
	if run == nil && len(f.calls) != 0 {
		t.Fatalf("docker reached without a run: %q", f.calls)
	}
	return run, e
}

func TestStartCPUSet(t *testing.T) {
	t.Run("default unpinned", func(t *testing.T) {
		defer hostres.SetAllowedCPUsForTest("0-3")()
		t.Setenv(hostres.EnvCPUSet, "")
		run, _ := dockerRun(t, StartSpec{})
		if run == nil || slices.Contains(run, "--cpuset-cpus") {
			t.Fatalf("default start pinned CPUs: %q", run)
		}
	})
	t.Run("env pinned", func(t *testing.T) {
		defer hostres.SetAllowedCPUsForTest("0-19")()
		t.Setenv(hostres.EnvCPUSet, "10-14")
		run, _ := dockerRun(t, StartSpec{})
		if i := slices.Index(run, "--cpuset-cpus"); i != 13 || run[i+1] != "10-14" {
			t.Fatalf("SRF_CPUSET=10-14 not honoured: %q", run)
		}
	})
	t.Run("explicit wins over env", func(t *testing.T) {
		defer hostres.SetAllowedCPUsForTest("0-19")()
		t.Setenv(hostres.EnvCPUSet, "10-14")
		run, _ := dockerRun(t, StartSpec{CPUs: "0-1"})
		if i := slices.Index(run, "--cpuset-cpus"); i < 0 || run[i+1] != "0-1" {
			t.Fatalf("explicit CPUs ignored: %q", run)
		}
	})
	for name, c := range map[string]struct{ env, cpus, reason string }{
		"env outside host":      {"10-14", "", hostres.CPUSetNotAllowed},
		"explicit outside host": {"", "10-14", hostres.CPUSetNotAllowed},
		"env syntax":            {"10-14,", "", hostres.CPUSetSyntax},
		"explicit syntax":       {"", "1;2", hostres.CPUSetSyntax},
	} {
		t.Run(name, func(t *testing.T) {
			defer hostres.SetAllowedCPUsForTest("0-3")()
			t.Setenv(hostres.EnvCPUSet, c.env)
			f := &fake{reply: func([]string) ([]byte, error) { return nil, nil }}
			_, e := tool(f, t).Start(context.Background(), StartSpec{Slots: 1, AppDir: appDir(t, 0o755), Scenario: "s", Seed: 1, CPUs: c.cpus})
			if Code(e) != 2 || !strings.Contains(e.Error(), c.reason) {
				t.Fatalf("want typed %s refusal (exit 2), got %v", c.reason, e)
			}
			if len(f.calls) != 0 {
				t.Fatalf("refused cpuset reached docker: %q", f.calls)
			}
		})
	}
}
