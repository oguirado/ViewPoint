package dockercapsule

import (
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"strings"
	"testing"
)

const fixtureBoot = "c0b44eac-1560-4a4a-9a41-20e7e496abc0"

func TestProveKernelCapsBindsPIDBootScopeAndLimits(t *testing.T) {
	for _, tc := range []struct {
		name   string
		parent string
		prefix string
	}{
		{"default", "", "system.slice/"},
		{"explicit_default", "system.slice", "system.slice/"},
		{"nested", "custom-work.slice", "custom.slice/custom-work.slice/"},
		{"root", "-.slice", ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := fixtureRequest()
			req.CgroupParent = tc.parent
			scope := tc.prefix + "docker-" + req.ContainerID + ".scope"
			fixture := newKernelFixture(t, req, scope)
			got, err := proveKernelCaps(req, fixture.proc, fixture.groups)
			if err != nil {
				t.Fatal(err)
			}
			want := KernelCapProof{
				Schema: "metaviewer.docker_capsule_contract/v0.4", Kind: "cap_proof", Mode: "kernel",
				CID: req.ContainerID, ResourceCaps: req.ResourceCaps,
				PID: 1234, StartTicks: 5678, BootID: fixtureBoot, Scope: "/" + scope,
			}
			if *got != want {
				t.Fatalf("got %+v; want %+v", *got, want)
			}
		})
	}
}

func TestProveKernelCapsRefusesInvalidLimits(t *testing.T) {
	for _, tc := range []struct {
		name, file, value string
	}{
		{"memory_max_literal", "memory.max", "max\n"},
		{"memory_above_8GiB", "memory.max", "8589934593\n"},
		{"memory_differs_from_request", "memory.max", "8589934591\n"},
		{"memory_zero", "memory.max", "0\n"},
		{"memory_malformed", "memory.max", "8589934592\n8589934592\n"},
		{"swap_nonzero", "memory.swap.max", "1\n"},
		{"swap_max_literal", "memory.swap.max", "max\n"},
		{"pids_max_literal", "pids.max", "max\n"},
		{"pids_differs_from_request", "pids.max", "63\n"},
		{"pids_zero", "pids.max", "0\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := fixtureRequest()
			fixture := defaultKernelFixture(t, req)
			writeKernelFile(t, fixture.groupPath, path.Join(fixture.scope, tc.file), tc.value)
			assertProofRefused(t, req, fixture.proc, fixture.groups, tc.file)
		})
	}
}

func TestProveKernelCapsRefusesMissingFiles(t *testing.T) {
	req := fixtureRequest()
	fixture := defaultKernelFixture(t, req)
	if err := os.Remove(filepath.Join(fixture.groupPath, fixture.scope, "memory.max")); err != nil {
		t.Fatal(err)
	}
	assertProofRefused(t, req, fixture.proc, fixture.groups, "memory.max")
}

func TestProveKernelCapsRefusesUnprovenInputs(t *testing.T) {
	for _, tc := range []struct {
		name   string
		change func(*KernelCapRequest)
	}{
		{"zero_pid", func(req *KernelCapRequest) { req.PID = 0 }},
		{"missing_memory", func(req *KernelCapRequest) { req.ResourceCaps.MemoryMaxBytes = 0 }},
		{"memory_over_limit", func(req *KernelCapRequest) { req.ResourceCaps.MemoryMaxBytes++ }},
		{"swap_not_zero", func(req *KernelCapRequest) { req.ResourceCaps.MemorySwapMaxBytes = 1 }},
		{"pids_not_set", func(req *KernelCapRequest) { req.ResourceCaps.PidsMax = 0 }},
		{"short_id", func(req *KernelCapRequest) { req.ContainerID = req.ContainerID[:12] }},
		{"non_systemd", func(req *KernelCapRequest) { req.CgroupDriver = "cgroupfs" }},
		{"unknown_driver", func(req *KernelCapRequest) { req.CgroupDriver = "" }},
		{"invalid_parent", func(req *KernelCapRequest) { req.CgroupParent = "../system.slice" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := fixtureRequest()
			fixture := defaultKernelFixture(t, req)
			tc.change(&req)
			assertProofRefused(t, req, fixture.proc, fixture.groups, "")
		})
	}
}

func TestProveKernelCapsRequiresRunningContainerPID(t *testing.T) {
	for _, tc := range []struct {
		name    string
		running bool
		pid     uint64
	}{
		{"not_running_with_live_pid", false, 1234},
		{"pid_one", true, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := fixtureRequest()
			req.Running, req.PID = tc.running, tc.pid
			fixture := defaultKernelFixture(t, req)
			assertProofRefused(t, req, fixture.proc, fixture.groups, "running container with host PID greater than 1")
		})
	}
}

func TestProveKernelCapsRefusesWrongScope(t *testing.T) {
	req := fixtureRequest()
	fixture := defaultKernelFixture(t, req)
	wrong := "0::/system.slice/docker-" + strings.Repeat("b", 64) + ".scope\n"
	writeKernelFile(t, fixture.procPath, "1234/cgroup", wrong)
	// A PID in the expected cgroup.procs file is insufficient if procfs
	// reports a different scope.
	assertProofRefused(t, req, fixture.proc, fixture.groups, "outside its expected cgroup v2 scope")
}

func TestProveKernelCapsRefusesWrongParent(t *testing.T) {
	req := fixtureRequest()
	fixture := defaultKernelFixture(t, req)
	scope := "custom.slice/docker-" + req.ContainerID + ".scope"
	if err := os.MkdirAll(filepath.Join(fixture.groupPath, scope), 0700); err != nil {
		t.Fatal(err)
	}
	req.CgroupParent = "custom.slice"
	assertProofRefused(t, req, fixture.proc, fixture.groups, "outside its expected cgroup v2 scope")
}

func TestProveKernelCapsRefusesUnverifiedScope(t *testing.T) {
	req := fixtureRequest()
	fixture := defaultKernelFixture(t, req)
	scopePath := filepath.Join(fixture.groupPath, fixture.scope)
	alias := scopePath + "-alias"
	if err := os.Rename(scopePath, alias); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(filepath.Base(alias), scopePath); err != nil {
		t.Fatal(err)
	}
	assertProofRefused(t, req, fixture.proc, fixture.groups, "physical directory")
}

func TestProveKernelCapsRefusesChangesDuringLimitReads(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		change     func(*testing.T, kernelFixture)
	}{
		{"pid_leaves_membership", "cgroup.procs", func(t *testing.T, f kernelFixture) {
			writeKernelFile(t, f.groupPath, path.Join(f.scope, "cgroup.procs"), "12345\n")
		}},
		{"pid_moves_to_another_scope", "outside its expected", func(t *testing.T, f kernelFixture) {
			writeKernelFile(t, f.procPath, "1234/cgroup", "0::/system.slice\n")
		}},
		{"pid_reused", "PID identity changed", func(t *testing.T, f kernelFixture) {
			writeKernelFile(t, f.procPath, "1234/stat", fixtureStat(1234, "S", 5679))
		}},
		{"pid_exits", "unavailable PID identity", func(t *testing.T, f kernelFixture) {
			writeKernelFile(t, f.procPath, "1234/stat", fixtureStat(1234, "Z", 5678))
		}},
		{"boot_id_changes", "boot or PID identity changed", func(t *testing.T, f kernelFixture) {
			writeKernelFile(t, f.procPath, "sys/kernel/random/boot_id", "2a93ad61-0510-4d50-a6cc-951fdc102f72\n")
		}},
		{"scope_replaced", "scope changed", func(t *testing.T, f kernelFixture) {
			dir := filepath.Join(f.groupPath, f.scope)
			if err := os.Rename(dir, dir+"-old"); err != nil {
				t.Fatal(err)
			}
			for _, file := range []string{"memory.max", "memory.swap.max", "pids.max", "cgroup.procs"} {
				raw, err := os.ReadFile(filepath.Join(dir+"-old", file))
				if err != nil {
					t.Fatal(err)
				}
				writeKernelFile(t, f.groupPath, path.Join(f.scope, file), string(raw))
			}
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := fixtureRequest()
			fixture := defaultKernelFixture(t, req)
			changed := false
			groups := observeKernelReads{
				kernelFiles: fixture.groups,
				afterRead: func(name string) {
					if name == path.Join(fixture.scope, "memory.max") {
						tc.change(t, fixture)
						changed = true
					}
				},
			}
			assertProofRefused(t, req, fixture.proc, groups, tc.want)
			if !changed {
				t.Fatal("fixture never reached a cap read")
			}
		})
	}
}

func TestProveKernelCapsRefusesInvalidPIDIdentity(t *testing.T) {
	req := fixtureRequest()
	fixture := defaultKernelFixture(t, req)
	writeKernelFile(t, fixture.procPath, "1234/stat", fixtureStat(req.PID, "S", 0))
	assertProofRefused(t, req, fixture.proc, fixture.groups, "start_ticks")
	writeKernelFile(t, fixture.procPath, "sys/kernel/random/boot_id", "not-a-boot-id\n")
	assertProofRefused(t, req, fixture.proc, fixture.groups, "boot_id")
}

func assertProofRefused(t *testing.T, req KernelCapRequest, proc, groups kernelFiles, detail string) {
	t.Helper()
	proof, err := proveKernelCaps(req, proc, groups)
	if proof != nil || !errors.Is(err, ErrMismatchedContainer) || !strings.Contains(err.Error(), detail) {
		t.Fatalf("got proof=%+v error=%v; want mismatch containing %q", proof, err, detail)
	}
}

type observeKernelReads struct {
	kernelFiles
	afterRead func(string)
}

func (f observeKernelReads) ReadFile(name string) ([]byte, error) {
	raw, err := f.kernelFiles.ReadFile(name)
	if err == nil {
		f.afterRead(name)
	}
	return raw, err
}

type kernelFixture struct {
	proc, groups               *os.Root
	procPath, groupPath, scope string
}

func fixtureRequest() KernelCapRequest {
	return KernelCapRequest{
		ContainerID: strings.Repeat("a", 64),
		PID:         1234, Running: true, CgroupDriver: "systemd",
		ResourceCaps: ResourceCaps{MemoryMaxBytes: 8589934592, PidsMax: 64},
	}
}

func defaultKernelFixture(t *testing.T, req KernelCapRequest) kernelFixture {
	t.Helper()
	return newKernelFixture(t, req, "system.slice/docker-"+req.ContainerID+".scope")
}

func newKernelFixture(t *testing.T, req KernelCapRequest, scope string) kernelFixture {
	t.Helper()
	fixture := kernelFixture{procPath: t.TempDir(), groupPath: t.TempDir(), scope: scope}
	writeKernelFile(t, fixture.procPath, "sys/kernel/random/boot_id", fixtureBoot+"\n")
	pid := fmt.Sprint(req.PID)
	writeKernelFile(t, fixture.procPath, path.Join(pid, "stat"), fixtureStat(req.PID, "S", 5678))
	writeKernelFile(t, fixture.procPath, path.Join(pid, "cgroup"), "0::/"+scope+"\n")
	for name, value := range map[string]string{
		"memory.max":      fmt.Sprintln(req.ResourceCaps.MemoryMaxBytes),
		"memory.swap.max": "0\n",
		"pids.max":        fmt.Sprintln(req.ResourceCaps.PidsMax),
		"cgroup.procs":    "12\n" + pid + "\n12345\n",
	} {
		writeKernelFile(t, fixture.groupPath, path.Join(scope, name), value)
	}
	for _, root := range []struct {
		path string
		out  **os.Root
	}{{fixture.procPath, &fixture.proc}, {fixture.groupPath, &fixture.groups}} {
		open, err := os.OpenRoot(root.path)
		if err != nil {
			t.Fatal(err)
		}
		*root.out = open
		t.Cleanup(func() { _ = open.Close() })
	}
	return fixture
}

func fixtureStat(pid uint64, state string, ticks uint64) string {
	return fmt.Sprintf("%d (name with a ) inside) %s%s %d 0\n", pid, state, strings.Repeat(" 0", 18), ticks)
}

func writeKernelFile(t *testing.T, root, name, value string) {
	t.Helper()
	target := filepath.Join(root, name)
	if err := os.MkdirAll(filepath.Dir(target), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(target, []byte(value), 0600); err != nil {
		t.Fatal(err)
	}
}
