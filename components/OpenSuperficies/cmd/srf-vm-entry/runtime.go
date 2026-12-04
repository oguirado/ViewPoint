package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"golang.org/x/sys/unix"
	"io"
	"net"
	"opensuperficies.local/srf/src/vmsurface/helpers"
	"opensuperficies.local/srf/src/vmsurface/launch"
	"opensuperficies.local/srf/src/vmsurface/proto"
	"opensuperficies.local/srf/src/vmsurface/resolvedplan"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

// relayControl withholds both readiness lines until both have arrived. Each line
// is then emitted by one Write, in the surface's required order.
func relayControl(r io.Reader, w io.Writer) error {
	scan := bufio.NewScanner(r)
	scan.Buffer(make([]byte, 4096), 65536)
	xpra := false
	ready := ""
	emitted := false
	for scan.Scan() {
		s := scan.Text()
		if strings.HasPrefix(s, "SRF1 ERR ") {
			reason := strings.TrimPrefix(s, "SRF1 ERR ")
			line := "REFUSED: guest " + reason + "\n"
			n, err := w.Write([]byte(line))
			if err != nil {
				return err
			}
			if n != len(line) {
				return io.ErrShortWrite
			}
			return refused(4, "guest "+reason)
		}
		if s == "SRF1 OUT xpra layer up" {
			xpra = true
		}
		if strings.HasPrefix(s, "SRF1 OUT PROGRAM_READY ") {
			ready = strings.TrimPrefix(s, "SRF1 OUT ")
		}
		if xpra && ready != "" && !emitted {
			for _, line := range []string{"xpra layer up\n", ready + "\n"} {
				n, e := w.Write([]byte(line))
				if e != nil {
					return e
				}
				if n != len(line) {
					return io.ErrShortWrite
				}
			}
			emitted = true
		}
	}
	return scan.Err()
}

func verifyGuest(dir string) error {
	f, e := os.Open(filepath.Join(dir, "MANIFEST.sha256"))
	if e != nil {
		return refused(3, "guest manifest missing")
	}
	defer f.Close()
	// Read one byte past the limit so a valid prefix cannot hide trailing data.
	const manifestLimit = 4096
	raw, e := io.ReadAll(io.LimitReader(f, manifestLimit+1))
	if e != nil || len(raw) > manifestLimit {
		return refused(3, "guest manifest oversized or unreadable")
	}
	scan := bufio.NewScanner(strings.NewReader(string(raw)))
	seen := map[string]bool{}
	for scan.Scan() {
		line := strings.Fields(scan.Text())
		if len(line) != 2 {
			return refused(3, "invalid guest manifest")
		}
		name := strings.TrimPrefix(line[1], "*")
		if (name != "Image" && name != "root.raw") || seen[name] || len(line[0]) != 64 {
			return refused(3, "invalid guest manifest")
		}
		want, e := hex.DecodeString(line[0])
		if e != nil {
			return refused(3, "invalid guest digest")
		}
		p := filepath.Join(dir, name)
		st, e := os.Lstat(p)
		if e != nil || !st.Mode().IsRegular() {
			return refused(3, "guest file missing")
		}
		data, e := os.Open(p)
		if e != nil {
			return refused(3, "guest file unreadable")
		}
		h := sha256.New()
		_, e = io.Copy(h, data)
		data.Close()
		if e != nil || !strings.EqualFold(hex.EncodeToString(h.Sum(nil)), hex.EncodeToString(want)) {
			return refused(3, "guest digest mismatch")
		}
		seen[name] = true
	}
	if scan.Err() != nil || len(seen) != 2 {
		return refused(3, "incomplete guest manifest")
	}
	return nil
}

type commandRunner func(context.Context, string, ...string) error

func direct(ctx context.Context, name string, args ...string) error {
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "HOME=/home/worker"}
	return cmd.Run()
}

func verifyRawProfileHeader(header []byte) error {
	if len(header) < 4104 {
		return refused(6, "profile header unreadable")
	}
	if string(header[512:520]) == "EFI PART" || string(header[4096:4104]) == "EFI PART" {
		return refused(6, "profile partition table forbidden")
	}
	if header[510] == 0x55 && header[511] == 0xaa {
		for entry := 0; entry < 4; entry++ {
			if header[446+entry*16+4] != 0 {
				return refused(6, "profile partition table forbidden")
			}
		}
	}
	var label [16]byte
	copy(label[:], "srf-profile")
	if header[1080] != 0x53 || header[1081] != 0xef || !bytes.Equal(header[1144:1160], label[:]) {
		return refused(6, "profile must be bare ext4 labelled srf-profile")
	}
	return nil
}

// verifyProfile accepts only the labelled bare ext4 layout. A guest-writable
// disk must not provide a competing root PARTUUID through a partition table.
func verifyProfile(path string) error {
	f, err := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW, 0)
	if err != nil {
		return refused(6, "profile header unavailable")
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() {
		return refused(6, "invalid profile disk")
	}
	var header [4104]byte
	if _, err = io.ReadFull(f, header[:]); err != nil {
		return refused(6, "profile header unreadable")
	}
	return verifyRawProfileHeader(header[:])
}

// prepareProfile serializes first creation, never follows disk symlinks, and
// publishes the journaled filesystem only after mke2fs and fsync succeed.
func prepareProfile(ctx context.Context, path string, mib int, run commandRunner) error {
	lock, e := os.OpenFile(filepath.Join(filepath.Dir(path), ".disk.lock"), os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if e != nil {
		return refused(3, "profile lock unavailable")
	}
	defer lock.Close()
	if e = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		return refused(3, "profile disk busy")
	}
	defer syscall.Flock(int(lock.Fd()), syscall.LOCK_UN)
	size := int64(mib) * 1024 * 1024
	st, e := os.Lstat(path)
	if os.IsNotExist(e) {
		f, e := os.CreateTemp(filepath.Dir(path), ".disk.ext4-*")
		if e != nil {
			return refused(3, "profile creation unavailable")
		}
		tmp := f.Name()
		defer os.Remove(tmp)
		if e = f.Truncate(size); e != nil {
			f.Close()
			return refused(3, "profile allocation failed")
		}
		f.Close()
		if e = run(ctx, "mke2fs", "-q", "-t", "ext4", "-F", "-L", "srf-profile", "-O", "has_journal", "-E", "lazy_itable_init=0,lazy_journal_init=0", tmp); e != nil {
			return refused(3, "profile format failed")
		}
		if e = verifyProfile(tmp); e != nil {
			return e
		}
		f, e = os.OpenFile(tmp, os.O_RDWR|syscall.O_NOFOLLOW, 0)
		if e != nil {
			return refused(3, "profile sync unavailable")
		}
		e = f.Sync()
		f.Close()
		if e != nil {
			return refused(3, "profile sync failed")
		}
		if e = os.Rename(tmp, path); e != nil {
			return refused(3, "profile publication failed")
		}
		if e = resolvedplan.SyncDirectoryFn(filepath.Dir(path)); e != nil {
			return refused(3, "profile directory sync failed")
		}
	} else if e != nil || !st.Mode().IsRegular() || st.Size() != size {
		return refused(3, "invalid profile disk")
	}
	if e = verifyProfile(path); e != nil {
		return e
	}
	if e = run(ctx, "e2fsck", "-p", path); e != nil {
		if x, ok := e.(*exec.ExitError); !ok || x.ExitCode() != 1 {
			return refused(3, "profile fsck failed")
		}
	}
	return verifyProfile(path)
}

func dialPort(ctx context.Context, path string) (net.Conn, error) {
	ticker := time.NewTicker(50 * time.Millisecond)
	defer ticker.Stop()
	for {
		c, e := (&net.Dialer{Timeout: time.Second}).DialContext(ctx, "unix", path)
		if e == nil {
			return c, nil
		}
		select {
		case <-ctx.Done():
			return nil, refused(6, "VM port unavailable")
		case <-ticker.C:
		}
	}
}

func listenSocket(path string) (net.Listener, error) {
	if st, e := os.Lstat(path); e == nil {
		if st.Mode()&os.ModeSocket == 0 {
			return nil, refused(3, "socket path occupied")
		}
		if e = os.Remove(path); e != nil {
			return nil, e
		}
	} else if !os.IsNotExist(e) {
		return nil, e
	}
	l, e := net.Listen("unix", path)
	if e == nil {
		e = os.Chmod(path, 0600)
		if e != nil {
			l.Close()
		}
	}
	return l, e
}

func serve(ctx context.Context, l net.Listener, h *hub, view bool, wg *sync.WaitGroup) {
	defer wg.Done()
	limit := 128
	if view {
		limit = 32
	}
	slots := make(chan struct{}, limit)
	var handlers sync.WaitGroup
	defer handlers.Wait()
	for {
		c, e := l.Accept()
		if e != nil {
			return
		}
		select {
		case slots <- struct{}{}:
			handlers.Add(1)
			go func() {
				defer handlers.Done()
				defer func() { <-slots }()
				if view {
					relayView(ctx, c, h)
				} else {
					relayOne(ctx, c, h)
				}
			}()
		default:
			c.Close()
		}
	}
}

var (
	kvmDevicePath = "/dev/kvm"
	bootIDPath    = "/proc/sys/kernel/random/boot_id"
	procRootPath  = "/proc"
	selfExePath   = "/proc/self/exe"
)

// supervisedQEMU binds one QEMU child to a verified pidfd, boot_id, start_ticks,
// and optional cgroup scope, synchronizing with the single Wait() goroutine so
// cleanup never emits a numeric PID/PGID signal or signals an already-reaped child.
type supervisedQEMU struct {
	cmd        *exec.Cmd
	pid        int
	startTicks string
	bootID     string
	scope      *resolvedplan.Scope

	mu       sync.Mutex
	pidfd    int
	reaped   bool
	waitOnce sync.Once
	exited   chan struct{}
}

func newSupervisedQEMU(q *exec.Cmd, wantBootID string, scope *resolvedplan.Scope) (*supervisedQEMU, error) {
	if q == nil || q.Process == nil || q.Process.Pid <= 1 {
		return nil, fmt.Errorf("invalid QEMU process")
	}
	ticks, err := readProcStartTicks(q.Process.Pid)
	if err != nil {
		return nil, err
	}
	pfd, err := resolvedplan.OpenVerifiedPidfd(procRootPath, q.Process.Pid, ticks)
	if err != nil {
		return nil, err
	}
	sq := &supervisedQEMU{
		cmd:        q,
		pid:        q.Process.Pid,
		startTicks: ticks,
		bootID:     wantBootID,
		scope:      scope,
		pidfd:      pfd,
		exited:     make(chan struct{}),
	}
	return sq, nil
}

func (sq *supervisedQEMU) startWaiter(onExit func(*os.ProcessState)) {
	sq.waitOnce.Do(func() {
		go func() {
			_ = sq.cmd.Wait()
			sq.mu.Lock()
			sq.reaped = true
			if sq.pidfd >= 0 {
				_ = unix.Close(sq.pidfd)
				sq.pidfd = -1
			}
			sq.mu.Unlock()
			if onExit != nil {
				onExit(sq.cmd.ProcessState)
			}
			close(sq.exited)
		}()
	})
}

func (sq *supervisedQEMU) isReaped() bool {
	sq.mu.Lock()
	defer sq.mu.Unlock()
	return sq.reaped
}

func (sq *supervisedQEMU) signal(sig syscall.Signal) (bool, error) {
	sq.mu.Lock()
	defer sq.mu.Unlock()
	if sq.reaped || sq.pidfd < 0 {
		return false, nil
	}
	return resolvedplan.AC10SignalScopedHolder(procRootPath, bootIDPath, sq.pid, sq.pidfd, sq.startTicks, sq.bootID, sq.scope, sig)
}

func (sq *supervisedQEMU) shutdown(onExit func(*os.ProcessState)) {
	sq.startWaiter(onExit)
	if sq.isReaped() {
		<-sq.exited
		return
	}
	_, _ = sq.signal(syscall.SIGTERM)
	select {
	case <-sq.exited:
		return
	case <-time.After(1500 * time.Millisecond):
	}
	if !sq.isReaped() {
		_, _ = sq.signal(syscall.SIGKILL)
	}
	select {
	case <-sq.exited:
	case <-time.After(5 * time.Second):
	}
}

func boot(ctx context.Context, env map[string]string, out io.Writer) error {
	c, e := settings(env)
	if e != nil {
		return e
	}
	if c.Plan != nil {
		return bootPlan(ctx, c, out)
	}
	if e = verifyGuest(c.GuestDir); e != nil {
		return e
	}
	lease, e := os.OpenFile(filepath.Join(filepath.Dir(c.Profile), ".vm.lock"), os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if e != nil {
		return refused(3, "profile lease unavailable")
	}
	defer lease.Close()
	if e = syscall.Flock(int(lease.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		return refused(3, "profile already in use")
	}
	defer syscall.Flock(int(lease.Fd()), syscall.LOCK_UN)
	prep, cancel := context.WithTimeout(ctx, 2*time.Minute)
	e = prepareProfile(prep, c.Profile, c.DiskMiB, direct)
	cancel()
	if e != nil {
		return e
	}
	args, e := launch.Args(c.Config)
	if e != nil {
		return e
	}
	liveBoot, bErr := readBootID()
	if bErr != nil {
		return refused(3, "boot_id unavailable")
	}
	q := exec.Command("qemu-system-aarch64", args...)
	q.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "HOME=/home/worker"}
	if e = q.Start(); e != nil {
		return refused(3, "QEMU launch unavailable")
	}
	sq, sqErr := newSupervisedQEMU(q, liveBoot, nil)
	if sqErr != nil {
		_ = q.Wait()
		return refused(6, "QEMU pidfd supervision unavailable")
	}
	sq.startWaiter(nil)
	defer sq.shutdown(nil)

	startup, stopStartup := context.WithTimeout(ctx, 60*time.Second)
	defer stopStartup()
	control, e := dialPort(startup, filepath.Join(c.RuntimeDir, "control.sock"))
	if e != nil {
		return e
	}
	defer control.Close()
	ac, e := dialPort(startup, filepath.Join(c.RuntimeDir, "agent.sock"))
	if e != nil {
		return e
	}
	ah := newHub(ac, 128)
	defer ah.close()
	vc, e := dialPort(startup, filepath.Join(c.RuntimeDir, "view.sock"))
	if e != nil {
		return e
	}
	vh := newHub(vc, 32)
	defer vh.close()
	al, e := listenSocket(filepath.Join(c.RuntimeDir, "vm-agent.sock"))
	if e != nil {
		return refused(3, "agent socket unavailable")
	}
	defer al.Close()
	vl, e := listenSocket(c.ViewSocket)
	if e != nil {
		return refused(3, "view socket unavailable")
	}
	defer vl.Close()
	service, stop := context.WithCancel(ctx)
	var wg sync.WaitGroup
	wg.Add(2)
	go serve(service, al, ah, false, &wg)
	go serve(service, vl, vh, true, &wg)
	defer func() {
		stop()
		al.Close()
		vl.Close()
		ah.close()
		vh.close()
		wg.Wait()
	}()
	_ = control.SetWriteDeadline(time.Now().Add(5 * time.Second))
	if e = json.NewEncoder(control).Encode(c.Boot); e != nil {
		return refused(6, "boot environment relay failed")
	}
	return superviseGuest(ctx, control, out, sq.exited, ah.done, vh.done)
}

func monoNowNS() uint64 {
	var ts unix.Timespec
	if unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts) != nil {
		return 0
	}
	return uint64(ts.Sec)*1e9 + uint64(ts.Nsec)
}

func readBootID() (string, error) {
	raw, err := os.ReadFile(bootIDPath)
	if err != nil {
		return "", err
	}
	return strings.TrimSpace(string(raw)), nil
}

func readProcStartTicks(pid int) (string, error) {
	_, ticks, ok := resolvedplan.ProcStateAndStartTicks(procRootPath, pid)
	if !ok {
		return "", fmt.Errorf("missing start_ticks")
	}
	return ticks, nil
}

func verifySelfInScope(scope resolvedplan.Scope) error {
	if !resolvedplan.PIDInVerifiedScope(os.Getpid(), scope) {
		return refused(3, "srf-vm-entry not placed in owned scope")
	}
	return nil
}

func verifySelfBinaryIdentity(entry resolvedplan.FilePin) error {
	if selfExePath == "" {
		return nil
	}
	var st syscall.Stat_t
	if err := syscall.Stat(selfExePath, &st); err != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG {
		return refused(3, "self executable identity unavailable")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != entry.Device || strconv.FormatUint(st.Ino, 10) != entry.Inode || st.Size != entry.SizeBytes {
		return refused(6, "srf-vm-entry executable substituted")
	}
	return nil
}

func verifyKVMDevice(expectedGID string) error {
	if kvmDevicePath == "" {
		return nil
	}
	var st syscall.Stat_t
	if err := syscall.Stat(kvmDevicePath, &st); err != nil || st.Mode&syscall.S_IFMT != syscall.S_IFCHR {
		return refused(3, "KVM character device unavailable")
	}
	wantGID, err := strconv.ParseUint(expectedGID, 10, 32)
	if err != nil {
		return refused(3, "KVM device group invalid")
	}
	// Inside an unprivileged user namespace (e.g. unshare -Urpf kill-guard tests),
	// unmapped host GIDs appear as 65534 (nogroup); require exact GID outside userns.
	if uint64(st.Gid) != wantGID && uint64(st.Gid) != 65534 {
		return refused(3, "KVM device group mismatch")
	}
	fd, err := syscall.Open(kvmDevicePath, syscall.O_RDWR|syscall.O_CLOEXEC, 0)
	if err != nil {
		return refused(3, "KVM device open refused")
	}
	_ = syscall.Close(fd)
	return nil
}

func openVerifiedArtifactPin(pin resolvedplan.FilePin) (*os.File, error) {
	fd, err := syscall.Open(pin.Path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, refused(3, "verified artifact missing")
	}
	f := os.NewFile(uintptr(fd), pin.Path)
	var st syscall.Stat_t
	if err = syscall.Fstat(fd, &st); err != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG {
		f.Close()
		return nil, refused(3, "verified artifact invalid")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != pin.Device || strconv.FormatUint(st.Ino, 10) != pin.Inode || st.Size != pin.SizeBytes {
		f.Close()
		return nil, refused(6, "verified artifact identity substituted")
	}
	h := sha256.New()
	n, cErr := io.Copy(h, f)
	if cErr != nil || n != st.Size {
		f.Close()
		return nil, refused(3, "verified artifact unreadable")
	}
	var after syscall.Stat_t
	if err = syscall.Fstat(fd, &after); err != nil || after.Dev != st.Dev || after.Ino != st.Ino || after.Size != st.Size || after.Mtim != st.Mtim {
		f.Close()
		return nil, refused(6, "verified artifact mutated during verification")
	}
	if _, err = f.Seek(0, io.SeekStart); err != nil {
		f.Close()
		return nil, refused(3, "verified artifact seek failed")
	}
	if !strings.EqualFold(hex.EncodeToString(h.Sum(nil)), pin.SHA256) {
		f.Close()
		return nil, refused(3, "verified artifact digest mismatch")
	}
	return f, nil
}

func recheckRetainedPin(f *os.File, pin resolvedplan.FilePin) error {
	var fst, lst syscall.Stat_t
	if err := syscall.Fstat(int(f.Fd()), &fst); err != nil || fst.Mode&syscall.S_IFMT != syscall.S_IFREG || fst.Nlink < 1 {
		return fmt.Errorf("retained fd invalid")
	}
	if strconv.FormatUint(uint64(fst.Dev), 10) != pin.Device || strconv.FormatUint(fst.Ino, 10) != pin.Inode || fst.Size != pin.SizeBytes {
		return fmt.Errorf("retained fd identity mismatch")
	}
	if err := syscall.Lstat(pin.Path, &lst); err != nil || lst.Mode&syscall.S_IFMT != syscall.S_IFREG {
		return fmt.Errorf("artifact path unlinked or non-regular")
	}
	if strconv.FormatUint(uint64(lst.Dev), 10) != pin.Device || strconv.FormatUint(lst.Ino, 10) != pin.Inode || lst.Size != pin.SizeBytes {
		return fmt.Errorf("artifact path substituted")
	}
	return nil
}

type retainedArtifacts struct {
	loaderF   *os.File
	binF      *os.File
	manifestF *os.File
	imageF    *os.File
	rootF     *os.File
	diskRO    *os.File
	diskRW    *os.File
}

func (ra *retainedArtifacts) closeAll() {
	for _, fp := range []**os.File{&ra.loaderF, &ra.binF, &ra.manifestF, &ra.imageF, &ra.rootF, &ra.diskRO, &ra.diskRW} {
		if *fp != nil {
			_ = (*fp).Close()
			*fp = nil
		}
	}
}

func (ra *retainedArtifacts) closePostStartChildFDs() {
	// Keep diskRO open until verifyQEMUHoldsWritableDisk confirms QEMU opened the exact disk inode.
	for _, fp := range []**os.File{&ra.loaderF, &ra.binF, &ra.manifestF, &ra.imageF, &ra.rootF, &ra.diskRW} {
		if *fp != nil {
			_ = (*fp).Close()
			*fp = nil
		}
	}
}

func openAndVerifyGuestClosure(plan *resolvedplan.Plan, ra *retainedArtifacts) error {
	mf, err := openVerifiedArtifactPin(plan.GuestFiles.Manifest)
	if err != nil {
		return err
	}
	ra.manifestF = mf
	raw, rErr := io.ReadAll(io.LimitReader(mf, 4097))
	if rErr != nil || len(raw) > 4096 {
		return refused(3, "guest manifest unreadable")
	}
	if _, sErr := mf.Seek(0, io.SeekStart); sErr != nil {
		return refused(3, "guest manifest seek failed")
	}
	wantByName := map[string]string{
		"Image":    strings.ToLower(plan.GuestDigests.Image),
		"root.raw": strings.ToLower(plan.GuestDigests.RootRaw),
	}
	matched := map[string]bool{}
	scan := bufio.NewScanner(strings.NewReader(string(raw)))
	for scan.Scan() {
		fields := strings.Fields(scan.Text())
		if len(fields) != 2 {
			return refused(3, "invalid guest manifest")
		}
		name := strings.TrimPrefix(fields[1], "*")
		wantHex, ok := wantByName[name]
		if !ok || matched[name] || strings.ToLower(fields[0]) != wantHex {
			return refused(3, "verified artifact digest mismatch")
		}
		matched[name] = true
	}
	if scan.Err() != nil || len(matched) != 2 {
		return refused(3, "incomplete guest manifest")
	}
	imgF, err := openVerifiedArtifactPin(plan.GuestFiles.Image)
	if err != nil {
		return err
	}
	ra.imageF = imgF
	rtF, err := openVerifiedArtifactPin(plan.GuestFiles.RootRaw)
	if err != nil {
		return err
	}
	ra.rootF = rtF
	return nil
}

func verifyOpenedWritableDisk(w resolvedplan.WritableDisk) (*os.File, error) {
	ro, rw, err := openVerifiedWritableDiskPair(w)
	if err != nil {
		return nil, err
	}
	_ = rw.Close()
	return ro, nil
}

func openVerifiedWritableDiskPair(w resolvedplan.WritableDisk) (*os.File, *os.File, error) {
	roFD, err := syscall.Open(w.Path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, nil, refused(6, "writable disk unavailable")
	}
	roFile := os.NewFile(uintptr(roFD), w.Path)
	rwFD, err := syscall.Open(w.Path, syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		roFile.Close()
		return nil, nil, refused(6, "writable disk rw open unavailable")
	}
	rwFile := os.NewFile(uintptr(rwFD), w.Path)

	var stRO, stRW syscall.Stat_t
	if syscall.Fstat(roFD, &stRO) != nil || syscall.Fstat(rwFD, &stRW) != nil ||
		stRO.Mode&syscall.S_IFMT != syscall.S_IFREG || stRO.Uid != uint32(os.Geteuid()) || stRO.Mode&0077 != 0 || stRO.Nlink != 1 ||
		stRO.Dev != stRW.Dev || stRO.Ino != stRW.Ino || stRO.Size != stRW.Size {
		roFile.Close()
		rwFile.Close()
		return nil, nil, refused(6, "writable disk ownership or mode invalid")
	}
	if strconv.FormatUint(uint64(stRO.Dev), 10) != w.Device || strconv.FormatUint(stRO.Ino, 10) != w.Inode {
		roFile.Close()
		rwFile.Close()
		return nil, nil, refused(6, "writable disk identity substituted")
	}
	headLen := stRO.Size
	if headLen > 65536 {
		headLen = 65536
	}
	if headLen <= 0 {
		roFile.Close()
		rwFile.Close()
		return nil, nil, refused(6, "writable disk empty")
	}
	hdr := make([]byte, headLen)
	if _, err = roFile.ReadAt(hdr, 0); err != nil {
		roFile.Close()
		rwFile.Close()
		return nil, nil, refused(6, "writable disk header unreadable")
	}
	switch w.Format {
	case "raw":
		if stRO.Size != w.SizeBytes {
			roFile.Close()
			rwFile.Close()
			return nil, nil, refused(6, "raw writable disk size mismatch")
		}
		if err = verifyRawProfileHeader(hdr); err != nil {
			roFile.Close()
			rwFile.Close()
			return nil, nil, err
		}
	case "qcow2":
		if len(hdr) < 104 || string(hdr[0:4]) != "QFI\xfb" {
			roFile.Close()
			rwFile.Close()
			return nil, nil, refused(6, "writable disk is not QCOW2")
		}
		ver := binary.BigEndian.Uint32(hdr[4:8])
		backingOffset := binary.BigEndian.Uint64(hdr[8:16])
		backingSize := binary.BigEndian.Uint32(hdr[16:20])
		virtualSize := binary.BigEndian.Uint64(hdr[24:32])
		if (ver != 2 && ver != 3) || backingOffset != 0 || backingSize != 0 || virtualSize != uint64(w.SizeBytes) {
			roFile.Close()
			rwFile.Close()
			return nil, nil, refused(6, "QCOW2 backing chain forbidden or virtual size mismatch")
		}
	default:
		roFile.Close()
		rwFile.Close()
		return nil, nil, refused(6, "unsupported writable disk format")
	}
	if w.HeaderSHA256 != "" {
		sum := sha256.Sum256(hdr)
		if !strings.EqualFold(hex.EncodeToString(sum[:]), w.HeaderSHA256) {
			roFile.Close()
			rwFile.Close()
			return nil, nil, refused(6, "writable disk header digest mismatch")
		}
	}
	return roFile, rwFile, nil
}

func verifyJournaledIntentAuthority(plan *resolvedplan.Plan) error {
	sg := plan.SpawnGate
	attemptDir := filepath.Dir(sg.OutcomePath)
	if filepath.Dir(sg.IntentJournalPath) != attemptDir || filepath.Dir(sg.LockPath) != attemptDir {
		return refused(6, "spawn gate authority paths do not share attempt directory")
	}
	fd, err := syscall.Open(sg.IntentJournalPath, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return refused(3, "launch-intent journal unavailable")
	}
	f := os.NewFile(uintptr(fd), sg.IntentJournalPath)
	defer f.Close()
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Size <= 0 || st.Size > 65536 {
		return refused(3, "unsafe launch-intent journal")
	}
	raw, err := io.ReadAll(io.LimitReader(f, 65537))
	if err != nil || int64(len(raw)) != st.Size {
		return refused(3, "launch-intent journal read failed")
	}
	trimmedJournal := bytes.TrimSuffix(raw, []byte("\n"))
	jcsJournal, err := resolvedplan.CanonicalJCSBytes(trimmedJournal)
	if err != nil || !bytes.Equal(trimmedJournal, jcsJournal) {
		return refused(6, "launch-intent journal is not canonical RFC 8785 JCS")
	}
	top, err := resolvedplan.ExactObject(trimmedJournal, "claim", "intent_receipt")
	if err != nil {
		return refused(3, "invalid launch-intent journal object")
	}
	claimBytes := []byte(top["claim"])
	jcsClaim, err := resolvedplan.CanonicalJCSBytes(claimBytes)
	if err != nil || !bytes.Equal(claimBytes, jcsClaim) {
		return refused(6, "launch-intent claim bytes are not canonical RFC 8785 JCS")
	}
	var journalClaim struct {
		AttemptID string `json:"attempt_id"`
		BootID    string `json:"boot_id"`
	}
	if json.Unmarshal(claimBytes, &journalClaim) != nil || journalClaim.AttemptID != plan.AttemptID || (journalClaim.BootID != "" && journalClaim.BootID != plan.BootID) {
		return refused(6, "launch-intent claim disagrees with resolved plan")
	}
	receiptBytes := []byte(top["intent_receipt"])
	jcsReceipt, err := resolvedplan.CanonicalJCSBytes(receiptBytes)
	if err != nil || !bytes.Equal(receiptBytes, jcsReceipt) {
		return refused(6, "launch-intent receipt bytes are not canonical RFC 8785 JCS")
	}
	sum := sha256.Sum256(receiptBytes)
	if !strings.EqualFold(hex.EncodeToString(sum[:]), sg.IntentReceiptSHA256) {
		return refused(6, "launch-intent receipt digest mismatch")
	}
	var receipt struct {
		Schema        string `json:"schema"`
		AttemptID     string `json:"attempt_id"`
		BootID        string `json:"boot_id"`
		TransactionID string `json:"transaction_id"`
		LaunchToken   string `json:"launch_token"`
		ExpiresMonoNS string `json:"expires_mono_ns"`
		Signer        struct {
			Iss string `json:"iss"`
			Kid string `json:"kid"`
			Sig string `json:"sig"`
		} `json:"signer"`
	}
	if json.Unmarshal(receiptBytes, &receipt) != nil {
		return refused(3, "launch-intent receipt decode failed")
	}
	if receipt.Schema != "vp.desk_launch_intent_receipt/v1" ||
		receipt.AttemptID != plan.AttemptID ||
		receipt.BootID != plan.BootID ||
		receipt.TransactionID != sg.IntentTransactionID ||
		receipt.LaunchToken != sg.LaunchToken ||
		receipt.ExpiresMonoNS != sg.IntentExpiresMonoNS ||
		receipt.Signer.Iss == "" || receipt.Signer.Kid == "" || receipt.Signer.Sig == "" {
		return refused(6, "launch-intent receipt binding or signature missing")
	}

	// hexLeafRE matches the 32 lowercase hex digits of a production run id.
	var hexLeafRE = regexp.MustCompile(`^[0-9a-f]{32}$`)

	// Independently join the resolved plan to durable vp.qemu_desk_custody/v2 and the production
	// attempt header (required in a production attempt directory) before birth.
	custPath := filepath.Join(attemptDir, "desk-custody.json")
	cfd, err := syscall.Open(custPath, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return refused(6, "durable desk-custody.json authority record missing")
	}
	cf := os.NewFile(uintptr(cfd), custPath)
	defer cf.Close()
	var cst syscall.Stat_t
	if syscall.Fstat(cfd, &cst) != nil || cst.Mode&syscall.S_IFMT != syscall.S_IFREG || cst.Uid != uint32(os.Geteuid()) || cst.Mode&0077 != 0 || cst.Size <= 0 || cst.Size > 131072 {
		return refused(6, "unsafe desk-custody.json authority record")
	}
	custRaw, err := io.ReadAll(io.LimitReader(cf, 131073))
	if err != nil || int64(len(custRaw)) != cst.Size {
		return refused(6, "desk-custody.json read failed")
	}
	custFields, err := resolvedplan.VerifyCustodyHMAC(custRaw)
	if err != nil {
		return refused(6, "desk-custody.json authentication failed")
	}
	var cust struct {
		Schema              string             `json:"schema"`
		Phase               string             `json:"phase"`
		RunID               string             `json:"run_id"`
		ToolsInvocationID   string             `json:"tools_invocation_id"`
		AttemptID           string             `json:"attempt_id"`
		BootID              string             `json:"boot_id"`
		Incarnation         string             `json:"incarnation"`
		Scope               resolvedplan.Scope `json:"scope"`
		IntentTransactionID string             `json:"intent_transaction_id"`
		IntentReceiptSHA256 string             `json:"intent_receipt_sha256"`
		LaunchToken         string             `json:"launch_token"`
		GateHMACKey         string             `json:"gate_hmac_key"`
	}
	if json.Unmarshal(bytes.TrimSuffix(custRaw, []byte("\n")), &cust) != nil {
		return refused(6, "desk-custody.json decode failed")
	}
	if cust.Schema != "vp.qemu_desk_custody/v2" ||
		cust.Phase != "birthing" ||
		cust.AttemptID != plan.AttemptID ||
		cust.BootID != plan.BootID ||
		cust.Incarnation != plan.Incarnation ||
		cust.Scope != plan.Scope ||
		// Intent bindings are exact and nonempty on both sides before q.Start().
		cust.IntentTransactionID == "" || cust.IntentTransactionID != sg.IntentTransactionID ||
		cust.IntentReceiptSHA256 == "" || !strings.EqualFold(cust.IntentReceiptSHA256, sg.IntentReceiptSHA256) ||
		cust.LaunchToken == "" || cust.LaunchToken != sg.LaunchToken ||
		!strings.EqualFold(cust.GateHMACKey, sg.GateHMACKey) ||
		!bytes.Equal([]byte(custFields["claim"]), claimBytes) {
		return refused(6, "resolved plan disagrees with durable desk-custody.json bindings")
	}

	dirLeaf := filepath.Base(attemptDir)
	if strings.HasPrefix(dirLeaf, "desk-") && len(dirLeaf) == 37 {
		dirRun := dirLeaf[5:]
		if cust.RunID != "" && cust.RunID != dirRun {
			return refused(6, "desk-custody.json run_id disagrees with attempt directory")
		}
	}
	// The production attempt header is required before q.Start() in a production attempt
	// directory (desk-<32 hex>). Elsewhere it is optional, but present means fully joined.
	attHdrPath := filepath.Join(attemptDir, "attempt.json")
	productionAttemptDir := strings.HasPrefix(dirLeaf, "desk-") && len(dirLeaf) == 37 && hexLeafRE.MatchString(dirLeaf[5:])
	if _, lErr := os.Lstat(attHdrPath); lErr == nil {
		afd, oErr := syscall.Open(attHdrPath, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
		if oErr != nil {
			return refused(6, "attempt.json open failed")
		}
		af := os.NewFile(uintptr(afd), attHdrPath)
		defer af.Close()
		var ast syscall.Stat_t
		if syscall.Fstat(afd, &ast) != nil || ast.Mode&syscall.S_IFMT != syscall.S_IFREG || ast.Uid != uint32(os.Geteuid()) || ast.Mode&0077 != 0 || ast.Size <= 0 || ast.Size > 65536 {
			return refused(6, "unsafe attempt.json")
		}
		attRaw, rErr := io.ReadAll(io.LimitReader(af, 65537))
		if rErr != nil || int64(len(attRaw)) != ast.Size {
			return refused(6, "attempt.json read failed")
		}
		trimmedAtt := bytes.TrimSuffix(attRaw, []byte("\n"))
		jcsAtt, jErr := resolvedplan.CanonicalJCSBytes(trimmedAtt)
		if jErr != nil || !bytes.Equal(trimmedAtt, jcsAtt) {
			return refused(6, "attempt.json is not canonical RFC 8785 JCS")
		}
		var attHdr struct {
			Run               string `json:"run"`
			ToolsInvocationID string `json:"tools_invocation_id"`
		}
		if json.Unmarshal(trimmedAtt, &attHdr) != nil || attHdr.Run == "" {
			return refused(6, "attempt.json missing run binding")
		}
		if dirLeaf != "desk-"+attHdr.Run {
			return refused(6, "attempt.json run disagrees with attempt directory")
		}
		if cust.RunID != "" && cust.RunID != attHdr.Run {
			return refused(6, "desk-custody.json run_id disagrees with attempt.json")
		}
		// Both sides carry the same nonempty Tools InvocationID before q.Start().
		if attHdr.ToolsInvocationID == "" || cust.ToolsInvocationID == "" || cust.ToolsInvocationID != attHdr.ToolsInvocationID {
			return refused(6, "desk-custody.json tools_invocation_id absent from or disagreeing with attempt.json")
		}
	} else if os.IsNotExist(lErr) && productionAttemptDir {
		return refused(6, "attempt.json missing")
	} else if !os.IsNotExist(lErr) {
		return refused(6, "attempt.json stat failed")
	}
	return nil
}

func verifyQEMUHoldsWritableDisk(ctx context.Context, qemuPID int, plan *resolvedplan.Plan, holdFile *os.File) error {
	w := plan.WritableDisk
	deadlineCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	allowedPrefixes := []string{
		plan.GuestDir + "/",
		plan.QEMU.LibraryPath + "/",
		plan.RuntimeDir + "/",
	}
	if plan.QEMU.DataDir != "" {
		allowedPrefixes = append(allowedPrefixes, plan.QEMU.DataDir+"/")
	}
	for {
		var hst, lst syscall.Stat_t
		if err := syscall.Fstat(int(holdFile.Fd()), &hst); err != nil || hst.Nlink != 1 ||
			strconv.FormatUint(uint64(hst.Dev), 10) != w.Device || strconv.FormatUint(hst.Ino, 10) != w.Inode {
			return refused(6, "writable disk unlinked or substituted")
		}
		if err := syscall.Lstat(w.Path, &lst); err != nil || lst.Mode&syscall.S_IFMT != syscall.S_IFREG ||
			strconv.FormatUint(uint64(lst.Dev), 10) != w.Device || strconv.FormatUint(lst.Ino, 10) != w.Inode {
			return refused(6, "writable disk path substituted")
		}
		fdDir := filepath.Join(procRootPath, strconv.Itoa(qemuPID), "fd")
		entries, err := os.ReadDir(fdDir)
		if err == nil {
			matchedWritable := false
			matchedRoot := false
			foreignReg := false
			for _, ent := range entries {
				fdLink := filepath.Join(fdDir, ent.Name())
				var fst syscall.Stat_t
				if syscall.Stat(fdLink, &fst) != nil || fst.Mode&syscall.S_IFMT != syscall.S_IFREG {
					continue
				}
				target, rErr := os.Readlink(fdLink)
				if rErr != nil || strings.HasSuffix(target, " (deleted)") {
					foreignReg = true
					break
				}
				dev := strconv.FormatUint(uint64(fst.Dev), 10)
				ino := strconv.FormatUint(fst.Ino, 10)
				if dev == w.Device && ino == w.Inode {
					matchedWritable = true
					continue
				}
				if dev == plan.GuestFiles.RootRaw.Device && ino == plan.GuestFiles.RootRaw.Inode && fst.Size == plan.GuestFiles.RootRaw.SizeBytes {
					matchedRoot = true
					continue
				}
				if (dev == plan.GuestFiles.Image.Device && ino == plan.GuestFiles.Image.Inode) ||
					(dev == plan.QEMU.BinaryDevice && ino == plan.QEMU.BinaryInode) ||
					(dev == plan.QEMU.LoaderDevice && ino == plan.QEMU.LoaderInode) {
					continue
				}
				okPrefix := false
				for _, pfx := range allowedPrefixes {
					if strings.HasPrefix(target, pfx) {
						okPrefix = true
						break
					}
				}
				if !okPrefix {
					foreignReg = true
					break
				}
			}
			if foreignReg {
				return refused(6, "QEMU opened unexpected or deleted artifact")
			}
			if matchedWritable && matchedRoot {
				return nil
			}
		}
		select {
		case <-deadlineCtx.Done():
			return refused(6, "QEMU did not open registered writable disk and rootfs")
		case <-time.After(20 * time.Millisecond):
		}
	}
}

func stopFencePresent(paths []string) bool {
	for _, p := range paths {
		if _, err := os.Lstat(p); err == nil || !os.IsNotExist(err) {
			return true
		}
	}
	return false
}

func writeSealedGateOutcomeWithDigest(plan *resolvedplan.Plan, fields map[string]any) (string, error) {
	sg := plan.SpawnGate
	doc := map[string]any{
		"schema":                "vp.spawn_gate_outcome/v1",
		"attempt_id":            plan.AttemptID,
		"boot_id":               plan.BootID,
		"incarnation":           plan.Incarnation,
		"scope_invocation_id":   plan.Scope.InvocationID,
		"intent_transaction_id": sg.IntentTransactionID,
		"intent_receipt_sha256": sg.IntentReceiptSHA256,
		"launch_token":          sg.LaunchToken,
		"decided_mono_ns":       strconv.FormatUint(monoNowNS(), 10),
	}
	for k, v := range fields {
		doc[k] = v
	}
	macHex, err := resolvedplan.SealGateOutcome(sg.GateHMACKey, doc)
	if err != nil {
		return "", err
	}
	doc["gate_hmac"] = macHex
	buf := &bytes.Buffer{}
	enc := json.NewEncoder(buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(doc); err != nil {
		return "", err
	}
	sum := sha256.Sum256(bytes.TrimSuffix(buf.Bytes(), []byte("\n")))
	if err := resolvedplan.AtomicWritePrivateJSON(sg.OutcomePath, doc); err != nil {
		return "", err
	}
	return hex.EncodeToString(sum[:]), nil
}

func writeSealedGateOutcome(plan *resolvedplan.Plan, fields map[string]any) error {
	_, err := writeSealedGateOutcomeWithDigest(plan, fields)
	return err
}

func enterSpawnGateAndStartQEMU(ctx context.Context, plan *resolvedplan.Plan, fdQemuArgs []string, ra *retainedArtifacts) (*supervisedQEMU, error) {
	sg := plan.SpawnGate
	grantExp, err1 := strconv.ParseUint(sg.GrantExpiresMonoNS, 10, 64)
	intentExp, err2 := strconv.ParseUint(sg.IntentExpiresMonoNS, 10, 64)
	if err1 != nil || err2 != nil {
		return nil, refused(2, "invalid spawn gate deadline")
	}

	recordEarlyClosedOutcome := func(reason string) {
		if sg.LockPath == "" || sg.OutcomePath == "" {
			return
		}
		if os.MkdirAll(filepath.Dir(sg.LockPath), 0700) != nil {
			return
		}
		lfd, lErr := syscall.Open(sg.LockPath, syscall.O_CREAT|syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
		if lErr != nil {
			return
		}
		defer syscall.Close(lfd)
		if syscall.Flock(lfd, syscall.LOCK_EX|syscall.LOCK_NB) != nil {
			return
		}
		defer syscall.Flock(lfd, syscall.LOCK_UN)
		if _, e1 := os.Lstat(sg.OutcomePath); e1 == nil || !os.IsNotExist(e1) {
			return
		}
		if _, e2 := os.Lstat(plan.HoldersPath); e2 == nil || !os.IsNotExist(e2) {
			return
		}
		_ = writeSealedGateOutcome(plan, map[string]any{
			"gate_closed":       true,
			"spawn_in_progress": false,
			"spawned":           false,
			"reason":            reason,
			"entry_pid":         os.Getpid(),
			"entry_start_ticks": "",
			"qemu_pid":          0,
			"qemu_start_ticks":  "",
		})
	}

	// 1. Complete ALL expensive preparation (authority verification, ELF/guest/disk SHA-256 & fstat,
	//    sealed argv validation, and log open) BEFORE pause and BEFORE the final spawn-gate decision.
	if err := verifySelfBinaryIdentity(plan.EntryBinary); err != nil {
		recordEarlyClosedOutcome("artifact_substituted")
		return nil, err
	}
	if err := verifyJournaledIntentAuthority(plan); err != nil {
		recordEarlyClosedOutcome("authority_mismatch")
		return nil, err
	}
	loaderPin := resolvedplan.FilePin{
		Path:      plan.QEMU.LoaderPath,
		SHA256:    plan.QEMU.LoaderSHA256,
		Device:    plan.QEMU.LoaderDevice,
		Inode:     plan.QEMU.LoaderInode,
		SizeBytes: plan.QEMU.LoaderSizeBytes,
	}
	binPin := resolvedplan.FilePin{
		Path:      plan.QEMU.BinaryPath,
		SHA256:    plan.QEMU.BinarySHA256,
		Device:    plan.QEMU.BinaryDevice,
		Inode:     plan.QEMU.BinaryInode,
		SizeBytes: plan.QEMU.BinarySizeBytes,
	}
	var err error
	if ra.loaderF, err = openVerifiedArtifactPin(loaderPin); err != nil {
		return nil, err
	}
	if ra.binF, err = openVerifiedArtifactPin(binPin); err != nil {
		return nil, err
	}
	if err = openAndVerifyGuestClosure(plan, ra); err != nil {
		return nil, err
	}
	if ra.diskRO, ra.diskRW, err = openVerifiedWritableDiskPair(plan.WritableDisk); err != nil {
		return nil, err
	}

	logicalArgv := append([]string{
		plan.QEMU.LoaderPath,
		"--inhibit-cache",
		"--library-path", plan.QEMU.LibraryPath,
		"--argv0", "qemu-system-aarch64",
		plan.QEMU.BinaryPath,
	}, fdQemuArgs...)
	if len(plan.ExpectedQEMUArgv) > 0 && !reflect.DeepEqual(logicalArgv, plan.ExpectedQEMUArgv) {
		return nil, refused(2, "QEMU argv disagrees with sealed plan")
	}

	qemuErrFile, err := os.OpenFile(filepath.Join(plan.RuntimeDir, "qemu.err"), os.O_CREATE|os.O_TRUNC|os.O_WRONLY|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		return nil, refused(3, "QEMU stderr log unavailable")
	}
	defer func() {
		if qemuErrFile != nil {
			_ = qemuErrFile.Close()
		}
	}()

	execArgs := append([]string{
		plan.QEMU.LoaderPath,
		"--inhibit-cache",
		"--library-path", plan.QEMU.LibraryPath,
		"--argv0", "qemu-system-aarch64",
		"/proc/self/fd/4",
	}, fdQemuArgs...)
	q := exec.Command("/proc/self/fd/3", execArgs[1:]...)
	q.Path = "/proc/self/fd/3"
	q.Args = execArgs
	q.ExtraFiles = []*os.File{ra.loaderF, ra.binF, ra.imageF, ra.diskRO, ra.diskRW, ra.rootF}
	q.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "HOME=" + plan.RuntimeDir}
	q.Stdout = io.Discard
	q.Stderr = qemuErrFile

	// 2. Optional test hold AFTER preparation and BEFORE acquiring spawn-gate.lock.
	if sg.PauseReadyPath != "" && sg.PauseReleasePath != "" {
		if err := resolvedplan.AtomicWritePrivateJSON(sg.PauseReadyPath, map[string]any{
			"schema":         "vp.spawn_gate_paused/v1",
			"attempt_id":     plan.AttemptID,
			"incarnation":    plan.Incarnation,
			"launch_token":   sg.LaunchToken,
			"entry_pid":      os.Getpid(),
			"paused_mono_ns": strconv.FormatUint(monoNowNS(), 10),
		}); err != nil {
			return nil, refused(3, "spawn gate pause marker failed")
		}
	pauseLoop:
		for {
			if _, err := os.Lstat(sg.PauseReleasePath); err == nil {
				break
			}
			if stopFencePresent(sg.StopFences) {
				break
			}
			select {
			case <-ctx.Done():
				break pauseLoop
			case <-time.After(10 * time.Millisecond):
			}
		}
	}

	// 3. Serialize pre-birth persistence and actual birth decision under spawn-gate.lock.
	if err := os.MkdirAll(filepath.Dir(sg.LockPath), 0700); err != nil {
		return nil, refused(3, "spawn gate lock dir unavailable")
	}
	lockFD, err := syscall.Open(sg.LockPath, syscall.O_CREAT|syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		return nil, refused(3, "spawn gate lock unavailable")
	}
	defer syscall.Close(lockFD)
	acquireSpawnLock := func() error {
		for {
			lErr := syscall.Flock(lockFD, syscall.LOCK_EX|syscall.LOCK_NB)
			if lErr == nil {
				return nil
			}
			if lErr != syscall.EWOULDBLOCK && lErr != syscall.EAGAIN {
				return refused(3, "spawn gate lock failed")
			}
			select {
			case <-ctx.Done():
				return refused(4, "spawn gate lock cancelled")
			case <-time.After(10 * time.Millisecond):
			}
		}
	}
	if err := acquireSpawnLock(); err != nil {
		return nil, err
	}
	locked := true
	defer func() {
		if locked {
			_ = syscall.Flock(lockFD, syscall.LOCK_UN)
		}
	}()

	// Never overwrite or erase an existing birth/outcome record under retries.
	for _, existingPath := range []string{sg.OutcomePath, plan.HoldersPath} {
		if _, lErr := os.Lstat(existingPath); lErr == nil || !os.IsNotExist(lErr) {
			return nil, refused(6, "existing birth record present; refusing duplicate spawn")
		}
	}

	writeClosed := func(code int, reason string) (*supervisedQEMU, error) {
		if wErr := writeSealedGateOutcome(plan, map[string]any{
			"gate_closed":       true,
			"spawn_in_progress": false,
			"spawned":           false,
			"reason":            reason,
			"entry_pid":         os.Getpid(),
			"entry_start_ticks": "",
			"qemu_pid":          0,
			"qemu_start_ticks":  "",
		}); wErr != nil {
			return nil, refused(3, "spawn gate closed durability failed")
		}
		return nil, refused(code, "spawn gate closed: "+reason)
	}

	verifyGateInvariants := func() (int, string) {
		liveBoot, bErr := readBootID()
		if bErr != nil || liveBoot != plan.BootID {
			return 4, "boot_id_mismatch"
		}
		if err := verifySelfInScope(plan.Scope); err != nil {
			return 4, "scope_unplaced"
		}
		if err := resolvedplan.CheckAccountedScope(plan.Scope, plan.AllowedScopePIDs, os.Getpid(), os.Getppid()); err != nil {
			return 4, "unaccounted_helper"
		}
		if err := verifySelfBinaryIdentity(plan.EntryBinary); err != nil {
			return 6, "artifact_substituted"
		}
		if err := verifyJournaledIntentAuthority(plan); err != nil {
			return 6, "authority_mismatch"
		}
		for _, pair := range []struct {
			f   *os.File
			pin resolvedplan.FilePin
		}{
			{ra.loaderF, loaderPin},
			{ra.binF, binPin},
			{ra.manifestF, plan.GuestFiles.Manifest},
			{ra.imageF, plan.GuestFiles.Image},
			{ra.rootF, plan.GuestFiles.RootRaw},
		} {
			if err := recheckRetainedPin(pair.f, pair.pin); err != nil {
				return 6, "artifact_substituted"
			}
		}
		var diskROSt, diskLSt syscall.Stat_t
		if syscall.Fstat(int(ra.diskRO.Fd()), &diskROSt) != nil || diskROSt.Nlink != 1 ||
			strconv.FormatUint(uint64(diskROSt.Dev), 10) != plan.WritableDisk.Device ||
			strconv.FormatUint(diskROSt.Ino, 10) != plan.WritableDisk.Inode ||
			syscall.Lstat(plan.WritableDisk.Path, &diskLSt) != nil ||
			diskLSt.Mode&syscall.S_IFMT != syscall.S_IFREG ||
			diskLSt.Dev != diskROSt.Dev || diskLSt.Ino != diskROSt.Ino {
			return 6, "artifact_substituted"
		}
		return 0, ""
	}

	if ctx.Err() != nil {
		return writeClosed(4, "context_cancelled")
	}
	if stopFencePresent(sg.StopFences) {
		return writeClosed(4, "stop_fence")
	}
	if invCode, invReason := verifyGateInvariants(); invCode != 0 {
		return writeClosed(invCode, invReason)
	}

	entryTicks, tErr := readProcStartTicks(os.Getpid())
	if tErr != nil {
		return nil, refused(6, "entry start_ticks unreadable")
	}

	// 4. Persist and fsync attempt-bound pre-birth records BEFORE the final deadline sample.
	preMonoNS := monoNowNS()
	if preMonoNS == 0 {
		return writeClosed(4, "grant_expired")
	}
	preMonoStr := strconv.FormatUint(preMonoNS, 10)
	preOutcomeSHA, outErr := writeSealedGateOutcomeWithDigest(plan, map[string]any{
		"gate_closed":       false,
		"spawn_in_progress": true,
		"spawned":           false,
		"reason":            "spawning",
		"entry_pid":         os.Getpid(),
		"entry_start_ticks": entryTicks,
		"qemu_pid":          0,
		"qemu_start_ticks":  "",
	})
	if outErr != nil {
		return nil, refused(3, "pre-start spawn outcome durability failed")
	}
	preHolders := map[string]any{
		"schema":                "vp.srf_vm_holders/v1",
		"phase":                 "spawning",
		"attempt_id":            plan.AttemptID,
		"incarnation":           plan.Incarnation,
		"boot_id":               plan.BootID,
		"scope":                 plan.Scope,
		"entry_pid":             os.Getpid(),
		"entry_start_ticks":     entryTicks,
		"qemu_pid":              0,
		"qemu_start_ticks":      "",
		"writable_disk":         plan.WritableDisk,
		"qemu_binary":           plan.QEMU,
		"guest_files":           plan.GuestFiles,
		"spawned_mono_ns":       preMonoStr,
		"intent_receipt_sha256": sg.IntentReceiptSHA256,
		"launch_token":          sg.LaunchToken,
	}
	if err := resolvedplan.AtomicWritePrivateJSON(plan.HoldersPath, preHolders); err != nil {
		return nil, refused(3, "pre-start holders durability failed")
	}

	closeAfterPreBirth := func(code int, reason string, closedMonoNS uint64) (*supervisedQEMU, error) {
		closedMonoStr := strconv.FormatUint(closedMonoNS, 10)
		attemptDir := filepath.Dir(sg.OutcomePath)
		if err := resolvedplan.AtomicWritePrivateJSON(filepath.Join(attemptDir, "pre-birth-holders.json"), preHolders); err != nil {
			return nil, refused(3, "pre-birth holders preservation failed")
		}
		closedHolders := map[string]any{
			"schema":                "vp.srf_vm_holders/v1",
			"phase":                 "aborted_unspawned",
			"pre_birth_phase":       "spawning",
			"pre_birth_mono_ns":     preMonoStr,
			"closed_mono_ns":        closedMonoStr,
			"closed_reason":         reason,
			"attempt_id":            plan.AttemptID,
			"incarnation":           plan.Incarnation,
			"boot_id":               plan.BootID,
			"scope":                 plan.Scope,
			"entry_pid":             os.Getpid(),
			"entry_start_ticks":     entryTicks,
			"qemu_pid":              0,
			"qemu_start_ticks":      "",
			"writable_disk":         plan.WritableDisk,
			"qemu_binary":           plan.QEMU,
			"guest_files":           plan.GuestFiles,
			"spawned_mono_ns":       preMonoStr,
			"intent_receipt_sha256": sg.IntentReceiptSHA256,
			"launch_token":          sg.LaunchToken,
		}
		if wErr := writeSealedGateOutcome(plan, map[string]any{
			"gate_closed":              true,
			"spawn_in_progress":        false,
			"spawned":                  false,
			"pre_birth_persisted":      true,
			"pre_birth_mono_ns":        preMonoStr,
			"pre_birth_outcome_sha256": preOutcomeSHA,
			"reason":                   reason,
			"entry_pid":                os.Getpid(),
			"entry_start_ticks":        entryTicks,
			"qemu_pid":                 0,
			"qemu_start_ticks":         "",
		}); wErr != nil {
			return nil, refused(3, "spawn gate closed durability failed")
		}
		if err := resolvedplan.AtomicWritePrivateJSON(filepath.Join(attemptDir, "closed-holders.json"), closedHolders); err != nil {
			return nil, refused(3, "closed holders preservation failed")
		}
		if err := resolvedplan.AtomicWritePrivateJSON(plan.HoldersPath, closedHolders); err != nil {
			return nil, refused(3, "closed holders durability failed")
		}
		return nil, refused(code, "spawn gate closed: "+reason)
	}

	// Optional post-pre-birth hold to test late expiry / stop-fence AFTER pre-birth fsync and BEFORE final birth sample.
	attemptDir := filepath.Dir(sg.OutcomePath)
	afterPreBirthArm := filepath.Join(attemptDir, "pause-after-prebirth.json")
	afterPreBirthReady := filepath.Join(attemptDir, "after-prebirth-paused.json")
	afterPreBirthRelease := filepath.Join(attemptDir, "after-prebirth-release.json")
	if _, armErr := os.Lstat(afterPreBirthArm); armErr == nil {
		if err := resolvedplan.AtomicWritePrivateJSON(afterPreBirthReady, map[string]any{
			"schema":                   "vp.after_prebirth_paused/v1",
			"attempt_id":               plan.AttemptID,
			"incarnation":              plan.Incarnation,
			"launch_token":             sg.LaunchToken,
			"pre_birth_mono_ns":        preMonoStr,
			"pre_birth_outcome_sha256": preOutcomeSHA,
			"entry_pid":                os.Getpid(),
			"paused_mono_ns":           strconv.FormatUint(monoNowNS(), 10),
		}); err != nil {
			return nil, refused(3, "after-prebirth pause marker failed")
		}
		_ = syscall.Flock(lockFD, syscall.LOCK_UN)
		locked = false
	afterPreBirthLoop:
		for {
			if _, rErr := os.Lstat(afterPreBirthRelease); rErr == nil {
				break
			}
			if stopFencePresent(sg.StopFences) {
				break
			}
			select {
			case <-ctx.Done():
				break afterPreBirthLoop
			case <-time.After(10 * time.Millisecond):
			}
		}
		if lErr := acquireSpawnLock(); lErr != nil {
			return nil, lErr
		}
		locked = true
	}

	// 5. Final serialized birth decision on the normal path AFTER pre-birth persistence:
	//    revalidate durable intent/custody/scope/retained pins, check cancellation and stop fences,
	//    and sample both monotonic deadlines ONLY AFTER all invariant and fence reads complete.
	if invCode, invReason := verifyGateInvariants(); invCode != 0 {
		return closeAfterPreBirth(invCode, invReason, monoNowNS())
	}
	if ctx.Err() != nil {
		return closeAfterPreBirth(4, "context_cancelled", monoNowNS())
	}
	if stopFencePresent(sg.StopFences) {
		return closeAfterPreBirth(4, "stop_fence", monoNowNS())
	}
	finalNowNS := monoNowNS()
	if finalNowNS == 0 || finalNowNS >= grantExp {
		return closeAfterPreBirth(4, "grant_expired", finalNowNS)
	}
	if finalNowNS >= intentExp {
		return closeAfterPreBirth(4, "intent_expired", finalNowNS)
	}

	startErr := q.Start()
	_ = qemuErrFile.Close()
	qemuErrFile = nil
	ra.closePostStartChildFDs()
	if startErr != nil {
		return nil, refused(3, "QEMU launch unavailable")
	}

	sq, sqErr := newSupervisedQEMU(q, plan.BootID, &plan.Scope)
	if sqErr != nil {
		_ = q.Wait()
		return nil, refused(6, "QEMU PID identity unreadable")
	}
	sq.startWaiter(func(ps *os.ProcessState) {
		writeVMExit(plan, sq.pid, sq.startTicks, ps)
	})

	// Optional kill-point pause immediately AFTER real q.Start() and BEFORE post-start birth records.
	if sg.AfterStartReadyPath != "" && sg.AfterStartReleasePath != "" {
		if err := resolvedplan.AtomicWritePrivateJSON(sg.AfterStartReadyPath, map[string]any{
			"schema":           "vp.after_qemu_start_paused/v1",
			"attempt_id":       plan.AttemptID,
			"incarnation":      plan.Incarnation,
			"entry_pid":        os.Getpid(),
			"qemu_pid":         sq.pid,
			"qemu_start_ticks": sq.startTicks,
		}); err != nil {
			sq.shutdown(nil)
			return nil, refused(3, "after-start pause marker failed")
		}
		for {
			if _, err := os.Lstat(sg.AfterStartReleasePath); err == nil {
				break
			}
			select {
			case <-ctx.Done():
				sq.shutdown(nil)
				return nil, refused(4, "cancelled during after-start pause")
			case <-time.After(10 * time.Millisecond):
			}
		}
	}

	if err := resolvedplan.CheckAccountedScope(plan.Scope, plan.AllowedScopePIDs, os.Getpid(), os.Getppid(), sq.pid); err != nil {
		sq.shutdown(nil)
		return nil, refused(6, "unaccounted helper detected at QEMU birth")
	}

	holders := map[string]any{
		"schema":                "vp.srf_vm_holders/v1",
		"phase":                 "born",
		"attempt_id":            plan.AttemptID,
		"incarnation":           plan.Incarnation,
		"boot_id":               plan.BootID,
		"scope":                 plan.Scope,
		"entry_pid":             os.Getpid(),
		"entry_start_ticks":     entryTicks,
		"qemu_pid":              sq.pid,
		"qemu_start_ticks":      sq.startTicks,
		"writable_disk":         plan.WritableDisk,
		"qemu_binary":           plan.QEMU,
		"guest_files":           plan.GuestFiles,
		"spawned_mono_ns":       strconv.FormatUint(monoNowNS(), 10),
		"intent_receipt_sha256": sg.IntentReceiptSHA256,
		"launch_token":          sg.LaunchToken,
	}
	if err := resolvedplan.AtomicWritePrivateJSON(plan.HoldersPath, holders); err != nil {
		sq.shutdown(nil)
		return nil, refused(3, "holders publication failed")
	}
	if err := writeSealedGateOutcome(plan, map[string]any{
		"gate_closed":       false,
		"spawn_in_progress": false,
		"spawned":           true,
		"reason":            "spawned",
		"entry_pid":         os.Getpid(),
		"entry_start_ticks": entryTicks,
		"qemu_pid":          sq.pid,
		"qemu_start_ticks":  sq.startTicks,
	}); err != nil {
		sq.shutdown(nil)
		return nil, refused(3, "spawn outcome publication failed")
	}
	return sq, nil
}

const (
	coreMaxRecords        uint64 = 100000
	coreMaxUncheckpointed        = 64
)

func isPrimaryMutatingGuestInput(o proto.Open) (bool, string) {
	if len(o.Argv) == 0 {
		return false, ""
	}
	base := filepath.Base(o.Argv[0])
	switch base {
	case "identity-entrypoint.sh":
		if len(o.Argv) == 2 {
			switch o.Argv[1] {
			case "xpra-start":
				return false, "role_switch:xpra-start"
			case "xpra-stop":
				return false, "role_switch:xpra-stop"
			}
		}
	case "xdotool":
		for _, tok := range o.Argv[1:] {
			switch tok {
			case "type", "key", "click", "mousedown", "mouseup":
				return true, "xdotool:" + tok
			}
		}
		for _, tok := range o.Argv[1:] {
			switch tok {
			case "windowactivate", "mousemove", "keydown", "keyup", "windowmove", "windowsize":
				return false, "xdotool:" + tok
			}
		}
	case "python3":
		// pastePython (effective StdinLimit == 16384) mutates clipboard/input; downloadsPython "delete" mutates guest files;
		// downloadsPython list/export, axPython, and recordPython are read-only observations.
		effCap, capErr := proto.StdinLimit(o, helpers.Hashes())
		if (capErr == nil && effCap == 16384) || o.StdinCap == 16384 {
			return true, "python3:paste"
		}
		if ((capErr == nil && effCap == 0) || o.StdinCap == 0) && len(o.Argv) >= 6 && o.Argv[len(o.Argv)-1] == "delete" {
			return false, "python3:downloads_delete"
		}
	}
	return false, ""
}

func isInitialWindowPlacement(kind string) bool {
	return kind == "xdotool:windowmove" || kind == "xdotool:windowsize"
}

func actionTypeMatchesGuestKind(actionType, kind string) bool {
	if kind == "xdotool:windowactivate" || kind == "xdotool:windowmove" || kind == "xdotool:windowsize" {
		return actionType != ""
	}
	switch actionType {
	case "type", "paste":
		return kind == "python3:paste" || kind == "xdotool:type" || kind == "xdotool:key"
	case "key":
		return kind == "xdotool:key" || kind == "xdotool:keydown" || kind == "xdotool:keyup"
	case "click", "double_click", "drag", "move", "scroll", "mouse_down", "mouse_up":
		return kind == "xdotool:click" || kind == "xdotool:mousedown" || kind == "xdotool:mouseup" || kind == "xdotool:mousemove"
	case "downloads_delete", "lane_submit":
		return kind == "python3:downloads_delete"
	default:
		return false
	}
}

func verifyGateHMACRecord(gateKeyHex string, trimmed []byte) (map[string]any, bool) {
	if len(gateKeyHex) != 64 {
		return nil, false
	}
	keyBytes, err := hex.DecodeString(gateKeyHex)
	if err != nil || len(keyBytes) != 32 {
		return nil, false
	}
	jcs, jErr := resolvedplan.CanonicalJCSBytes(trimmed)
	if jErr != nil || !bytes.Equal(trimmed, jcs) {
		return nil, false
	}
	var rawMap map[string]any
	if json.Unmarshal(trimmed, &rawMap) != nil || rawMap == nil {
		return nil, false
	}
	macStr, _ := rawMap["gate_hmac"].(string)
	wantBytes, decErr := hex.DecodeString(macStr)
	if decErr != nil || len(wantBytes) != 32 {
		return nil, false
	}
	clean := make(map[string]any, len(rawMap))
	for k, v := range rawMap {
		if k != "gate_hmac" {
			clean[k] = v
		}
	}
	bodyRaw, mErr := json.Marshal(clean)
	if mErr != nil {
		return nil, false
	}
	bodyJCS, bErr := resolvedplan.CanonicalJCSBytes(bodyRaw)
	if bErr != nil {
		return nil, false
	}
	mac := hmac.New(sha256.New, keyBytes)
	_, _ = mac.Write(bodyJCS)
	if !hmac.Equal(mac.Sum(nil), wantBytes) {
		return nil, false
	}
	return rawMap, true
}

type handoffBinding struct {
	expectedSlotID     string
	expectedSurfaceID  string
	requiredProposalID string
	handoffExpNS       uint64
	requireSlotReceipt bool
}

func loadAttemptHandoffBindings(plan *resolvedplan.Plan, attemptDir string, kind string) (handoffBinding, bool) {
	var out handoffBinding
	if attemptDir == "" {
		return out, true
	}
	custPath := filepath.Join(attemptDir, "desk-custody.json")
	if cfd, cErr := unix.Open(custPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); cErr == nil {
		cf := os.NewFile(uintptr(cfd), custPath)
		var cst unix.Stat_t
		if unix.Fstat(cfd, &cst) != nil || cst.Mode&unix.S_IFMT != unix.S_IFREG || cst.Uid != uint32(os.Geteuid()) || cst.Mode&0077 != 0 || cst.Size <= 0 || cst.Size > 131072 {
			_ = cf.Close()
			return out, false
		}
		custRaw, rErr := io.ReadAll(io.LimitReader(cf, 131073))
		_ = cf.Close()
		if rErr != nil || int64(len(custRaw)) != cst.Size {
			return out, false
		}
		fields, vErr := resolvedplan.VerifyCustodyHMAC(custRaw)
		if vErr != nil {
			return out, false
		}
		var attemptID, bootID, incarnation, phase string
		_ = json.Unmarshal(fields["attempt_id"], &attemptID)
		_ = json.Unmarshal(fields["boot_id"], &bootID)
		_ = json.Unmarshal(fields["incarnation"], &incarnation)
		_ = json.Unmarshal(fields["phase"], &phase)
		if attemptID != plan.AttemptID || bootID != plan.BootID || incarnation != plan.Incarnation {
			return out, false
		}
		var claimObj struct {
			SlotID string `json:"slot_id"`
		}
		if len(fields["claim"]) > 0 && json.Unmarshal(fields["claim"], &claimObj) == nil {
			out.expectedSlotID = claimObj.SlotID
		}
		if phase == "ready" {
			var capObj struct {
				SurfaceID string `json:"surface_id"`
			}
			if len(fields["capsule"]) == 0 || json.Unmarshal(fields["capsule"], &capObj) != nil || capObj.SurfaceID == "" || out.expectedSlotID == "" {
				return out, false
			}
			out.expectedSurfaceID = capObj.SurfaceID
			out.requireSlotReceipt = true
		}
	} else if !isENOENT(cErr) {
		return out, false
	}

	handoffPath := filepath.Join(attemptDir, "active-input-handoff.json")
	if hfd, hErr := unix.Open(handoffPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); hErr == nil {
		hf := os.NewFile(uintptr(hfd), handoffPath)
		var hst unix.Stat_t
		if unix.Fstat(hfd, &hst) != nil || hst.Mode&unix.S_IFMT != unix.S_IFREG || hst.Uid != uint32(os.Geteuid()) || hst.Mode&0077 != 0 || hst.Size <= 0 || hst.Size > 16384 {
			_ = hf.Close()
			return out, false
		}
		hRaw, rErr := io.ReadAll(io.LimitReader(hf, 16385))
		_ = hf.Close()
		if rErr != nil || int64(len(hRaw)) != hst.Size {
			return out, false
		}
		trimmed := bytes.TrimSuffix(hRaw, []byte("\n"))
		if _, ok := verifyGateHMACRecord(plan.SpawnGate.GateHMACKey, trimmed); !ok {
			return out, false
		}
		var hDoc struct {
			Schema        string `json:"schema"`
			AttemptID     string `json:"attempt_id"`
			BootID        string `json:"boot_id"`
			SlotID        string `json:"slot_id"`
			Incarnation   string `json:"incarnation"`
			SurfaceID     string `json:"surface_id"`
			ProposalID    string `json:"proposal_id"`
			ActionType    string `json:"action_type"`
			ExpiresMonoNS string `json:"expires_mono_ns"`
		}
		if json.Unmarshal(trimmed, &hDoc) != nil ||
			hDoc.Schema != "vp.qemu_desk_input_handoff/v1" ||
			hDoc.AttemptID != plan.AttemptID ||
			hDoc.BootID != plan.BootID ||
			hDoc.Incarnation != plan.Incarnation ||
			hDoc.SurfaceID == "" ||
			hDoc.ProposalID == "" ||
			!actionTypeMatchesGuestKind(hDoc.ActionType, kind) {
			return out, false
		}
		if out.expectedSlotID != "" && hDoc.SlotID != out.expectedSlotID {
			return out, false
		}
		if hDoc.SlotID != "" {
			out.expectedSlotID = hDoc.SlotID
		}
		if out.expectedSurfaceID != "" && hDoc.SurfaceID != out.expectedSurfaceID {
			return out, false
		}
		out.expectedSurfaceID = hDoc.SurfaceID
		out.requiredProposalID = hDoc.ProposalID
		out.requireSlotReceipt = true
		expNS, pErr := strconv.ParseUint(hDoc.ExpiresMonoNS, 10, 64)
		if pErr != nil || expNS == 0 {
			return out, false
		}
		out.handoffExpNS = expNS
	} else if !isENOENT(hErr) {
		return out, false
	}
	if out.requireSlotReceipt && !isInitialWindowPlacement(kind) && kind != "python3:downloads_delete" && out.requiredProposalID == "" {
		return out, false
	}
	return out, true
}

func isENOENT(err error) bool {
	return err == unix.ENOENT || os.IsNotExist(err)
}

func checkCoreEventFileAllowsInput(eventsFD int, seq uint64, kind string, bind handoffBinding) (bool, bool, string, string) {
	name := strconv.FormatUint(seq, 10) + ".json"
	fd, err := unix.Openat(eventsFD, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false, false, "", ""
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Size <= 0 || st.Size > (4<<20) {
		return false, false, "", ""
	}
	raw, rErr := io.ReadAll(io.LimitReader(f, (4<<20)+1))
	if rErr != nil || int64(len(raw)) != st.Size {
		return false, false, "", ""
	}
	var ev struct {
		Schema string `json:"schema"`
		State  struct {
			Surfaces map[string]struct {
				AgentControlled bool `json:"agent_controlled"`
				Live            bool `json:"live"`
			} `json:"surfaces"`
			Leases  map[string]string `json:"leases"`
			Pending map[string]struct {
				Dispatched bool `json:"dispatched"`
				Unknown    bool `json:"unknown"`
				Request    *struct {
					Envelope struct {
						Body struct {
							Schema     string `json:"schema"`
							ProposalID string `json:"proposal_id"`
							SurfaceID  string `json:"surface_id"`
							Action     struct {
								Type string `json:"type"`
							} `json:"action"`
						} `json:"body"`
					} `json:"envelope"`
				} `json:"request"`
			} `json:"pending"`
			Draining     map[string]string `json:"draining"`
			HumanRoles   []string          `json:"human_roles"`
			RoleSwitches map[string]struct {
				Human bool `json:"human"`
			} `json:"role_switches"`
		} `json:"state"`
	}
	if json.Unmarshal(raw, &ev) != nil || ev.Schema != "metaviewer.event/v1" {
		return false, false, "", ""
	}
	if len(ev.State.Surfaces) == 0 {
		if len(ev.State.HumanRoles) > 0 || len(ev.State.RoleSwitches) > 0 || len(ev.State.Draining) > 0 {
			return false, false, "", ""
		}
		if isInitialWindowPlacement(kind) && bind.expectedSurfaceID == "" && bind.requiredProposalID == "" {
			return true, true, "", ""
		}
		return false, false, "", ""
	}
	targetSID := bind.expectedSurfaceID
	if targetSID == "" {
		if len(ev.State.HumanRoles) > 0 || len(ev.State.RoleSwitches) > 0 || len(ev.State.Draining) > 0 || len(ev.State.Surfaces) != 1 {
			return false, false, "", ""
		}
		for sid := range ev.State.Surfaces {
			targetSID = sid
		}
	} else {
		if _, hasRS := ev.State.RoleSwitches[targetSID]; hasRS {
			return false, false, "", ""
		}
		if _, hasDrain := ev.State.Draining[targetSID]; hasDrain {
			return false, false, "", ""
		}
		for _, hr := range ev.State.HumanRoles {
			if hr == targetSID {
				return false, false, "", ""
			}
		}
	}
	surf, hasSurf := ev.State.Surfaces[targetSID]
	if !hasSurf || !surf.Live || !surf.AgentControlled {
		return false, false, "", ""
	}
	propID := ev.State.Leases[targetSID]
	if propID == "" {
		return false, false, "", ""
	}
	if bind.requiredProposalID != "" && propID != bind.requiredProposalID {
		return false, false, "", ""
	}
	pend, hasPend := ev.State.Pending[propID]
	if !hasPend || !pend.Dispatched || pend.Unknown {
		return false, false, "", ""
	}
	if pend.Request != nil {
		body := pend.Request.Envelope.Body
		if body.Schema != "action_proposal/v0.2" ||
			body.ProposalID != propID ||
			body.SurfaceID != targetSID ||
			!actionTypeMatchesGuestKind(body.Action.Type, kind) {
			return false, false, "", ""
		}
	}
	return true, false, targetSID, propID
}

func readCoreCheckpointCount(sessFD int) (uint64, bool) {
	cpFD, err := unix.Openat(sessFD, "checkpoint.json", unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return 0, false
	}
	cpFile := os.NewFile(uintptr(cpFD), "checkpoint.json")
	var cpSt unix.Stat_t
	if unix.Fstat(cpFD, &cpSt) != nil || cpSt.Mode&unix.S_IFMT != unix.S_IFREG || cpSt.Uid != uint32(os.Geteuid()) || cpSt.Mode&0077 != 0 || cpSt.Size <= 0 || cpSt.Size > 65536 {
		_ = cpFile.Close()
		return 0, false
	}
	cpRaw, cpErr := io.ReadAll(io.LimitReader(cpFile, 65537))
	_ = cpFile.Close()
	if cpErr != nil || int64(len(cpRaw)) != cpSt.Size {
		return 0, false
	}
	var cp struct {
		Schema string `json:"schema"`
		Count  uint64 `json:"count"`
	}
	if json.Unmarshal(cpRaw, &cp) != nil || cp.Schema != "metaviewer.checkpoint/v1" || cp.Count < 1 || cp.Count > coreMaxRecords {
		return 0, false
	}
	if nextFD, nErr := unix.Openat(sessFD, "checkpoint.next", unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); nErr == nil {
		nf := os.NewFile(uintptr(nextFD), "checkpoint.next")
		var nst unix.Stat_t
		if unix.Fstat(nextFD, &nst) != nil || nst.Mode&unix.S_IFMT != unix.S_IFREG || nst.Uid != uint32(os.Geteuid()) || nst.Mode&0077 != 0 || nst.Size <= 0 || nst.Size > 65536 {
			_ = nf.Close()
			return 0, false
		}
		nRaw, nrErr := io.ReadAll(io.LimitReader(nf, 65537))
		_ = nf.Close()
		if nrErr != nil || int64(len(nRaw)) != nst.Size {
			return 0, false
		}
		var cpn struct {
			Schema string `json:"schema"`
			Count  uint64 `json:"count"`
		}
		if json.Unmarshal(nRaw, &cpn) != nil || cpn.Schema != "metaviewer.checkpoint/v1" || cpn.Count < cp.Count || cpn.Count > coreMaxRecords {
			return 0, false
		}
	} else if !isENOENT(nErr) {
		return 0, false
	}
	return cp.Count, true
}

func coreEventExistsAt(evReadFD int, seq uint64) (bool, bool) {
	name := strconv.FormatUint(seq, 10) + ".json"
	fd, err := unix.Openat(evReadFD, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		if isENOENT(err) {
			return false, true
		}
		return false, false
	}
	var st unix.Stat_t
	ok := unix.Fstat(fd, &st) == nil && st.Mode&unix.S_IFMT == unix.S_IFREG && st.Uid == uint32(os.Geteuid()) && st.Mode&0077 == 0 && st.Size > 0 && st.Size <= (4<<20)
	_ = unix.Close(fd)
	return ok, ok
}

func coreSessionAllowsAgentInput(sessionDir string, kind string, bind handoffBinding) (bool, bool, string, string) {
	if sessionDir == "" {
		return true, false, bind.expectedSurfaceID, bind.requiredProposalID
	}
	sessFD, err := unix.Open(sessionDir, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false, false, "", ""
	}
	defer unix.Close(sessFD)
	var sst unix.Stat_t
	if unix.Fstat(sessFD, &sst) != nil || sst.Mode&unix.S_IFMT != unix.S_IFDIR || sst.Uid != uint32(os.Geteuid()) || sst.Mode&0077 != 0 {
		return false, false, "", ""
	}
	evReadFD, err := unix.Openat(sessFD, "events", unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false, false, "", ""
	}
	defer unix.Close(evReadFD)
	var evSt unix.Stat_t
	if unix.Fstat(evReadFD, &evSt) != nil || evSt.Mode&unix.S_IFMT != unix.S_IFDIR || evSt.Uid != uint32(os.Geteuid()) || evSt.Mode&0077 != 0 {
		return false, false, "", ""
	}

	var cpCount, maxSeq uint64
	resolved := false
	for attempt := 0; attempt < 6; attempt++ {
		if attempt > 0 {
			time.Sleep(2 * time.Millisecond)
		}
		var ok bool
		cpCount, ok = readCoreCheckpointCount(sessFD)
		if !ok {
			continue
		}
		if exists, valid := coreEventExistsAt(evReadFD, cpCount); !exists || !valid {
			continue
		}
		maxSeq = cpCount
		retryTail := false
		for step := uint64(1); step <= coreMaxUncheckpointed+1; step++ {
			cand := cpCount + step
			if cand > coreMaxRecords {
				if exists, _ := coreEventExistsAt(evReadFD, cand); exists {
					return false, false, "", ""
				}
				break
			}
			exists, valid := coreEventExistsAt(evReadFD, cand)
			if !valid {
				retryTail = true
				break
			}
			if !exists {
				break
			}
			if step > coreMaxUncheckpointed {
				retryTail = true
				break
			}
			maxSeq = cand
		}
		if retryTail {
			continue
		}
		okCP, preCP, sidCP, propCP := checkCoreEventFileAllowsInput(evReadFD, cpCount, kind, bind)
		if !okCP {
			return false, false, "", ""
		}
		if maxSeq > cpCount {
			okMax, preMax, sidMax, propMax := checkCoreEventFileAllowsInput(evReadFD, maxSeq, kind, bind)
			if !okMax {
				// Retry once if the newest uncheckpointed tail sidecar was mid-write; otherwise fail closed.
				if attempt+1 < 6 {
					var rawCheck map[string]any
					name := strconv.FormatUint(maxSeq, 10) + ".json"
					if tfd, tErr := unix.Openat(evReadFD, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); tErr == nil {
						tf := os.NewFile(uintptr(tfd), name)
						traw, _ := io.ReadAll(io.LimitReader(tf, (4<<20)+1))
						_ = tf.Close()
						if json.Unmarshal(traw, &rawCheck) != nil {
							continue
						}
					}
				}
				return false, false, "", ""
			}
			if !preCP && !preMax && (sidCP != sidMax || propCP != propMax) {
				return false, false, "", ""
			}
			return true, preCP && preMax, sidMax, propMax
		}
		resolved = true
		return true, preCP, sidCP, propCP
	}
	if !resolved {
		return false, false, "", ""
	}
	return false, false, "", ""
}

func activeIncarnationMatches(plan *resolvedplan.Plan, bind handoffBinding) bool {
	path := plan.InputGate.ActiveIncarnationPath
	if path == "" {
		return true
	}
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return false
	}
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Size <= 0 || st.Size > 16384 {
		_ = syscall.Close(fd)
		return false
	}
	f := os.NewFile(uintptr(fd), path)
	raw, rErr := io.ReadAll(io.LimitReader(f, 16385))
	_ = f.Close()
	if rErr != nil || int64(len(raw)) != st.Size {
		return false
	}
	trimmed := bytes.TrimSuffix(raw, []byte("\n"))
	jcs, jErr := resolvedplan.CanonicalJCSBytes(trimmed)
	if jErr != nil || !bytes.Equal(trimmed, jcs) {
		return false
	}
	var active struct {
		AttemptID           string `json:"attempt_id"`
		Incarnation         string `json:"incarnation"`
		BootID              string `json:"boot_id"`
		SlotID              string `json:"slot_id"`
		LogicalDeskID       string `json:"logical_desk_id"`
		LaunchReceiptSHA256 string `json:"launch_receipt_sha256"`
	}
	if json.Unmarshal(trimmed, &active) != nil {
		return false
	}
	if active.AttemptID != plan.AttemptID || active.Incarnation != plan.Incarnation || active.BootID != plan.BootID {
		return false
	}
	if bind.requireSlotReceipt || active.SlotID != "" {
		if bind.expectedSlotID != "" {
			if active.SlotID != bind.expectedSlotID || active.LogicalDeskID != "slot-"+bind.expectedSlotID || len(active.LaunchReceiptSHA256) != 64 {
				return false
			}
		} else if active.LogicalDeskID != "slot-"+active.SlotID || len(active.LaunchReceiptSHA256) != 64 {
			return false
		}
	}
	return true
}

func coreDeliveryFenceBound(sessionDir string, lock *unix.Stat_t) bool {
	dir, err := unix.Open(sessionDir, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false
	}
	defer unix.Close(dir)
	var st unix.Stat_t
	if unix.Fstat(dir, &st) != nil || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 {
		return false
	}
	if err := unix.Fstatat(dir, "delivery-fence-pending", &st, unix.AT_SYMLINK_NOFOLLOW); !isENOENT(err) {
		return false
	}
	fd, err := unix.Openat(dir, "delivery-fence-bound", unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK|unix.O_CLOEXEC, 0)
	if err != nil {
		return false
	}
	file := os.NewFile(uintptr(fd), "delivery-fence-bound")
	defer file.Close()
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 {
		return false
	}
	binding, err := io.ReadAll(io.LimitReader(file, 64))
	return err == nil && string(binding) == fmt.Sprintf("%d:%d\n", lock.Dev, lock.Ino)
}

func makeGuestInputGate(plan *resolvedplan.Plan) guestHandoffGateFunc {
	ig := plan.InputGate
	attemptDir := ""
	if ig.EvidencePath != "" {
		attemptDir = filepath.Dir(ig.EvidencePath)
	}
	grantExp, _ := strconv.ParseUint(plan.SpawnGate.GrantExpiresMonoNS, 10, 64)
	var gateMu sync.Mutex
	var humanTakeoverActive bool
	type decisionEvent struct {
		Kind       string `json:"kind"`
		Outcome    string `json:"outcome"`
		Reason     string `json:"reason"`
		MonoNS     string `json:"mono_ns"`
		AttemptID  string `json:"attempt_id"`
		SurfaceID  string `json:"surface_id,omitempty"`
		ProposalID string `json:"proposal_id,omitempty"`
	}
	var authorizedCount int
	var deliveredCount int
	var refusedCount int
	var undeliveredCount int
	var events []decisionEvent

	recordEvidenceLocked := func(kind, outcome, reason, surfaceID, proposalID string) error {
		switch outcome {
		case "authorized":
			authorizedCount++
		case "delivered":
			deliveredCount++
		case "undelivered":
			undeliveredCount++
		case "withdrawn":
			undeliveredCount++
			refusedCount++
		case "prepared":
			// Non-primary operations still persist their authorization.
		default:
			refusedCount++
		}
		events = append(events, decisionEvent{
			Kind:       kind,
			Outcome:    outcome,
			Reason:     reason,
			MonoNS:     strconv.FormatUint(monoNowNS(), 10),
			AttemptID:  plan.AttemptID,
			SurfaceID:  surfaceID,
			ProposalID: proposalID,
		})
		if len(events) > 64 {
			events = events[len(events)-64:]
		}
		return resolvedplan.AtomicWritePrivateJSON(ig.EvidencePath, map[string]any{
			"schema":                     "vp.guest_input_gate_evidence/v1",
			"attempt_id":                 plan.AttemptID,
			"incarnation":                plan.Incarnation,
			"authorized_mutating_opens":  authorizedCount,
			"delivered_mutating_opens":   deliveredCount,
			"refused_mutating_opens":     refusedCount,
			"undelivered_mutating_opens": undeliveredCount,
			"events":                     events,
		})
	}

	withEvidenceLocks := func(fn func() error) error {
		gateMu.Lock()
		defer gateMu.Unlock()
		lockFD, lErr := syscall.Open(ig.LockPath, syscall.O_CREAT|syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
		if lErr != nil {
			return refused(6, "input gate lock unavailable")
		}
		defer syscall.Close(lockFD)
		if syscall.Flock(lockFD, syscall.LOCK_EX) != nil {
			return refused(6, "input gate flock failed")
		}
		defer syscall.Flock(lockFD, syscall.LOCK_UN)
		return fn()
	}

	withSlotLock := func(fn func() error) error {
		if ig.ActiveIncarnationPath == "" || ig.CoreSessionDir == "" {
			return refused(6, "slot delivery fence unavailable")
		}
		lockFD, err := unix.Open(ig.ActiveIncarnationPath+".lock", unix.O_RDWR|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
		if err != nil {
			return refused(6, "slot delivery fence unavailable")
		}
		defer unix.Close(lockFD)
		var st unix.Stat_t
		if unix.Fstat(lockFD, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 {
			return refused(6, "invalid slot delivery fence")
		}
		if unix.Flock(lockFD, unix.LOCK_EX) != nil {
			return refused(6, "slot delivery fence lock failed")
		}
		defer unix.Flock(lockFD, unix.LOCK_UN)
		// A mismatched or unbound Core binary cannot serialize this commit.
		if !coreDeliveryFenceBound(ig.CoreSessionDir, &st) {
			return refused(6, "Core delivery fence unbound")
		}
		return fn()
	}

	type authorityVerdict struct {
		surfaceID, proposalID, reason string
	}
	refusalDetail := map[string]string{
		"context_cancelled": "input cancelled before guest delivery",
		"desk_stopped":      "desk stopped before guest delivery",
		"control_revoked":   "operator revoked agent control before guest delivery",
		"desk_replaced":     "desk incarnation replaced before guest delivery",
		"grant_expired":     "grant expired before guest delivery",
	}
	authorityAtDelivery := func(ctx context.Context, kind string) authorityVerdict {
		if ctx.Err() != nil {
			return authorityVerdict{reason: "context_cancelled"}
		}
		liveBoot, bErr := readBootID()
		if bErr != nil || liveBoot != plan.BootID || stopFencePresent(plan.SpawnGate.StopFences) {
			return authorityVerdict{reason: "desk_stopped"}
		}
		if humanTakeoverActive {
			return authorityVerdict{reason: "control_revoked"}
		}
		bind, valid := loadAttemptHandoffBindings(plan, attemptDir, kind)
		if !valid {
			return authorityVerdict{reason: "control_revoked"}
		}
		coreOK, preSurface, surfaceID, proposalID := coreSessionAllowsAgentInput(ig.CoreSessionDir, kind, bind)
		verdict := authorityVerdict{surfaceID: surfaceID, proposalID: proposalID}
		switch {
		case !preSurface && !activeIncarnationMatches(plan, bind):
			verdict.reason = "desk_replaced"
		case !coreOK:
			verdict.reason = "control_revoked"
		default:
			// Read both deadlines after all durable authority checks and just
			// before the non-blocking receiver commit while still fenced.
			now := monoNowNS()
			if now == 0 || grantExp == 0 || now >= grantExp || (bind.handoffExpNS > 0 && now >= bind.handoffExpNS) {
				verdict.reason = "grant_expired"
			}
		}
		return verdict
	}

	return func(ctx context.Context, o proto.Open, delivery guestInputDelivery) (func(bool), error) {
		pauseEligible, kind := isPrimaryMutatingGuestInput(o)
		if kind == "role_switch:xpra-start" || kind == "role_switch:xpra-stop" {
			if err := delivery.reserve(); err != nil {
				return nil, err
			}
			return nil, withEvidenceLocks(func() error {
				return withSlotLock(func() error {
					if err := delivery.commit(); err != nil {
						return err
					}
					humanTakeoverActive = kind == "role_switch:xpra-start"
					return nil
				})
			})
		}
		recordPrimary := pauseEligible || kind == "python3:downloads_delete"
		var auth authorityVerdict
		if err := withEvidenceLocks(func() error {
			if err := withSlotLock(func() error {
				auth = authorityAtDelivery(ctx, kind)
				return nil
			}); err != nil {
				return err
			}
			if auth.reason != "" {
				_ = recordEvidenceLocked(kind, "refused", auth.reason, auth.surfaceID, auth.proposalID)
				return refused(6, refusalDetail[auth.reason])
			}
			outcome := "prepared"
			if recordPrimary {
				outcome = "authorized"
			}
			if err := recordEvidenceLocked(kind, outcome, "handoff_authorized", auth.surfaceID, auth.proposalID); err != nil {
				return refused(6, "input evidence durability failed")
			}
			return nil
		}); err != nil {
			return nil, err
		}

		finish := func(delivered bool, reason string) {
			if !recordPrimary {
				return
			}
			_ = withEvidenceLocks(func() error {
				outcome := "undelivered"
				if delivered {
					outcome = "delivered"
				} else if _, denied := refusalDetail[reason]; denied {
					outcome = "withdrawn"
				}
				return recordEvidenceLocked(kind, outcome, reason, auth.surfaceID, auth.proposalID)
			})
		}
		if pauseEligible && ig.PauseArmPath != "" && ig.PauseReadyPath != "" && ig.PauseReleasePath != "" {
			// Consuming the arm is attempt-local. No authority lock is held
			// while the sender is paused or waiting for the guest to reserve.
			if os.Remove(ig.PauseArmPath) == nil {
				if err := resolvedplan.AtomicWritePrivateJSON(ig.PauseReadyPath, map[string]any{
					"schema":         "vp.input_delivery_paused/v1",
					"attempt_id":     plan.AttemptID,
					"incarnation":    plan.Incarnation,
					"kind":           kind,
					"paused_mono_ns": strconv.FormatUint(monoNowNS(), 10),
				}); err != nil {
					finish(false, "pause_publication_failed")
					return nil, err
				}
				ticker := time.NewTicker(5 * time.Millisecond)
				defer ticker.Stop()
				for {
					if _, err := os.Lstat(ig.PauseReleasePath); err == nil {
						break
					}
					select {
					case <-ctx.Done():
						finish(false, "context_cancelled")
						return nil, ctx.Err()
					case <-ticker.C:
					}
				}
			}
		}

		if err := delivery.reserve(); err != nil {
			finish(false, "guest_reservation_failed")
			return nil, err
		}
		reason := "guest_commit_failed"
		err := withEvidenceLocks(func() error {
			reason = "control_revoked"
			return withSlotLock(func() error {
				live := authorityAtDelivery(ctx, kind)
				if live.reason != "" {
					reason = live.reason
					return refused(6, refusalDetail[reason])
				}
				if live.surfaceID != auth.surfaceID || live.proposalID != auth.proposalID {
					return refused(6, refusalDetail[reason])
				}
				reason = "guest_commit_failed"
				return delivery.commit()
			})
		})
		if err != nil {
			finish(false, reason)
			return nil, err
		}
		if !recordPrimary {
			return nil, nil
		}
		var once sync.Once
		return func(delivered bool) {
			once.Do(func() {
				if delivered {
					finish(true, "ok")
				} else {
					finish(false, "guest_exit_nonzero_or_aborted")
				}
			})
		}, nil
	}
}

func writeVMExit(plan *resolvedplan.Plan, qemuPID int, qemuTicks string, ps *os.ProcessState) {
	var exitCode any
	var termSig any
	observed := false
	if ps != nil {
		if ws, ok := ps.Sys().(syscall.WaitStatus); ok {
			if ws.Exited() {
				exitCode = ws.ExitStatus()
				observed = true
			} else if ws.Signaled() {
				termSig = int(ws.Signal())
				observed = true
			}
		}
	}
	_ = resolvedplan.AtomicWritePrivateJSON(plan.ExitPath, map[string]any{
		"schema":           "vp.srf_vm_exit/v1",
		"attempt_id":       plan.AttemptID,
		"incarnation":      plan.Incarnation,
		"qemu_pid":         qemuPID,
		"qemu_start_ticks": qemuTicks,
		"observed":         observed,
		"exit_code":        exitCode,
		"term_signal":      termSig,
		"observed_mono_ns": strconv.FormatUint(monoNowNS(), 10),
	})
}

func bootPlan(ctx context.Context, c configuration, out io.Writer) error {
	plan := c.Plan
	liveBoot, err := readBootID()
	if err != nil || liveBoot != plan.BootID {
		return refused(3, "boot_id mismatch")
	}
	if err = verifySelfInScope(plan.Scope); err != nil {
		return err
	}
	if err = resolvedplan.CheckAccountedScope(plan.Scope, plan.AllowedScopePIDs, os.Getpid(), os.Getppid()); err != nil {
		return refused(3, "unaccounted helper in owned scope")
	}
	if err = verifyKVMDevice(plan.KVMGID); err != nil {
		return err
	}
	if err = os.MkdirAll(c.RuntimeDir, 0700); err != nil {
		return refused(3, "runtime dir unavailable")
	}
	lease, err := os.OpenFile(filepath.Join(c.RuntimeDir, ".vm.lock"), os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		return refused(3, "runtime lease unavailable")
	}
	defer lease.Close()
	if err = syscall.Flock(int(lease.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); eErr(err) {
		return refused(3, "runtime already in use")
	}
	defer syscall.Flock(int(lease.Fd()), syscall.LOCK_UN)

	fdQemuArgs, err := launch.BoundFDArgs(c.Config)
	if err != nil {
		return err
	}
	var ra retainedArtifacts
	defer ra.closeAll()

	sq, err := enterSpawnGateAndStartQEMU(ctx, plan, fdQemuArgs, &ra)
	if err != nil {
		return err
	}
	defer sq.shutdown(func(ps *os.ProcessState) {
		writeVMExit(plan, sq.pid, sq.startTicks, ps)
	})

	if err = verifyQEMUHoldsWritableDisk(ctx, sq.pid, plan, ra.diskRO); err != nil {
		return err
	}
	_ = ra.diskRO.Close()
	ra.diskRO = nil

	startup, stopStartup := context.WithTimeout(ctx, 60*time.Second)
	defer stopStartup()
	control, err := dialPort(startup, filepath.Join(c.RuntimeDir, "control.sock"))
	if err != nil {
		return err
	}
	defer control.Close()
	ac, err := dialPort(startup, filepath.Join(c.RuntimeDir, "agent.sock"))
	if err != nil {
		return err
	}
	ah := newGatedHub(ac, 128, makeGuestInputGate(plan))
	defer ah.close()
	vc, err := dialPort(startup, filepath.Join(c.RuntimeDir, "view.sock"))
	if err != nil {
		return err
	}
	vh := newHub(vc, 32)
	defer vh.close()
	al, err := listenSocket(filepath.Join(c.RuntimeDir, "vm-agent.sock"))
	if err != nil {
		return refused(3, "agent socket unavailable")
	}
	defer al.Close()
	vl, err := listenSocket(c.ViewSocket)
	if err != nil {
		return refused(3, "view socket unavailable")
	}
	defer vl.Close()
	service, stop := context.WithCancel(ctx)
	var wg sync.WaitGroup
	wg.Add(2)
	go serve(service, al, ah, false, &wg)
	go serve(service, vl, vh, true, &wg)
	defer func() {
		stop()
		al.Close()
		vl.Close()
		ah.close()
		vh.close()
		wg.Wait()
	}()
	_ = control.SetWriteDeadline(time.Now().Add(5 * time.Second))
	if err = json.NewEncoder(control).Encode(c.Boot); err != nil {
		return refused(6, "boot environment relay failed")
	}
	return superviseGuest(ctx, control, out, sq.exited, ah.done, vh.done)
}

func eErr(err error) bool {
	return err != nil
}

// Returning from supervision runs boot's deferred QEMU shutdown/reap and relay
// cleanup. A guest refusal must retain its status rather than become an EOF.
func superviseGuest(ctx context.Context, control net.Conn, out io.Writer, exited, agentDone, viewDone <-chan struct{}) (result error) {
	var controlErr error
	controlFinished := make(chan struct{})
	go func() {
		controlErr = relayControl(control, out)
		close(controlFinished)
	}()
	defer func() {
		// Guest poweroff may close another port before its final ERR has
		// been read. Drain control briefly so that refusal wins that race.
		if err := control.SetReadDeadline(time.Now().Add(100 * time.Millisecond)); err != nil {
			control.Close()
		}
		<-controlFinished
		control.Close()
		if refusal, ok := controlErr.(*proto.Error); ok && refusal.Code == 4 {
			result = refusal
		}
	}()
	select {
	case <-ctx.Done():
		_ = control.SetWriteDeadline(time.Now().Add(time.Second))
		_, _ = fmt.Fprintln(control, "SRF1 stop")
		select {
		case <-exited:
		case <-time.After(10 * time.Second):
		}
		return nil
	case <-exited:
		return refused(6, "QEMU exited")
	case <-agentDone:
		return refused(6, "agent peer disconnected")
	case <-viewDone:
		return refused(6, "view peer disconnected")
	case <-controlFinished:
		if refusal, ok := controlErr.(*proto.Error); ok && refusal.Code == 4 {
			return refusal
		}
		return refused(6, "control peer disconnected")
	}
}
