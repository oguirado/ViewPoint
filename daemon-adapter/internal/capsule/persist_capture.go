package capsule

import (
	"bufio"
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"image/png"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

const (
	residentDisplay     = ":100"
	residentPacketLimit = 64 << 20
	residentTimeout     = 3 * time.Second
)

// The exec leader is a subreaper outside the supervised process group. It
// owns the private directory and can reap the group during framebuffer setup
// or capture. Both processes retain UID 0 for signal isolation.
const residentBridge = `
import ctypes, errno, json, os, select, signal, socket, stat, struct, subprocess, sys, tempfile, time

helper, xid, generation, stamps, root = sys.argv[1:]
os.umask(0o077)
libc = ctypes.CDLL(None, use_errno=True)
framebuffer_uid = 10001

def drop_capabilities():
    # Linux capability ABI v3: u32 version, s32 pid, and two zeroed
    # effective/permitted/inheritable mask triplets.
    if libc.capset(struct.pack("=Ii", 0x20080522, 0), bytes(24)) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))

def grant(fd, kind, permission):
    st = os.fstat(fd)
    if st.st_uid != framebuffer_uid or stat.S_IFMT(st.st_mode) != kind:
        raise OSError("unproven resident framebuffer access")
    name = "system.posix_acl_access"
    try:
        os.getxattr(fd, name)
        return
    except OSError as err:
        if err.errno != errno.ENODATA:
            raise
    owner, group, other = (st.st_mode >> 6) & 7, (st.st_mode >> 3) & 7, st.st_mode & 7
    entries = [(1, owner, -1), (2, permission, 0), (4, group, -1),
               (16, group | permission, -1), (32, other, -1)]
    data = struct.pack("<I", 2) + b"".join(struct.pack("<HHi", *entry) for entry in entries)
    os.setxattr(fd, name, data, os.XATTR_CREATE)

def prepare_framebuffer():
    # Only filesystem access uses the framebuffer owner's UID. The real,
    # effective and saved UIDs still isolate signals from the workload.
    libc.setfsuid(framebuffer_uid)
    if libc.setfsuid(-1) != framebuffer_uid:
        raise OSError("resident framebuffer filesystem UID unavailable")
    drop_capabilities()
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open("/run/vqa/fb", flags | os.O_DIRECTORY)
    try:
        frame = os.open("Xvfb_screen0", flags, dir_fd=directory)
        try:
            grant(frame, stat.S_IFREG, 4)
        finally:
            os.close(frame)
        grant(directory, stat.S_IFDIR, 5)
    finally:
        os.close(directory)
    libc.setfsuid(0)
    if libc.setfsuid(-1) != 0:
        raise OSError("resident capture filesystem UID unavailable")

def relay(child_pid, address, stamp_path, progress):
    deadline = time.monotonic() + 1.5
    while not os.path.exists(address):
        if time.monotonic() >= deadline:
            return
        time.sleep(.01)
    # Check the peer before readiness and again on every connection. The
    # supervisor keeps the child PID unreaped until after the relay exits.
    def connect():
        channel = socket.socket(socket.AF_UNIX)
        try:
            channel.settimeout(2.25)
            channel.connect(address)
            pid, uid, _ = struct.unpack("3i", channel.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if pid != child_pid or uid != os.geteuid():
                raise OSError("resident peer identity mismatch")
            return channel
        except OSError:
            channel.close()
            raise

    with connect():
        pass
    with open("/proc/%d/stat" % child_pid) as proc:
        start_ticks = int(proc.read().rsplit(")", 1)[1].split()[19])
    out = sys.stdout.buffer
    out.write(json.dumps({"pid":child_pid, "start_ticks":start_ticks,
                          "relay_pid":os.getpid(), "supervisor_pid":os.getppid()}).encode() + b"\n")
    out.flush()
    os.write(progress, b"-")
    while request := sys.stdin.buffer.readline(1025):
        if len(request) > 1024 or not request.endswith(b"\n"):
            return
        os.write(progress, b"+")
        with connect() as channel:
            channel.sendall(request)
            channel.shutdown(socket.SHUT_WR)
            with channel.makefile("rb") as stream:
                reply = stream.read((64 << 20) + 1)
        if len(reply) > 64 << 20:
            return
        native = b""
        if stamps == "1":
            try:
                fd = os.open(stamp_path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                pass
            else:
                with os.fdopen(fd, "r+b", buffering=0) as rows:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1:
                        return
                    native = rows.read(8193)
                    rows.truncate(0)
                if len(native) > 8192:
                    native = b""
        out.write(struct.pack(">II", len(reply), len(native)))
        out.write(reply)
        out.write(native)
        out.flush()
        os.write(progress, b"-")

def supervise(progress):
    # The exec leader never reads requests, writes replies or waits on the
    # capture socket. HUP is visible even if the relay is stopped.
    poller = select.poll()
    poller.register(0, select.POLLHUP | select.POLLERR)
    poller.register(progress, select.POLLIN | select.POLLHUP)
    timeout = 3500
    while events := poller.poll(timeout):
        for fd, event in events:
            if fd == 0 or event & (select.POLLHUP | select.POLLERR):
                return
            updates = os.read(progress, 4096)
            if not updates:
                return
            # Bound a stalled exchange and expire abandoned, idle sessions.
            timeout = 3500 if updates[-1:] == b"+" else 30000

def run_capture(directory, progress):
    address = directory + "/capture.sock"
    stamp_path = directory + "/stages.jsonl"
    env = os.environ.copy()
    env.pop("MV_OBS_STAGES_PATH", None)
    if stamps == "1":
        env["MV_OBS_STAGES_PATH"] = stamp_path
    child = subprocess.Popen([helper, "serve", os.environ["DISPLAY"], xid, directory, generation],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=env)
    pid = os.fork()
    if pid == 0:
        try:
            child.stdin.close()
            relay(child.pid, address, stamp_path, progress)
        except (OSError, ValueError):
            pass
        finally:
            os._exit(0)
    os.close(progress)
    os.waitpid(pid, 0)
    child.stdin.close()
    child.wait()

# PR_SET_CHILD_SUBREAPER keeps orphaned children in our wait set if the
# supervisor or relay cannot perform ordinary cleanup.
if libc.prctl(36, 1, 0, 0, 0) != 0:
    sys.exit(0)  # No resident process was started; the host uses legacy.
with tempfile.TemporaryDirectory(prefix="mv-cap-", dir=root) as directory:
    read_progress, write_progress = os.pipe()
    supervisor = os.fork()
    if supervisor == 0:
        try:
            os.setpgid(0, 0)
            os.close(read_progress)
            prepare_framebuffer()
            run_capture(directory, write_progress)
        except (OSError, ValueError):
            pass
        finally:
            os._exit(0)
    os.close(write_progress)
    try:
        # Establish the group before testing for HUP. A child that already
        # exited is still reaped by PID below.
        try:
            os.setpgid(supervisor, supervisor)
        except ProcessLookupError:
            pass
        drop_capabilities()
        supervise(read_progress)
    finally:
        try:
            os.killpg(supervisor, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(supervisor, 0)
        while True:
            try:
                os.waitpid(-supervisor, 0)
            except ChildProcessError:
                break

`

type residentCaptureKey struct{}

type residentCapture struct {
	binding    Binding
	window     Window
	xid        string
	generation string
	root       *os.Root
	paths      []string

	cmd    *exec.Cmd
	in     *os.File
	out    *os.File
	reader *bufio.Reader
	done   chan error

	pid        int
	startTicks uint64
	request    uint64
	lastSeq    uint64
	disabled   bool
}

func (m *Manager) residentRunner(b Binding) *ProcessRunner {
	r, ok := m.runner.(*ProcessRunner)
	if !ok || !r.persistCapture || (b.NativeKind != "browser" && b.NativeKind != "program") ||
		b.Window == "" || b.Surface.Display != residentDisplay || !identityContainer.MatchString(b.Container) ||
		refuseProtectedContainer([]string{"--container", b.Container}) != nil {
		return nil
	}
	return r
}

// ViewCaptureSurfaces resolves an operator alias to every bound surface,
// including retired bindings. The order is shared by concurrent fences.
func (m *Manager) ViewCaptureSurfaces(id string) []string {
	m.mu.Lock()
	defer m.mu.Unlock()
	var ids []string
	for surface, b := range m.bindings {
		if surface == id || b.Container == id {
			ids = append(ids, surface)
		}
	}
	if len(ids) == 0 {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	return ids
}

// OpenResidentCapture is called inside an admitted subscription epoch. Setup
// failures leave capture on the legacy path. The drain joins the owned process
// and retires its source files after both frame stages finish.
func (m *Manager) OpenResidentCapture(ctx context.Context, id string) (context.Context, func() error) {
	process, ok := m.runner.(*ProcessRunner)
	if !ok || !process.persistCapture || ctx.Err() != nil {
		return ctx, nil
	}
	b, err := m.SubscriptionBinding(id)
	if err != nil || ctx.Err() != nil {
		return ctx, nil
	}
	r := m.residentRunner(b)
	if r == nil || r.validateStateDir() != nil {
		return ctx, nil
	}
	window, xid, err := readResidentWindow(r.stateDir, b)
	if err != nil {
		return ctx, nil
	}
	m.mu.Lock()
	p, ok := m.profileFor(b.Surface.ProfileID)
	m.mu.Unlock()
	if !ok || p.Display != residentDisplay || !under(p.RAMRoot, b.FramesRoot) {
		return ctx, nil
	}
	root, err := os.OpenRoot(p.RAMRoot)
	if err != nil {
		return ctx, nil
	}
	rel, err := filepath.Rel(p.RAMRoot, b.FramesRoot)
	if err != nil || root.MkdirAll(rel, 0700) != nil {
		root.Close()
		return ctx, nil
	}
	generation := b.Container + ":" + rand.Text()
	stamps := "0"
	if ObservationStampsEnabled() {
		stamps = "1"
	}
	docker, err := ResolveHostBinary("docker", r.SearchPath())
	if err != nil {
		root.Close()
		return ctx, nil
	}
	if ctx.Err() != nil {
		root.Close()
		return ctx, nil
	}
	// Docker exec has no per-command cap-add. Use setpriv as its entrypoint
	// to restrict Python to CAP_SETUID and disallow subsequent privilege
	// gains. The bridge drops that capability before opening the framebuffer.
	cmd := exec.Command(docker, "exec", "-i", "--privileged", "-u", "0:0", "-w", "/",
		"-e", "DISPLAY="+residentDisplay, "-e", "LD_PRELOAD=", "-e", "LD_LIBRARY_PATH=", "-e", "LD_AUDIT=", b.Container,
		"/usr/bin/setpriv", "--no-new-privs", "--bounding-set=-all,+setuid", "--inh-caps=-all", "--ambient-caps=-all",
		"/usr/bin/python3", "-I", "-S", "-c", residentBridge, "/usr/local/libexec/srf-fbread", xid, generation, stamps, "/tmp")
	cmd.Env = r.env
	capture, err := startResidentCapture(cmd, b, window, xid, generation, root)
	if err != nil {
		root.Close()
		return ctx, nil
	}
	return context.WithValue(ctx, residentCaptureKey{}, capture), capture.close
}

var residentFrameSequence atomic.Uint64

func readResidentWindow(stateDir string, b Binding) (Window, string, error) {
	refuse := errors.New("unproven resident window")
	fd, err := syscall.Open(filepath.Join(stateDir, b.Container+".json"), syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK|syscall.O_CLOEXEC, 0)
	if err != nil {
		return Window{}, "", err
	}
	f := os.NewFile(uintptr(fd), b.Container)
	defer f.Close()
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode != syscall.S_IFREG|0600 || st.Uid != uint32(os.Geteuid()) || st.Size > 1<<20 {
		return Window{}, "", refuse
	}
	var state struct {
		Ready   bool
		Capsule struct {
			Container string   `json:"container"`
			RunID     string   `json:"run_id"`
			Windows   []Window `json:"windows"`
		}
		XIDs map[string]string
	}
	data, err := io.ReadAll(io.LimitReader(f, (1<<20)+1))
	if err != nil || len(data) > 1<<20 || json.Unmarshal(data, &state) != nil || !state.Ready ||
		state.Capsule.Container != b.Container || state.Capsule.RunID != b.RunID {
		return Window{}, "", refuse
	}
	xid := state.XIDs[b.Window]
	n, err := strconv.ParseUint(xid, 10, 32)
	if err != nil || n == 0 || strconv.FormatUint(n, 10) != xid {
		return Window{}, "", refuse
	}
	for _, w := range state.Capsule.Windows {
		if w.ID == b.Window && w.X >= 0 && w.Y >= 0 && w.W > 0 && w.H > 0 &&
			w.W == b.Surface.Geometry.W && w.H == b.Surface.Geometry.H {
			// The pinned frame route sanitizes titles and URLs for display.
			// Frame publication does not use either field as a policy input,
			// so never copy unverified metadata from the state file.
			w.Title, w.URL = "", ""
			return w, xid, nil
		}
	}
	return Window{}, "", refuse
}

func startResidentCapture(cmd *exec.Cmd, b Binding, w Window, xid, generation string, root *os.Root) (*residentCapture, error) {
	childIn, in, err := os.Pipe()
	if err != nil {
		return nil, err
	}
	defer childIn.Close()
	out, childOut, err := os.Pipe()
	if err != nil {
		in.Close()
		return nil, err
	}
	defer childOut.Close()
	cmd.Stdin, cmd.Stdout = childIn, childOut
	if err := cmd.Start(); err != nil {
		in.Close()
		out.Close()
		return nil, err
	}
	c := &residentCapture{cmd: cmd, binding: b, window: w, xid: xid, generation: generation, root: root,
		in: in, out: out, reader: bufio.NewReader(out), done: make(chan error, 1)}
	go func() { c.done <- cmd.Wait() }()
	return c, nil
}

func (c *residentCapture) close() error {
	c.in.Close()
	// Finish draining any interrupted reply so Docker stays attached until
	// the bridge has observed stdin EOF and acknowledged reaping the helper.
	_ = c.out.SetReadDeadline(time.Now().Add(4 * time.Second))
	drained := make(chan struct{})
	go func() {
		defer close(drained)
		_, _ = io.Copy(io.Discard, c.out)
	}()
	timer := time.NewTimer(4 * time.Second)
	defer timer.Stop()
	var err error
	select {
	case err = <-c.done:
		var exit *exec.ExitError
		if errors.As(err, &exit) && exit.ExitCode() == 125 {
			err = nil // Docker refused the exec before running the bridge.
		}
	case <-timer.C:
		_ = c.cmd.Process.Kill()
		err = errors.Join(errors.New("resident helper teardown was not acknowledged"), <-c.done)
	}
	c.out.Close()
	<-drained
	for _, name := range c.paths {
		if e := c.root.Remove(name); e != nil && !errors.Is(e, os.ErrNotExist) {
			err = errors.Join(err, e)
		}
	}
	return errors.Join(err, c.root.Close())
}

type residentReply struct {
	ID         string `json:"request_id"`
	Generation string `json:"generation"`
	Domain     string `json:"clock_domain"`
	Boot       string `json:"boot_id"`
	Namespace  string `json:"time_namespace_id"`
	JoinID     string `json:"join_id"`
	Seq        uint64 `json:"capture_seq"`
	Start      uint64 `json:"start_ns"`
	End        uint64 `json:"end_ns"`
	Pair       int    `json:"pair_bytes"`
	PNG        int    `json:"png_bytes"`
	Error      string `json:"error"`
}

func (c *residentCapture) exchange(ctx context.Context, id string) ([]byte, []byte, error) {
	if c.disabled {
		return nil, nil, errors.New("resident channel retired")
	}
	deadline := time.Now().Add(residentTimeout)
	if d, ok := ctx.Deadline(); ok && d.Before(deadline) {
		deadline = d
	}
	if err := errors.Join(c.in.SetWriteDeadline(deadline), c.out.SetReadDeadline(deadline)); err != nil {
		return nil, nil, err
	}
	interrupted := make(chan struct{})
	cancelIO := context.AfterFunc(ctx, func() {
		defer close(interrupted)
		_ = c.in.SetWriteDeadline(time.Now())
		_ = c.out.SetReadDeadline(time.Now())
	})
	defer func() {
		if !cancelIO() {
			<-interrupted
		}
	}()

	data, stamps, err := c.readPacket(id)
	if err != nil || ctx.Err() != nil {
		c.disabled = true // A partial packet cannot be resumed on this stream.
		c.in.Close()
	}
	return data, stamps, err
}

func (c *residentCapture) readPacket(id string) ([]byte, []byte, error) {
	if c.pid == 0 {
		line, err := c.reader.ReadSlice('\n')
		if err != nil {
			return nil, nil, err
		}
		var ready struct {
			PID        int    `json:"pid"`
			StartTicks uint64 `json:"start_ticks"`
		}
		if json.Unmarshal(line, &ready) != nil || ready.PID < 1 || ready.StartTicks == 0 {
			return nil, nil, errors.New("resident helper identity unavailable")
		}
		c.pid, c.startTicks = ready.PID, ready.StartTicks
	}
	request := fmt.Sprintf("{\"request_id\":%q,\"generation\":%q,\"png\":true}\n", id, c.generation)
	if _, err := io.WriteString(c.in, request); err != nil {
		return nil, nil, err
	}
	var lengths [8]byte
	if _, err := io.ReadFull(c.reader, lengths[:]); err != nil {
		return nil, nil, err
	}
	size, stamps := int(binary.BigEndian.Uint32(lengths[:4])), int(binary.BigEndian.Uint32(lengths[4:]))
	if size < 0 || size > residentPacketLimit || stamps < 0 || stamps > 8192 {
		return nil, nil, errors.New("resident packet exceeds bounds")
	}
	data := make([]byte, size+stamps)
	_, err := io.ReadFull(c.reader, data)
	return data[:size], data[size:], err
}

func (c *residentCapture) frame(ctx context.Context, r *ProcessRunner, b Binding, origin, before uint64, clock func() uint64, trace *ObservationTrace) (NativeFrame, error) {
	switch {
	case c.binding.Surface.SurfaceID != b.Surface.SurfaceID || c.binding.Container != b.Container ||
		c.binding.RunID != b.RunID || c.binding.Window != b.Window || c.binding.FramesRoot != b.FramesRoot:
		return NativeFrame{}, errors.New("resident capture binding changed")
	case ctx.Err() != nil:
		return NativeFrame{}, ctx.Err()
	}
	select {
	case r.nativeGate <- struct{}{}:
		defer func() { <-r.nativeGate }()
	case <-ctx.Done():
		return NativeFrame{}, ctx.Err()
	}
	if err := r.validateStateDir(); err != nil {
		return NativeFrame{}, err
	}
	release, err := r.lockFrameControl()
	if err != nil {
		return NativeFrame{}, err
	}
	defer release()
	verifyWindow := func() error {
		window, xid, err := readResidentWindow(r.stateDir, b)
		if err != nil || xid != c.xid || window != c.window {
			c.disabled = true
			_ = c.in.Close()
			return errors.New("resident logical window changed")
		}
		return nil
	}
	if err := verifyWindow(); err != nil {
		return NativeFrame{}, err
	}
	c.request++
	request := strconv.FormatUint(c.request, 10)
	data, stamps, err := c.exchange(ctx, request)
	if err != nil {
		return NativeFrame{}, err
	}
	after := clock()
	header, payload, found := bytes.Cut(data, []byte{'\n'})
	var reply residentReply
	boot, ns := observationHostClock()
	if !found || len(header) > 4096 || json.Unmarshal(header, &reply) != nil ||
		reply.Error != "" || reply.ID != request || reply.Generation != c.generation || reply.Seq <= c.lastSeq ||
		reply.Domain != "CLOCK_MONOTONIC" || boot == "" || ns == "" || reply.Boot != boot || reply.Namespace != ns ||
		reply.Start < origin || reply.Start < before || reply.End <= reply.Start || reply.End > after ||
		reply.Pair < 216 || reply.Pair > len(payload) || reply.PNG < 1 || reply.PNG != len(payload)-reply.Pair {
		return NativeFrame{}, errors.New("resident capture reply refused")
	}
	pair, encoded := payload[:reply.Pair], payload[reply.Pair:]
	a, rest, ok := residentLeg(pair)
	win, tail, more := residentLeg(rest)
	if !ok || !more || len(tail) != 0 || !c.validGeometry(a, win) {
		return NativeFrame{}, errors.New("resident pair geometry or identity changed")
	}
	hash, err := residentPNGDigest(encoded, c.window.W, c.window.H)
	if err != nil || ctx.Err() != nil {
		return NativeFrame{}, errors.Join(err, ctx.Err())
	}
	if err := c.verifyPixels(a, win, hash); err != nil {
		return NativeFrame{}, err
	}
	if err := verifyWindow(); err != nil {
		return NativeFrame{}, err
	}
	c.lastSeq = reply.Seq
	return c.store(b, encoded, hash, reply, stamps, trace)
}

func residentLeg(pair []byte) (leg, rest []byte, valid bool) {
	if len(pair) < 8 {
		return nil, nil, false
	}
	n := binary.BigEndian.Uint64(pair[:8])
	if n < 100 || n > uint64(len(pair)-8) {
		return nil, nil, false
	}
	return pair[8 : 8+n], pair[8+n:], true
}

func (c *residentCapture) validGeometry(root, window []byte) bool {
	word := func(data []byte, i int) uint32 { return binary.BigEndian.Uint32(data[4*i:]) }
	size := word(window, 0)
	w := c.window
	return word(root, 1) == 7 && word(window, 1) == 7 &&
		size >= 100 && uint64(size) <= uint64(len(window)) &&
		string(window[100:size]) == "srf-fbread xid="+c.xid+"\x00" &&
		word(window, 4) == uint32(w.W) && word(window, 5) == uint32(w.H) &&
		word(window, 22) == uint32(w.X) && word(window, 23) == uint32(w.Y) &&
		uint64(w.X)+uint64(w.W) <= uint64(word(root, 4)) && uint64(w.Y)+uint64(w.H) <= uint64(word(root, 5))
}

func (c *residentCapture) verifyPixels(root, window []byte, pngHash string) error {
	for _, leg := range [][]byte{root, window} {
		if binary.BigEndian.Uint32(leg[56:]) != 0xff0000 ||
			binary.BigEndian.Uint32(leg[60:]) != 0xff00 ||
			binary.BigEndian.Uint32(leg[64:]) != 0xff {
			return errors.New("resident XWD color layout mismatch")
		}
	}
	desktop, width, height, err := DecodeHostWindowXWD(root)
	if err != nil {
		return err
	}
	w := c.window
	if w.X > width-w.W || w.Y > height-w.H {
		return errors.New("resident XWD crop outside desktop")
	}
	pixels, _, _, err := DecodeHostWindowXWD(window)
	if err != nil {
		return err
	}
	for y := range w.H {
		start := 3 * ((w.Y+y)*width + w.X)
		if !bytes.Equal(desktop[start:start+3*w.W], pixels[3*y*w.W:3*(y+1)*w.W]) {
			return errors.New("resident XWD pair pixels differ")
		}
	}
	digest := sha256.Sum256(pixels)
	if hex.EncodeToString(digest[:]) != pngHash {
		return errors.New("resident PNG differs from XWD pair")
	}
	return nil
}

func residentPNGDigest(encoded []byte, w, h int) (string, error) {
	cfg, err := png.DecodeConfig(bytes.NewReader(encoded))
	if err != nil || cfg.Width != w || cfg.Height != h {
		return "", errors.New("resident PNG geometry mismatch")
	}
	img, err := png.Decode(bytes.NewReader(encoded))
	if err != nil {
		return "", err
	}
	hsh := sha256.New()
	row := make([]byte, w*3)
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			r, g, b, a := img.At(x, y).RGBA()
			if a != 0xffff {
				return "", errors.New("resident PNG alpha mismatch")
			}
			row[3*x], row[3*x+1], row[3*x+2] = byte(r>>8), byte(g>>8), byte(b>>8)
		}
		_, _ = hsh.Write(row)
	}
	return hex.EncodeToString(hsh.Sum(nil)), nil
}

func (c *residentCapture) store(b Binding, encoded []byte, hash string, reply residentReply, stamps []byte, trace *ObservationTrace) (NativeFrame, error) {
	// The unbuffered handoff permits one publishing frame and one capture.
	if len(c.paths) >= 2 {
		old := c.paths[0]
		if err := c.root.Remove(old); err != nil && !errors.Is(err, os.ErrNotExist) {
			return NativeFrame{}, err
		}
		c.paths = c.paths[1:]
	}
	dir, err := filepath.Rel(c.root.Name(), b.FramesRoot)
	if err != nil {
		return NativeFrame{}, err
	}
	name := filepath.Join(dir, fmt.Sprintf("resident-%d-%d.png", c.pid, reply.Start))
	f, err := c.root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return NativeFrame{}, err
	}
	_, err = f.Write(encoded)
	if err := errors.Join(err, f.Close()); err != nil {
		_ = c.root.Remove(name)
		return NativeFrame{}, err
	}
	c.paths = append(c.paths, name)
	if trace != nil {
		trace.Route = "resident"
		c.markNative(trace, stamps, reply)
		trace.Mark("native_frame_linked", "", "")
	}
	w := c.window
	return NativeFrame{Path: filepath.Join(c.root.Name(), name), Seq: reply.Seq, SHA256RGB24: hash,
		Width: w.W, Height: w.H, CaptureMonoNS: reply.Start, Generation: b.Container, Window: &w}, nil
}

func (c *residentCapture) markNative(trace *ObservationTrace, stamps []byte, reply residentReply) {
	expected := []string{"native_geometry_begin", "native_pair_begin", "native_pair_end",
		"native_rgb_ready", "native_png_begin", "native_png_end"}
	lines := strings.Split(strings.TrimSuffix(string(stamps), "\n"), "\n")
	if len(lines) != len(expected) || reply.JoinID == "" {
		return
	}
	times := make([]int64, len(expected))
	last := reply.Start
	for i, line := range lines {
		var row struct {
			Stage      string `json:"stage"`
			Mono       uint64 `json:"monotonic_ns"`
			JoinID     string `json:"join_id"`
			RequestID  string `json:"request_id"`
			Generation string `json:"generation"`
			Boot       string `json:"boot_id"`
			Namespace  string `json:"time_namespace_id"`
			PID        int    `json:"pid"`
		}
		if json.Unmarshal([]byte(line), &row) != nil || row.Stage != expected[i] ||
			row.JoinID != reply.JoinID || row.RequestID != reply.ID || row.Generation != reply.Generation ||
			row.Boot != reply.Boot || row.Namespace != reply.Namespace || row.PID != c.pid ||
			row.Mono <= last || row.Mono >= reply.End {
			return
		}
		times[i], last = int64(row.Mono), row.Mono
	}
	trace.NativePID = c.pid
	for i, stage := range expected {
		trace.MarkNative(times[i], stage)
	}
}
