package main

import (
	"context"
	"encoding/json"
	"io"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"testing"
	"time"

	"golang.org/x/sys/unix"
	"opensuperficies.local/srf/src/vmsurface/launch"
)

// Scaler architecture §4, B10: pin devices and overlay, reject wrong
// incarnation, and reap owned helpers. TestB10PrivateOverlay and
// TestB10OwnedProcess exercise the private runtime and owned process.
// Verified goals/hour requires a live matched machine profile.
func TestB10VMExecutor(t *testing.T) {
	t.Run("machine and disk policy", func(t *testing.T) {
		args, err := launch.Args(launch.Config{
			CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant/vm-test",
			Profile: "/profile/disk.ext4",
		})
		if err != nil {
			t.Fatal(err)
		}
		for flag, value := range map[string]string{
			"-machine": "virt-8.2,accel=kvm,gic-version=host",
			"-cpu":     "host,pmu=off",
			"-nic":     "none",
		} {
			i := slices.Index(args, flag)
			if i < 0 || i+1 == len(args) || args[i+1] != value {
				t.Errorf("missing pinned %s %s", flag, value)
			}
		}
		for _, disk := range []string{
			"file=/profile/disk.ext4,if=none,format=raw,id=profile",
			"file=/usr/local/share/srf-vm/root.raw,if=none,format=raw,snapshot=on,id=root",
		} {
			if !slices.Contains(args, disk) {
				t.Errorf("missing pinned drive %s", disk)
			}
		}
		devices := []string{}
		for i, arg := range args[:len(args)-1] {
			if arg == "-device" {
				devices = append(devices, args[i+1])
			}
		}
		want := []string{
			"virtio-blk-device,drive=profile",
			"virtio-blk-device,drive=root",
			"virtio-serial-device",
			"virtserialport,chardev=control,name=opensuperficies.control",
			"virtserialport,chardev=agent,name=opensuperficies.agent",
			"virtserialport,chardev=view,name=opensuperficies.view",
		}
		if !slices.Equal(devices, want) {
			t.Errorf("device inventory: got %q, want %q", devices, want)
		}
	})
	t.Run("occupied socket survives", func(t *testing.T) {
		path := filepath.Join(t.TempDir(), "view.sock")
		foreign, err := net.Listen("unix", path)
		if err != nil {
			t.Fatal(err)
		}
		defer foreign.Close()
		got, err := listenSocket(path)
		if err == nil {
			got.Close()
			t.Fatal("took over the existing socket")
		}
		conn, err := net.Dial("unix", path)
		if err != nil {
			t.Fatalf("the original socket is unreachable: %v", err)
		}
		conn.Close()
	})
}

func TestB10PrivateOverlay(t *testing.T) {
	base := t.TempDir()
	c := launch.Config{CPUs: 4, MemoryMiB: 6144, RuntimeDir: base, Profile: "/profile/disk.ext4"}
	first, firstDir, err := newVMCommand(c)
	if err != nil {
		t.Fatal(err)
	}
	second, secondDir, err := newVMCommand(c)
	if err != nil {
		t.Fatal(err)
	}
	if firstDir == secondDir {
		t.Fatal("VM launches share scratch")
	}
	for _, cmd := range []*exec.Cmd{first, second} {
		st, err := os.Stat(cmd.Dir)
		if err != nil {
			t.Fatal(err)
		}
		if cmd.Path != "/usr/bin/qemu-system-aarch64" || filepath.Dir(cmd.Dir) != base ||
			st.Mode().Perm() != 0700 || !slices.Contains(cmd.Env, "TMPDIR="+cmd.Dir) {
			t.Fatal("QEMU scratch or executable is unpinned")
		}
		if !slices.Contains(cmd.Args, "socket,id=control,path="+filepath.Join(cmd.Dir, "control.sock")+",server=on,wait=off") {
			t.Fatal("control port is outside the VM's private directory")
		}
	}
}

func TestB10RelayCleanup(t *testing.T) {
	path := filepath.Join(t.TempDir(), "view.sock")
	owned, err := listenSocket(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := owned.Close(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Fatal("owned relay path survived close", err)
	}
	owned, err = listenSocket(path)
	if err != nil {
		t.Fatal(err)
	}
	defer owned.Close()
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	foreign, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	defer foreign.Close()
	if err := owned.Close(); err == nil {
		t.Fatal("replaced relay identity was reported as clean")
	}
	conn, err := net.Dial("unix", path)
	if err != nil {
		t.Fatal("foreign relay was removed", err)
	}
	conn.Close()
}

func TestB10VMTestPeer(t *testing.T) {
	path := os.Getenv("B10_TEST_PEER")
	if path == "" {
		return
	}
	l, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	if _, err := io.Copy(io.Discard, os.Stdin); err != nil {
		t.Fatal(err)
	}
}

func startB10TestPeer(t *testing.T, path string) (*vmProcess, io.WriteCloser) {
	t.Helper()
	cmd := exec.Command(os.Args[0], "-test.run=^TestB10VMTestPeer$", "-test.timeout=10s")
	cmd.Env = append(os.Environ(), "B10_TEST_PEER="+path)
	stdin, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	p, err := startVM(cmd)
	if err != nil {
		stdin.Close()
		t.Fatal(err)
	}
	t.Cleanup(func() {
		stdin.Close()
		<-p.exited
		if p.pidfd >= 0 {
			if err := p.reap(); err != nil {
				t.Error(err)
			}
		}
	})
	return p, stdin
}

func TestB10OwnedProcess(t *testing.T) {
	dir := t.TempDir()
	ownedPath, foreignPath := filepath.Join(dir, "owned.sock"), filepath.Join(dir, "foreign.sock")
	owned, stdin := startB10TestPeer(t, ownedPath)
	foreign, _ := startB10TestPeer(t, foreignPath)
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	check := func(path string, p *vmProcess) {
		t.Helper()
		c, err := dialPort(ctx, path, p)
		if err != nil {
			t.Fatal(err)
		}
		c.Close()
	}
	check(ownedPath, owned)
	check(foreignPath, foreign)
	if c, err := dialPort(ctx, foreignPath, owned); err == nil {
		c.Close()
		t.Fatal("connected to a different live process")
	} else if !strings.Contains(err.Error(), "wrong VM port incarnation") {
		t.Fatal(err)
	}
	force := os.Getenv("B10_FORCE_REAP_TEST") == "1"
	if force {
		uid, err := os.ReadFile("/proc/self/uid_map")
		mapping := strings.Fields(string(uid))
		if err != nil || os.Getuid() != 0 || len(mapping) != 3 || mapping[1] == "0" || mapping[2] != "1" {
			t.Fatal("forced reap requires an isolated mapped user namespace")
		}
		initNS, err := os.Stat("/proc/1/ns/pid")
		selfNS, selfErr := os.Stat("/proc/self/ns/pid")
		if err != nil || selfErr != nil || !os.SameFile(initNS, selfNS) {
			t.Fatal("forced reap requires an isolated PID namespace with its own procfs")
		}
	} else {
		stdin.Close()
		<-owned.exited
	}
	if err := owned.reap(); err != nil {
		t.Fatal(err)
	}
	status := owned.cmd.ProcessState.Sys().(syscall.WaitStatus)
	if force && (!status.Signaled() || status.Signal() != syscall.SIGKILL) {
		t.Fatal("owned process was not force-reaped", status)
	}
	if !force && !status.Exited() {
		t.Fatal("normal peer exit was not reaped", status)
	}
	check(foreignPath, foreign)
}

func TestB10ReapReplay(t *testing.T) {
	p, stdin := startB10TestPeer(t, filepath.Join(t.TempDir(), "owned.sock"))
	if err := stdin.Close(); err != nil {
		t.Fatal(err)
	}
	<-p.exited
	fd, err := unix.FcntlInt(uintptr(p.pidfd), unix.F_DUPFD_CLOEXEC, 256)
	if err != nil {
		t.Fatal(err)
	}
	unix.Close(p.pidfd)
	p.pidfd = fd
	if err := p.reap(); err != nil {
		t.Fatal(err)
	}
	replacement, err := unix.FcntlInt(os.Stdin.Fd(), unix.F_DUPFD_CLOEXEC, fd)
	if err != nil {
		t.Fatal(err)
	}
	defer unix.Close(replacement)
	if replacement != fd {
		t.Fatal("test did not reuse the retired descriptor number")
	}
	if err := p.reap(); err != nil {
		t.Fatalf("replay changed terminal outcome: %v", err)
	}
	if _, err := unix.FcntlInt(uintptr(replacement), unix.F_GETFD, 0); err != nil {
		t.Fatalf("replay closed a foreign descriptor: %v", err)
	}
}

func TestB10MemoryCap(t *testing.T) {
	for _, tc := range []struct {
		name, memory, swap, refusal string
	}{
		{"pinned limit", "8589934592", "0", ""},
		{"over cap", "8589934593", "0", "VM memory cap unavailable or outside profile"},
		{"unlimited", "max", "0", "VM memory cap unavailable or outside profile"},
		{"missing", "", "0", "VM memory cap unavailable or outside profile"},
		{"insufficient overhead", "6442450944", "0", "VM memory cap unavailable or outside profile"},
		{"swap enabled", "8589934592", "1", "VM swap cap unavailable or outside profile"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := verifyVMMemory("/test/cgroup", 6144, func(path string) ([]byte, error) {
				switch filepath.Base(path) {
				case "memory.max":
					return []byte(tc.memory), nil
				case "memory.swap.max":
					return []byte(tc.swap), nil
				default:
					t.Fatalf("unexpected cgroup lookup: %s", path)
					return nil, os.ErrNotExist
				}
			})
			if tc.refusal == "" {
				if err != nil {
					t.Fatal(err)
				}
				return
			}
			var reply strings.Builder
			if err == nil || writeVMRefusal(&reply, err) != 3 ||
				!strings.Contains(reply.String(), `"reason":"AUSENTE — `+tc.refusal+`"`) {
				t.Fatalf("expected a resource refusal, got %v %s", err, reply.String())
			}
			t.Log(strings.TrimSpace(reply.String()))
		})
	}
}

func TestB10GuestRefusalHidesPayload(t *testing.T) {
	var out strings.Builder
	err := relayControl(strings.NewReader("SRF1 ERR private-fixture-value\n"), &out)
	if err == nil || out.String() != "REFUSED: guest startup refused\n" ||
		strings.Contains(err.Error(), "private-fixture-value") {
		t.Fatalf("unexpected guest refusal: %q %v", out.String(), err)
	}
}

func TestB10BootRefusalRecord(t *testing.T) {
	var out strings.Builder
	const detail = "wrong VM port incarnation"
	if rc := writeVMRefusal(&out, refused(6, detail)); rc != 6 {
		t.Fatalf("unexpected exit status: %d", rc)
	}
	record, ok := strings.CutPrefix(out.String(), "SRF_VM_REFUSAL ")
	var fields struct {
		Reason      string   `json:"reason"`
		RetryAfter  *int     `json:"retry_after"`
		NextCommand []string `json:"next_command"`
	}
	if !ok || json.Unmarshal([]byte(record), &fields) != nil || !strings.Contains(fields.Reason, detail) ||
		fields.RetryAfter == nil || !slices.Equal(fields.NextCommand, []string{"srf-identity-surface", "capabilities"}) {
		t.Fatalf("unexpected refusal record: %s", out.String())
	}
}
