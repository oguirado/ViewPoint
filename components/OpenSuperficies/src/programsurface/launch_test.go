package programsurface

import (
	"encoding/json"
	"opensuperficies.local/srf/src/vmsurface/resolvedplan"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"syscall"
	"testing"
)

func TestRunArgsGolden(t *testing.T) {
	p := Program{ID: "notepad", Image: "opensuperficies-program-gtk-arm64:0.1.0", Network: NetNone, MinWidth: 400, MinHeight: 300, MaxWindows: 4, ExchangeDir: ExchangeDir, A11y: true, Enabled: true}
	tiles := []Tile{{"w1", 0, 0, 640, 900}, {"w2", 640, 0, 640, 900}}
	for _, network := range []Network{NetNone, NetProxy} {
		t.Run(string(network), func(t *testing.T) {
			p.Network = network
			want := []string{"docker", "run", "-d", "--name", "srf-pg-test", "--user", "10001:10001", "--read-only", "--cap-drop", "ALL", "--network", string(network)}
			if network == NetProxy {
				want[len(want)-1] = "srf-idnet"
			}
			want = append(want, "--cpuset-cpus", "10-14", "--memory", "4g", "--memory-swap", "4g", "--pids-limit", "256", "--shm-size", "2g",
				"--tmpfs", "/run/vqa/fb:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
				"--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=256m",
				"--tmpfs", "/run/user/10001:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=16m",
				"--tmpfs", "/run/newton-tenant:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
				"--tmpfs", "/home/worker:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
				"--mount", "type=bind,src=/profiles/test,dst=/profile", "--mount", "type=bind,src=/views/test,dst=/srfview")
			proxy := ""
			if network == NetProxy {
				proxy = "http://proxy:3128"
				want = append(want, "--env", "SRF_EGRESS_PROXY="+proxy)
			}
			want = append(want, "--env", "SRF_PROGRAM=notepad", "--env", "SRF_WINDOWS=2", "--env", `SRF_TILES=[{"id":"w1","x":0,"y":0,"w":640,"h":900},{"id":"w2","x":640,"y":0,"w":640,"h":900}]`, "--env", "NO_AT_BRIDGE=0", p.Image)
			if got := RunArgs("srf-pg-test", "/profiles/test", "/views/test", p, tiles, proxy); !reflect.DeepEqual(got, want) {
				t.Fatalf("argv\ngot  %q\nwant %q", got, want)
			}
		})
	}
	p.Network = NetProxy
	if RunArgs("srf-pg-test", "/p", "/v", p, tiles, "") != nil {
		t.Fatal("missing proxy accepted")
	}
	p.Network = NetNone
	p.A11y = false
	for _, arg := range RunArgs("srf-pg-test", "/p", "/v", p, tiles, "ignored") {
		if strings.Contains(arg, "SRF_EGRESS_PROXY") || arg == "NO_AT_BRIDGE=0" {
			t.Fatal("unexpected env", arg)
		}
	}
}

func TestMetaviewerRunArgsGolden(t *testing.T) {
	p, err := Lookup("metaviewer-nested")
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"docker", "run", "-d", "--name", "srf-pg-metaviewer", "--user", "10001:10001", "--read-only", "--cap-drop", "ALL", "--network", "none",
		"--cpuset-cpus", "10-14", "--memory", "4g", "--memory-swap", "4g", "--pids-limit", "256", "--shm-size", "2g",
		"--tmpfs", "/run/vqa/fb:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
		"--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=256m",
		"--tmpfs", "/run/user/10001:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=16m",
		"--tmpfs", "/run/newton-tenant:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
		"--tmpfs", "/home/worker:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001,size=64m",
		"--mount", "type=bind,src=/profiles/test,dst=/profile", "--mount", "type=bind,src=/views/test,dst=/srfview",
		"--env", "SRF_PROGRAM=metaviewer-nested", "--env", "SRF_WINDOWS=1", "--env", `SRF_TILES=[{"id":"w1","x":0,"y":0,"w":1280,"h":720}]`, "--env", "NO_AT_BRIDGE=0", "opensuperficies-program-electron-arm64:0.1.0"}
	got := RunArgs("srf-pg-metaviewer", "/profiles/test", "/views/test", p, []Tile{{"w1", 0, 0, 1280, 720}}, "ignored")
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("argv\ngot  %q\nwant %q", got, want)
	}
}

func TestParseReady(t *testing.T) {
	tiles := []Tile{{"w1", 0, 0, 640, 900}, {"w2", 640, 0, 640, 900}}
	valid := `PROGRAM_READY {"windows":[{"id":"w1","x":0,"y":0,"w":640,"h":900,"xid":"0x1"},{"id":"w2","x":640,"y":0,"w":640,"h":900,"xid":"0xabcdef12"}]}`
	got, err := ParseReady(valid, tiles)
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 2 || got[1].XID != "0xabcdef12" {
		t.Fatalf("windows: %+v", got)
	}
	cases := map[string]string{
		"prefix": strings.Replace(valid, "PROGRAM_READY", "IDENTITY_READY", 1), "separator": strings.Replace(valid, "READY ", "READY", 1),
		"trailing": valid + ` {}`, "extra top": strings.Replace(valid, `{"windows":`, `{"other":0,"windows":`, 1),
		"extra window":  strings.Replace(valid, `"id":"w1"`, `"extra":0,"id":"w1"`, 1),
		"missing field": strings.Replace(valid, `"x":0,`, "", 1), "null field": strings.Replace(valid, `"x":0`, `"x":null`, 1),
		"duplicate key":         strings.Replace(valid, `"x":0`, `"x":0,"x":0`, 1),
		"duplicate top":         strings.Replace(valid, `{"windows":`, `{"windows":[],"windows":`, 1),
		"xid numeric duplicate": strings.Replace(valid, "0xabcdef12", "0x01", 1),
		"xid duplicate":         strings.Replace(valid, "0xabcdef12", "0x1", 1), "xid uppercase": strings.Replace(valid, "0x1", "0xA", 1),
		"xid long": strings.Replace(valid, "0x1", "0x123456789", 1), "xid prefix": strings.Replace(valid, "0x1", "1", 1),
		"geometry": strings.Replace(valid, `"w":640`, `"w":641`, 1), "id order": strings.Replace(valid, `"id":"w1"`, `"id":"w2"`, 1),
		"count": `PROGRAM_READY {"windows":[]}`, "null": `PROGRAM_READY {"windows":null}`, "malformed": `PROGRAM_READY {`,
		"oversize": valid + strings.Repeat(" ", 65537),
	}
	for name, line := range cases {
		t.Run(name, func(t *testing.T) { _, err := ParseReady(line, tiles); requireCode(t, err, 6) })
	}
}

func sampleFilePin(path, sha string) resolvedplan.FilePin {
	return resolvedplan.FilePin{Path: path, SHA256: sha, Device: "1", Inode: "99", SizeBytes: 4096}
}

func writeTestVMPlan(t *testing.T, gid string, procsContent string, mutate func(*resolvedplan.Plan)) (string, resolvedplan.Plan) {
	t.Helper()
	base := t.TempDir()
	scopeDir := filepath.Join(base, "attempt.scope")
	if err := os.MkdirAll(scopeDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(scopeDir, "cgroup.procs"), []byte(procsContent), 0600); err != nil {
		t.Fatal(err)
	}
	var st syscall.Stat_t
	if err := syscall.Stat(scopeDir, &st); err != nil {
		t.Fatal(err)
	}
	h := strings.Repeat("a", 64)
	ldrPath := filepath.Join(base, "qemu/lib/ld-linux-aarch64.so.1")
	binPath := filepath.Join(base, "qemu/bin/qemu-system-aarch64")
	entryPath := filepath.Join(base, "bin/srf-vm-entry")
	plan := resolvedplan.Plan{
		Schema:         resolvedplan.Schema,
		ProgramID:      "notepad-vm",
		Arch:           "aarch64",
		SourceImageID:  "sha256:" + h,
		BootID:         "11111111-2222-3333-4444-555555555555",
		AttemptID:      "att-test-1",
		Incarnation:    "1",
		KVMGID:         gid,
		GuestCPUs:      4,
		GuestMemMiB:    6144,
		ProfileDiskMiB: 1024,
		Scope: resolvedplan.Scope{
			Path:         scopeDir,
			Device:       strconv.FormatUint(uint64(st.Dev), 10),
			Inode:        strconv.FormatUint(st.Ino, 10),
			InvocationID: "inv-test-1",
		},
		GuestDir:     filepath.Join(base, "guest"),
		GuestDigests: resolvedplan.GuestDigests{Image: h, RootRaw: h, Manifest: h},
		GuestFiles: resolvedplan.GuestFilePins{
			Image:    sampleFilePin(filepath.Join(base, "guest/Image"), h),
			RootRaw:  sampleFilePin(filepath.Join(base, "guest/root.raw"), h),
			Manifest: sampleFilePin(filepath.Join(base, "guest/MANIFEST.sha256"), h),
		},
		QEMU: resolvedplan.QEMURuntime{
			LoaderPath:      ldrPath,
			LoaderSHA256:    h,
			LoaderDevice:    "1",
			LoaderInode:     "10",
			LoaderSizeBytes: 4096,
			LibraryPath:     filepath.Join(base, "qemu/lib"),
			BinaryPath:      binPath,
			BinarySHA256:    h,
			BinaryDevice:    "1",
			BinaryInode:     "11",
			BinarySizeBytes: 8192,
			DataDir:         filepath.Join(base, "qemu/share/qemu"),
		},
		EntryBinary: sampleFilePin(entryPath, h),
		WritableDisk: resolvedplan.WritableDisk{
			Path:         filepath.Join(base, "private.qcow2"),
			Format:       "qcow2",
			SizeBytes:    1024 * 1024 * 1024,
			Device:       "1",
			Inode:        "99",
			HeaderSHA256: h,
		},
		RuntimeDir:  filepath.Join(base, "vmrt"),
		ViewSocket:  filepath.Join(base, "xpra.sock"),
		ReadyLog:    filepath.Join(base, "vmrt/ready.log"),
		HoldersPath: filepath.Join(base, "vmrt/vm-holders.json"),
		ExitPath:    filepath.Join(base, "vmrt/vm-exit.json"),
		SpawnGate: resolvedplan.SpawnGate{
			LockPath:            filepath.Join(base, "spawn-gate.lock"),
			OutcomePath:         filepath.Join(base, "spawn-gate-outcome.json"),
			StopFences:          []string{filepath.Join(base, "stop.fence")},
			GrantExpiresMonoNS:  "999999999999999999",
			IntentExpiresMonoNS: "999999999999999999",
			IntentJournalPath:   filepath.Join(base, "launch-intent.json"),
			IntentTransactionID: "tx-intent-1",
			IntentReceiptSHA256: h,
			LaunchToken:         "ltok-1",
			GateHMACKey:         h,
		},
		InputGate: resolvedplan.InputGate{
			LockPath:     filepath.Join(base, "input-gate.lock"),
			EvidencePath: filepath.Join(base, "guest-input-gate.json"),
		},
		ExpectedEntryArgv: []string{},
		ExpectedQEMUArgv:  []string{},
		AllowedScopePIDs:  []int{os.Getpid()},
	}
	if mutate != nil {
		mutate(&plan)
	}
	planPath := filepath.Join(base, "direct-vm-plan.json")
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(planPath, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return planPath, plan
}

func TestVMRunArgsGolden(t *testing.T) {
	t.Setenv("SRF_KVM_GID", "109")
	planPath, plan := writeTestVMPlan(t, "109", strconv.Itoa(os.Getpid())+"\n", nil)
	t.Setenv("SRF_VM_RESOLVED_PLAN", planPath)
	p := vmProgram()
	want := []string{
		plan.EntryBinary.Path,
		"--native-vm-capsule", "srf-vm-test",
		"--resolved-plan", planPath,
		"--scope", plan.Scope.Path,
		"--writable-disk", plan.WritableDisk.Path,
		"--profile-dir", "/p",
		"--view-dir", "/v",
		"--kvm-gid", "109",
		"--env", "SRF_PROGRAM=notepad-vm",
		"--env", "SRF_WINDOWS=1",
		"--env", `SRF_TILES=[{"id":"w1","x":0,"y":0,"w":1280,"h":900}]`,
		"--env", "SRF_GUEST_CPUS=4",
		"--env", "SRF_GUEST_MEM_MIB=6144",
		"--env", "SRF_PROFILE_DISK_MIB=1024",
		"--env", "NO_AT_BRIDGE=0",
	}
	got := RunArgs("srf-vm-test", "/p", "/v", p, []Tile{{"w1", 0, 0, 1280, 900}}, "ignored")
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %q; want %q", got, want)
	}
	for _, arg := range got {
		if arg == "docker" {
			t.Fatalf("unexpected docker birth arg in %q", got)
		}
	}
	for _, id := range []string{"", "srf-pg-test", "srf-vm-", "srf-vm-A", "srf-vm--a", "srf-vm-a\n", "srf-vm-" + strings.Repeat("a", 41)} {
		if RunArgs(id, "/p", "/v", p, nil, "") != nil {
			t.Errorf("accepted name %q", id)
		}
	}
	for _, id := range []string{"srf-vm-a", "srf-vm-0", "srf-vm-" + strings.Repeat("a", 40)} {
		if RunArgs(id, "/p", "/v", p, nil, "") == nil {
			t.Errorf("refused name %q", id)
		}
	}
	for _, gid := range []string{"", "-1", "+1", " 109", "109\n", "109,110", "kvm", "١٠٩"} {
		t.Setenv("SRF_KVM_GID", gid)
		if RunArgs("srf-vm-test", "/p", "/v", p, nil, "") != nil {
			t.Errorf("accepted gid %q", gid)
		}
	}
}

func TestVMRunArgsRejectsUnaccountedHelperAndMissingPlan(t *testing.T) {
	p := vmProgram()
	t.Setenv("SRF_KVM_GID", "109")
	t.Setenv("SRF_VM_RESOLVED_PLAN", "")
	if got := RunArgs("srf-vm-test", "/p", "/v", p, nil, ""); got != nil {
		t.Fatalf("accepted missing resolved plan: %q", got)
	}
	// Inject an unaccounted helper PID into cgroup.procs; RunArgs must reject.
	unaccountedPID := os.Getpid() + 100000
	if unaccountedPID == os.Getppid() {
		unaccountedPID++
	}
	procs := strconv.Itoa(os.Getpid()) + "\n" + strconv.Itoa(unaccountedPID) + "\n"
	planPath, _ := writeTestVMPlan(t, "109", procs, nil)
	t.Setenv("SRF_VM_RESOLVED_PLAN", planPath)
	if got := RunArgs("srf-vm-test", "/p", "/v", p, nil, ""); got != nil {
		t.Fatalf("accepted unaccounted helper PID %d: %q", unaccountedPID, got)
	}
	// Scope inode tamper must also reject.
	badInodePath, _ := writeTestVMPlan(t, "109", strconv.Itoa(os.Getpid())+"\n", func(pl *resolvedplan.Plan) {
		pl.Scope.Inode = "99999999999"
	})
	t.Setenv("SRF_VM_RESOLVED_PLAN", badInodePath)
	if got := RunArgs("srf-vm-test", "/p", "/v", p, nil, ""); got != nil {
		t.Fatalf("accepted mismatched scope inode: %q", got)
	}
	// Sealed ExpectedEntryArgv mismatch must also fail closed.
	sealedMismatchPath, _ := writeTestVMPlan(t, "109", strconv.Itoa(os.Getpid())+"\n", func(pl *resolvedplan.Plan) {
		pl.CapsuleName = "srf-vm-test"
		pl.ExpectedEntryArgv = []string{pl.EntryBinary.Path, "--native-vm-capsule", "srf-vm-other"}
		pl.ExpectedQEMUArgv = []string{pl.QEMU.LoaderPath, "--inhibit-cache", "--library-path", pl.QEMU.LibraryPath, "--argv0", "qemu-system-aarch64", pl.QEMU.BinaryPath}
	})
	t.Setenv("SRF_VM_RESOLVED_PLAN", sealedMismatchPath)
	if got := RunArgs("srf-vm-test", "/p", "/v", p, nil, ""); got != nil {
		t.Fatalf("accepted mismatched ExpectedEntryArgv: %q", got)
	}
}

func TestKVMOnlyForVM(t *testing.T) {
	t.Setenv("SRF_KVM_GID", "109")
	p, _ := Lookup("notepad")
	for _, runtime := range []Runtime{"", RuntimeContainer} {
		p.Runtime = runtime
		args := RunArgs("srf-pg-test", "/p", "/v", p, nil, "")
		if args == nil {
			t.Fatal("container refused")
		}
		for _, arg := range args {
			if strings.Contains(arg, "kvm") || arg == "--device" || arg == "--group-add" {
				t.Fatalf("container KVM: %q", args)
			}
		}
	}
}

func TestVMRunArgsKVMGIDBounds(t *testing.T) {
	p := vmProgram()
	for _, gid := range []string{"0", "00", "01", "0109", "4294967295", "4294967296", "18446744073709551616", "+109", "-109"} {
		t.Run("reject_"+gid, func(t *testing.T) {
			t.Setenv("SRF_KVM_GID", gid)
			if got := RunArgs("srf-vm-test", "/p", "/v", p, nil, ""); got != nil {
				t.Errorf("accepted invalid KVM GID %q", gid)
			}
		})
	}
	for _, gid := range []string{"1", "109", "4294967294"} {
		t.Run("accept_"+gid, func(t *testing.T) {
			planPath, _ := writeTestVMPlan(t, gid, strconv.Itoa(os.Getpid())+"\n", nil)
			t.Setenv("SRF_VM_RESOLVED_PLAN", planPath)
			t.Setenv("SRF_KVM_GID", gid)
			got := RunArgs("srf-vm-test", "/p", "/v", p, nil, "")
			if got == nil {
				t.Fatalf("refused valid KVM GID %q", gid)
			}
			for i, arg := range got {
				if arg == "--kvm-gid" && got[i+1] != gid {
					t.Fatalf("GID changed: %q", got[i+1])
				}
			}
		})
	}
}

func TestRunArgsMountPathValidation(t *testing.T) {
	t.Setenv("SRF_KVM_GID", "109")
	planPath, _ := writeTestVMPlan(t, "109", strconv.Itoa(os.Getpid())+"\n", nil)
	t.Setenv("SRF_VM_RESOLVED_PLAN", planPath)
	container, _ := Lookup("notepad")
	for _, p := range []Program{container, vmProgram()} {
		t.Run(p.ID, func(t *testing.T) {
			name := "srf-pg-test"
			if p.Runtime == RuntimeVM {
				name = "srf-vm-test"
			}
			for _, path := range []string{"", "relative", "p/v", "/p/", "/p//v", "/p/./v", "/p/../v", "/p/..", "/../p", "/p,dst=/etc", "/p\nv", "/p\rv", "/p\x00v", "/p\xffv"} {
				for _, field := range []string{"profile", "view"} {
					t.Run(field+"_"+path, func(t *testing.T) {
						profile, view := "/profiles/test", "/views/test"
						if field == "profile" {
							profile = path
						} else {
							view = path
						}
						if got := RunArgs(name, profile, view, p, nil, ""); got != nil {
							t.Errorf("accepted unsafe %s path %q", field, path)
						}
					})
				}
			}
			for _, path := range []string{"/", "/profiles/a-b_1.ext", "/home/user/Música/TeamWork_Antigravity2/campaigns/os-vm-0/state/identities/profiles/notepad-1", "/p with spaces/{view}=value", "/p..v", "/p=v", t.TempDir()} {
				for _, field := range []string{"profile", "view"} {
					t.Run("accept_"+field+"_"+path, func(t *testing.T) {
						profile, view, dst := path, "/views/test", "/profile"
						vmFlag := "--profile-dir"
						if field == "view" {
							profile, view, dst = "/profiles/test", path, "/srfview"
							vmFlag = "--view-dir"
						}
						args := RunArgs(name, profile, view, p, nil, "")
						if p.Runtime == RuntimeVM {
							for i, arg := range args {
								if arg == vmFlag && i+1 < len(args) && args[i+1] == path {
									return
								}
							}
							t.Fatalf("VM path not preserved as one argv element: %q in %q", path, args)
						}
						want := "type=bind,src=" + path + ",dst=" + dst
						for i, arg := range args {
							if arg == "--mount" && i+1 < len(args) && args[i+1] == want {
								return
							}
						}
						t.Fatalf("mount path not preserved as one argv element: %q in %q", path, args)
					})
				}
			}
		})
	}
}
