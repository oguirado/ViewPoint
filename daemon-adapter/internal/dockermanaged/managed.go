// Package dockermanaged implements the daemon-adapter custody sequence for
// managed Docker capsules using an explicit capability contract and bounded CLI seam.
package dockermanaged

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const ContractSchema = "metaviewer.docker_managed_contract/v0.3"
const maxArtifactBytes = 16 << 20
const maxExchangeEntries = 256

const (
	dockerStopGraceSeconds  = 2
	dockerStopKillAllowance = 2 * time.Second
	dockerStopCLIMargin     = 3 * time.Second
	dockerStopCLITimeout    = dockerStopGraceSeconds*time.Second + dockerStopKillAllowance + dockerStopCLIMargin + time.Second
)

var errDockerStopTimeout = errors.New("DOCKER_STOP_TIMEOUT")

const (
	CodeTraceDestinationUnset   = "TRACE_DESTINATION_UNSET"
	CodeTraceDestinationInvalid = "TRACE_DESTINATION_INVALID"
	CodeMismatchedContainer     = "MISMATCHED_CONTAINER"
	CodeForeignContainer        = "FOREIGN_CONTAINER"
	CodeInvalidArgv             = "INVALID_ARGV"
	CodeInvalidCwd              = "INVALID_CWD"
	CodeInvalidEnv              = "INVALID_ENV"
	CodeIncompatibleCapability  = "INCOMPATIBLE_CAPABILITY"
	CodeProfileQuarantined      = "PROFILE_QUARANTINED"
	CodePartialCreationLeak     = "PARTIAL_CREATION_LEAK"
	CodeArtifactMismatch        = "ARTIFACT_MISMATCH"
	CodeTeardownIncomplete      = "TEARDOWN_INCOMPLETE"
)

var (
	reAttemptID   = regexp.MustCompile(`^[0-9a-f]{32}$`)
	reCapsuleID   = regexp.MustCompile(`^capsule-[a-z0-9][a-z0-9._-]{0,63}$`)
	reSurfaceID   = regexp.MustCompile(`^surface-[a-z0-9][a-z0-9._-]{0,63}$`)
	reProfileID   = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,39}$`)
	reOwnerID     = regexp.MustCompile(`^actor-[a-z0-9][a-z0-9._-]{0,63}$`)
	reJobID       = regexp.MustCompile(`^job-[a-z0-9][a-z0-9._-]{0,63}$`)
	reRecordingID = regexp.MustCompile(`^rec-[a-z0-9][a-z0-9._-]{0,63}$`)
	reHex64       = regexp.MustCompile(`^[0-9a-f]{64}$`)
	reImageDigest = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
	reEnvKey      = regexp.MustCompile(`^[A-Z0-9_]{1,256}$`)
	reRelArtifact = regexp.MustCompile(`^[A-Za-z0-9_][A-Za-z0-9._/-]{0,511}$`)
)

var forbiddenEnvPrefixes = []string{"LD_", "DYLD_", "PYTHON", "NODE_", "ELECTRON_"}
var forbiddenEnvExact = map[string]bool{
	"BASH_ENV": true, "ENV": true, "GCONV_PATH": true, "HOSTALIASES": true,
	"ZDOTDIR": true, "GLIBC_TUNABLES": true, "LOCPATH": true, "NLSPATH": true,
	"TZDIR": true, "DOCKER_HOST": true, "DOCKER_CONFIG": true,
}

type RefusalError struct {
	Code   string
	Detail string
	Leaked []LeakedResource
}

func (e *RefusalError) Error() string {
	return e.Code + ": " + e.Detail
}

func refuse(code, detail string, leaked ...LeakedResource) error {
	return &RefusalError{Code: code, Detail: detail, Leaked: leaked}
}

type RetainedAuthority struct {
	// NetworkMode is the v0.3 descriptor field. A v0.4 capsule selects
	// its actual network through RunSpec.NetworkPolicy.
	NetworkMode           string   `json:"network_mode"`
	User                  string   `json:"user"`
	ReadonlyRootfs        bool     `json:"readonly_rootfs"`
	CapDropAll            bool     `json:"cap_drop_all"`
	NoNewPrivileges       bool     `json:"no_new_privileges"`
	DockerSocketDelegated bool     `json:"docker_socket_delegated"`
	WritableMounts        []string `json:"writable_mounts"`
}

type CapabilityDescriptor struct {
	Schema               string            `json:"schema"`
	Kind                 string            `json:"kind"`
	Backend              string            `json:"backend"`
	ISA                  string            `json:"isa"`
	CommandForm          string            `json:"command_form"`
	MaxArgvItems         int               `json:"max_argv_items"`
	MaxArgvBytes         int               `json:"max_argv_bytes"`
	MaxCwdBytes          int               `json:"max_cwd_bytes"`
	MaxStreamBytes       int               `json:"max_stream_bytes"`
	MaxTimeoutMS         int               `json:"max_timeout_ms"`
	MaxActiveRuns        int               `json:"max_active_runs"`
	SupportsCancellation bool              `json:"supports_cancellation"`
	SupportsRewind       bool              `json:"supports_rewind"`
	RetainedAuthority    RetainedAuthority `json:"retained_authority"`
}

func DefaultCapability(isa string) CapabilityDescriptor {
	return CapabilityDescriptor{
		Schema:               ContractSchema,
		Kind:                 "capability_descriptor",
		Backend:              "docker",
		ISA:                  isa,
		CommandForm:          "argv",
		MaxArgvItems:         64,
		MaxArgvBytes:         16384,
		MaxCwdBytes:          1024,
		MaxStreamBytes:       65536,
		MaxTimeoutMS:         60000,
		MaxActiveRuns:        1,
		SupportsCancellation: true,
		SupportsRewind:       false,
		RetainedAuthority: RetainedAuthority{
			NetworkMode:           "none",
			User:                  "10001:10001",
			ReadonlyRootfs:        true,
			CapDropAll:            true,
			NoNewPrivileges:       true,
			DockerSocketDelegated: false,
			WritableMounts:        []string{"/profile", "/srfview"},
		},
	}
}

func ValidateCapability(c CapabilityDescriptor) error {
	if c.Schema != ContractSchema || c.Kind != "capability_descriptor" || c.Backend != "docker" || (c.ISA != "aarch64" && c.ISA != "x86_64") || c.CommandForm != "argv" {
		return refuse(CodeIncompatibleCapability, "invalid Docker capability identity")
	}
	if c.MaxArgvItems < 1 || c.MaxArgvItems > 64 || c.MaxArgvBytes < 1 || c.MaxArgvBytes > 16384 || c.MaxCwdBytes < 8 || c.MaxCwdBytes > 1024 || c.MaxStreamBytes < 1 || c.MaxStreamBytes > 65536 || c.MaxTimeoutMS < 1 || c.MaxTimeoutMS > 60000 || c.MaxActiveRuns != 1 || !c.SupportsCancellation || c.SupportsRewind {
		return refuse(CodeIncompatibleCapability, "capability limits outside contract bounds")
	}
	ra := c.RetainedAuthority
	if ra.NetworkMode != "none" || ra.User != "10001:10001" || !ra.ReadonlyRootfs || !ra.CapDropAll || !ra.NoNewPrivileges || ra.DockerSocketDelegated || len(ra.WritableMounts) < 1 || len(ra.WritableMounts) > 4 {
		return refuse(CodeIncompatibleCapability, "retained authority violates Docker custody invariants")
	}
	for _, m := range ra.WritableMounts {
		if m != "/profile" && m != "/srfview" {
			return refuse(CodeIncompatibleCapability, "unapproved writable mount "+m)
		}
	}
	return nil
}

func ValidateCommandSpec(cap CapabilityDescriptor, argv []string, cwd string, env map[string]string, timeoutMS int) error {
	if len(argv) < 1 || len(argv) > cap.MaxArgvItems {
		return refuse(CodeInvalidArgv, "argv item count outside capability bounds")
	}
	totalBytes := 0
	for i, arg := range argv {
		if arg == "" || len(arg) > 4096 || strings.ContainsRune(arg, 0) {
			return refuse(CodeInvalidArgv, "argv item empty, oversized or contains NUL")
		}
		if i == 0 {
			if !strings.HasPrefix(arg, "/") || strings.HasPrefix(arg, "//") || filepath.Clean(arg) != arg || strings.Contains(arg, "..") {
				return refuse(CodeInvalidArgv, "argv[0] must be a canonical absolute container executable path")
			}
		}
		totalBytes += len(arg)
	}
	if totalBytes > cap.MaxArgvBytes {
		return refuse(CodeInvalidArgv, "total argv UTF-8 length exceeds cap")
	}
	if len(cwd) < 8 || len(cwd) > cap.MaxCwdBytes || strings.ContainsAny(cwd, "\x00\r\n") {
		return refuse(CodeInvalidCwd, "cwd length or control characters invalid")
	}
	for _, r := range cwd {
		if r < 0x20 || r == 0x7f {
			return refuse(CodeInvalidCwd, "cwd contains control rune")
		}
	}
	if filepath.Clean(cwd) != cwd || (cwd != "/profile" && !strings.HasPrefix(cwd, "/profile/")) {
		return refuse(CodeInvalidCwd, "cwd must resolve strictly within /profile")
	}
	for _, seg := range strings.Split(strings.TrimPrefix(cwd, "/profile"), "/") {
		if seg == "" {
			continue
		}
		for _, ch := range seg {
			if !((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '.' || ch == '_' || ch == '-') {
				return refuse(CodeInvalidCwd, "cwd segment contains disallowed character")
			}
		}
	}
	if len(env) > 64 {
		return refuse(CodeInvalidEnv, "environment exceeds key ceiling")
	}
	for k, v := range env {
		if !reEnvKey.MatchString(k) || forbiddenEnvExact[k] || len(v) > 65536 || strings.ContainsRune(v, 0) {
			return refuse(CodeInvalidEnv, "forbidden or malformed environment variable "+k)
		}
		for _, pfx := range forbiddenEnvPrefixes {
			if strings.HasPrefix(k, pfx) {
				return refuse(CodeInvalidEnv, "forbidden environment prefix "+k)
			}
		}
	}
	if timeoutMS < 1 || timeoutMS > cap.MaxTimeoutMS {
		return refuse(CodeInvalidArgv, "timeout_ms outside capability bounds")
	}
	return nil
}

type PIDIdentity struct {
	PID        uint64 `json:"pid"`
	StartTicks uint64 `json:"start_ticks"`
}

type ContainerBinding struct {
	CapsuleID      string            `json:"capsule_id"`
	SurfaceID      string            `json:"surface_id"`
	ProfileID      string            `json:"profile_id"`
	AttemptID      string            `json:"attempt_id"`
	OwnerID        string            `json:"owner_id"`
	Generation     uint64            `json:"generation"`
	ContainerName  string            `json:"container_name"`
	CID            string            `json:"cid"`
	RunID          string            `json:"run_id"`
	ImageID        string            `json:"image_id"`
	Labels         map[string]string `json:"labels"`
	NativePID      PIDIdentity       `json:"native_pid"`
	ExchangeDir    string            `json:"exchange_dir"`
	ExchangeDevice uint64            `json:"exchange_device"`
	ExchangeInode  uint64            `json:"exchange_inode"`
	networkPolicy  string
	resourceCaps   dockercapsule.ResourceCaps
}

type RecordingSummary struct {
	RecordingID     string `json:"recording_id"`
	DestinationPath string `json:"destination_path"`
	TraceSHA256     string `json:"trace_sha256"`
	ByteCount       int    `json:"byte_count"`
	EventCount      int    `json:"event_count"`
	State           string `json:"state"`
}

type CommandSummary struct {
	JobID          string       `json:"job_id"`
	Argv           []string     `json:"argv"`
	Cwd            string       `json:"cwd"`
	TimeoutMS      int          `json:"timeout_ms"`
	Cause          string       `json:"cause"`
	ExitCode       *int         `json:"exit_code"`
	Signal         *int         `json:"signal"`
	OutputComplete bool         `json:"output_complete"`
	StdoutSHA256   string       `json:"stdout_sha256"`
	StderrSHA256   string       `json:"stderr_sha256"`
	ExecPID        *PIDIdentity `json:"exec_pid"`
	WrapperPID     *PIDIdentity `json:"-"`
	Stdout         []byte       `json:"-"`
	Stderr         []byte       `json:"-"`
}

type ArtifactRef struct {
	Relpath   string `json:"relpath"`
	HostPath  string `json:"host_path"`
	SHA256    string `json:"sha256"`
	ByteCount int    `json:"byte_count"`
	Device    uint64 `json:"device"`
	Inode     uint64 `json:"inode"`
	CapsuleID string `json:"capsule_id"`
	CID       string `json:"cid"`
	JobID     string `json:"job_id"`
	raw       []byte
}

type TeardownSummary struct {
	ContainerAbsent    bool `json:"container_absent"`
	PIDAbsent          bool `json:"pid_absent"`
	StateAbsent        bool `json:"state_absent"`
	RAMDirAbsent       bool `json:"ram_dir_absent"`
	QuarantineReleased bool `json:"quarantine_released"`
	Retired            bool `json:"retired"`
}

type LeakedResource struct {
	ResourceKind       string `json:"resource_kind"`
	Identifier         string `json:"identifier"`
	Remediated         bool   `json:"remediated"`
	RetainedQuarantine bool   `json:"retained_quarantine"`
}

type CustodyEvent struct {
	Schema      string  `json:"schema"`
	Kind        string  `json:"kind"`
	Seq         uint64  `json:"seq"`
	Stage       string  `json:"stage"`
	AttemptID   string  `json:"attempt_id"`
	CapsuleID   string  `json:"capsule_id"`
	SurfaceID   string  `json:"surface_id"`
	ProfileID   string  `json:"profile_id"`
	OwnerID     string  `json:"owner_id"`
	Generation  uint64  `json:"generation"`
	RefusalCode *string `json:"refusal_code"`
	Detail      string  `json:"detail"`
}

type CreateRequest struct {
	AttemptID        string
	CapsuleID        string
	SurfaceID        string
	ProfileID        string
	OwnerID          string
	Generation       uint64
	ImageID          string
	ResourceCaps     dockercapsule.ResourceCaps
	NetworkPolicy    string
	PerceptionLevel  int
	ExchangeDir      string
	RequireRecording bool
	RecordingID      string
	TraceDestination string
}

type CommandRequest struct {
	JobID                   string
	Argv                    []string
	Cwd                     string
	Env                     map[string]string
	TimeoutMS               int
	ExpectedArtifactRelpath string
}

type inspectPayload struct {
	ID              string            `json:"Id"`
	Name            string            `json:"Name"`
	Image           string            `json:"Image"`
	Running         bool              `json:"Running"`
	PID             uint64            `json:"Pid"`
	StartTicks      uint64            `json:"StartTicks"`
	NetworkMode     string            `json:"NetworkMode"`
	ReadonlyRootfs  bool              `json:"ReadonlyRootfs"`
	CapDropAll      *bool             `json:"CapDropAll"`
	NoNewPrivileges *bool             `json:"NoNewPrivileges"`
	User            string            `json:"User"`
	Workdir         string            `json:"Workdir"`
	Labels          map[string]string `json:"Labels"`
	Mounts          []struct {
		Source      string `json:"Source"`
		Destination string `json:"Destination"`
		RW          bool   `json:"RW"`
	} `json:"Mounts"`
}

type inodeRecord struct {
	mtim   syscall.Timespec
	ctim   syscall.Timespec
	sha256 string
}

type inodeKey struct {
	dev uint64
	ino uint64
}

type activeExec struct {
	done   chan struct{}
	jobID  string
	cancel context.CancelFunc
	cmd    *exec.Cmd
	pid    *PIDIdentity
}

type ManagedSession struct {
	manager         *Manager
	commandPort     dockercapsule.CommandPerception[CommandSummary, ArtifactRef]
	runSpec         dockercapsule.RunSpec
	intent          dockercapsule.Intent
	witness         *cleanupObservation
	witnessProof    *dockercapsule.WitnessVerdict
	ledgerReleased  bool
	receipts        []dockercapsule.CommandCapture
	traceCapture    []byte
	Binding         ContainerBinding
	StatePath       string
	RAMRunDir       string
	Reservation     dockercapsule.Reservation
	capProof        dockercapsule.KernelCapProof
	TraceFile       *os.File
	TracePath       string
	RecordingID     string
	TraceEvents     int
	TraceBytes      int
	traceErr        error
	traceDigest     hash.Hash
	pendingTraceJob bool
	closing         bool
	Recording       *RecordingSummary
	LastCommand     *CommandSummary
	LastArtifact    *ArtifactRef
	Teardown        *TeardownSummary
	teardownErr     error
	running         *activeExec
}

type Manager struct {
	mu                      sync.Mutex
	cap                     CapabilityDescriptor
	cliPath                 string
	cliEnv                  []string
	fakeStateDir            string
	stateRoot               string
	ramRoot                 string
	timeout                 time.Duration
	quarantined             map[string]bool
	sessions                map[string]*ManagedSession
	events                  []CustodyEvent
	pidObserver             func(uint64) (*PIDIdentity, error)
	capsule                 CapsuleConfig
	witnessHost             func(context.Context, witnessInventory) error
	proveCaps               func(dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error)
	PostBindHook            func() error
	TraceWriteHook          func(*os.File) error
	qualificationCheckpoint func(dockercapsule.RecoveryRequest)
	qualificationNetwork    func(dockercapsule.KernelCapProof) error
	measurement             *capsuleMeasurement
}

// CapsuleConfig supplies host admission and command policy.
type CapsuleConfig struct {
	Ledger     dockercapsule.AdmissionLedger
	DenyShells bool
	// WitnessScript is the absolute path to the independent W0 Docker profile.
	WitnessScript string
}

func NewManager(cap CapabilityDescriptor, cliPath, stateRoot, ramRoot string, extraEnv []string, config ...CapsuleConfig) (*Manager, error) {
	var capsule CapsuleConfig
	if len(config) > 1 {
		return nil, refuse(CodeIncompatibleCapability, "multiple Docker capsule configurations")
	}
	if len(config) == 1 {
		capsule = config[0]
	}
	if capsule.WitnessScript != "" && (!filepath.IsAbs(capsule.WitnessScript) || filepath.Clean(capsule.WitnessScript) != capsule.WitnessScript) {
		return nil, refuse(CodeIncompatibleCapability, "W0 witness path must be canonical and absolute")
	}
	if err := ValidateCapability(cap); err != nil {
		return nil, err
	}
	if err := checkPrivateDirWithCode(stateRoot, CodeIncompatibleCapability); err != nil {
		return nil, err
	}
	if err := checkPrivateDirWithCode(ramRoot, CodeIncompatibleCapability); err != nil {
		return nil, err
	}
	if !filepath.IsAbs(cliPath) || filepath.Clean(cliPath) != cliPath {
		return nil, refuse(CodeIncompatibleCapability, "cliPath must be canonical absolute path")
	}
	nativeStateDir := filepath.Join(stateRoot, "native-state")
	if err := os.Mkdir(nativeStateDir, 0700); err != nil && !errors.Is(err, os.ErrExist) {
		return nil, err
	}
	if err := checkPrivateDirWithCode(nativeStateDir, CodeIncompatibleCapability); err != nil {
		return nil, err
	}
	dockerConfig := filepath.Join(stateRoot, "docker-cli-config")
	if err := os.Mkdir(dockerConfig, 0700); err != nil && !errors.Is(err, os.ErrExist) {
		return nil, err
	}
	if err := checkPrivateDir(dockerConfig); err != nil {
		return nil, err
	}
	entries, err := os.ReadDir(dockerConfig)
	if err != nil || len(entries) != 0 {
		return nil, refuse(CodeIncompatibleCapability, "local Docker CLI configuration directory must be empty")
	}
	env := []string{"PATH=/usr/bin:/bin", "DOCKER_HOST=unix:///var/run/docker.sock", "DOCKER_CONFIG=" + dockerConfig}
	var fakeStateDir string
	for _, e := range extraEnv {
		if strings.HasPrefix(e, "MV_DOCKER_FAKE_") {
			env = append(env, e)
			if strings.HasPrefix(e, "MV_DOCKER_FAKE_STATE=") {
				fakeStateDir = strings.TrimPrefix(e, "MV_DOCKER_FAKE_STATE=")
			}
		}
	}
	return &Manager{
		cap:          cap,
		cliPath:      cliPath,
		cliEnv:       env,
		fakeStateDir: fakeStateDir,
		stateRoot:    stateRoot,
		ramRoot:      ramRoot,
		timeout:      10 * time.Second,
		quarantined:  make(map[string]bool),
		sessions:     make(map[string]*ManagedSession),
		pidObserver:  ReadProcPID,
		capsule:      capsule,
		proveCaps:    dockercapsule.ProveKernelCaps,
	}, nil
}

func ReadProcPID(pid uint64) (*PIDIdentity, error) {
	if pid == 0 {
		return nil, errors.New("zero pid")
	}
	raw, err := os.ReadFile(filepath.Join("/proc", strconv.FormatUint(pid, 10), "stat"))
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	text := string(raw)
	idx := strings.LastIndex(text, ") ")
	if idx < 0 || !strings.HasPrefix(text, strconv.FormatUint(pid, 10)+" (") {
		return nil, errors.New("malformed proc stat")
	}
	fields := strings.Fields(text[idx+2:])
	if len(fields) < 20 {
		return nil, errors.New("short proc stat")
	}
	if fields[0] == "Z" || fields[0] == "X" {
		return nil, nil
	}
	start, err := strconv.ParseUint(fields[19], 10, 64)
	if err != nil || (start == 0 && pid != 1) {
		return nil, errors.New("invalid start_ticks")
	}
	return &PIDIdentity{PID: pid, StartTicks: start}, nil
}

func isConfirmedAbsent(path string) (bool, error) {
	_, err := os.Lstat(path)
	if err == nil {
		return false, nil
	}
	if errors.Is(err, os.ErrNotExist) {
		return true, nil
	}
	return false, err
}

func syncDir(path string) error {
	dfd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return err
	}
	defer syscall.Close(dfd)
	return syscall.Fsync(dfd)
}

func sha256Hex(b []byte) string {
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:])
}

func checkPrivateDirWithCode(path, refusalCode string) error {
	if path == "" || !filepath.IsAbs(path) || strings.HasPrefix(path, "//") || filepath.Clean(path) != path {
		return refuse(refusalCode, "canonical absolute directory path required")
	}
	st, err := os.Lstat(path)
	if err != nil || !st.IsDir() || st.Mode()&os.ModeSymlink != 0 {
		return refuse(refusalCode, "directory missing or symlinked")
	}
	real, err := filepath.EvalSymlinks(path)
	if err != nil || real != path {
		return refuse(refusalCode, "directory ancestor symlink refused")
	}
	sys, ok := st.Sys().(*syscall.Stat_t)
	if !ok || sys.Uid != uint32(os.Getuid()) || st.Mode().Perm() != 0700 {
		return refuse(refusalCode, "owner-private 0700 directory required")
	}
	return nil
}

func checkPrivateDir(path string) error {
	return checkPrivateDirWithCode(path, CodeTraceDestinationInvalid)
}

func protectedProfile(id string) bool {
	return strings.HasPrefix(id, "srf-id-cuentas-") || strings.HasPrefix(id, "srf-id-perplexity-") || strings.HasPrefix(id, "srf-pg-")
}

func isForeignLabels(labels map[string]string, req CreateRequest) bool {
	if labels["metaviewer.managed"] != "true" || labels["metaviewer.owner_id"] == "" ||
		labels["metaviewer.capsule_id"] == "" {
		return true
	}
	if ownerLabel, ok := labels["metaviewer.owner_id"]; ok && ownerLabel != req.OwnerID {
		return true
	}
	if capLabel, ok := labels["metaviewer.capsule_id"]; ok && capLabel != req.CapsuleID && labels["metaviewer.attempt_id"] != req.AttemptID {
		return true
	}
	return false
}

func matchesOwnershipLabels(actual, expected map[string]string) bool {
	for key, value := range actual {
		if want, ok := expected[key]; strings.HasPrefix(key, "metaviewer.") && (!ok || want != value) {
			return false
		}
	}
	for key, value := range expected {
		if actual[key] != value {
			return false
		}
	}
	return true
}

func validateInspectedPosture(in *inspectPayload, expectedCID, containerName, imageID string, wantLabels map[string]string, payloadDir, networkPolicy string, expectRunning bool) error {
	if in == nil || !reHex64.MatchString(in.ID) {
		return errors.New("container Id missing or malformed")
	}
	if expectedCID != "" && in.ID != expectedCID {
		return errors.New("inspected container Id differs from bound CID")
	}
	if in.Name != "/"+containerName || in.Image != imageID {
		return errors.New("container Name or Image mismatch")
	}
	if expectRunning {
		if !in.Running || in.PID == 0 {
			return errors.New("started container must report Running=true and positive Pid")
		}
	} else {
		if in.Running || in.PID != 0 {
			return errors.New("newly created container must remain stopped until explicit start")
		}
	}
	capDropOK := in.CapDropAll != nil && *in.CapDropAll
	noNewPrivsOK := in.NoNewPrivileges != nil && *in.NoNewPrivileges
	if in.NetworkMode != networkPolicy || !in.ReadonlyRootfs || !capDropOK || !noNewPrivsOK || in.User != "10001:10001" || in.Workdir != "/profile" {
		return errors.New("container security posture or workdir mismatch")
	}
	if !matchesOwnershipLabels(in.Labels, wantLabels) {
		return errors.New("container ownership label mismatch")
	}
	if len(in.Mounts) != 1 || in.Mounts[0].Destination != "/profile" ||
		in.Mounts[0].Source != payloadDir || !in.Mounts[0].RW {
		return errors.New("expected one writable /profile mount from the profile payload directory")
	}
	return nil
}

func validateCapsulePosture(in *parsedDockerInspect, cid, name, image string, labels map[string]string, payloadDir, network string, running bool, caps dockercapsule.ResourceCaps) error {
	if err := validateInspectedPosture(&in.inspectPayload, cid, name, image, labels, payloadDir, network, running); err != nil {
		return err
	}
	if in.networks == nil || len(in.networks) > 1 || (running && network == dockercapsule.NetworkBridge && len(in.networks) != 1) {
		return errors.New("Docker network attachment inventory is unverified")
	}
	for attached := range in.networks {
		if attached != network {
			return errors.New("Docker has an unexpected network attachment")
		}
	}
	configured, err := in.configuredCaps()
	if err != nil {
		return err
	}
	return configured.validateConfiguredCaps(caps.MemoryMaxBytes, caps.PidsMax)
}

func (m *Manager) appendEventLocked(stage string, req CreateRequest, code *string, detail string) {
	if len(detail) > 512 {
		detail = detail[:512]
	}
	ev := CustodyEvent{
		Schema:      ContractSchema,
		Kind:        "custody_event",
		Seq:         uint64(len(m.events) + 1),
		Stage:       stage,
		AttemptID:   req.AttemptID,
		CapsuleID:   req.CapsuleID,
		SurfaceID:   req.SurfaceID,
		ProfileID:   req.ProfileID,
		OwnerID:     req.OwnerID,
		Generation:  req.Generation,
		RefusalCode: code,
		Detail:      detail,
	}
	m.events = append(m.events, ev)
}

func (m *Manager) Events() []CustodyEvent {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := make([]CustodyEvent, len(m.events))
	copy(out, m.events)
	return out
}

func (m *Manager) IsQuarantined(profileID string) bool {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.quarantined[profileID] {
		return true
	}
	if !reProfileID.MatchString(profileID) {
		return false
	}
	absent, err := isConfirmedAbsent(m.createRollbackPath("srf-dk-" + profileID))
	return err != nil || !absent
}

type cappedBuffer struct {
	buf      bytes.Buffer
	limit    int
	overflow bool
}

func (c *cappedBuffer) Write(p []byte) (int, error) {
	if c.buf.Len()+len(p) > c.limit {
		c.overflow = true
		prefix := p[:c.limit-c.buf.Len()]
		_, _ = c.buf.Write(prefix)
		return len(p), nil
	}
	return c.buf.Write(p)
}

func (m *Manager) runCLI(ctx context.Context, args ...string) ([]byte, []byte, error) {
	return m.runCLIWithTimeout(ctx, m.timeout, args...)
}

func (m *Manager) runCLIWithTimeout(ctx context.Context, timeout time.Duration, args ...string) ([]byte, []byte, error) {
	runCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := exec.CommandContext(runCtx, m.cliPath, args...)
	cmd.Env = append([]string(nil), m.cliEnv...)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.Cancel = func() error {
		if cmd.Process == nil {
			return os.ErrProcessDone
		}
		err := syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		if errors.Is(err, syscall.ESRCH) {
			return os.ErrProcessDone
		}
		return err
	}
	out := &cappedBuffer{limit: m.cap.MaxStreamBytes}
	errBuf := &cappedBuffer{limit: m.cap.MaxStreamBytes}
	cmd.Stdout = out
	cmd.Stderr = errBuf
	err := cmd.Run()
	if err != nil && runCtx.Err() != nil {
		err = errors.Join(err, runCtx.Err())
	}
	if out.overflow || errBuf.overflow {
		err = errors.Join(err, errors.New("CLI output exceeded bound"))
	}
	return out.buf.Bytes(), errBuf.buf.Bytes(), err
}

func expectedLabels(req CreateRequest, runID string) map[string]string {
	return map[string]string{
		"metaviewer.managed":               "true",
		"metaviewer.capsule_id":            req.CapsuleID,
		"metaviewer.surface_id":            req.SurfaceID,
		"metaviewer.profile_id":            req.ProfileID,
		"metaviewer.attempt_id":            req.AttemptID,
		"metaviewer.owner_id":              req.OwnerID,
		"metaviewer.run_id":                runID,
		"metaviewer.generation":            strconv.FormatUint(req.Generation, 10),
		dockercapsule.PerceptionLevelLabel: "0",
	}
}

func writeAtomicPrivate(path string, data []byte) error {
	parent := filepath.Dir(path)
	tmp, err := os.CreateTemp(parent, ".stage-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName)
	if err := tmp.Chmod(0600); err != nil {
		tmp.Close()
		return err
	}
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Link(tmpName, path); err != nil {
		return err
	}
	os.Remove(tmpName)
	return syncDir(parent)
}

func (m *Manager) inspectContainer(ctx context.Context, target string) (*parsedDockerInspect, error) {
	out, _, err := m.runCLI(ctx, "inspect", "--type", "container", target)
	if err != nil {
		return nil, err
	}
	return parseDockerInspect(out)
}

func (m *Manager) inspectLocalImage(ctx context.Context, imageID string) error {
	out, _, err := m.runCLI(ctx, "image", "inspect", imageID)
	if err != nil {
		return fmt.Errorf("cannot inspect the pinned local image: %w", err)
	}
	var rows []struct {
		ID     string `json:"Id"`
		Config *struct {
			Volumes map[string]json.RawMessage
		}
	}
	if err := json.Unmarshal(out, &rows); err != nil {
		return fmt.Errorf("decode pinned local image inspect: %w", err)
	}
	if len(rows) != 1 || rows[0].ID != imageID || rows[0].Config == nil {
		return errors.New("pinned local image ID or Config is unverified")
	}
	if len(rows[0].Config.Volumes) != 0 {
		return errors.New("pinned local image declares Config.Volumes")
	}
	return nil
}

// CreateRunSpec allocates from a v0.4 wire request after applying its defaults.
func (m *Manager) CreateRunSpec(ctx context.Context, data []byte) (*ManagedSession, error) {
	spec, err := dockercapsule.ParseRunSpec(data)
	if err != nil {
		return nil, refuse(CodeIncompatibleCapability, err.Error())
	}
	return m.Create(ctx, CreateRequest{
		AttemptID: spec.AttemptID, CapsuleID: spec.CapsuleID, SurfaceID: spec.SurfaceID, ProfileID: spec.ProfileID,
		OwnerID: spec.OwnerID, Generation: spec.Generation, ImageID: spec.ImageID, ExchangeDir: spec.ExchangeDir,
		ResourceCaps: spec.ResourceCaps, NetworkPolicy: spec.NetworkPolicy, PerceptionLevel: spec.PerceptionLevel,
		RequireRecording: spec.RequireRecording, RecordingID: spec.RecordingID, TraceDestination: spec.TraceDestination,
	})
}

func (req CreateRequest) runSpec() dockercapsule.RunSpec {
	return dockercapsule.RunSpec{
		Schema: "metaviewer.docker_capsule_contract/v0.4", Kind: "run_spec",
		AttemptID: req.AttemptID, CapsuleID: req.CapsuleID, SurfaceID: req.SurfaceID,
		ProfileID: req.ProfileID, OwnerID: req.OwnerID, Generation: req.Generation, ImageID: req.ImageID,
		ResourceCaps: req.ResourceCaps, NetworkPolicy: req.NetworkPolicy, PerceptionLevel: req.PerceptionLevel,
		ExchangeDir: req.ExchangeDir, RequireRecording: req.RequireRecording,
		RecordingID: req.RecordingID, TraceDestination: req.TraceDestination,
	}
}

func (m *Manager) listMatchingContainers(ctx context.Context, filter string) ([]string, error) {
	out, _, err := m.runCLI(ctx, "ps", "--all", "--quiet", "--no-trunc", "--filter", filter)
	if err != nil {
		return nil, err
	}
	var ids []string
	for _, line := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		line = strings.TrimSpace(line)
		if line != "" {
			if !reHex64.MatchString(line) {
				return nil, errors.New("inventory returned a malformed container ID")
			}
			ids = append(ids, line)
		}
	}
	return ids, nil
}

func (m *Manager) Create(ctx context.Context, req CreateRequest) (_ *ManagedSession, createErrResult error) {
	m.mu.Lock()
	defer m.mu.Unlock()

	if !reAttemptID.MatchString(req.AttemptID) || !reCapsuleID.MatchString(req.CapsuleID) || !reSurfaceID.MatchString(req.SurfaceID) || !reProfileID.MatchString(req.ProfileID) || protectedProfile(req.ProfileID) || !reOwnerID.MatchString(req.OwnerID) || req.Generation == 0 || !reImageDigest.MatchString(req.ImageID) {
		code := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &code, "invalid create identity or unpinned image")
		return nil, refuse(code, "invalid create identity or unpinned image")
	}
	if m.quarantined[req.ProfileID] {
		code := CodeProfileQuarantined
		m.appendEventLocked("preflight_refused", req, &code, "profile quarantined by unresolved custody")
		return nil, refuse(code, "profile quarantined by unresolved custody")
	}
	for _, s := range m.sessions {
		if s.Binding.ProfileID == req.ProfileID || s.Binding.CapsuleID == req.CapsuleID {
			code := CodeProfileQuarantined
			m.appendEventLocked("preflight_refused", req, &code, "profile or capsule already active")
			return nil, refuse(code, "profile or capsule already active")
		}
	}
	if req.RequireRecording {
		if strings.TrimSpace(req.TraceDestination) == "" {
			code := CodeTraceDestinationUnset
			m.appendEventLocked("preflight_refused", req, &code, "recording trace destination unset before allocation")
			return nil, refuse(code, "recording trace destination unset before allocation")
		}
		if !reRecordingID.MatchString(req.RecordingID) {
			code := CodeTraceDestinationInvalid
			m.appendEventLocked("preflight_refused", req, &code, "invalid recording_id")
			return nil, refuse(code, "invalid recording_id")
		}
		if err := checkPrivateDir(req.TraceDestination); err != nil {
			code := CodeTraceDestinationInvalid
			m.appendEventLocked("preflight_refused", req, &code, err.Error())
			return nil, refuse(code, err.Error())
		}
		profTracePre := filepath.Join(req.TraceDestination, req.ProfileID)
		absPre, errPre := isConfirmedAbsent(profTracePre)
		if errPre != nil {
			code := CodeTraceDestinationInvalid
			m.appendEventLocked("preflight_refused", req, &code, errPre.Error())
			return nil, refuse(code, errPre.Error())
		}
		if !absPre {
			if err := checkPrivateDir(profTracePre); err != nil {
				code := CodeTraceDestinationInvalid
				m.appendEventLocked("preflight_refused", req, &code, err.Error())
				return nil, refuse(code, err.Error())
			}
		}
	}
	if err := checkPrivateDirWithCode(req.ExchangeDir, CodeIncompatibleCapability); err != nil {
		code := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &code, "exchange directory must be canonical 0700")
		return nil, refuse(code, "exchange directory must be canonical 0700")
	}
	exStatInfo, err := os.Lstat(req.ExchangeDir)
	if err != nil {
		return nil, err
	}
	exStat := exStatInfo.Sys().(*syscall.Stat_t)
	profilePayloadDir := filepath.Dir(req.ExchangeDir)
	spec := req.runSpec()
	if err := dockercapsule.ValidateRunSpec(spec); err != nil {
		code := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &code, err.Error())
		return nil, refuse(code, err.Error())
	}
	if err := dockercapsule.ValidatePerceptionLevel(req.PerceptionLevel); err != nil {
		code := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &code, err.Error())
		return nil, refuse("UNSUPPORTED", err.Error())
	}
	if strings.Contains(profilePayloadDir, ":") {
		code := CodeIncompatibleCapability
		detail := "unsupported Docker payload bind source"
		m.appendEventLocked("preflight_refused", req, &code, detail)
		return nil, refuse(code, detail)
	}

	containerName := "srf-dk-" + req.ProfileID
	runID := containerName
	labels := expectedLabels(req, runID)
	ramRunDir := filepath.Join(m.ramRoot, runID)
	nativeStateDir := filepath.Join(m.stateRoot, "native-state")
	statePath := filepath.Join(nativeStateDir, containerName+".json")
	intentPath := filepath.Join(nativeStateDir, containerName+".intent.json")
	rollbackPath := m.createRollbackPath(containerName)
	for _, record := range []string{intentPath, statePath, rollbackPath} {
		if absent, err := isConfirmedAbsent(record); err != nil || !absent {
			code := CodeProfileQuarantined
			detail := "an earlier Docker capsule custody record requires cleanup verification"
			m.appendEventLocked("preflight_refused", req, &code, detail)
			return nil, refuse(code, detail)
		}
	}
	if m.capsule.Ledger == nil {
		code := CodeIncompatibleCapability
		detail := "Docker capsule admission ledger is unavailable"
		m.appendEventLocked("preflight_refused", req, &code, detail)
		return nil, refuse(code, detail)
	}
	if ledger, ok := m.capsule.Ledger.(*PythonLedger); ok {
		if err := ledger.checkExchange(req.ProfileID, req.ExchangeDir); err != nil {
			code := CodeIncompatibleCapability
			m.appendEventLocked("preflight_refused", req, &code, err.Error())
			return nil, refuse(code, err.Error())
		}
	}
	imageDone := m.measurement.span("image_inspect")
	imageErr := m.inspectLocalImage(ctx, req.ImageID)
	imageDone()
	if err := imageErr; err != nil {
		code := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &code, err.Error())
		return nil, refuse(code, err.Error())
	}
	m.measurement.mark("image_ready")
	driver, _, err := m.runCLI(ctx, "info", "--format", "{{.CgroupDriver}}")
	if err != nil || strings.TrimSpace(string(driver)) != "systemd" {
		code := CodeIncompatibleCapability
		detail := "local Docker daemon systemd cgroup driver is unverified"
		m.appendEventLocked("preflight_refused", req, &code, detail)
		return nil, refuse(code, detail)
	}

	var witness *cleanupObservation
	ledger := observeBeforeReserve{
		AdmissionLedger: m.capsule.Ledger,
		observe: func(ctx context.Context) error {
			var err error
			witness, err = m.beginCleanupObservation(ctx, spec)
			return err
		},
	}
	admissionDone := m.measurement.span("admission")
	reservation, err := dockercapsule.ReserveCapsule(ctx, ledger, spec)
	admissionDone()
	if err != nil {
		// Custody events use the v0.3 enum. Keep the specific PSI refusal for the caller.
		eventCode := CodeIncompatibleCapability
		m.appendEventLocked("preflight_refused", req, &eventCode, err.Error())
		if errors.Is(err, dockercapsule.ErrPSIPressureExceeded) {
			return nil, refuse(dockercapsule.ErrPSIPressureExceeded.Error(), err.Error())
		}
		var refusal *RefusalError
		if errors.As(err, &refusal) {
			return nil, refusal
		}
		return nil, fmt.Errorf("%w: %w", refuse(eventCode, err.Error()), err)
	}
	var intent dockercapsule.Intent
	var issuedCID string
	nativeRetired, dispatched := true, false
	m.quarantined[req.ProfileID] = true
	defer func() {
		if createErrResult == nil {
			return
		}
		ctx := context.WithoutCancel(ctx)
		// Keep the fence recoverable across the gap between unlinking the
		// intent and releasing the reservation.
		handoff := createRollbackRecord{
			Reservation: reservation, RunSpec: req.runSpec(), Intent: intent,
			IssuedCID: issuedCID, NativeRetired: nativeRetired, Dispatched: dispatched,
		}
		raw, err := json.Marshal(handoff)
		if err == nil {
			err = writeAtomicPrivate(rollbackPath, raw)
		}
		cleanupErr := dockercapsule.ErrCleanupUnproven
		if err == nil && nativeRetired && witness != nil {
			cleanupErr = m.rollbackCreate(ctx, witness, reservation, intent, issuedCID)
		}
		if cleanupErr == nil {
			if err = removeCreateRollback(rollbackPath, handoff); err == nil {
				delete(m.quarantined, req.ProfileID)
				return
			}
		}
		if ledger, ok := m.capsule.Ledger.(*PythonLedger); ok {
			err = errors.Join(err, ledger.handoffCreate(ctx, reservation))
		}
		code := CodeTeardownIncomplete
		m.appendEventLocked("unknown", req, &code, errors.Join(cleanupErr, err).Error())
		createErrResult = errors.Join(createErrResult, cleanupErr, err)
	}()
	m.checkpoint(dockercapsule.BoundaryB1, reservation, "", "")
	intent, err = dockercapsule.WriteIntent(nativeStateDir, spec, reservation.ID)
	if err != nil {
		m.quarantined[req.ProfileID] = true
		code := CodePartialCreationLeak
		m.appendEventLocked("unknown", req, &code, "intent publication failed")
		return nil, refuse(code, err.Error())
	}
	m.checkpoint(dockercapsule.BoundaryB2, reservation, "", "")
	network := intent.NetworkPolicy
	spec.NetworkPolicy = network

	m.appendEventLocked("pending", req, nil, "quarantined profile before managed create")

	if err := os.Mkdir(ramRunDir, 0700); err != nil {
		nativeRetired, _ = isConfirmedAbsent(ramRunDir)
		code := CodePartialCreationLeak
		m.appendEventLocked("unknown", req, &code, "RAM run directory collision")
		return nil, refuse(code, "RAM run directory collision")
	}

	memory := strconv.FormatUint(req.ResourceCaps.MemoryMaxBytes, 10)
	cliArgs := []string{
		"create",
		"--name", containerName,
		"--pull", "never",
		"--init",
		"--user", "10001:10001",
		"--network", network,
		"--memory", memory,
		"--memory-swap", memory,
		"--pids-limit", strconv.FormatUint(req.ResourceCaps.PidsMax, 10),
		"--restart", "no",
		"--read-only",
		"--cap-drop", "ALL",
		"--security-opt", "no-new-privileges",
		"--workdir", "/profile",
		"--volume", profilePayloadDir + ":/profile:rw",
	}
	for _, k := range []string{
		"metaviewer.managed", "metaviewer.capsule_id", "metaviewer.surface_id",
		"metaviewer.profile_id", "metaviewer.attempt_id", "metaviewer.owner_id",
		"metaviewer.run_id", "metaviewer.generation", dockercapsule.PerceptionLevelLabel,
	} {
		cliArgs = append(cliArgs, "--label", k+"="+labels[k])
	}
	cliArgs = append(cliArgs, req.ImageID)

	nativeRetired, dispatched = false, true
	createDone := m.measurement.span("docker_create")
	createOut, _, createErr := m.runCLI(ctx, cliArgs...)
	createDone()
	if createErr != nil {
		leaked, foreign, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, "", statePath, ramRunDir)
		nativeRetired = allRemediated && !errors.Is(createErr, context.Canceled) && !errors.Is(createErr, context.DeadlineExceeded)
		if foreign {
			code := CodeForeignContainer
			m.appendEventLocked("foreign_refused", req, &code, "foreign container encountered during create failure; left untouched")
			return nil, refuse(code, "foreign container encountered during create failure", leaked...)
		}
		code := CodePartialCreationLeak
		m.appendEventLocked("leak_detected", req, &code, "detected residual resources after partial creation")
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "unremediated partial creation resources; quarantine retained")
		}
		return nil, refuse(code, fmt.Sprintf("create failed (%v); leaks=%d remediated=%v", createErr, len(leaked), allRemediated), leaked...)
	}

	createdCID := strings.TrimSpace(string(createOut))
	if !reHex64.MatchString(createdCID) {
		leaked, foreign, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, "", statePath, ramRunDir)
		nativeRetired = allRemediated
		if foreign {
			code := CodeForeignContainer
			m.appendEventLocked("foreign_refused", req, &code, "foreign container observed after invalid create CID")
			return nil, refuse(code, "foreign container preserved", leaked...)
		}
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "cleanup incomplete after invalid create CID; quarantine retained")
		}
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "create returned malformed container ID")
		return nil, refuse(code, "create returned malformed container ID", leaked...)
	}

	issuedCID = createdCID
	m.checkpoint(dockercapsule.BoundaryB3, reservation, createdCID, "")
	// Pre-start inspection by both returned CID and expected container name so we bind
	// strictly to createdCID and never start a foreign or mismatched container.
	inspPreID, errPreID := m.inspectContainer(ctx, createdCID)
	inspPreName, errPreName := m.inspectContainer(ctx, containerName)

	for _, doc := range []*parsedDockerInspect{inspPreID, inspPreName} {
		if doc != nil && isForeignLabels(doc.Labels, req) {
			code := CodeForeignContainer
			m.appendEventLocked("foreign_refused", req, &code, "container carries foreign owner or capsule label; preserved untouched")
			return nil, refuse(code, "container carries foreign owner or capsule label")
		}
	}

	if errPreID != nil && errPreName != nil {
		leaked, _, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, createdCID, statePath, ramRunDir)
		nativeRetired = allRemediated
		code := CodePartialCreationLeak
		m.appendEventLocked("leak_detected", req, &code, "inspect failed after create")
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "inspect failed after create; quarantine retained")
		}
		return nil, refuse(code, "inspect failed after create", leaked...)
	}

	if inspPreID == nil || inspPreName == nil || inspPreID.ID != createdCID || inspPreName.ID != createdCID {
		leaked, foreign, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, createdCID, statePath, ramRunDir)
		nativeRetired = allRemediated
		if foreign {
			code := CodeForeignContainer
			m.appendEventLocked("foreign_refused", req, &code, "foreign container encountered during CID mismatch check")
			return nil, refuse(code, "foreign container preserved", leaked...)
		}
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "cleanup incomplete after returned CID mismatch; quarantine retained")
		}
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "returned CID from create does not match inspected container")
		return nil, refuse(code, "returned CID from create does not match inspected container", leaked...)
	}

	if witness != nil {
		witness.neverStarted = inspPreID.neverStarted() && inspPreName.neverStarted()
	}
	for _, observed := range []*parsedDockerInspect{inspPreID, inspPreName} {
		if preErr := validateCapsulePosture(observed, createdCID, containerName, req.ImageID, labels, profilePayloadDir, network, false, req.ResourceCaps); preErr != nil {
			nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, nil, statePath, ramRunDir)
			code := CodeMismatchedContainer
			m.appendEventLocked("preflight_refused", req, &code, preErr.Error())
			return nil, refuse(code, preErr.Error())
		}
	}

	// Explicit start bound strictly to createdCID.
	if witness != nil {
		witness.neverStarted = false
	}
	startDone := m.measurement.span("docker_start")
	startOut, _, startErr := m.runCLI(ctx, "start", createdCID)
	startDone()
	if startErr != nil {
		leaked, foreign, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, createdCID, statePath, ramRunDir)
		nativeRetired = allRemediated && !errors.Is(startErr, context.Canceled) && !errors.Is(startErr, context.DeadlineExceeded)
		if foreign {
			code := CodeForeignContainer
			m.appendEventLocked("foreign_refused", req, &code, "foreign container encountered during start failure")
			return nil, refuse(code, "foreign container preserved", leaked...)
		}
		code := CodePartialCreationLeak
		m.appendEventLocked("leak_detected", req, &code, "start failed after container allocation")
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "unremediated resources after start failure; quarantine retained")
		}
		return nil, refuse(code, fmt.Sprintf("start failed (%v); leaks=%d remediated=%v", startErr, len(leaked), allRemediated), leaked...)
	}

	if strings.TrimSpace(string(startOut)) != createdCID {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, nil, statePath, ramRunDir)
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "start returned unexpected container ID")
		return nil, refuse(code, "start returned unexpected container ID")
	}

	m.checkpoint(dockercapsule.BoundaryB4, reservation, createdCID, "")
	insp1, err := m.inspectContainer(ctx, createdCID)
	if err != nil {
		leaked, _, allRemediated := m.detectAndCompensatePartial(ctx, req, containerName, createdCID, statePath, ramRunDir)
		nativeRetired = allRemediated
		code := CodePartialCreationLeak
		m.appendEventLocked("leak_detected", req, &code, "inspect failed after start")
		if !allRemediated {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "inspect failed after start; quarantine retained")
		}
		return nil, refuse(code, "inspect failed after start", leaked...)
	}

	if isForeignLabels(insp1.Labels, req) {
		code := CodeForeignContainer
		m.appendEventLocked("foreign_refused", req, &code, "container carries foreign owner or capsule label; preserved untouched")
		return nil, refuse(code, "container carries foreign owner or capsule label")
	}

	if vErr := validateCapsulePosture(insp1, createdCID, containerName, req.ImageID, labels, profilePayloadDir, network, true, req.ResourceCaps); vErr != nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, nil, statePath, ramRunDir)
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, vErr.Error())
		return nil, refuse(code, vErr.Error())
	}

	m.measurement.mark("start")
	pid1, pid1Err := m.pidObserver(insp1.PID)
	if pid1Err != nil || pid1 == nil || pid1.PID != insp1.PID || pid1.StartTicks == 0 {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, nil, statePath, ramRunDir)
		if pid1Err != nil {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "PID observation failed after start: "+pid1Err.Error())
		}
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "container PID unobserved after start")
		return nil, refuse(code, "container PID unobserved after start")
	}

	m.measurement.pid(*pid1)

	// Re-stat exchange directory and double-inspect full binding + PID for TOCTOU stability.
	if exErr := checkPrivateDirWithCode(req.ExchangeDir, CodeMismatchedContainer); exErr != nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "exchange directory invalid during binding")
		return nil, refuse(code, "exchange directory invalid during binding")
	}
	exAfterInfo, err := os.Lstat(req.ExchangeDir)
	if err != nil || !exAfterInfo.IsDir() || exAfterInfo.Mode()&os.ModeSymlink != 0 {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "exchange directory changed during create")
		return nil, refuse(code, "exchange directory changed during create")
	}
	exAfter := exAfterInfo.Sys().(*syscall.Stat_t)

	insp2, err2 := m.inspectContainer(ctx, createdCID)
	if err2 != nil || insp2 == nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		unkCode := CodeTeardownIncomplete
		m.appendEventLocked("unknown", req, &unkCode, "second inspect failed during binding")
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, "second inspect failed during binding")
		return nil, refuse(code, "second inspect failed during binding")
	}
	if isForeignLabels(insp2.Labels, req) {
		code := CodeForeignContainer
		m.appendEventLocked("foreign_refused", req, &code, "second inspect observed foreign container label")
		return nil, refuse(code, "second inspect observed foreign container label")
	}

	vErr2 := validateCapsulePosture(insp2, createdCID, containerName, req.ImageID, labels, profilePayloadDir, network, true, req.ResourceCaps)
	var pid2 *PIDIdentity
	var err3 error
	if vErr2 == nil {
		pid2, err3 = m.pidObserver(insp2.PID)
	}
	if vErr2 != nil || insp2.PID != insp1.PID || insp2.CgroupParent != insp1.CgroupParent || err3 != nil || pid2 == nil || *pid2 != *pid1 || exAfter.Dev != exStat.Dev || exAfter.Ino != exStat.Ino {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		if err3 != nil {
			unkCode := CodeTeardownIncomplete
			m.appendEventLocked("unknown", req, &unkCode, "PID observation failed on second inspect: "+err3.Error())
		}
		reason := "container binding, PID or exchange inode drifted during binding"
		if vErr2 != nil {
			reason = vErr2.Error()
		}
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", req, &code, reason)
		return nil, refuse(code, reason)
	}

	capDone := m.measurement.span("kernel_cap_proof")
	proof, proofErr := m.proveBoundCaps(dockercapsule.KernelCapRequest{
		ContainerID: createdCID, PID: insp2.PID, Running: insp2.Running,
		CgroupDriver: "systemd", CgroupParent: insp2.CgroupParent, ResourceCaps: req.ResourceCaps,
	})
	if proofErr == nil && proof != nil && (m.fakeStateDir == "" || m.qualificationNetwork != nil) && network == dockercapsule.NetworkNone {
		proofErr = m.verifyLoopbackOnly(*proof)
	}
	capDone()
	if proofErr != nil || proof == nil || proof.PID != pid1.PID || proof.StartTicks != pid1.StartTicks ||
		proof.BootID != intent.BootID || proof.CID != createdCID || proof.ResourceCaps != req.ResourceCaps {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		code := CodeMismatchedContainer
		detail := "kernel cap proof missing or does not match the container binding"
		if proofErr != nil {
			detail = proofErr.Error()
		}
		m.appendEventLocked("preflight_refused", req, &code, detail)
		return nil, refuse(code, detail)
	}

	m.measurement.mark("cap_proof")
	m.measurement.scope(*proof)

	binding := ContainerBinding{
		CapsuleID:      req.CapsuleID,
		SurfaceID:      req.SurfaceID,
		ProfileID:      req.ProfileID,
		AttemptID:      req.AttemptID,
		OwnerID:        req.OwnerID,
		Generation:     req.Generation,
		ContainerName:  containerName,
		CID:            createdCID,
		RunID:          runID,
		ImageID:        req.ImageID,
		Labels:         labels,
		NativePID:      *pid1,
		ExchangeDir:    req.ExchangeDir,
		ExchangeDevice: uint64(exStat.Dev),
		ExchangeInode:  exStat.Ino,
		networkPolicy:  network,
		resourceCaps:   req.ResourceCaps,
	}
	stateRaw, err := json.Marshal(struct {
		Container ContainerBinding             `json:"container"`
		CapProof  dockercapsule.KernelCapProof `json:"cap_proof"`
	}{binding, *proof})
	if err != nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		return nil, err
	}
	if err := writeAtomicPrivate(statePath, append(stateRaw, '\n')); err != nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		code := CodePartialCreationLeak
		m.appendEventLocked("preflight_refused", req, &code, "failed persisting state file: "+err.Error())
		return nil, refuse(code, "failed persisting state file: "+err.Error())
	}
	m.appendEventLocked("bound", req, nil, "verified container labels, PID and exchange mount")

	if m.PostBindHook != nil {
		if hookErr := m.PostBindHook(); hookErr != nil {
			nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
			var re *RefusalError
			if errors.As(hookErr, &re) {
				m.appendEventLocked("preflight_refused", req, &re.Code, re.Detail)
				return nil, re
			}
			code := CodeTraceDestinationInvalid
			m.appendEventLocked("preflight_refused", req, &code, "post-bind hook failed: "+hookErr.Error())
			return nil, refuse(code, "post-bind hook failed: "+hookErr.Error())
		}
	}

	var sess *ManagedSession
	port, err := dockercapsule.NewCommandPort(req.CapsuleID, m.capsule.DenyShells,
		func(argv []string, cwd string, env map[string]string, timeout int) error {
			return ValidateCommandSpec(m.cap, argv, cwd, env, timeout)
		}, func(ctx context.Context, capsuleID string, cmd dockercapsule.CommandRequest) (*CommandSummary, *ArtifactRef, error) {
			return m.runCommand(ctx, sess, capsuleID, CommandRequest(cmd))
		})
	if err != nil {
		nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
		return nil, err
	}
	sess = &ManagedSession{
		manager: m, commandPort: port, runSpec: spec, intent: intent, witness: witness,
		Binding:     binding,
		StatePath:   statePath,
		RAMRunDir:   ramRunDir,
		Reservation: reservation,
		capProof:    *proof,
	}

	if witness != nil {
		if err := witness.bind(ctx, reservation, binding, *proof, insp2); err != nil {
			nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
			return nil, err
		}
	}
	if req.RequireRecording {
		if err := m.startRecordingLocked(sess, req); err != nil {
			nativeRetired = m.compensateOwnedContainer(ctx, req, createdCID, labels, pid1, statePath, ramRunDir)
			return nil, err
		}
	}

	m.sessions[req.CapsuleID] = sess
	m.checkpoint(dockercapsule.BoundaryB5, reservation, createdCID, "")
	delete(m.quarantined, req.ProfileID)
	return sess, nil
}

func (m *Manager) startRecordingLocked(sess *ManagedSession, req CreateRequest) error {
	if strings.TrimSpace(req.TraceDestination) == "" {
		code := CodeTraceDestinationUnset
		m.appendEventLocked("preflight_refused", req, &code, "post-bind trace destination unset")
		return refuse(code, "post-bind trace destination unset")
	}
	if err := checkPrivateDirWithCode(req.TraceDestination, CodeTraceDestinationUnset); err != nil {
		code := CodeTraceDestinationUnset
		m.appendEventLocked("preflight_refused", req, &code, "trace destination unavailable at mount")
		return refuse(code, "trace destination unavailable at mount")
	}
	profDir := filepath.Join(req.TraceDestination, req.ProfileID)
	if err := os.MkdirAll(profDir, 0700); err != nil {
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, err.Error())
		return refuse(code, err.Error())
	}
	if err := checkPrivateDir(profDir); err != nil {
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, err.Error())
		return refuse(code, err.Error())
	}
	tracePath := filepath.Join(profDir, req.RecordingID+".jsonl")
	fd, err := syscall.Open(tracePath, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, "trace open refused: "+err.Error())
		return refuse(code, "trace open refused: "+err.Error())
	}
	f := os.NewFile(uintptr(fd), tracePath)
	sess.TraceFile = f
	sess.TracePath = tracePath
	sess.RecordingID = req.RecordingID
	sess.traceDigest = sha256.New()
	if err := m.writeTraceRowLocked(sess, "recording_started", map[string]any{"cid": sess.Binding.CID}); err != nil {
		_ = f.Close()
		_ = os.Remove(tracePath)
		sess.TraceFile = nil
		sess.TracePath = ""
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, "post-bind trace write failed: "+err.Error())
		return refuse(code, "post-bind trace write failed: "+err.Error())
	}
	if err := syncDir(profDir); err != nil {
		_ = f.Close()
		_ = os.Remove(tracePath)
		sess.TraceFile = nil
		sess.TracePath = ""
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, "post-bind trace dir sync failed: "+err.Error())
		return refuse(code, "post-bind trace dir sync failed: "+err.Error())
	}
	m.appendEventLocked("recording_started", req, nil, "opened no-clobber trace recording")
	return nil
}

func (m *Manager) writeTraceRowLocked(sess *ManagedSession, event string, extra map[string]any) (err error) {
	if sess.traceErr != nil {
		return sess.traceErr
	}
	defer func() {
		if err != nil {
			sess.traceErr = refuse(CodeTraceDestinationInvalid, "trace write failed: "+err.Error())
			err = sess.traceErr
		}
	}()
	if sess.TraceFile == nil {
		return nil
	}
	if event == "command_started" && sess.pendingTraceJob {
		return errors.New("recording lacks a command terminal event")
	}
	if m.TraceWriteHook != nil {
		if err := m.TraceWriteHook(sess.TraceFile); err != nil {
			return err
		}
	}
	row := map[string]any{
		"seq":          sess.TraceEvents + 1,
		"recording_id": sess.RecordingID,
		"capsule_id":   sess.Binding.CapsuleID,
		"surface_id":   sess.Binding.SurfaceID,
		"cid":          sess.Binding.CID,
		"event":        event,
		"details":      extra,
	}
	line, err := json.Marshal(row)
	if err != nil {
		return err
	}
	line = append(line, '\n')
	n, err := sess.TraceFile.Write(line)
	if err != nil || n != len(line) {
		return errors.New("trace write failed")
	}
	if err := sess.TraceFile.Sync(); err != nil {
		return err
	}
	_, _ = sess.traceDigest.Write(line)
	sess.TraceEvents++
	sess.TraceBytes += n
	switch event {
	case "command_started":
		sess.pendingTraceJob = true
	case "command_finished", "command_cancelled":
		sess.pendingTraceJob = false
	}
	return nil
}

// retireContainer rechecks ownership at each destructive CLI call and then observes absence.
func (m *Manager) retireContainer(ctx context.Context, cid, name string, labels map[string]string, recordedPID *PIDIdentity, binding *ContainerBinding) (containerAbsent, pidAbsent bool, pid uint64, err error) {
	inspectOwned := func() (*inspectPayload, error) {
		insp, err := m.inspectContainer(ctx, cid)
		if err != nil {
			return nil, fmt.Errorf("container ownership could not be inspected: %w", err)
		}
		if insp.ID != cid || insp.Name != "/"+name || !matchesOwnershipLabels(insp.Labels, labels) {
			return nil, errors.New("container ownership binding changed")
		}
		if binding != nil {
			err := validateCapsulePosture(insp, cid, name, binding.ImageID, labels, filepath.Dir(binding.ExchangeDir), binding.networkPolicy, insp.Running, binding.resourceCaps)
			if err != nil {
				return nil, err
			}
		}
		return &insp.inspectPayload, nil
	}

	insp, err := inspectOwned()
	if err != nil {
		return false, false, 0, err
	}
	pid = insp.PID
	var observedBefore *PIDIdentity
	if insp.Running != (pid != 0) {
		return false, false, pid, errors.New("container PID or running state is unverified")
	}
	if recordedPID != nil {
		if pid != 0 && pid != recordedPID.PID {
			return false, false, pid, errors.New("container PID changed before cleanup")
		}
		pid = recordedPID.PID
	}
	if pid != 0 {
		before, err := m.pidObserver(pid)
		if err != nil || (recordedPID != nil && insp.PID != 0 &&
			(before == nil || *before != *recordedPID)) {
			return false, false, pid, errors.New("container PID identity is unverified before cleanup")
		}
		observedBefore = before
		if recordedPID != nil {
			observedBefore = recordedPID
		}
	}

	if insp.Running {
		stopDone := m.measurement.span("docker_stop")
		_, _, err := m.runCLIWithTimeout(ctx, dockerStopCLITimeout, "stop", "--time", strconv.Itoa(dockerStopGraceSeconds), cid)
		stopDone()
		if errors.Is(err, context.DeadlineExceeded) {
			return false, false, pid, fmt.Errorf("%w: stop of %s exceeded its CLI deadline: %w",
				errDockerStopTimeout, cid, context.DeadlineExceeded)
		}
		if err != nil {
			return false, false, pid, err
		}
		stopped, err := inspectOwned()
		if err != nil {
			return false, false, pid, err
		}
		if stopped.Running || stopped.PID != 0 {
			return false, false, pid, errors.New("container stop was not verified")
		}
		m.measurement.mark("stop")
	}
	removeDone := m.measurement.span("docker_remove")
	_, _, rmErr := m.runCLI(ctx, "rm", "-f", "-v", cid)
	removeDone()
	still, inventoryErr := m.listMatchingContainers(ctx, "id="+cid)
	containerAbsent = inventoryErr == nil && len(still) == 0
	if containerAbsent {
		m.measurement.mark("remove")
	} else {
		err = errors.Join(rmErr, inventoryErr)
	}
	pidAbsent = true
	if pid != 0 {
		after, err := m.pidObserver(pid)
		pidAbsent = err == nil && (after == nil || observedBefore != nil && *after != *observedBefore)
	}
	return containerAbsent, pidAbsent, pid, err
}

func retireLocalPaths(statePath, ramDir string, remove bool) (stateAbsent, ramAbsent bool) {
	if remove {
		_ = os.Remove(statePath)
		_ = os.RemoveAll(ramDir)
	}
	stateAbsent, stateErr := isConfirmedAbsent(statePath)
	ramAbsent, ramErr := isConfirmedAbsent(ramDir)
	return stateAbsent && stateErr == nil, ramAbsent && ramErr == nil
}

func (m *Manager) detectAndCompensatePartial(ctx context.Context, req CreateRequest, containerName, extraCID, statePath, ramRunDir string) (leaked []LeakedResource, foreign bool, allRemediated bool) {
	allRemediated = true
	record := func(kind, identifier string, gone bool) {
		leaked = append(leaked, LeakedResource{
			ResourceKind: kind, Identifier: identifier, Remediated: gone, RetainedQuarantine: !gone,
		})
		allRemediated = allRemediated && gone
	}

	ctx = context.WithoutCancel(ctx)
	filters := []string{"label=metaviewer.attempt_id=" + req.AttemptID, "name=^/" + regexp.QuoteMeta(containerName) + "$"}
	if extraCID != "" {
		filters = append(filters, "id="+extraCID)
	}
	seen := make(map[string]bool)
	var candidates []string
	for _, filter := range filters {
		ids, err := m.listMatchingContainers(ctx, filter)
		if err != nil {
			record("container", "inventory_unknown:"+filter, false)
		}
		for _, cid := range ids {
			if !seen[cid] {
				seen[cid] = true
				candidates = append(candidates, cid)
			}
		}
	}

	if allRemediated {
		labels := expectedLabels(req, containerName)
		for _, cid := range candidates {
			insp, err := m.inspectContainer(ctx, cid)
			if err != nil || insp.ID != cid {
				record("container", cid, false)
				continue
			}
			if isForeignLabels(insp.Labels, req) {
				foreign = true
				record("container", cid, false)
				continue
			}
			gone, pidGone, pid, _ := m.retireContainer(ctx, cid, containerName, labels, nil, nil)
			record("container", cid, gone)
			if pid != 0 {
				record("process", fmt.Sprintf("pid=%d", pid), pidGone)
			}
		}
	}

	stateAbsentBefore, _ := isConfirmedAbsent(statePath)
	ramAbsentBefore, _ := isConfirmedAbsent(ramRunDir)
	stateGone, ramGone := retireLocalPaths(statePath, ramRunDir, allRemediated)
	if !stateAbsentBefore || !stateGone {
		record("state_file", statePath, stateGone)
	}
	if !ramAbsentBefore || !ramGone {
		record("mount_or_dir", ramRunDir, ramGone)
	}
	return leaked, foreign, allRemediated
}

func (m *Manager) compensateOwnedContainer(ctx context.Context, req CreateRequest, cid string, labels map[string]string, recordedPID *PIDIdentity, statePath, ramRunDir string) bool {
	containerGone, pidGone, _, err := m.retireContainer(context.WithoutCancel(ctx), cid, labels["metaviewer.run_id"], labels, recordedPID, nil)
	stateGone, ramGone := retireLocalPaths(statePath, ramRunDir, containerGone && pidGone)
	if containerGone && pidGone && stateGone && ramGone {
		return true
	}
	detail := "cleanup failed to prove absence; quarantine retained"
	if err != nil {
		detail = err.Error()
	}
	code := CodeTeardownIncomplete
	m.appendEventLocked("unknown", req, &code, detail)
	return false
}

func (m *Manager) recheckBoundLocked(ctx context.Context, sess *ManagedSession) error {
	reqMeta := reqFromBinding(sess.Binding)
	insp, err := m.inspectContainer(ctx, sess.Binding.CID)
	if err != nil || insp == nil {
		m.quarantined[sess.Binding.ProfileID] = true
		unkCode := CodeTeardownIncomplete
		m.appendEventLocked("unknown", reqMeta, &unkCode, "inspect failed on bound container")
		return refuse(CodeMismatchedContainer, "bound container inspect failed")
	}
	payloadDir := filepath.Dir(sess.Binding.ExchangeDir)
	if vErr := validateCapsulePosture(insp, sess.Binding.CID, sess.Binding.ContainerName, sess.Binding.ImageID, sess.Binding.Labels, payloadDir, sess.Binding.networkPolicy, true, sess.capProof.ResourceCaps); vErr != nil {
		return refuse(CodeMismatchedContainer, vErr.Error())
	}
	if insp.PID != sess.Binding.NativePID.PID {
		return refuse(CodeMismatchedContainer, "bound container PID changed")
	}
	nowPID, pidErr := m.pidObserver(sess.Binding.NativePID.PID)
	if pidErr != nil {
		m.quarantined[sess.Binding.ProfileID] = true
		unkCode := CodeTeardownIncomplete
		m.appendEventLocked("unknown", reqMeta, &unkCode, "PID observation failed on bound container: "+pidErr.Error())
		return refuse(CodeMismatchedContainer, "bound container PID observation failed")
	}
	if nowPID == nil || *nowPID != sess.Binding.NativePID {
		return refuse(CodeMismatchedContainer, "bound container PID start_ticks drifted")
	}
	proof, err := m.proveBoundCaps(dockercapsule.KernelCapRequest{
		ContainerID: insp.ID, PID: insp.PID, Running: insp.Running, CgroupDriver: "systemd",
		CgroupParent: insp.CgroupParent, ResourceCaps: sess.capProof.ResourceCaps,
	})
	if err != nil || proof == nil || *proof != sess.capProof {
		return refuse(CodeMismatchedContainer, "bound container kernel cap proof drifted")
	}
	if (m.fakeStateDir == "" || m.qualificationNetwork != nil) && sess.Binding.networkPolicy == dockercapsule.NetworkNone {
		if err := m.verifyLoopbackOnly(*proof); err != nil {
			return refuse(CodeMismatchedContainer, err.Error())
		}
	}
	return nil
}

func (m *Manager) proveBoundCaps(req dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) {
	proof, err := m.proveCaps(req)
	if err != nil || proof == nil {
		return nil, err
	}
	snapshot := *proof
	if m.fakeStateDir != "" {
		// Older fake fixtures report the host mount path. Store the cgroup-relative form.
		if scope, ok := strings.CutPrefix(snapshot.Scope, "/sys/fs/cgroup/"); ok {
			snapshot.Scope = "/" + scope
		}
	}
	if err := dockercapsule.ValidateKernelCapProof(snapshot); err != nil {
		return nil, err
	}
	return &snapshot, nil
}

func reqFromBinding(b ContainerBinding) CreateRequest {
	return CreateRequest{
		AttemptID:  b.AttemptID,
		CapsuleID:  b.CapsuleID,
		SurfaceID:  b.SurfaceID,
		ProfileID:  b.ProfileID,
		OwnerID:    b.OwnerID,
		Generation: b.Generation,
		ImageID:    b.ImageID,
	}
}

func openVerifiedExchangeParent(binding ContainerBinding, relpath string) (openedFds []int, leaf string, err error) {
	closeAll := func() {
		for i := len(openedFds) - 1; i >= 0; i-- {
			_ = syscall.Close(openedFds[i])
		}
		openedFds = nil
	}
	if err := checkPrivateDirWithCode(binding.ExchangeDir, CodeArtifactMismatch); err != nil {
		return nil, "", err
	}
	cleanRel := filepath.Clean(relpath)
	if cleanRel == "" || cleanRel == "." || strings.HasPrefix(cleanRel, "/") || strings.HasPrefix(cleanRel, "..") || cleanRel != relpath {
		return nil, "", refuse(CodeArtifactMismatch, "invalid relative artifact path")
	}
	parts := strings.Split(cleanRel, "/")
	for _, p := range parts {
		if p == "" || p == "." || p == ".." {
			return nil, "", refuse(CodeArtifactMismatch, "invalid relative artifact path segment")
		}
	}

	var dirLstat, dirFstat syscall.Stat_t
	if err := syscall.Lstat(binding.ExchangeDir, &dirLstat); err != nil {
		return nil, "", refuse(CodeArtifactMismatch, "exchange directory lstat failed")
	}
	dirFd, err := syscall.Open(binding.ExchangeDir, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, "", refuse(CodeArtifactMismatch, "exchange directory open failed")
	}
	openedFds = append(openedFds, dirFd)
	if err := syscall.Fstat(dirFd, &dirFstat); err != nil {
		closeAll()
		return nil, "", refuse(CodeArtifactMismatch, "exchange directory fstat failed")
	}
	if uint64(dirLstat.Dev) != binding.ExchangeDevice || dirLstat.Ino != binding.ExchangeInode ||
		uint64(dirFstat.Dev) != binding.ExchangeDevice || dirFstat.Ino != binding.ExchangeInode ||
		dirFstat.Uid != uint32(os.Getuid()) || dirFstat.Mode&0777 != 0700 {
		closeAll()
		return nil, "", refuse(CodeArtifactMismatch, "exchange directory device/inode or custody drifted")
	}

	curFd := dirFd
	for _, seg := range parts[:len(parts)-1] {
		subFd, err := syscall.Openat(curFd, seg, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
		if err != nil {
			closeAll()
			if errors.Is(err, syscall.ENOENT) {
				return nil, "", os.ErrNotExist
			}
			return nil, "", refuse(CodeArtifactMismatch, "artifact subdirectory open refused")
		}
		openedFds = append(openedFds, subFd)
		var subStat syscall.Stat_t
		if err := syscall.Fstat(subFd, &subStat); err != nil || subStat.Mode&syscall.S_IFMT != syscall.S_IFDIR || uint64(subStat.Dev) != binding.ExchangeDevice || subStat.Uid != uint32(os.Getuid()) {
			closeAll()
			return nil, "", refuse(CodeArtifactMismatch, "artifact subdirectory device or ownership mismatch")
		}
		curFd = subFd
	}
	return openedFds, parts[len(parts)-1], nil
}

// snapshotPreArtifact records all regular source inodes before dispatch.
func snapshotPreArtifact(binding ContainerBinding) (map[inodeKey]inodeRecord, error) {
	// A root-level leaf opens only the verified exchange directory.
	opened, _, err := openVerifiedExchangeParent(binding, ".provenance")
	if err != nil {
		return nil, err
	}
	root := os.NewFile(uintptr(opened[0]), binding.ExchangeDir)
	defer root.Close()
	inodes := make(map[inodeKey]inodeRecord)
	remaining := maxExchangeEntries
	const flags = syscall.O_RDONLY | syscall.O_NOFOLLOW | syscall.O_CLOEXEC | syscall.O_NONBLOCK

	var scan func(*os.File) error
	scan = func(dir *os.File) error {
		before, err := dir.Stat()
		if err != nil {
			return err
		}
		entries, err := dir.ReadDir(remaining + 1)
		if err != nil && !errors.Is(err, io.EOF) {
			return err
		}
		remaining -= len(entries)
		if remaining < 0 {
			return errors.New("exchange provenance scan exceeds entry limit")
		}
		for _, entry := range entries {
			if !entry.IsDir() && !entry.Type().IsRegular() {
				continue
			}
			mode := flags
			if entry.IsDir() {
				mode |= syscall.O_DIRECTORY
			}
			fd, err := syscall.Openat(int(dir.Fd()), entry.Name(), mode, 0)
			if err != nil {
				return err
			}
			file := os.NewFile(uintptr(fd), filepath.Join(dir.Name(), entry.Name()))
			err = func() error {
				defer file.Close()
				var st syscall.Stat_t
				if err := syscall.Fstat(fd, &st); err != nil {
					return err
				}
				if uint64(st.Dev) != binding.ExchangeDevice || st.Uid != uint32(os.Getuid()) {
					return errors.New("exchange entry is outside custody")
				}
				if entry.IsDir() {
					return scan(file)
				}
				if st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Size > maxArtifactBytes {
					return errors.New("invalid or oversized source in exchange provenance scan")
				}
				raw, err := io.ReadAll(io.LimitReader(file, maxArtifactBytes+1))
				if err != nil {
					return err
				}
				var after syscall.Stat_t
				if err := syscall.Fstat(fd, &after); err != nil {
					return err
				}
				if int64(len(raw)) != st.Size || after.Ctim != st.Ctim || after.Mtim != st.Mtim || after.Size != st.Size {
					return errors.New("exchange source changed during provenance scan")
				}
				inodes[inodeKey{dev: uint64(st.Dev), ino: st.Ino}] = inodeRecord{mtim: st.Mtim, ctim: st.Ctim, sha256: sha256Hex(raw)}
				return nil
			}()
			if err != nil {
				return err
			}
		}
		after, err := dir.Stat()
		if err != nil {
			return err
		}
		beforeStat, afterStat := before.Sys().(*syscall.Stat_t), after.Sys().(*syscall.Stat_t)
		if beforeStat.Mtim != afterStat.Mtim || beforeStat.Ctim != afterStat.Ctim {
			return errors.New("exchange directory changed during provenance scan")
		}
		return nil
	}

	if err := scan(root); err != nil {
		return nil, refuse(CodeArtifactMismatch, "exchange provenance scan failed: "+err.Error())
	}
	var observed syscall.Stat_t
	if err := syscall.Lstat(binding.ExchangeDir, &observed); err != nil ||
		uint64(observed.Dev) != binding.ExchangeDevice || observed.Ino != binding.ExchangeInode {
		return nil, refuse(CodeArtifactMismatch, "exchange directory replaced during provenance scan")
	}
	return inodes, nil
}

func (m *Manager) RunCommand(ctx context.Context, capsuleID string, spec CommandRequest) (*CommandSummary, *ArtifactRef, error) {
	m.mu.Lock()
	sess := m.sessions[capsuleID]
	m.mu.Unlock()
	if sess == nil {
		return nil, nil, refuse(CodeMismatchedContainer, "unknown capsule_id")
	}
	if !reJobID.MatchString(spec.JobID) {
		return m.runCommand(ctx, sess, capsuleID, spec)
	}
	summary, artifact, err := sess.commandPort.Run(ctx, dockercapsule.CommandRequest(spec))
	if errors.Is(err, dockercapsule.ErrCommandInFlight) {
		err = refuse(CodeIncompatibleCapability, err.Error())
	}
	if errors.Is(err, dockercapsule.ErrShellDenied) {
		err = refuse(CodeInvalidArgv, err.Error())
	}
	var refusal *RefusalError
	if summary == nil && errors.As(err, &refusal) {
		switch refusal.Code {
		case CodeInvalidArgv, CodeInvalidCwd, CodeInvalidEnv:
			m.mu.Lock()
			m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &refusal.Code, refusal.Detail)
			m.mu.Unlock()
		}
	}
	return summary, artifact, err
}

func (m *Manager) runCommand(ctx context.Context, expected *ManagedSession, capsuleID string, spec CommandRequest) (*CommandSummary, *ArtifactRef, error) {
	m.mu.Lock()
	sess, ok := m.sessions[capsuleID]
	if !ok || sess != expected {
		m.mu.Unlock()
		return nil, nil, refuse(CodeMismatchedContainer, "unknown capsule_id")
	}
	if sess.running != nil || sess.closing {
		m.mu.Unlock()
		return nil, nil, refuse(CodeIncompatibleCapability, "command or teardown already in flight")
	}
	if !reJobID.MatchString(spec.JobID) {
		code := CodeInvalidArgv
		m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &code, "invalid job_id")
		m.mu.Unlock()
		return nil, nil, refuse(CodeInvalidArgv, "invalid job_id")
	}
	if err := ValidateCommandSpec(m.cap, spec.Argv, spec.Cwd, spec.Env, spec.TimeoutMS); err != nil {
		code := err.(*RefusalError).Code
		m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &code, err.Error())
		m.mu.Unlock()
		return nil, nil, err
	}
	if spec.ExpectedArtifactRelpath != "" && (!reRelArtifact.MatchString(spec.ExpectedArtifactRelpath) || strings.Contains(spec.ExpectedArtifactRelpath, "..")) {
		code := CodeArtifactMismatch
		m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &code, "invalid artifact relative path")
		m.mu.Unlock()
		return nil, nil, refuse(code, "invalid artifact relative path")
	}
	if err := m.recheckBoundLocked(ctx, sess); err != nil {
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &code, err.Error())
		m.mu.Unlock()
		return nil, nil, err
	}

	var preSnap map[inodeKey]inodeRecord
	if spec.ExpectedArtifactRelpath != "" {
		snap, snapErr := snapshotPreArtifact(sess.Binding)
		if snapErr != nil {
			code := CodeArtifactMismatch
			m.appendEventLocked("preflight_refused", reqFromBinding(sess.Binding), &code, snapErr.Error())
			m.mu.Unlock()
			return nil, nil, snapErr
		}
		preSnap = snap
	}

	reqMeta := reqFromBinding(sess.Binding)
	if sess.witness != nil {
		p := sess.witness.evidencePath(".job-" + spec.JobID)
		raw, err := json.Marshal(struct {
			Reservation dockercapsule.Reservation
			JobID       string
		}{sess.Reservation, spec.JobID})
		if err == nil {
			err = writeAtomicPrivate(p, raw)
		}
		if err != nil {
			m.mu.Unlock()
			return nil, nil, refuse(CodeInvalidArgv, "command job custody already exists or cannot be recorded")
		}
	}
	if err := m.writeTraceRowLocked(sess, "command_started", map[string]any{"job_id": spec.JobID, "cwd": spec.Cwd, "argv": spec.Argv}); err != nil {
		_, _ = m.teardownLocked(ctx, sess)
		m.mu.Unlock()
		return nil, nil, err
	}

	execCtx, cancel := context.WithTimeout(ctx, time.Duration(spec.TimeoutMS)*time.Millisecond)
	args := []string{"exec", "--workdir", spec.Cwd, "--user", "10001:10001"}
	envKeys := make([]string, 0, len(spec.Env))
	for k := range spec.Env {
		envKeys = append(envKeys, k)
	}
	sort.Strings(envKeys)
	for _, k := range envKeys {
		args = append(args, "--env", k+"="+spec.Env[k])
	}
	args = append(args, sess.Binding.CID)
	if m.fakeStateDir != "" { // Retain the existing disposable CLI wire format.
		args = append(args, "--")
	}
	args = append(args, spec.Argv...)

	cmd := exec.Command(m.cliPath, args...)
	cmd.Env = append([]string(nil), m.cliEnv...)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	stdoutBuf := &cappedBuffer{limit: m.cap.MaxStreamBytes}
	stderrBuf := &cappedBuffer{limit: m.cap.MaxStreamBytes}
	cmd.Stdout = stdoutBuf
	cmd.Stderr = stderrBuf

	if err := cmd.Start(); err != nil {
		cancel()
		if traceErr := m.writeTraceRowLocked(sess, "command_finished", map[string]any{"job_id": spec.JobID, "cause": "launch_failed"}); traceErr != nil {
			_, _ = m.teardownLocked(ctx, sess)
			err = traceErr
		}
		m.mu.Unlock()
		return nil, nil, err
	}
	m.appendEventLocked("command_started", reqMeta, nil, "dispatched bounded argv "+spec.JobID)
	var wrapperPID *PIDIdentity
	if cmd.Process != nil {
		if p, pErr := ReadProcPID(uint64(cmd.Process.Pid)); pErr == nil && p != nil {
			wrapperPID = p
		}
	}
	if sess.witness != nil && wrapperPID != nil {
		raw, journalErr := json.Marshal(jobWrapper{sess.Reservation, spec.JobID, sess.capProof.BootID, *wrapperPID})
		if journalErr == nil {
			journalErr = writeAtomicPrivate(sess.witness.evidencePath(".wrapper-"+spec.JobID), raw)
		}
		if journalErr != nil {
			cancel()
			_ = terminateRecordedProcessGroup(cmd, wrapperPID)
			_ = cmd.Wait()
			sess.traceErr = journalErr
			_, _ = m.teardownLocked(ctx, sess)
			m.mu.Unlock()
			return nil, nil, journalErr
		}
	}
	if sess.witness != nil && wrapperPID != nil {
		m.checkpoint(dockercapsule.BoundaryB6, sess.Reservation, sess.Binding.CID, spec.JobID)
	}
	act := &activeExec{done: make(chan struct{}), jobID: spec.JobID, cancel: cancel, cmd: cmd, pid: wrapperPID}
	sess.running = act
	fakeStateDir := m.fakeStateDir
	m.mu.Unlock()

	doneCh := make(chan error, 1)
	go func() {
		doneCh <- cmd.Wait()
	}()

	var waitErr error
	var cause = "exit"
	var cancelledByCaller bool
	select {
	case waitErr = <-doneCh:
	case <-execCtx.Done():
		if errors.Is(execCtx.Err(), context.DeadlineExceeded) {
			cause = "timeout"
		} else {
			cause = "cancel"
			cancelledByCaller = true
		}
		_ = terminateRecordedProcessGroup(cmd, wrapperPID)
		waitErr = <-doneCh
		if wrapperPID != nil {
			ensurePgroupRetired(int(wrapperPID.PID))
		}
	}
	cancel()

	m.mu.Lock()
	defer m.mu.Unlock()
	defer close(act.done)
	if sess.running == act {
		sess.running = nil
	}

	var exitCode *int
	var sigNum *int
	outputComplete := true
	if cause == "exit" {
		if waitErr == nil {
			zero := 0
			exitCode = &zero
		} else {
			var ee *exec.ExitError
			if errors.As(waitErr, &ee) {
				if ws, ok := ee.Sys().(syscall.WaitStatus); ok && ws.Signaled() {
					s := int(ws.Signal())
					sigNum = &s
					cause = "cancel"
				} else {
					ec := ee.ExitCode()
					exitCode = &ec
				}
			} else {
				outputComplete = false
			}
		}
	} else if cancelledByCaller {
		s := int(syscall.SIGTERM)
		sigNum = &s
	} else if cause == "timeout" {
		outputComplete = false
	}

	recordedExecPID := wrapperPID
	if wrapperPID != nil && fakeStateDir != "" {
		recPath := filepath.Join(fakeStateDir, fmt.Sprintf("exec_pid_%d.json", wrapperPID.PID))
		if rawRec, rErr := os.ReadFile(recPath); rErr == nil {
			var parsedRec struct {
				PID        uint64      `json:"pid"`
				StartTicks uint64      `json:"start_ticks"`
				WrapperPID PIDIdentity `json:"wrapper_pid"`
			}
			if json.Unmarshal(rawRec, &parsedRec) == nil && parsedRec.WrapperPID == *wrapperPID && parsedRec.PID != 0 && parsedRec.StartTicks != 0 {
				recordedExecPID = &PIDIdentity{PID: parsedRec.PID, StartTicks: parsedRec.StartTicks}
			}
		}
	}

	summary := &CommandSummary{
		JobID:          spec.JobID,
		Argv:           append([]string(nil), spec.Argv...),
		Cwd:            spec.Cwd,
		TimeoutMS:      spec.TimeoutMS,
		Cause:          cause,
		ExitCode:       exitCode,
		Signal:         sigNum,
		OutputComplete: outputComplete && !stdoutBuf.overflow && !stderrBuf.overflow,
		StdoutSHA256:   sha256Hex(stdoutBuf.buf.Bytes()),
		StderrSHA256:   sha256Hex(stderrBuf.buf.Bytes()),
		ExecPID:        recordedExecPID,
		WrapperPID:     wrapperPID,
		Stdout:         append([]byte{}, stdoutBuf.buf.Bytes()...),
		Stderr:         append([]byte{}, stderrBuf.buf.Bytes()...),
	}
	stage := "command_finished"
	if cause == "cancel" {
		stage = "command_cancelled"
	}
	if err := m.writeTraceRowLocked(sess, stage, map[string]any{"job_id": spec.JobID, "cause": cause}); err != nil {
		_, _ = m.teardownLocked(ctx, sess)
		return nil, nil, err
	}
	var art *ArtifactRef
	defer func() {
		sess.receipts = append(sess.receipts, captureCommand(summary, art))
	}()
	sess.LastCommand = summary
	sess.LastArtifact = nil
	m.appendEventLocked(stage, reqMeta, nil, fmt.Sprintf("%s job %s", cause, spec.JobID))
	if cause == "cancel" {
		return summary, nil, nil
	}

	if err := m.recheckBoundLocked(ctx, sess); err != nil {
		code := CodeMismatchedContainer
		m.appendEventLocked("preflight_refused", reqMeta, &code, err.Error())
		return summary, nil, err
	}

	if spec.ExpectedArtifactRelpath != "" {
		if cause != "exit" || exitCode == nil || *exitCode != 0 {
			code := CodeArtifactMismatch
			m.appendEventLocked("preflight_refused", reqMeta, &code, "command did not exit 0; artifact unattributed")
			return summary, nil, refuse(code, "command did not exit 0; artifact unattributed")
		}
		verified, err := verifyHostArtifact(sess.Binding, spec.JobID, spec.ExpectedArtifactRelpath, preSnap)
		if err != nil {
			code := CodeArtifactMismatch
			m.appendEventLocked("preflight_refused", reqMeta, &code, err.Error())
			return summary, nil, err
		}
		art = verified
		sess.LastArtifact = art
		if sess.witness != nil {
			sess.witness.allowArtifact(*art)
		}
	}

	return summary, art, nil
}

func reapAdoptedPgroup(pgid int) {
	if pgid <= 0 {
		return
	}
	for {
		var ws syscall.WaitStatus
		wpid, err := syscall.Wait4(-pgid, &ws, syscall.WNOHANG, nil)
		if wpid <= 0 || err != nil {
			break
		}
	}
}

func isPgroupGone(pgid int) bool {
	reapAdoptedPgroup(pgid)
	err := syscall.Kill(-pgid, 0)
	return errors.Is(err, syscall.ESRCH)
}

func ensurePgroupRetired(pgid int) {
	if pgid <= 0 || isPgroupGone(pgid) {
		return
	}
	_ = syscall.Kill(-pgid, syscall.SIGKILL)
	deadline := time.Now().Add(300 * time.Millisecond)
	for time.Now().Before(deadline) {
		if isPgroupGone(pgid) {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
}

func terminateRecordedProcessGroup(cmd *exec.Cmd, recorded *PIDIdentity) error {
	if cmd == nil || cmd.Process == nil || recorded == nil || recorded.PID == 0 {
		return nil
	}
	pgid := int(recorded.PID)
	current, err := ReadProcPID(recorded.PID)
	if (err != nil || current == nil || *current != *recorded) && isPgroupGone(pgid) {
		return nil
	}
	_ = syscall.Kill(-pgid, syscall.SIGTERM)
	deadline := time.Now().Add(300 * time.Millisecond)
	for time.Now().Before(deadline) {
		if isPgroupGone(pgid) {
			return nil
		}
		time.Sleep(15 * time.Millisecond)
	}
	if !isPgroupGone(pgid) {
		_ = syscall.Kill(-pgid, syscall.SIGKILL)
		killDeadline := time.Now().Add(250 * time.Millisecond)
		for time.Now().Before(killDeadline) {
			if isPgroupGone(pgid) {
				return nil
			}
			time.Sleep(10 * time.Millisecond)
		}
	}
	return nil
}

func (m *Manager) CancelCommand(capsuleID, jobID string) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	sess, ok := m.sessions[capsuleID]
	if !ok || sess.running == nil || sess.running.jobID != jobID {
		return refuse(CodeInvalidArgv, "no matching running job to cancel")
	}
	return sess.commandPort.Cancel(jobID)
}

func verifyHostArtifact(binding ContainerBinding, jobID, relpath string, preSnap map[inodeKey]inodeRecord) (*ArtifactRef, error) {
	opened, leaf, err := openVerifiedExchangeParent(binding, relpath)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil, refuse(CodeArtifactMismatch, "expected host artifact missing")
		}
		return nil, err
	}
	defer func() {
		for i := len(opened) - 1; i >= 0; i-- {
			_ = syscall.Close(opened[i])
		}
	}()

	dirFd := opened[0]
	parentFd := opened[len(opened)-1]
	joined := filepath.Join(binding.ExchangeDir, relpath)
	cleanExchange := filepath.Clean(binding.ExchangeDir)
	if !strings.HasPrefix(joined, cleanExchange+"/") {
		return nil, refuse(CodeArtifactMismatch, "artifact path escapes exchange directory")
	}

	var beforeLstat syscall.Stat_t
	if err := syscall.Lstat(joined, &beforeLstat); err != nil {
		return nil, refuse(CodeArtifactMismatch, "expected host artifact missing")
	}
	if beforeLstat.Mode&syscall.S_IFMT != syscall.S_IFREG || beforeLstat.Nlink != 1 || beforeLstat.Uid != uint32(os.Getuid()) || uint64(beforeLstat.Dev) != binding.ExchangeDevice {
		return nil, refuse(CodeArtifactMismatch, "artifact must be single-link regular owned file on bound exchange device")
	}
	real, err := filepath.EvalSymlinks(joined)
	if err != nil || real != joined {
		return nil, refuse(CodeArtifactMismatch, "artifact symlink alias refused")
	}

	fd, err := syscall.Openat(parentFd, leaf, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, refuse(CodeArtifactMismatch, "artifact open failed")
	}
	f := os.NewFile(uintptr(fd), joined)
	defer f.Close()

	var fstatBefore syscall.Stat_t
	if err := syscall.Fstat(int(f.Fd()), &fstatBefore); err != nil ||
		fstatBefore.Dev != beforeLstat.Dev || fstatBefore.Ino != beforeLstat.Ino ||
		uint64(fstatBefore.Dev) != binding.ExchangeDevice || fstatBefore.Nlink != 1 || fstatBefore.Size > maxArtifactBytes {
		return nil, refuse(CodeArtifactMismatch, "artifact replaced before read or invalid metadata")
	}
	raw, err := io.ReadAll(io.LimitReader(f, maxArtifactBytes+1))
	if err != nil || len(raw) > maxArtifactBytes {
		return nil, refuse(CodeArtifactMismatch, "artifact read or size failed")
	}

	var fstatAfter, lstatAfter, dirAfterFstat, dirAfterLstat syscall.Stat_t
	if syscall.Fstat(int(f.Fd()), &fstatAfter) != nil || syscall.Lstat(joined, &lstatAfter) != nil ||
		syscall.Fstat(dirFd, &dirAfterFstat) != nil || syscall.Lstat(binding.ExchangeDir, &dirAfterLstat) != nil ||
		fstatAfter.Dev != fstatBefore.Dev || fstatAfter.Ino != fstatBefore.Ino ||
		fstatAfter.Size != fstatBefore.Size || fstatAfter.Mtim != fstatBefore.Mtim || fstatAfter.Ctim != fstatBefore.Ctim ||
		lstatAfter.Ino != fstatBefore.Ino || lstatAfter.Nlink != 1 ||
		uint64(dirAfterFstat.Dev) != binding.ExchangeDevice || dirAfterFstat.Ino != binding.ExchangeInode ||
		uint64(dirAfterLstat.Dev) != binding.ExchangeDevice || dirAfterLstat.Ino != binding.ExchangeInode {
		return nil, refuse(CodeArtifactMismatch, "artifact or exchange directory mutated during host verification")
	}

	digest := sha256Hex(raw)
	if prev, found := preSnap[inodeKey{dev: uint64(fstatBefore.Dev), ino: fstatBefore.Ino}]; found {
		if digest == prev.sha256 || (fstatBefore.Mtim == prev.mtim && fstatBefore.Ctim == prev.ctim) {
			return nil, refuse(CodeArtifactMismatch, "pre-existing inode was not produced by job "+jobID)
		}
	}

	return &ArtifactRef{
		Relpath:   relpath,
		HostPath:  joined,
		SHA256:    digest,
		ByteCount: len(raw),
		Device:    uint64(fstatBefore.Dev),
		Inode:     fstatBefore.Ino,
		CapsuleID: binding.CapsuleID,
		CID:       binding.CID,
		JobID:     jobID,
		raw:       raw,
	}, nil
}

func (m *Manager) Teardown(ctx context.Context, capsuleID string) (*TeardownSummary, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	sess, ok := m.sessions[capsuleID]
	if !ok {
		return nil, refuse(CodeMismatchedContainer, "unknown capsule for teardown")
	}
	sess.closing = true
	if sess.running != nil {
		m.quarantined[sess.Binding.ProfileID] = true
		active := sess.running
		active.cancel()
		m.mu.Unlock()
		<-active.done
		m.mu.Lock()
	}
	return m.teardownLocked(ctx, sess)
}

func readTrace(path string, size int) ([]byte, error) {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, err
	}
	file := os.NewFile(uintptr(fd), path)
	defer file.Close()
	return io.ReadAll(io.LimitReader(file, int64(size)+1))
}

func (m *Manager) teardownLocked(ctx context.Context, sess *ManagedSession) (*TeardownSummary, error) {
	if sess.Teardown != nil {
		return sess.Teardown, sess.teardownErr
	}

	req := reqFromBinding(sess.Binding)
	if sess.pendingTraceJob && sess.traceErr == nil {
		sess.traceErr = refuse(CodeTraceDestinationInvalid, "recording lacks a command terminal event")
	}
	if sess.TraceFile != nil {
		writeErr := m.writeTraceRowLocked(sess, "recording_stopped", map[string]any{"cid": sess.Binding.CID})
		closeErr := sess.TraceFile.Close()
		sess.TraceFile = nil
		if writeErr == nil {
			syncErr := syncDir(filepath.Dir(sess.TracePath))
			rawTrace, readErr := readTrace(sess.TracePath, sess.TraceBytes)
			if closeErr != nil || syncErr != nil || readErr != nil ||
				len(rawTrace) != sess.TraceBytes || sha256Hex(rawTrace) != hex.EncodeToString(sess.traceDigest.Sum(nil)) {
				sess.traceErr = refuse(CodeTraceDestinationInvalid, "failed sealing trace recording")
			} else {
				sess.traceCapture = rawTrace
				sess.Recording = &RecordingSummary{
					RecordingID:     sess.RecordingID,
					DestinationPath: sess.TracePath,
					TraceSHA256:     sha256Hex(rawTrace),
					ByteCount:       len(rawTrace),
					EventCount:      sess.TraceEvents,
					State:           "stopped",
				}
				m.appendEventLocked("recording_stopped", req, nil, "trace recording sealed")
			}
		}
	}

	b := &sess.Binding
	m.quarantined[b.ProfileID] = true
	containerGone, pidGone, _, cleanupErr := m.retireContainer(
		context.WithoutCancel(ctx), b.CID, b.ContainerName, b.Labels, &b.NativePID, b,
	)
	if containerGone && pidGone {
		m.checkpoint(dockercapsule.BoundaryB7, sess.Reservation, sess.Binding.CID, "")
	}
	stateGone, ramGone := retireLocalPaths(sess.StatePath, sess.RAMRunDir, containerGone && pidGone)
	retired := containerGone && pidGone && stateGone && ramGone
	if retired && sess.witness != nil {
		cleanupErr = m.settleCleanup(context.WithoutCancel(ctx), sess)
		retired = cleanupErr == nil
	}
	td := &TeardownSummary{
		ContainerAbsent: containerGone, PIDAbsent: pidGone, StateAbsent: stateGone,
		RAMDirAbsent: ramGone, QuarantineReleased: retired, Retired: retired,
	}
	sess.Teardown = td
	delete(m.sessions, b.CapsuleID)
	if retired {
		delete(m.quarantined, b.ProfileID)
		m.appendEventLocked("closed", req, nil, "verified container, PID, state and RAM dir absence")
	} else {
		detail := fmt.Sprintf("teardown incomplete, reservation retained (container_absent=%t pid_absent=%t state_absent=%t ram_dir_absent=%t)",
			containerGone, pidGone, stateGone, ramGone)
		if cleanupErr != nil {
			detail = cleanupErr.Error()
		}
		if errors.Is(cleanupErr, errDockerStopTimeout) {
			sess.teardownErr = fmt.Errorf("reservation retained: %w", cleanupErr)
		} else {
			sess.teardownErr = refuse(CodeTeardownIncomplete, detail)
		}
		code := CodeTeardownIncomplete
		m.appendEventLocked("unknown", req, &code, detail)
	}
	if sess.traceErr != nil {
		sess.LastArtifact = nil
		code := CodeTraceDestinationInvalid
		m.appendEventLocked("preflight_refused", req, &code, sess.traceErr.Error())
		if errors.Is(sess.teardownErr, errDockerStopTimeout) {
			sess.teardownErr = errors.Join(sess.traceErr, sess.teardownErr)
		} else {
			sess.teardownErr = sess.traceErr
		}
	}
	return td, sess.teardownErr
}
