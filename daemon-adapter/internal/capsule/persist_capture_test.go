package capsule

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/cli"
)

// Both fake executables use the same predetermined pixels. The docker stub
// runs the adapter's actual bridge, including its private socket and wait path.
const residentFixture = `#!/usr/bin/python3
import hashlib, json, os, socket, struct, sys, threading, time, zlib
from pathlib import Path

root = Path(__file__).resolve().parent
log = root / "exec.log"
def event(line):
    with log.open("a") as f:
        f.write(line + "\n")
def pixels(seq):
    return bytes((seq + (3 * i)) % 256 for i in range(6))
def png(rgb):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">II5B", 2, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0" + rgb)) + chunk(b"IEND", b""))
def leg(xid, rgb, x=0):
    name = ("srf-fbread xid=%d\0" % xid).encode()
    header = [100+len(name),7,2,24,2,1,0,0,32,0,32,32,8,4,
              0xff0000,0xff00,0xff,8,0,0,2,1,x,0,0]
    payload = bytes([rgb[2],rgb[1],rgb[0],0,rgb[5],rgb[4],rgb[3],0])
    data = struct.pack(">25I", *header) + name + payload
    return struct.pack(">Q", len(data)) + data
if Path(sys.argv[0]).name == "docker":
    assert sys.argv[1:7] == ["exec","-i","--privileged","-u","0:0","-w"]
    assert "DISPLAY=:100" in sys.argv and "srf-id-persist" in sys.argv
    event("docker exec resident")
    os.environ["DISPLAY"] = ":100"
    script, _, xid, generation, stamps, _ = sys.argv[sys.argv.index("-c")+1:]
    # The synthetic framebuffer is produced by fake-fbread. The Docker
    # integration fixture exercises the real filesystem credential path.
    script = script.replace("    prepare_framebuffer()\n", "    pass\n")
    os.execvp("python3", ["python3","-I","-c",script,str(root/"fake-fbread"),
                            xid,generation,stamps,str(root)])
if sys.argv[1] == "frame":
    event("srf-identity-surface frame")
    count = root / "legacy-seq"
    seq = int(count.read_text()) + 1 if count.exists() else 1
    count.write_text(str(seq))
    rgb = pixels(seq)
    path = root / "srf-id-persist" / "frames" / "w1" / ("legacy-%d.png" % seq)
    path.write_bytes(png(rgb))
    print(json.dumps(dict(path=str(path), seq=seq, sha256_rgb24=hashlib.sha256(rgb).hexdigest(),
                          width=2, height=1, capture_mono_ns=time.monotonic_ns(),
                          generation="srf-id-persist", window=dict(id="w1",w=2,h=1))))
    sys.exit(0)
assert sys.argv[1:4] == ["serve", ":100", "42"]
event("srf-fbread serve")
directory, generation = sys.argv[4:]
if (root/"preclaim").exists():
    (root/"attack-dir").write_text(directory)
    sys.stdin.buffer.read()
    sys.exit(0)
address = str(Path(directory)/"capture.sock")
server = socket.socket(socket.AF_UNIX)
server.bind(address)
os.chmod(address, 0o600)
server.listen()
def end():
    sys.stdin.buffer.read()
    os._exit(0)
threading.Thread(target=end, daemon=True).start()
(root/"socket").write_text(address)
seq = 0
while True:
    channel, _ = server.accept()
    with channel:
        raw = channel.makefile("rb").readline()
        if not raw:
            continue
        request = json.loads(raw)
        seq += 1
        start = time.monotonic_ns()
        mode = (root/"mode").read_text() if (root/"mode").exists() else ""
        if mode == "hold":
            (root/"held").touch()
            time.sleep(60)
        rgb = pixels(seq)
        if mode == "remap":
            state = root/"srf-id-persist.json"
            updated = root/"replace-state.json"
            updated.write_text(state.read_text().replace('"42"', '"43"'))
            os.chmod(updated, 0o600)
            updated.replace(state)
        pair = leg(1, rgb) + leg(42, pixels(seq+1) if mode == "pixels" else rgb,
                                int(mode == "geometry"))
        encoded = png(pixels(seq+1) if mode == "png" else rgb)
        header = dict(request_id=request["request_id"], generation=generation, capture_seq=seq,
                      clock_domain="CLOCK_MONOTONIC", boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                      time_namespace_id=os.readlink("/proc/self/ns/time"), start_ns=start,
                      end_ns=time.monotonic_ns(), pair_bytes=len(pair), png_bytes=len(encoded))
        if request["generation"] != generation or mode == "torn":
            header.update(error="png_failed" if mode == "torn" else "stale_generation", pair_bytes=0, png_bytes=0)
            pair = encoded = b""
        channel.sendall(json.dumps(header).encode() + b"\n" + pair + encoded)
`

func residentTestManager(t *testing.T, enabled bool) (*Manager, Binding, string) {
	t.Helper()
	dir, err := os.MkdirTemp("/dev/shm", "rp-")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(dir) })
	// tmpfs may be noexec. The executable copies live in a normal temp dir
	// and receive the short, private tmpfs fixture directory via their source.
	bin := t.TempDir()
	for _, name := range []string{"docker", "fake-fbread", "srf-identity-surface"} {
		fixture := strings.Replace(residentFixture, "root = Path(__file__).resolve().parent", "root = Path("+strconv.Quote(dir)+")", 1)
		fixture = strings.Replace(fixture, `str(root/"fake-fbread")`, strconv.Quote(filepath.Join(bin, "fake-fbread")), 1)
		if err := os.WriteFile(filepath.Join(bin, name), []byte(fixture), 0700); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", bin+":"+os.Getenv("PATH"))
	t.Setenv("MV_CAPTURE_RING", "")
	t.Setenv("MV_CAPTURE_PERSIST", "0")
	if enabled {
		t.Setenv("MV_CAPTURE_PERSIST", "1")
	}
	container := "srf-id-persist"
	profiles := map[string]Profile{"demo": {Kind: "browser", NativeKind: "browser", RAMRoot: dir, Display: ":100", Width: 2, Height: 1}}
	r, err := NewProcessRunner(bin, []string{"PATH=" + bin + ":/usr/bin:/bin", "MV_SRF_STATE_DIR=" + dir}, 8192, time.Second)
	if err != nil {
		t.Fatal(err)
	}
	m, err := NewManager(Config{BinDir: bin, Profiles: profiles, MaxSurfaces: 1, MaxOutputBytes: 8192, Timeout: time.Second, OriginNS: 1},
		r, func() uint64 { return uint64(observationMonotonic()) })
	if err != nil {
		t.Fatal(err)
	}
	b := Binding{Container: container, RunID: container, Window: "w1", NativeKind: "browser", FramesRoot: filepath.Join(dir, container, "frames", "w1"),
		Surface: Surface{SurfaceID: "fixture", ProfileID: "demo", Display: ":100", State: "active", Geometry: Geometry{W: 2, H: 1}}}
	if err := os.MkdirAll(b.FramesRoot, 0700); err != nil {
		t.Fatal(err)
	}
	m.bindings[b.Surface.SurfaceID] = b
	state := `{"Ready":true,"Capsule":{"container":"srf-id-persist","run_id":"srf-id-persist","windows":[{"id":"w1","x":0,"y":0,"w":2,"h":1,"title":"https://user:secret@example.test/?q=secret","url":"https://user:secret@example.test/?q=secret"}]},"XIDs":{"w1":"42"}}`
	if err := os.WriteFile(filepath.Join(dir, container+".json"), []byte(state), 0600); err != nil {
		t.Fatal(err)
	}
	return m, b, dir
}

func requireResidentExit(t *testing.T, c *residentCapture, socket string) {
	t.Helper()
	if c.pid < 1 || c.startTicks == 0 {
		t.Fatal("helper PID and start time were not recorded")
	}
	if _, err := os.Stat(fmt.Sprintf("/proc/%d/stat", c.pid)); !os.IsNotExist(err) {
		t.Fatalf("owned helper PID %d survived teardown: %v", c.pid, err)
	}
	if _, err := os.Stat(socket); !os.IsNotExist(err) {
		t.Fatalf("old socket file survived teardown: %v", err)
	}
	if conn, err := net.DialTimeout("unix", socket, time.Second); err == nil {
		conn.Close()
		t.Fatal("old socket accepted a connection after retirement")
	}
	t.Logf("reaped helper PID=%d start_ticks=%d; old socket refused", c.pid, c.startTicks)
}

func TestResidentCaptureParityAndTeardown(t *testing.T) {
	ctx := context.Background()
	m, b, dir := residentTestManager(t, true)
	epoch, retire := m.OpenResidentCapture(ctx, b.Surface.SurfaceID)
	if retire == nil {
		t.Fatal("resident helper was not opened")
	}
	retired := false
	defer func() {
		if !retired {
			_ = retire()
		}
	}()
	r := epoch.Value(residentCaptureKey{}).(*residentCapture)
	var order []string
	for range 200 {
		_, f, err := m.Capture(epoch, b.Surface.SurfaceID)
		if err != nil || !strings.HasPrefix(filepath.Base(f.Path), "resident-") {
			t.Fatalf("resident capture fell back: %v %+v", err, f)
		}
		if f.Window.Title != "" || f.Window.URL != "" {
			t.Fatal("unverified page metadata escaped resident capture")
		}
		order = append(order, f.SHA256RGB24)
	}
	if data, err := os.ReadFile(filepath.Join(dir, "exec.log")); err != nil || string(data) != "docker exec resident\nsrf-fbread serve\n" {
		t.Fatalf("resident execs: %q %v", data, err)
	}
	socket, err := os.ReadFile(filepath.Join(dir, "socket"))
	if err != nil {
		t.Fatal(err)
	}
	if err := retire(); err != nil {
		t.Fatal(err)
	}
	retired = true
	requireResidentExit(t, r, string(socket))
	leftovers, err := filepath.Glob(filepath.Join(b.FramesRoot, "resident-*"))
	if err != nil || len(leftovers) != 0 {
		t.Fatalf("resident source files survived teardown: %v %v", leftovers, err)
	}

	freshEpoch, stopFresh := m.OpenResidentCapture(ctx, b.Surface.SurfaceID)
	if stopFresh == nil {
		t.Fatal("fresh channel was not opened")
	}
	defer stopFresh()
	_, fresh, err := m.Capture(freshEpoch, b.Surface.SurfaceID)
	if err != nil || fresh.SHA256RGB24 != order[0] || fresh.Seq <= uint64(len(order)) {
		t.Fatalf("fresh channel did not advance adapter sequence: %+v %v", fresh, err)
	}

	legacy, lb, legacyDir := residentTestManager(t, false)
	if _, stop := legacy.OpenResidentCapture(ctx, lb.Surface.SurfaceID); stop != nil {
		_ = stop()
		t.Fatal("flag off started a helper")
	}
	for i, expected := range order {
		_, f, err := legacy.Capture(ctx, lb.Surface.SurfaceID)
		if err != nil || f.SHA256RGB24 != expected || f.Seq != uint64(i+1) {
			t.Fatalf("legacy parity at %d: %v %+v want %s", i, err, f, expected)
		}
	}
	if data, err := os.ReadFile(filepath.Join(legacyDir, "exec.log")); err != nil || string(data) != strings.Repeat("srf-identity-surface frame\n", len(order)) {
		t.Fatalf("flag-off execs: %v len=%d", err, len(data))
	}
	t.Logf("ordered RGB24 parity %d/%d, digest=%x; resident execs=1; per-capture execs=0", len(order), len(order), sha256.Sum256([]byte(strings.Join(order, "\n"))))
}

func TestResidentCaptureRefusesTornPairAndChangedGeometry(t *testing.T) {
	for _, mode := range []string{"torn", "geometry", "pixels", "png", "remap"} {
		t.Run(mode, func(t *testing.T) {
			m, b, dir := residentTestManager(t, true)
			ctx, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
			if retire == nil {
				t.Fatal("resident helper was not opened")
			}
			defer retire()
			if err := os.WriteFile(filepath.Join(dir, "mode"), []byte(mode), 0600); err != nil {
				t.Fatal(err)
			}
			r := ctx.Value(residentCaptureKey{}).(*residentCapture)
			_, f, err := m.Capture(ctx, b.Surface.SurfaceID)
			if err != nil || r.lastSeq != 0 || !strings.HasPrefix(filepath.Base(f.Path), "legacy-") {
				t.Fatalf("invalid resident frame did not fall back: %v %+v", err, f)
			}
		})
	}
}

func TestResidentCaptureKillAndFallback(t *testing.T) {
	if os.Getenv("MV_R4_KILL_FIXTURE") != "1" {
		t.Skip("run the deliberate kill fixture in unshare -Urpf --mount-proc")
	}
	uidMap, err := os.ReadFile("/proc/self/uid_map")
	fields := strings.Fields(string(uidMap))
	if err != nil || os.Getuid() != 0 || len(fields) != 3 || fields[0] != "0" || fields[1] == "0" || fields[2] != "1" {
		t.Fatal("deliberate kill fixture requires a mapped root user namespace")
	}
	m, b, dir := residentTestManager(t, true)
	ctx, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
	if retire == nil {
		t.Fatal("resident helper was not opened")
	}
	retired := false
	defer func() {
		if !retired {
			_ = retire()
		}
	}()
	_, first, err := m.Capture(ctx, b.Surface.SurfaceID)
	if err != nil || !strings.HasPrefix(filepath.Base(first.Path), "resident-") {
		t.Fatalf("first resident frame: %+v %v", first, err)
	}
	r := ctx.Value(residentCaptureKey{}).(*residentCapture)
	socket, err := os.ReadFile(filepath.Join(dir, "socket"))
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "mode"), []byte("hold"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "legacy-seq"), []byte("50"), 0600); err != nil {
		t.Fatal(err)
	}
	type result struct {
		f   NativeFrame
		err error
	}
	done := make(chan result, 1)
	go func() {
		_, f, err := m.Capture(ctx, b.Surface.SurfaceID)
		done <- result{f: f, err: err}
	}()
	deadline := time.Now().Add(time.Second)
	for {
		if _, err := os.Stat(filepath.Join(dir, "held")); err == nil {
			break
		}
		if time.Now().After(deadline) {
			<-done
			t.Fatal("second capture was never held")
		}
		time.Sleep(time.Millisecond)
	}
	stat, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", r.pid))
	text := string(stat)
	tail := strings.Fields(text[strings.LastIndexByte(text, ')')+1:])
	if err != nil || len(tail) < 20 || tail[19] != strconv.FormatUint(r.startTicks, 10) {
		t.Fatal("owned helper PID/start time no longer matched")
	}
	if err := syscall.Kill(r.pid, syscall.SIGKILL); err != nil {
		t.Fatal(err)
	}
	second := <-done
	if second.err != nil || second.f.Seq <= first.Seq || second.f.SHA256RGB24 == first.SHA256RGB24 || !strings.HasPrefix(filepath.Base(second.f.Path), "legacy-") {
		t.Fatalf("killed helper returned stale data: %+v %v", second.f, second.err)
	}
	if err := retire(); err != nil {
		t.Fatal(err)
	}
	retired = true
	requireResidentExit(t, r, string(socket))
	t.Logf("fresh fallback sequence=%d digest=%s after resident sequence=%d digest=%s", second.f.Seq, second.f.SHA256RGB24, first.Seq, first.SHA256RGB24)
}

func TestResidentCaptureRefusesSameUIDSocketPreclaim(t *testing.T) {
	m, b, dir := residentTestManager(t, true)
	if err := os.WriteFile(filepath.Join(dir, "preclaim"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	ctx, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
	if retire == nil {
		t.Fatal("resident bridge was not started")
	}
	defer func() {
		if err := retire(); err != nil {
			t.Error(err)
		}
	}()
	r := ctx.Value(residentCaptureKey{}).(*residentCapture)
	var address string
	for deadline := time.Now().Add(time.Second); time.Now().Before(deadline); time.Sleep(time.Millisecond) {
		if data, err := os.ReadFile(filepath.Join(dir, "attack-dir")); err == nil && string(data) != "" {
			address = filepath.Join(string(data), "capture.sock")
			break
		}
	}
	if address == "" {
		t.Fatal("helper did not reveal its directory to the same-UID test peer")
	}
	peer, err := net.ListenUnix("unix", &net.UnixAddr{Name: address, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	defer peer.Close()
	if _, f, err := m.Capture(ctx, b.Surface.SurfaceID); err != nil || r.pid != 0 || !strings.HasPrefix(filepath.Base(f.Path), "legacy-") {
		t.Fatalf("unauthenticated socket entered the resident protocol: pid=%d frame=%+v err=%v", r.pid, f, err)
	}
}

func TestResidentFrameControlInstallsLockBeforeRecorder(t *testing.T) {
	m, _, dir := residentTestManager(t, true)
	path := filepath.Join(dir, "control.lock")
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatalf("control lock should be absent initially: %v", err)
	}
	r := m.runner.(*ProcessRunner)
	release, err := r.lockFrameControl()
	if err != nil {
		t.Fatal(err)
	}
	released := false
	defer func() {
		if !released {
			_ = release()
		}
	}()
	recorder, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		t.Fatal(err)
	}
	defer recorder.Close()
	fd := int(recorder.Fd())
	if err := syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != syscall.EWOULDBLOCK {
		t.Fatalf("recorder acquired or missed the in-flight resident lock: %v", err)
	}
	if err := release(); err != nil {
		t.Fatal(err)
	}
	released = true
	if err := syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		t.Fatalf("recorder cannot acquire released lock: %v", err)
	}
	var refusal *cli.Fault
	if err := r.deferBusyFrame(); !errors.As(err, &refusal) || refusal.Code != "native_busy" {
		t.Fatalf("legacy path admitted a frame while the recorder owned the lock: %v", err)
	}
}

func TestResidentCaptureUsesConfiguredDocker(t *testing.T) {
	m, b, dir := residentTestManager(t, true)
	ambient := t.TempDir()
	marker := filepath.Join(dir, "ambient-docker")
	stub := "#!/usr/bin/python3\nfrom pathlib import Path\nPath(" + strconv.Quote(marker) + ").touch()\n"
	if err := os.WriteFile(filepath.Join(ambient, "docker"), []byte(stub), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", ambient+":"+os.Getenv("PATH"))
	epoch, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
	if retire == nil {
		t.Fatal("resident helper did not start")
	}
	defer func() {
		if err := retire(); err != nil {
			t.Error(err)
		}
	}()
	_, frame, err := m.Capture(epoch, b.Surface.SurfaceID)
	if err != nil || !strings.HasPrefix(filepath.Base(frame.Path), "resident-") {
		t.Errorf("configured Docker failed to produce the frame: %v", err)
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		t.Fatalf("ambient executable ran: %v", err)
	}
}

func TestResidentCaptureRequiresPinnedDisplay(t *testing.T) {
	for _, changed := range []string{"binding", "profile"} {
		t.Run(changed, func(t *testing.T) {
			m, b, _ := residentTestManager(t, true)
			if changed == "binding" {
				b.Surface.Display = ":101"
				m.bindings[b.Surface.SurfaceID] = b
			} else {
				profile := m.cfg.Profiles[b.Surface.ProfileID]
				profile.Display = ":101"
				m.cfg.Profiles[b.Surface.ProfileID] = profile
			}
			_, retire := m.OpenResidentCapture(context.Background(), b.Surface.SurfaceID)
			if retire != nil {
				_ = retire()
				t.Fatal("resident capture accepted a different display")
			}
		})
	}
}

func TestLegacyFrameProbeDoesNotCreateMissingLock(t *testing.T) {
	m, _, dir := residentTestManager(t, false)
	if err := m.runner.(*ProcessRunner).deferBusyFrame(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(dir, "control.lock")); !os.IsNotExist(err) {
		t.Fatalf("legacy preflight changed the state directory: %v", err)
	}
}
