package capsule

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// Run with unshare -Urpf --mount-proc; signals are scoped to the process
// identities sampled inside a disposable Docker PID namespace.
func TestResidentDockerReapsStalledRelayAndHelper(t *testing.T) {
	image, binary := os.Getenv("MV_R4_DOCKER_IMAGE"), os.Getenv("MV_R4_FBREAD")
	if image == "" || binary == "" {
		t.Skip("set MV_R4_DOCKER_IMAGE and MV_R4_FBREAD to run the Docker integration test")
	}
	mapping, err := os.ReadFile("/proc/self/uid_map")
	fields := strings.Fields(string(mapping))
	if err != nil || os.Getuid() != 0 || len(fields) != 3 || fields[0] != "0" || fields[1] == "0" || fields[2] != "1" {
		t.Fatal("Docker signal fixture requires a mapped root user namespace")
	}
	dockerPath, err := exec.LookPath("docker")
	if err != nil {
		t.Fatal(err)
	}
	docker := func(args ...string) (string, error) {
		ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		out, err := exec.CommandContext(ctx, dockerPath, args...).CombinedOutput()
		return strings.TrimSpace(string(out)), err
	}
	runArgs := []string{"run", "--detach", "--rm", "--init", "--pull=never", "--network=none",
		"--read-only", "--user=10001:10001", "--cap-drop=ALL", "--memory=256m", "--pids-limit=32",
		"--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777", "--tmpfs", "/run/vqa/fb:rw,nosuid,nodev,mode=0700,uid=10001,gid=10001",
		"--mount", "type=bind,src=" + binary + ",dst=/usr/local/libexec/srf-fbread,readonly", "--entrypoint", "Xvfb"}
	if seccomp := os.Getenv("MV_R4_SECCOMP"); seccomp != "" {
		runArgs = append(runArgs, "--security-opt", "seccomp="+seccomp)
	}
	container, err := docker(append(runArgs, image, ":100", "-screen", "0", "128x96x24", "-fbdir", "/run/vqa/fb", "-nolisten", "tcp", "-noreset")...)
	if err != nil {
		t.Fatalf("start disposable capture capsule: %s: %v", container, err)
	}
	t.Cleanup(func() {
		if out, err := docker("rm", "-f", container); err != nil {
			t.Errorf("remove disposable capture capsule: %s: %v", out, err)
		}
	})
	run := func(args ...string) (string, error) {
		return docker(append([]string{"exec", container}, args...)...)
	}
	var xid string
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		out, _ := run("xwininfo", "-display", ":100", "-root")
		for _, line := range strings.Split(out, "\n") {
			if _, rest, ok := strings.Cut(line, "Window id: "); ok {
				n, err := strconv.ParseUint(strings.Fields(rest)[0], 0, 32)
				if err == nil {
					xid = strconv.FormatUint(n, 10)
				}
			}
		}
		if xid != "" {
			break
		}
		time.Sleep(25 * time.Millisecond)
	}
	if xid == "" {
		t.Fatal("disposable Xvfb root XID unavailable")
	}
	const owned = `
import os, sys

def command(pid):
    with open("/proc/%d/cmdline" % pid, "rb") as cmd:
        return cmd.read().split(b"\0")

def info(pid):
    with open("/proc/%d/stat" % pid) as row:
        return row.read().rsplit(")", 1)[1].split()

def verify_credentials(pid):
    with open("/proc/%d/status" % pid) as row:
        status = dict(line.strip().split(":", 1) for line in row)
    assert status["Uid"].split() == ["0"] * 4
    assert all(int(status[key], 16) == 0 for key in ("CapInh", "CapPrm", "CapEff", "CapAmb"))
    assert status["NoNewPrivs"].strip() == "1"
    assert status["Seccomp"].strip() == "2"

generation, helper, relay, started = sys.argv[1:]
helper, relay = int(helper), int(relay)
assert started == info(helper)[19]
supervisor = int(info(helper)[1])
for pid in (int(info(supervisor)[1]), supervisor, helper, relay):
    verify_credentials(pid)
assert command(helper)[0] == b"/usr/local/libexec/srf-fbread"
assert generation.encode() == command(helper)[5]
assert generation.encode() in command(supervisor)
assert generation.encode() in command(relay) and int(info(relay)[1]) == supervisor
directory = os.fsdecode(command(helper)[4])
print(supervisor, directory, os.stat("/proc/%d" % supervisor).st_uid, info(supervisor)[19], info(relay)[19])
`
	const stopOwned = `
import os, signal, sys
pid, started, generation = sys.argv[1:]
pid = int(pid)
fd = os.pidfd_open(pid)
with open("/proc/%d/stat" % pid) as row:
    assert row.read().rsplit(")", 1)[1].split()[19] == started
with open("/proc/%d/cmdline" % pid, "rb") as row:
    assert generation.encode() in row.read().split(b"\0")
signal.pidfd_send_signal(fd, signal.SIGSTOP)
`
	const noWorkloadAccess = `
import os, sys
directory = sys.argv[1]
assert os.geteuid() == 10001
assert not os.access(directory, os.W_OK | os.X_OK)
assert not os.path.exists(directory + "/capture.sock")
`
	const probe = `
import os, sys
supervisor, helper, relay, directory = sys.argv[1:]
live = [pid for pid in (supervisor, helper, relay) if os.path.exists("/proc/%s/stat" % pid)]
present = os.path.lexists(directory)
print(len(live), int(present))
assert not live and not present
`
	for _, mode := range []string{"normal", "relay", "supervisor", "isolation", "setup-cancel", "setup-timeout"} {
		t.Run(mode, func(t *testing.T) {
			m, b, dir := residentTestManager(t, true)
			path := filepath.Join(dir, b.Container+".json")
			state, err := os.ReadFile(path)
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(path, []byte(strings.Replace(string(state), `"42"`, strconv.Quote(xid), 1)), 0600); err != nil {
				t.Fatal(err)
			}
			// Exercise the adapter's actual Docker arguments. The wrapper only
			// maps the fixture binding to this test's unlabelled container ID.
			r := m.runner.(*ProcessRunner)
			wrapper := fmt.Sprintf(`#!/usr/bin/python3
import os, sys
path = %s
argv = sys.argv[1:]
argv[argv.index(%s)] = %s
mode = %s
if mode.startswith("setup-"):
    anchor = "flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK"
    pos = argv.index("-c") + 1
    script = argv[pos]
    for line in script.splitlines():
        if line.strip() == anchor:
            indent = line[:len(line) - len(line.lstrip())]
            injected = [
                "import signal",
                "with open('/proc/self/stat') as row:",
                "    ticks = row.read().rsplit(')', 1)[1].split()[19]",
                "with open('/tmp/mv-test-' + " + repr(mode) + ", 'x') as mark:",
                "    mark.write(str(os.getpid()) + ' ' + ticks)",
                "    os.fchmod(mark.fileno(), 0o644)",
                "os.kill(os.getpid(), signal.SIGSTOP)",
            ]
            argv[pos] = script.replace(line, "\n".join(indent + row for row in injected) + "\n" + line, 1)
            break
os.execv(path, [path] + argv)
`, strconv.Quote(dockerPath), strconv.Quote(b.Container), strconv.Quote(container), strconv.Quote(mode))
			if err := os.WriteFile(filepath.Join(r.root, "docker"), []byte(wrapper), 0700); err != nil {
				t.Fatal(err)
			}
			if strings.HasPrefix(mode, "setup-") {
				ctx, cancel := context.WithCancel(context.Background())
				defer cancel()
				closed := make(chan error, 1)
				go func() {
					epoch, retire := m.OpenResidentCapture(ctx, b.Surface.SurfaceID)
					if retire == nil {
						closed <- nil
						return
					}
					c := epoch.Value(residentCaptureKey{}).(*residentCapture)
					_, _, exchangeErr := c.exchange(ctx, "1")
					switch {
					case exchangeErr == nil:
						exchangeErr = errors.New("capture became available during suspended framebuffer setup")
					case mode == "setup-timeout" && !os.IsTimeout(exchangeErr):
						exchangeErr = fmt.Errorf("expected a startup timeout: %w", exchangeErr)
					default:
						exchangeErr = nil
					}
					closed <- errors.Join(exchangeErr, retire())
				}()
				var pid, ticks string
				for end := time.Now().Add(2 * time.Second); time.Now().Before(end); {
					out, _ := run("cat", "/tmp/mv-test-"+mode)
					if fields := strings.Fields(out); len(fields) == 2 {
						pid, ticks = fields[0], fields[1]
						break
					}
					time.Sleep(20 * time.Millisecond)
				}
				if pid == "" {
					t.Fatal("framebuffer setup never reached the injected stall")
				}
				if mode == "setup-cancel" {
					cancel()
				}
				select {
				case err := <-closed:
					if err != nil {
						t.Fatal(err)
					}
				case <-time.After(8 * time.Second):
					t.Fatal("resident capture did not retire")
				}
				const reaped = `
from pathlib import Path
import sys
pid, start = sys.argv[1:]
try:
    row = Path("/proc/" + pid + "/stat").read_text()
except FileNotFoundError:
    pass
else:
    assert row.rsplit(")", 1)[1].split()[19] != start, "stalled framebuffer setup survived teardown"
assert not list(Path("/tmp").glob("mv-cap-*")), "resident socket directory survived teardown"
`
				out, err := docker("exec", "-u", "0:0", container, "/usr/bin/python3", "-I", "-c", reaped, pid, ticks)
				if err != nil {
					t.Fatalf("Docker framebuffer setup census: %v: %s", err, out)
				}
				t.Log("stalled framebuffer setup reaped and private directory removed")
				return
			}
			epoch, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
			if retire == nil {
				t.Fatal("resident helper did not start")
			}
			c := epoch.Value(residentCaptureKey{}).(*residentCapture)
			closed := false
			defer func() {
				if !closed {
					_ = retire()
				}
			}()
			if err := c.out.SetReadDeadline(time.Now().Add(5 * time.Second)); err != nil {
				t.Fatal(err)
			}
			ready, err := c.reader.ReadSlice('\n')
			var identity struct {
				PID        int    `json:"pid"`
				StartTicks uint64 `json:"start_ticks"`
				Relay      int    `json:"relay_pid"`
			}
			if err != nil || json.Unmarshal(ready, &identity) != nil || identity.PID < 1 || identity.StartTicks == 0 || identity.Relay < 1 {
				t.Fatalf("no Docker-native helper readiness: %q: %v", ready, err)
			}
			c.pid, c.startTicks = identity.PID, identity.StartTicks
			data, _, err := c.exchange(context.Background(), "1")
			var reply residentReply
			header, _, _ := strings.Cut(string(data), "\n")
			if err != nil || json.Unmarshal([]byte(header), &reply) != nil || reply.Error != "" || reply.PNG <= 0 {
				t.Fatalf("real Docker Xvfb frame unavailable: %q, %v", header, err)
			}
			helper, relay := strconv.Itoa(identity.PID), strconv.Itoa(identity.Relay)
			started := strconv.FormatUint(identity.StartTicks, 10)
			out, err := docker("exec", "-u", "0:0", container, "python3", "-I", "-c", owned, c.generation, helper, relay, started)
			fields := strings.Fields(out)
			if err != nil || len(fields) != 5 || !filepath.IsAbs(fields[1]) {
				t.Fatalf("inspect owned process identities: %s: %v", out, err)
			}
			supervisor, directory, uid := fields[0], fields[1], fields[2]
			if mode == "relay" || mode == "supervisor" {
				pid, ticks := supervisor, fields[3]
				if mode == "relay" {
					pid, ticks = relay, fields[4]
				}
				if out, err := docker("exec", "-u", uid, container, "python3", "-I", "-c", stopOwned, pid, ticks, c.generation); err != nil {
					t.Fatalf("pause disposable %s: %s: %v", mode, out, err)
				}
			}
			if mode == "isolation" {
				out, err := docker("exec", "-u", "10001:10001", container, "python3", "-I", "-c", noWorkloadAccess, directory)
				if err != nil {
					t.Errorf("workload can reach resident socket directory: %s: %v", out, err)
				}
			}
			if mode == "relay" {
				ctx, cancel := context.WithTimeout(context.Background(), 150*time.Millisecond)
				_, _, err := c.exchange(ctx, "2")
				cancel()
				if !os.IsTimeout(err) {
					t.Fatalf("stalled relay exchange did not time out: %v", err)
				}
			}
			closeErr := retire()
			closed = true
			out, err = docker("exec", "-u", uid, container, "python3", "-I", "-c", probe, supervisor, helper, relay, directory)
			if closeErr != nil || err != nil {
				t.Fatalf("retirement: %v; Docker process and socket probe: %s: %v", closeErr, out, err)
			}
			t.Logf("Docker-internal remaining owned processes and socket directories: %s", out)
		})
	}
}
