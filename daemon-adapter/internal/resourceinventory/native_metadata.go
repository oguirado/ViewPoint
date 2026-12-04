package resourceinventory

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"metaviewer/daemon-adapter/internal/cli"
)

type Mount struct {
	Source      string `json:"source"`
	Destination string `json:"destination"`
}
type NativeSnapshot struct {
	CID     string  `json:"id"`
	Name    string  `json:"name"`
	Image   string  `json:"image"`
	PID     uint64  `json:"pid"`
	Running bool    `json:"running"`
	Memory  uint64  `json:"memory"`
	Swap    uint64  `json:"swap"`
	Mounts  []Mount `json:"mounts"`
}

// Docker does not guarantee a stable order for the mount list on inspection.
func sameNativeSnapshot(a, b NativeSnapshot) bool {
	ordered := func(mounts []Mount) []Mount {
		mounts = slices.Clone(mounts)
		slices.SortFunc(mounts, func(a, b Mount) int {
			if byDestination := strings.Compare(a.Destination, b.Destination); byDestination != 0 {
				return byDestination
			}
			return strings.Compare(a.Source, b.Source)
		})
		return mounts
	}
	a.Mounts = ordered(a.Mounts)
	b.Mounts = ordered(b.Mounts)
	return same(a, b)
}

type NativePID struct {
	PID   uint64 `json:"pid"`
	Start uint64 `json:"start"`
}
type nativeObserver interface {
	Inspect(context.Context, string) (NativeSnapshot, error)
	Absent(context.Context, string) (bool, error)
	PID(uint64) (*NativePID, error)
}
type dockerObserver struct{}

const inspectTemplate = `{"id":{{json .Id}},"name":{{json .Name}},"image":{{json .Image}},"pid":{{.State.Pid}},"running":{{.State.Running}},"memory":{{.HostConfig.Memory}},"swap":{{.HostConfig.MemorySwap}},"mounts":[{{range $i,$m := .Mounts}}{{if $i}},{{end}}{"source":{{json $m.Source}},"destination":{{json $m.Destination}}}{{end}}]}`

type boundedBuffer struct{ bytes.Buffer }

func (b *boundedBuffer) Write(p []byte) (int, error) {
	if b.Len()+len(p) > 1<<20 {
		return 0, fail("Docker metadata bound")
	}
	return b.Buffer.Write(p)
}
func dockerMetadata(ctx context.Context, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/usr/bin/docker", append([]string{"--host", "unix:///var/run/docker.sock"}, args...)...)
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	var out boundedBuffer
	cmd.Stdout = &out
	cmd.Stderr = &boundedBuffer{}
	if e := cmd.Run(); e != nil {
		return nil, fail("Docker metadata unavailable")
	}
	return out.Bytes(), nil
}
func (dockerObserver) Inspect(ctx context.Context, name string) (NativeSnapshot, error) {
	var s NativeSnapshot
	b, e := dockerMetadata(ctx, "container", "inspect", "--format", inspectTemplate, name)
	if e != nil {
		return s, e
	}
	e = decode(bytes.TrimSpace(b), &s)
	return s, e
}
func (dockerObserver) Absent(ctx context.Context, cid string) (bool, error) {
	if !hexLen(cid, 64) {
		return false, fail("CID format")
	}
	b, e := dockerMetadata(ctx, "container", "ls", "--all", "--no-trunc", "--filter", "id="+cid, "--format", "{{.ID}}")
	if e != nil {
		return false, e
	}
	s := strings.TrimSpace(string(b))
	if s == "" {
		return true, nil
	}
	if s != cid {
		return false, fail("unexpected container inventory")
	}
	return false, nil
}
func (dockerObserver) PID(pid uint64) (*NativePID, error) { return readPID(pid) }
func readPID(pid uint64) (*NativePID, error) {
	if pid == 0 || pid > maxSafe {
		return nil, fail("PID bound")
	}
	b, e := os.ReadFile(filepath.Join("/proc", strconv.FormatUint(pid, 10), "stat"))
	if os.IsNotExist(e) {
		return nil, nil
	}
	if e != nil {
		return nil, e
	}
	s := string(b)
	at := strings.LastIndex(s, ") ")
	if at < 0 || !strings.HasPrefix(s, strconv.FormatUint(pid, 10)+" (") {
		return nil, fail("malformed proc stat")
	}
	f := strings.Fields(s[at+2:])
	if len(f) < 20 || !strings.Contains("RSDZTtXxKWPI", f[0]) {
		return nil, fail("malformed proc state")
	}
	start, e := strconv.ParseUint(f[19], 10, 64)
	if e != nil || start == 0 || start > maxSafe {
		return nil, fail("malformed process start")
	}
	return &NativePID{pid, start}, nil
}

type Graphical struct {
	producer    *Producer
	observer    nativeObserver
	payloadStat func(string) (os.FileInfo, error)
	relayStat   func(string, *syscall.Stat_t) error
	relays      sync.Map // inventory ID -> observed VM relay identity
}

func NewGraphicalFromEnv() (*Graphical, error) {
	p, e := OpenFromEnv("graphical")
	if e != nil || p == nil {
		return nil, e
	}
	return &Graphical{producer: p, observer: dockerObserver{}}, nil
}
func (g *Graphical) statPayload(path string) (os.FileInfo, error) {
	if g.payloadStat != nil {
		return g.payloadStat(path)
	}
	return os.Stat(path)
}

// The launcher owns these directories. Walk each component so a dangling
// alias cannot turn an unverified teardown into an absence observation.
func vmViewDirectory(root, container string) (string, error) {
	for _, part := range []string{"native-state", "view", container} {
		root = filepath.Join(root, part)
		info, err := os.Lstat(root)
		if err != nil {
			return "", err
		}
		st, ok := info.Sys().(*syscall.Stat_t)
		if !ok || info.Mode() != os.ModeDir|0700 || st.Uid != uint32(os.Geteuid()) {
			return "", fail("VM view directory custody")
		}
	}
	return root, nil
}

type vmRelayIdentity struct {
	bind   syscall.Stat_t
	socket syscall.Stat_t
}

func (g *Graphical) vmViewRelay(container string) (vmRelayIdentity, error) {
	var relay vmRelayIdentity
	dir, err := vmViewDirectory(g.producer.cfg.Root, container)
	if err != nil {
		return relay, err
	}
	lstat := g.relayStat
	if lstat == nil {
		lstat = syscall.Lstat
	}
	bind := filepath.Join(dir, "s")
	if err := lstat(bind, &relay.bind); err != nil || relay.bind.Mode != syscall.S_IFDIR|0700 ||
		relay.bind.Uid != uint32(os.Geteuid()) || relay.bind.Gid != uint32(os.Getegid()) {
		return relay, fail("VM view mount source custody")
	}
	// The private host relay belongs to the infrastructure principal. A
	// container's internal numeric UID is not a host access credential.
	if err := lstat(filepath.Join(bind, "xpra.sock"), &relay.socket); err != nil ||
		relay.socket.Mode != syscall.S_IFSOCK|0600 || relay.socket.Nlink != 1 ||
		relay.socket.Uid != uint32(os.Geteuid()) || relay.socket.Gid != uint32(os.Getegid()) {
		return relay, fail("VM Xpra relay socket unavailable or unsafe")
	}
	return relay, nil
}

func (g *Graphical) VerifyDeskRelay(id, container string) error {
	recorded, ok := g.relays.Load(id)
	if !ok {
		return cli.ErrDeskRelayChanged
	}
	want := recorded.(vmRelayIdentity)
	current, err := g.vmViewRelay(container)
	if err != nil || !statSame(want.bind, current.bind) || !statSame(want.socket, current.socket) {
		return cli.ErrDeskRelayChanged
	}
	return nil
}

func (g *Graphical) Pending(id, profile, kind, container string) error {
	c := g.producer.cfg
	expected := profile
	prefix := map[string]string{"vm": "srf-vm-", "browser": "srf-id-", "program": "srf-pg-"}[kind]
	if id == "" || !c.allowsProfile(kind, profile) || prefix == "" || container != prefix+expected || c.Images[kind] == "" {
		return fail("unconfigured native allocation")
	}
	payload := filepath.Join(c.Root, "store", "profiles", profile)
	if e := canonical(payload); e != nil {
		return e
	}
	s, e := g.statPayload(payload)
	if e != nil {
		return e
	}
	st, ok := s.Sys().(*syscall.Stat_t)
	if !ok || !s.IsDir() || st.Uid != 10001 || st.Gid != 10001 || s.Mode().Perm() != 0700 {
		return fail("payload inode custody")
	}
	return g.producer.Append("native_pending", id, map[string]any{"generation": id, "profile_id": profile, "native_kind": kind, "container_name": container, "image_id": c.Images[kind], "payload": payload, "payload_device": st.Dev, "payload_inode": st.Ino})
}
func (p *Producer) history() (History, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.closed || p.poisoned {
		return History{}, fail("producer fenced")
	}
	if e := lockBounded(p.lock); e != nil {
		return History{}, e
	}
	defer syscall.Flock(int(p.lock.Fd()), syscall.LOCK_UN)
	if e := p.checkRoot(); e != nil {
		return History{}, e
	}
	if _, e := p.journal.Seek(0, 0); e != nil {
		return History{}, e
	}
	raw, e := io.ReadAll(io.LimitReader(p.journal, maxJournal+1))
	if e != nil {
		return History{}, e
	}
	return parseHistory(p.cfg, raw, p.rootStat)
}
func (g *Graphical) Bound(ctx context.Context, id, container, run string) error {
	err := g.bind(ctx, id, container, run)
	if err != nil && !errors.Is(err, cli.ErrDeskRelayChanged) {
		_ = g.producer.Unknown(id)
	}
	return err
}
func (g *Graphical) bind(ctx context.Context, id, container, run string) error {
	h, e := g.producer.history()
	if e != nil {
		return e
	}
	r := h.Resources["graphical:"+id]
	if r == nil {
		return fail("unreserved native binding")
	}
	pending := object(r["pending"])
	if text(pending, "container_name") != container || run != container {
		return fail("returned native tuple")
	}
	statePath := filepath.Join(g.producer.cfg.Root, "native-state", container+".json")
	raw, e := readProtected(statePath, 65536, true)
	if e != nil {
		return e
	}
	var state map[string]any
	if e = decode(raw, &state); e != nil {
		return e
	}
	capsule, lease := object(state["Capsule"]), object(state["Lease"])
	kind := text(pending, "native_kind")
	if text(state, "kind") != kind || text(capsule, "kind") != kind || text(capsule, "container") != container || text(capsule, "run_id") != run || text(lease, "ProfileID") != text(pending, "profile_id") || text(lease, "Holder") != container {
		return fail("native state corroboration")
	}
	inspect, e := g.observer.Inspect(ctx, container)
	if e != nil {
		return e
	}
	if !hexLen(inspect.CID, 64) || inspect.Name != "/"+container || inspect.Image != text(pending, "image_id") || !inspect.Running || inspect.PID == 0 || inspect.Memory == 0 || inspect.Memory > 8<<30 || inspect.Swap != inspect.Memory {
		return fail("native Docker identity or limits")
	}
	if kind == "vm" && inspect.Memory != 8<<30 {
		return fail("VM memory limits")
	}
	payload := text(pending, "payload")
	view := filepath.Join(g.producer.cfg.Root, "native-state", "view", container, "s")
	mounted, viewMounted := false, false
	for _, m := range inspect.Mounts {
		switch m.Destination {
		case "/profile":
			if m.Source != payload || mounted {
				return fail("native payload mount")
			}
			mounted = true
		case "/srfview":
			if kind != "vm" {
				continue
			}
			if m.Source != view || viewMounted {
				return fail("VM view mount mismatch")
			}
			viewMounted = true
		default:
			if kind == "vm" {
				return fail("unexpected VM mount")
			}
		}
	}
	if !mounted {
		return fail("native payload absent")
	}
	var relay vmRelayIdentity
	var relayErr error
	if kind == "vm" {
		if !viewMounted {
			return fail("VM view mount absent")
		}
		relay, relayErr = g.vmViewRelay(container)
	}
	s, e := g.statPayload(payload)
	if e != nil {
		return e
	}
	st := s.Sys().(*syscall.Stat_t)
	dev, _ := number(pending["payload_device"])
	ino, _ := number(pending["payload_inode"])
	if st.Dev != dev || st.Ino != ino || st.Uid != 10001 || st.Gid != 10001 || s.Mode().Perm() != 0700 {
		return fail("payload changed")
	}
	pid, e := g.observer.PID(inspect.PID)
	if e != nil || pid == nil || pid.PID != inspect.PID || pid.Start == 0 {
		return fail("native process unobserved")
	}
	again, e := g.observer.Inspect(ctx, container)
	if e != nil || !sameNativeSnapshot(inspect, again) {
		return fail("native container changed")
	}
	now, e := g.observer.PID(pid.PID)
	if e != nil || now == nil || *now != *pid {
		return fail("native process changed")
	}
	raw2, e := readProtected(statePath, 65536, true)
	if e != nil || hash(raw) != hash(raw2) {
		return fail("native state changed")
	}
	if kind == "vm" {
		current, e := g.vmViewRelay(container)
		if e != nil || !statSame(relay.socket, current.socket) || !statSame(relay.bind, current.bind) {
			relayErr = cli.ErrDeskRelayChanged
		}
	}
	if err := g.producer.Append("native_bound", id, map[string]any{"container_name": container, "run_id": run, "cid": inspect.CID, "native_pid": pid, "native_state_path": statePath, "native_state_sha256": hash(raw)}); err != nil {
		return err
	}
	if kind == "vm" {
		// A proven native identity can be retired even when it never acquired
		// a usable relay. Such an identity never gets a dispatch pin.
		if relayErr != nil {
			return cli.ErrDeskRelayChanged
		}
		g.relays.Store(id, relay)
	}
	return nil
}

func (g *Graphical) DeskPresent(ctx context.Context, id, container string) (bool, error) {
	h, err := g.producer.history()
	if err != nil {
		return false, err
	}
	r := h.Resources["graphical:"+id]
	b := object(r["bound"])
	if r["closed"] != nil || text(object(r["pending"]), "native_kind") != "vm" ||
		text(b, "container_name") != container {
		return false, fail("VM cleanup lacks a bound identity")
	}
	absent, err := g.observer.Absent(ctx, text(b, "cid"))
	if err != nil || absent {
		return false, err
	}
	inspect, err := g.observer.Inspect(ctx, container)
	recorded := object(b["native_pid"])
	pid, _ := number(recorded["pid"])
	start, _ := number(recorded["start"])
	if err != nil || inspect.CID != text(b, "cid") || inspect.Name != "/"+container {
		return false, fail("VM cleanup container identity changed")
	}
	// A stopped container has no running PID. Its immutable CID still
	// establishes ownership of removal.
	if inspect.Running {
		current, e := g.observer.PID(inspect.PID)
		if e != nil || current == nil || current.PID != pid || current.Start != start {
			return false, fail("VM cleanup process identity changed")
		}
	}
	return true, nil
}
func (g *Graphical) Closed(ctx context.Context, id string) error {
	h, e := g.producer.history()
	if e != nil {
		return e
	}
	r := h.Resources["graphical:"+id]
	if r == nil || r["bound"] == nil {
		return fail("native closure lacks bound identity")
	}
	b := object(r["bound"])
	absent, e := g.observer.Absent(ctx, text(b, "cid"))
	if e != nil || !absent {
		_ = g.producer.Unknown(id)
		return fail("native CID closure unknown")
	}
	recorded := object(b["native_pid"])
	pid, _ := number(recorded["pid"])
	start, _ := number(recorded["start"])
	current, e := g.observer.PID(pid)
	if e != nil || current != nil && current.Start == start {
		_ = g.producer.Unknown(id)
		return fail("native PID closure unknown")
	}
	if _, e = os.Lstat(text(b, "native_state_path")); !os.IsNotExist(e) {
		_ = g.producer.Unknown(id)
		return fail("native state closure unknown")
	}
	if text(object(r["pending"]), "native_kind") == "vm" {
		if _, e = vmViewDirectory(g.producer.cfg.Root, text(b, "container_name")); !errors.Is(e, os.ErrNotExist) {
			_ = g.producer.Unknown(id)
			return fail("VM Xpra relay closure unknown")
		}
	}
	if err := g.producer.Append("native_closed", id, nil); err != nil {
		return err
	}
	g.relays.Delete(id)
	return nil
}
func (g *Graphical) Unknown(id string) error { return g.producer.Unknown(id) }
func (g *Graphical) Seal() error {
	if g == nil {
		return nil
	}
	return g.producer.Seal()
}
func (p *Producer) Actor() string { return p.cfg.Actor }
func (p *Producer) ServicePending(id, unit string) error {
	return p.Append("service_pending", id, map[string]any{"unit": unit})
}
func (p *Producer) ServiceBound(id, unit, invocation, group string, device, inode uint64, pid int, start string) error {
	n, e := strconv.ParseUint(start, 10, 64)
	if e != nil {
		return e
	}
	return p.Append("service_bound", id, map[string]any{"unit": unit, "invocation": invocation, "cgroup": group, "device": device, "inode": inode, "pid": pid, "start_ticks": n})
}
func (p *Producer) ServiceClosed(id string) error { return p.Append("service_closed", id, nil) }
