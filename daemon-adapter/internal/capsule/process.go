package capsule

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"metaviewer/daemon-adapter/internal/cli"
)

// [TARGET, unit decision] Executables and environment are configured at the
// trusted seam; no request may add an executable, environment key or shell text.
type ProcessRunner struct {
	// Native identity commands share a control lock. Keep our probe and the
	// following command in one cancellable lane so our own captures cannot be
	// mistaken for an external recorder holding that lock.
	nativeGate chan struct{}
	stateDir   string
	stat       func(string) (os.FileInfo, error)
	env        []string
	limit      int
	timeout    time.Duration
	root       string
}

func NewProcessRunner(binDir string, environment []string, maxOutput int, timeout time.Duration) (*ProcessRunner, error) {
	if !filepath.IsAbs(binDir) || maxOutput < 1 || maxOutput > 1<<20 || timeout <= 0 || timeout > 3*time.Minute {
		return nil, fault("configuration", "bounded process configuration required")
	}
	allowed := map[string]bool{"PATH": true, "HOME": true, "XDG_RUNTIME_DIR": true, "MV_SRF_STATE_DIR": true, "SRF_IDENTITY_STORE_ROOT": true, "SRF_IDENTITY_FRAME_ROOT": true, "SRF_PROXY_REGISTRY": true, "SRF_EGRESS_PROXY": true}
	var stateDir string
	var childEnv []string
	seen := map[string]bool{}
	for _, v := range environment {
		k, _, ok := strings.Cut(v, "=")
		if !ok || !allowed[k] || seen[k] || strings.ContainsRune(v, 0) {
			return nil, fault("configuration", "unadmitted process environment")
		}
		seen[k] = true
		if k == "MV_SRF_STATE_DIR" {
			_, stateDir, _ = strings.Cut(v, "=")
		} else {
			childEnv = append(childEnv, v)
		}
	}
	if !seen["PATH"] {
		return nil, fault("configuration", "explicit process search path required")
	}
	return &ProcessRunner{nativeGate: make(chan struct{}, 1), env: childEnv, stateDir: stateDir, stat: stateDirInfo, limit: maxOutput, timeout: timeout, root: filepath.Clean(binDir)}, nil
}

// [TARGET, unit decision] State configuration is captured with the trusted
// environment and revalidated before every identity verb. Reject symlinks and
// special permission bits; create only the final directory, never its parents.
func (r *ProcessRunner) validateStateDir() error {
	refuse := func() error {
		return fault("configuration", "MV_SRF_STATE_DIR must be a current-uid directory with mode 0700")
	}
	if !filepath.IsAbs(r.stateDir) || filepath.Clean(r.stateDir) != r.stateDir {
		return refuse()
	}
	st, err := r.stat(r.stateDir)
	if err != nil {
		return refuse()
	}
	owner, ok := st.Sys().(*syscall.Stat_t)
	if !ok || owner.Uid != uint32(os.Getuid()) || !st.IsDir() || st.Mode() != os.ModeDir|0700 {
		return refuse()
	}
	return nil
}

// The native writable viewer holds control.lock through demo sealing. Probe
// contention without waiting or changing that owner's lock. Never infer absence
// from this condition or launch frame commands that block behind the recorder.
func (r *ProcessRunner) deferBusyFrame() error {
	fd, err := syscall.Open(filepath.Join(r.stateDir, "control.lock"), syscall.O_RDONLY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if errors.Is(err, syscall.ENOENT) {
		return nil
	}
	if err != nil {
		return &preSpawnRefusal{fault("configuration", "native control lock unavailable")}
	}
	defer syscall.Close(fd)
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Getuid()) || st.Mode&0777 != 0600 {
		return &preSpawnRefusal{fault("configuration", "native control lock invalid")}
	}
	err = syscall.Flock(fd, syscall.LOCK_SH|syscall.LOCK_NB)
	if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
		return &preSpawnRefusal{fault("native_busy", "native control lock held")}
	}
	if err != nil {
		return &preSpawnRefusal{fault("configuration", "native control lock probe failed")}
	}
	return syscall.Flock(fd, syscall.LOCK_UN)
}

// preSpawnRefusal is evidence produced only before exec. A generic configuration
// fault from a Runner is insufficient to clear a native-effect quarantine.
type preSpawnRefusal struct{ error }

func (e *preSpawnRefusal) Unwrap() error { return e.error }

// vmStartRefusal is diagnostic evidence only. A refusal can occur after birth.
type vmStartRefusal struct {
	error
	stage string
}

func (e *vmStartRefusal) Unwrap() error { return e.error }

func vmStartRefusalStage(stdout []byte) string {
	var envelope struct {
		Error struct {
			Code   int    `json:"code"`
			Detail string `json:"detail"`
		} `json:"error"`
		Result json.RawMessage `json:"result"`
	}
	if cli.ParseLine(stdout, 4096, &envelope) != nil || envelope.Error.Code != 4 {
		return "unclassified"
	}
	switch envelope.Error.Detail {
	case "capsule name already reserved":
		return "capsule_name_reserved"
	case "identity unavailable":
		return "identity_lookup"
	case "identity kind mismatch":
		return "identity_kind"
	case "identity unavailable or exclusively held":
		return "identity_lease"
	case "unsafe profile parent", "direct VM profile must be private 0700 and owned by custodian uid":
		return "vm_profile"
	case "view socket directory already exists or unavailable", "view socket directory permissions unavailable":
		return "view_socket"
	case "docker not found on PATH":
		return "native_exec_unavailable"
	case "state lock unavailable", "state lock refused", "private state directory unavailable",
		"unsafe state directory", "state directory must be private 0700", "state directory unavailable",
		"state directory owner mismatch", "unsafe private state", "short state read":
		return "private_state"
	case "state write unavailable", "state write failed", "state directory sync failed":
		return "state_save"
	case "stale RAM frames could not be cleared":
		return "stale_ram_frames"
	case "direct VM runtime dir unavailable", "unsafe VM ready log path", "direct VM ready log unavailable", "/dev/null unavailable":
		return "vm_runtime_setup"
	case "capsule readiness unavailable":
		return "readiness_unavailable"
	case "readiness timeout; lease retained":
		return "readiness_timeout"
	}
	if strings.HasPrefix(envelope.Error.Detail, "REFUSED: ") {
		// Native readiness forwards the guest's line. Keep only the branch name.
		return "readiness_refused"
	}
	return "unclassified"
}

type cappedBuffer struct {
	buffer   bytes.Buffer
	limit    int
	overflow bool
}

func (b *cappedBuffer) Write(p []byte) (int, error) {
	if len(p) > b.limit-b.buffer.Len() {
		b.overflow = true
		return 0, errors.New("native output cap exceeded")
	}
	return b.buffer.Write(p)
}
func extractHostProgramRefusal(outputs ...string) string {
	for _, s := range outputs {
		idx := strings.Index(s, "host_program_unavailable:")
		if idx < 0 {
			continue
		}
		line := s[idx:]
		if nl := strings.IndexAny(line, "\r\n"); nl >= 0 {
			line = line[:nl]
		}
		if q := strings.IndexByte(line, '"'); q >= 0 {
			line = line[:q]
		}
		line = strings.TrimSpace(line)
		if len(line) > 256 {
			line = line[:256]
		}
		if len(line) > len("host_program_unavailable:") {
			return line
		}
	}
	return ""
}

func extractHostWindowRefusal(outputs ...string) string {
	for _, s := range outputs {
		idx := strings.Index(s, "host_window_unavailable:")
		if idx < 0 {
			continue
		}
		line := s[idx:]
		if nl := strings.IndexAny(line, "\r\n"); nl >= 0 {
			line = line[:nl]
		}
		if q := strings.IndexByte(line, '"'); q >= 0 {
			line = line[:q]
		}
		line = strings.TrimSpace(line)
		if len(line) > 256 {
			line = line[:256]
		}
		if len(line) > len("host_window_unavailable:") {
			return line
		}
	}
	return ""
}

func readOneXWDStream(r io.Reader) ([]byte, string, error) {
	h := make([]byte, 100)
	n, err := io.ReadFull(r, h)
	if err != nil {
		return nil, string(h[:n]), err
	}
	be := binary.BigEndian
	size := int(be.Uint32(h[0:]))
	w, ht := int(be.Uint32(h[16:])), int(be.Uint32(h[20:]))
	order, bpp, bpl, ncolors := be.Uint32(h[28:]), be.Uint32(h[44:]), int(be.Uint32(h[48:])), int(be.Uint32(h[76:]))
	if size < 100 || size > 4096 || be.Uint32(h[4:]) != 7 || be.Uint32(h[8:]) != 2 || order > 1 || bpp != 32 || w < 1 || ht < 1 || w > 4096 || ht > 4096 || bpl < 4*w || bpl > 4*w+64 || ncolors < 0 || ncolors > 256 {
		tail, _ := io.ReadAll(io.LimitReader(r, 1024))
		return nil, string(h) + string(tail), errors.New("invalid XWD header")
	}
	restLen := (size - 100) + ncolors*12 + bpl*ht
	buf := make([]byte, 100+restLen)
	copy(buf, h)
	if _, err := io.ReadFull(r, buf[100:]); err != nil {
		return nil, "", err
	}
	return buf, "", nil
}

func extractExitReason(stderr string) string {
	for _, rawLine := range strings.Split(stderr, "\n") {
		var b strings.Builder
		for _, r := range strings.TrimSpace(strings.TrimSuffix(rawLine, "\r")) {
			if r >= 0x20 && r != 0x7f {
				b.WriteRune(r)
			}
		}
		line := strings.TrimSpace(b.String())
		if line == "" {
			continue
		}
		if len(line) > 256 {
			line = line[:256]
		}
		return line
	}
	return ""
}

func (r *ProcessRunner) SearchPath() string {
	for _, entry := range r.env {
		if k, v, ok := strings.Cut(entry, "="); ok && k == "PATH" {
			return v
		}
	}
	return ""
}

func (r *ProcessRunner) Run(ctx context.Context, argv []string, stdin []byte) ([]byte, error) {
	adminShow := len(argv) == 4 && filepath.Base(argv[0]) == "srf-identity-admin" && argv[1] == "show" && argv[2] == "--id" && storedIdentityID.MatchString(argv[3]) && !protectedIdentity(argv[3]) && len(stdin) == 0
	// Native browser creation uses the default chromium engine; program copy
	// alone selects --browser program. Keep the create seam closed and path-free.
	adminCreate := (len(argv) == 8 || len(argv) == 10) && filepath.Base(argv[0]) == "srf-identity-admin" && argv[1] == "create" && argv[2] == "--id" && storedIdentityID.MatchString(argv[3]) && !protectedIdentity(argv[3]) && argv[4] == "--label" && argv[5] == argv[3] && len(stdin) == 0 && ((len(argv) == 8 && argv[6] == "--domains" && argv[7] == "") || (len(argv) == 10 && argv[6] == "--browser" && argv[7] == "program" && argv[8] == "--domains" && argv[9] == ""))
	hostWin := len(argv) >= 2 && filepath.Base(argv[0]) == "srf-host-window" && (argv[1] == "list" || argv[1] == "capture" || argv[1] == "input")
	if len(argv) < 2 || filepath.Dir(argv[0]) != r.root || (!adminShow && !adminCreate && !hostWin && filepath.Base(argv[0]) != "srf-identity-surface" && filepath.Base(argv[0]) != "srf-holdings-capsule") {
		return nil, fault("execution", "unadmitted executable")
	}
	ctx, cancel := context.WithTimeout(ctx, r.timeout)
	defer cancel()
	if filepath.Base(argv[0]) == "srf-identity-surface" {
		select {
		case r.nativeGate <- struct{}{}:
			defer func() { <-r.nativeGate }()
		case <-ctx.Done():
			return nil, &preSpawnRefusal{fault("timeout", "native command queue deadline")}
		}
		if err := r.validateStateDir(); err != nil {
			return nil, &preSpawnRefusal{err}
		}
		if argv[1] == "frame" {
			if err := r.deferBusyFrame(); err != nil {
				return nil, err
			}
		}
		// Own the flag so callers cannot override the configured directory.
		for _, arg := range argv[1:] {
			if arg == "--" || arg == "--state-dir" || strings.HasPrefix(arg, "--state-dir=") || arg == "-state-dir" || strings.HasPrefix(arg, "-state-dir=") {
				return nil, fault("configuration", "state directory flag is adapter-owned")
			}
		}
		argv = append(append([]string(nil), argv...), "--state-dir", r.stateDir)
	}
	cmd := exec.CommandContext(ctx, argv[0], argv[1:]...)
	// [TARGET, unit decision] Own a fresh group for this native invocation.
	// CommandContext's default Kill reaches only the leader, leaving helpers
	// executing after a cancelled operation. Never accept a caller-supplied PID.
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.Cancel = func() error {
		err := syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		if errors.Is(err, syscall.ESRCH) {
			return os.ErrProcessDone
		}
		return err
	}
	cmd.Env = append([]string(nil), r.env...)
	cmd.Stdin = bytes.NewReader(stdin)
	errBuf := &cappedBuffer{limit: min(r.limit, 4096)}
	cmd.Stderr = errBuf
	cmd.WaitDelay = time.Second
	if hostWin && argv[1] == "capture" {
		stdoutPipe, err := cmd.StdoutPipe()
		if err != nil {
			return nil, &preSpawnRefusal{fault("execution", "native pipe failed before start")}
		}
		if e := cmd.Start(); e != nil {
			stdoutPipe.Close()
			if ctx.Err() != nil {
				return nil, fault("uncertain", "native command deadline or cancellation")
			}
			if cmd.Process == nil {
				return nil, &preSpawnRefusal{fault("execution", "native executable failed before start")}
			}
			return nil, fault("uncertain", "native command failed without a verified result")
		}
		xwd, outSample, readErr := readOneXWDStream(stdoutPipe)
		_ = stdoutPipe.Close()
		if readErr == nil && cmd.Process != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		}
		waitErr := cmd.Wait()
		if readErr == nil {
			return xwd, nil
		}
		if ctx.Err() != nil {
			return nil, fault("uncertain", "native command deadline or cancellation")
		}
		if reason := extractHostWindowRefusal(errBuf.buffer.String(), outSample); reason != "" {
			return nil, &preSpawnRefusal{fault("host_window_unavailable", reason)}
		}
		if reason := extractExitReason(errBuf.buffer.String()); reason != "" {
			return nil, &preSpawnRefusal{fault("host_window_unavailable", "host_window_unavailable: "+reason)}
		}
		if waitErr != nil {
			var exit *exec.ExitError
			if errors.As(waitErr, &exit) {
				return nil, &preSpawnRefusal{cli.ExitFault("srf-host-window", exit.ExitCode(), "")}
			}
		}
		return nil, &preSpawnRefusal{fault("host_window_unavailable", "host_window_unavailable: invalid or truncated XWD capture")}
	}
	out := &cappedBuffer{limit: r.limit}
	cmd.Stdout = out
	if e := cmd.Start(); e != nil {
		if ctx.Err() != nil {
			return nil, fault("uncertain", "native command deadline or cancellation")
		}
		if cmd.Process == nil {
			return nil, &preSpawnRefusal{fault("execution", "native executable failed before start")}
		}
		return nil, fault("uncertain", "native command failed without a verified result")
	}
	if e := cmd.Wait(); e != nil {
		if ctx.Err() != nil {
			return nil, fault("uncertain", "native command deadline or cancellation")
		}
		var exit *exec.ExitError
		if errors.As(e, &exit) {
			if exit.ExitCode() == 4 && filepath.Base(argv[0]) == "srf-identity-surface" &&
				len(argv) >= 4 && argv[1] == "start" && argv[2] == "--kind" && argv[3] == "vm" {
				stage := "unclassified"
				if !out.overflow {
					stage = vmStartRefusalStage(out.buffer.Bytes())
				}
				return nil, &vmStartRefusal{
					error: cli.ExitFault("srf-identity-surface", exit.ExitCode(), ""),
					stage: stage,
				}
			}
			if exit.ExitCode() == 2 && filepath.Base(argv[0]) == "srf-identity-surface" {
				if reason := extractHostProgramRefusal(errBuf.buffer.String(), out.buffer.String()); reason != "" {
					return nil, &preSpawnRefusal{fault("host_program_unavailable", reason)}
				}
			}
			if filepath.Base(argv[0]) == "srf-host-window" {
				if reason := extractHostWindowRefusal(errBuf.buffer.String(), out.buffer.String()); reason != "" {
					return nil, &preSpawnRefusal{fault("host_window_unavailable", reason)}
				}
				if reason := extractExitReason(errBuf.buffer.String()); reason != "" {
					return nil, &preSpawnRefusal{fault("host_window_unavailable", "host_window_unavailable: "+reason)}
				}
			}
			errFault := cli.ExitFault(filepath.Base(argv[0]), exit.ExitCode(), "")
			if reason := extractExitReason(errBuf.buffer.String()); reason != "" {
				var f *cli.Fault
				if errors.As(errFault, &f) {
					f.Detail = f.Detail + ": " + reason
				}
			}
			return nil, errFault
		}
		return nil, fault("uncertain", "native command failed without a verified result")
	}
	if ObservationStampsEnabled() && filepath.Base(argv[0]) == "srf-identity-surface" && argv[1] == "frame" {
		if trace := ObservationTraceFromContext(ctx); trace != nil {
			trace.NativePID = cmd.ProcessState.Pid()
		}
	}
	return out.buffer.Bytes(), nil
}

// NewRuntime resolves the native binary directory only from the admitted environment.
func NewRuntime(cfg Config, clock cli.Clock) (*Manager, error) {
	cfg.BinDir = os.Getenv("MV_SRF_BIN_DIR")
	cfg.SlotLiveProfile = os.Getenv("MV_SRF_LIVE_PROFILE")
	// [TARGET, unit decision] Optional trusted runtime knobs use the same bounded
	// validation as Config. Invalid explicit values fail startup, never default.
	if raw, ok := os.LookupEnv("MV_LIVENESS_INTERVAL"); ok {
		value, err := time.ParseDuration(raw)
		if err != nil || value <= 0 {
			return nil, fault("configuration", "invalid MV_LIVENESS_INTERVAL")
		}
		cfg.LivenessInterval = value
	}
	if raw, ok := os.LookupEnv("MV_LIVENESS_MISSES"); ok {
		value, err := strconv.Atoi(raw)
		if err != nil || value <= 0 {
			return nil, fault("configuration", "invalid MV_LIVENESS_MISSES")
		}
		cfg.LivenessMisses = value
	}
	var environment []string
	for _, key := range []string{"PATH", "HOME", "XDG_RUNTIME_DIR", "MV_SRF_STATE_DIR", "SRF_IDENTITY_STORE_ROOT", "SRF_PROXY_REGISTRY", "SRF_EGRESS_PROXY"} {
		if value, ok := os.LookupEnv(key); ok {
			environment = append(environment, key+"="+value)
		}
	}
	// Normal graphical sessions already supply one private RAM root in their
	// trusted profile map. Use that same root for the identity frame writer.
	if cfg.Inventory != nil {
		stateDir := os.Getenv("MV_SRF_STATE_DIR")
		frameRoot := filepath.Join(filepath.Dir(stateDir), "frames")
		for _, profile := range cfg.Profiles {
			if profile.NativeKind == "holdings" || profile.NativeKind == "host-window" {
				continue
			}
			if filepath.Base(stateDir) != "native-state" || !withinRAM(frameRoot) || profile.RAMRoot != frameRoot {
				return nil, fault("configuration", "graphical profile frame root must belong to the private session")
			}
		}
		environment = append(environment, "SRF_IDENTITY_FRAME_ROOT="+frameRoot)
	}
	runner, e := NewProcessRunner(cfg.BinDir, environment, cfg.MaxOutputBytes, cfg.Timeout)
	if e != nil {
		return nil, e
	}
	return NewManager(cfg, runner, clock)
}

const ObservationStampsPathEnv = "MV_OBS_STAGES_PATH"

var observationStampsPath = os.Getenv(ObservationStampsPathEnv)

var observationStampsEnabled = filepath.IsAbs(observationStampsPath)

func ObservationStampsEnabled() bool { return observationStampsEnabled }

type ObservationFields struct {
	CaptureID     string `json:"capture_id,omitempty"`
	SurfaceID     string `json:"surface_id,omitempty"`
	SessionID     string `json:"session_id,omitempty"`
	RunID         string `json:"run_id,omitempty"`
	CaptureSeq    uint64 `json:"capture_seq,omitempty"`
	Generation    uint64 `json:"generation,omitempty"`
	FrameDigest   string `json:"frame_digest,omitempty"`
	CaptureBranch string `json:"capture_branch,omitempty"`
	Route         string `json:"route,omitempty"`
	SkippedPolls  uint64 `json:"skipped_polls,omitempty"`
}

type observationRow struct {
	Stage         string `json:"stage"`
	MonoNS        int64  `json:"mono_ns"`
	BootID        string `json:"boot_id"`
	TimeNamespace string `json:"time_namespace"`
	PID           int    `json:"pid"`
	Role          string `json:"role"`
	FrameID       string `json:"frame_id"`
	Outcome       string `json:"outcome,omitempty"`
	Reason        string `json:"reason,omitempty"`
	AttemptID     string `json:"attempt_id"`
	ObservationFields
}

// ObservationTrace buffers timestamps while a capture owns its existing locks.
type ObservationTrace struct {
	ObservationFields
	CaptureContextErr error
	NativePID         int
	role              string
	rows              []observationRow
}

var nextObservationID atomic.Uint64

func NewObservationTrace(role string, fields ObservationFields) *ObservationTrace {
	if fields.CaptureID == "" {
		fields.CaptureID = fmt.Sprintf("%d:%d:%d", os.Getpid(), observationMonotonic(), nextObservationID.Add(1))
	}
	return &ObservationTrace{ObservationFields: fields, role: role, rows: make([]observationRow, 0, 8)}
}

func observationMonotonic() int64 {
	var ts syscall.Timespec
	_, _, errno := syscall.Syscall(syscall.SYS_CLOCK_GETTIME, 1, uintptr(unsafe.Pointer(&ts)), 0)
	if errno != 0 {
		return 0
	}
	return ts.Nano()
}

func (t *ObservationTrace) Mark(stage, outcome, reason string) {
	if ns := observationMonotonic(); ns > 0 {
		t.rows = append(t.rows, observationRow{Stage: stage, MonoNS: ns, Outcome: outcome, Reason: reason})
	}
}

// MarkNative records an event timestamp already witnessed by the child.
func (t *ObservationTrace) MarkNative(ns int64, stage string) {
	if ns <= 0 {
		return
	}
	event := observationRow{Stage: stage, MonoNS: ns}
	if t.NativePID > 0 {
		event.PID, event.Role = t.NativePID, "native"
	}
	t.rows = append(t.rows, event)
}

var observationHostClock = sync.OnceValues(func() (string, string) {
	raw, _ := os.ReadFile("/proc/sys/kernel/random/boot_id")
	ns, _ := os.Readlink("/proc/self/ns/time")
	return strings.TrimSpace(string(raw)), ns
})

func (t *ObservationTrace) Flush() {
	rows := t.rows
	t.rows = t.rows[:0]
	if len(rows) == 0 || !observationStampsEnabled {
		return
	}
	boot, ns := observationHostClock()
	if boot == "" || ns == "" {
		return
	}
	fd, err := syscall.Open(observationStampsPath, syscall.O_WRONLY|syscall.O_APPEND|syscall.O_CREAT|syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0600)
	if err != nil {
		return
	}
	defer syscall.Close(fd)
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Mode&077 != 0 || st.Nlink != 1 || st.Uid != uint32(os.Geteuid()) {
		return
	}
	frameID := t.CaptureID
	if t.Generation != 0 && t.FrameDigest != "" {
		frameID = fmt.Sprintf("%s:%d:%s", t.SurfaceID, t.Generation, t.FrameDigest)
	}
	for _, event := range rows {
		event.BootID, event.TimeNamespace = boot, ns
		if event.PID == 0 {
			event.PID, event.Role = os.Getpid(), t.role
		}
		event.FrameID, event.AttemptID, event.ObservationFields = frameID, t.CaptureID, t.ObservationFields
		line, err := json.Marshal(event)
		if err == nil && len(line) < 4096 {
			// O_APPEND and a single write keep concurrent local-file rows contiguous.
			_, _ = syscall.Write(fd, append(line, '\n'))
		}
	}
}

type observationCaptureKey struct{}

func WithObservationTrace(ctx context.Context, t *ObservationTrace) context.Context {
	return context.WithValue(ctx, observationCaptureKey{}, t)
}

func ObservationTraceFromContext(ctx context.Context) *ObservationTrace {
	t, _ := ctx.Value(observationCaptureKey{}).(*ObservationTrace)
	return t
}
