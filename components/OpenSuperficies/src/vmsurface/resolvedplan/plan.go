// Package resolvedplan validates the direct-QEMU launch plan shared by the
// scoped native opener, srf-identity-surface, and srf-vm-entry.
package resolvedplan

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"unicode/utf16"
	"unicode/utf8"
)

const (
	Schema   = "vp.srf_vm_resolved_plan/v1"
	MaxBytes = 128 * 1024
)

var (
	sha256RE    = regexp.MustCompile(`^[0-9a-f]{64}$`)
	imageIDRE   = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
	uintRE      = regexp.MustCompile(`^(0|[1-9][0-9]{0,19})$`)
	posUintRE   = regexp.MustCompile(`^[1-9][0-9]{0,19}$`)
	bootIDRE    = regexp.MustCompile(`^[0-9a-f-]{32,64}$`)
	tokenRE     = regexp.MustCompile(`^[A-Za-z0-9_.:-]{1,128}$`)
	vmCapsuleRE = regexp.MustCompile(`^srf-vm-[a-z0-9][a-z0-9-]{0,39}$`)
	safePathRE  = regexp.MustCompile(`^/[A-Za-z0-9_./:@+-]+$`)
)

type Scope struct {
	Path         string `json:"path"`
	Device       string `json:"device"`
	Inode        string `json:"inode"`
	InvocationID string `json:"invocation_id"`
}

type FilePin struct {
	Path      string `json:"path"`
	SHA256    string `json:"sha256"`
	Device    string `json:"device"`
	Inode     string `json:"inode"`
	SizeBytes int64  `json:"size_bytes"`
}

type GuestDigests struct {
	Image    string `json:"Image"`
	RootRaw  string `json:"root.raw"`
	Manifest string `json:"MANIFEST.sha256"`
}

type GuestFilePins struct {
	Image    FilePin `json:"Image"`
	RootRaw  FilePin `json:"root.raw"`
	Manifest FilePin `json:"MANIFEST.sha256"`
}

type QEMURuntime struct {
	LoaderPath      string `json:"loader_path"`
	LoaderSHA256    string `json:"loader_sha256"`
	LoaderDevice    string `json:"loader_device"`
	LoaderInode     string `json:"loader_inode"`
	LoaderSizeBytes int64  `json:"loader_size_bytes"`
	LibraryPath     string `json:"library_path"`
	BinaryPath      string `json:"binary_path"`
	BinarySHA256    string `json:"binary_sha256"`
	BinaryDevice    string `json:"binary_device"`
	BinaryInode     string `json:"binary_inode"`
	BinarySizeBytes int64  `json:"binary_size_bytes"`
	DataDir         string `json:"data_dir"`
}

type WritableDisk struct {
	Path         string `json:"path"`
	Format       string `json:"format"`
	SizeBytes    int64  `json:"size_bytes"`
	Device       string `json:"device"`
	Inode        string `json:"inode"`
	HeaderSHA256 string `json:"header_sha256"`
}

type SpawnGate struct {
	LockPath              string   `json:"lock_path"`
	OutcomePath           string   `json:"outcome_path"`
	StopFences            []string `json:"stop_fences"`
	GrantExpiresMonoNS    string   `json:"grant_expires_mono_ns"`
	IntentExpiresMonoNS   string   `json:"intent_expires_mono_ns"`
	IntentJournalPath     string   `json:"intent_journal_path"`
	IntentTransactionID   string   `json:"intent_transaction_id"`
	IntentReceiptSHA256   string   `json:"intent_receipt_sha256"`
	LaunchToken           string   `json:"launch_token"`
	GateHMACKey           string   `json:"gate_hmac_key"`
	PauseReadyPath        string   `json:"pause_ready_path"`
	PauseReleasePath      string   `json:"pause_release_path"`
	AfterStartReadyPath   string   `json:"after_start_ready_path"`
	AfterStartReleasePath string   `json:"after_start_release_path"`
}

type InputGate struct {
	LockPath              string `json:"lock_path"`
	EvidencePath          string `json:"evidence_path"`
	ActiveIncarnationPath string `json:"active_incarnation_path"`
	CoreSessionDir        string `json:"core_session_dir"`
	PauseArmPath          string `json:"pause_arm_path"`
	PauseReadyPath        string `json:"pause_ready_path"`
	PauseReleasePath      string `json:"pause_release_path"`
}

type Plan struct {
	Schema            string        `json:"schema"`
	ProgramID         string        `json:"program_id"`
	CapsuleName       string        `json:"capsule_name"`
	Arch              string        `json:"arch"`
	SourceImageID     string        `json:"source_image_id"`
	BootID            string        `json:"boot_id"`
	AttemptID         string        `json:"attempt_id"`
	Incarnation       string        `json:"incarnation"`
	KVMGID            string        `json:"kvm_gid"`
	GuestCPUs         int           `json:"guest_cpus"`
	GuestMemMiB       int           `json:"guest_mem_mib"`
	ProfileDiskMiB    int           `json:"profile_disk_mib"`
	Scope             Scope         `json:"scope"`
	GuestDir          string        `json:"guest_dir"`
	GuestDigests      GuestDigests  `json:"guest_digests"`
	GuestFiles        GuestFilePins `json:"guest_files"`
	QEMU              QEMURuntime   `json:"qemu"`
	EntryBinary       FilePin       `json:"entry_binary"`
	WritableDisk      WritableDisk  `json:"writable_disk"`
	RuntimeDir        string        `json:"runtime_dir"`
	ViewSocket        string        `json:"view_socket"`
	ReadyLog          string        `json:"ready_log"`
	HoldersPath       string        `json:"holders_path"`
	ExitPath          string        `json:"exit_path"`
	SpawnGate         SpawnGate     `json:"spawn_gate"`
	InputGate         InputGate     `json:"input_gate"`
	ExpectedEntryArgv []string      `json:"expected_entry_argv"`
	ExpectedQEMUArgv  []string      `json:"expected_qemu_argv"`
	AllowedScopePIDs  []int         `json:"allowed_scope_pids"`
}

func ValidSafePath(p string) bool {
	if !safePathRE.MatchString(p) || !filepath.IsAbs(p) || !utf8.ValidString(p) || filepath.Clean(p) != p {
		return false
	}
	for _, elem := range strings.Split(p, "/") {
		if elem == ".." {
			return false
		}
	}
	return true
}

func ExactObject(raw []byte, keys ...string) (map[string]json.RawMessage, error) {
	dec := json.NewDecoder(bytes.NewReader(raw))
	tok, err := dec.Token()
	if err != nil || tok != json.Delim('{') {
		return nil, fmt.Errorf("expected JSON object")
	}
	allowed := make(map[string]bool, len(keys))
	for _, k := range keys {
		allowed[k] = true
	}
	fields := make(map[string]json.RawMessage, len(keys))
	for dec.More() {
		tok, err = dec.Token()
		if err != nil {
			return nil, err
		}
		key, ok := tok.(string)
		if !ok || !allowed[key] || fields[key] != nil {
			return nil, fmt.Errorf("invalid or duplicate key %q", key)
		}
		var val json.RawMessage
		if err = dec.Decode(&val); err != nil {
			return nil, err
		}
		if bytes.Equal(bytes.TrimSpace(val), []byte("null")) {
			return nil, fmt.Errorf("null member %q", key)
		}
		fields[key] = val
	}
	if _, err = dec.Token(); err != nil {
		return nil, err
	}
	if len(fields) != len(keys) {
		return nil, fmt.Errorf("missing required member")
	}
	if _, err = dec.Token(); err != io.EOF {
		return nil, fmt.Errorf("trailing JSON data")
	}
	return fields, nil
}

func Load(path string) (Plan, error) {
	var zero Plan
	if !ValidSafePath(path) {
		return zero, fmt.Errorf("AUSENTE — invalid resolved plan path")
	}
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return zero, fmt.Errorf("AUSENTE — resolved plan unavailable")
	}
	f := os.NewFile(uintptr(fd), path)
	defer f.Close()
	var st syscall.Stat_t
	if err = syscall.Fstat(fd, &st); err != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Size <= 0 || st.Size > MaxBytes {
		return zero, fmt.Errorf("AUSENTE — unsafe resolved plan file")
	}
	raw, err := io.ReadAll(io.LimitReader(f, MaxBytes+1))
	if err != nil || int64(len(raw)) != st.Size {
		return zero, fmt.Errorf("AUSENTE — resolved plan read failed")
	}
	return Parse(raw)
}

func validateFilePinObject(raw json.RawMessage) error {
	_, err := ExactObject(raw, "path", "sha256", "device", "inode", "size_bytes")
	return err
}

func Parse(raw []byte) (Plan, error) {
	var p Plan
	top, err := ExactObject(raw,
		"schema", "program_id", "capsule_name", "arch", "source_image_id", "boot_id", "attempt_id", "incarnation",
		"kvm_gid", "guest_cpus", "guest_mem_mib", "profile_disk_mib",
		"scope", "guest_dir", "guest_digests", "guest_files", "qemu", "entry_binary", "writable_disk",
		"runtime_dir", "view_socket", "ready_log", "holders_path", "exit_path",
		"spawn_gate", "input_gate", "expected_entry_argv", "expected_qemu_argv", "allowed_scope_pids",
	)
	if err != nil {
		return p, fmt.Errorf("AUSENTE — invalid resolved plan object: %w", err)
	}
	if _, err = ExactObject(top["scope"], "path", "device", "inode", "invocation_id"); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan scope")
	}
	if _, err = ExactObject(top["guest_digests"], "Image", "root.raw", "MANIFEST.sha256"); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan guest_digests")
	}
	gfFields, err := ExactObject(top["guest_files"], "Image", "root.raw", "MANIFEST.sha256")
	if err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan guest_files")
	}
	for _, gfRaw := range gfFields {
		if err = validateFilePinObject(gfRaw); err != nil {
			return p, fmt.Errorf("AUSENTE — invalid plan guest_files entry")
		}
	}
	if _, err = ExactObject(top["qemu"],
		"loader_path", "loader_sha256", "loader_device", "loader_inode", "loader_size_bytes",
		"library_path", "binary_path", "binary_sha256", "binary_device", "binary_inode", "binary_size_bytes",
		"data_dir",
	); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan qemu runtime")
	}
	if err = validateFilePinObject(top["entry_binary"]); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan entry_binary")
	}
	if _, err = ExactObject(top["writable_disk"], "path", "format", "size_bytes", "device", "inode", "header_sha256"); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan writable_disk")
	}
	if _, err = ExactObject(top["spawn_gate"],
		"lock_path", "outcome_path", "stop_fences", "grant_expires_mono_ns",
		"intent_expires_mono_ns", "intent_journal_path", "intent_transaction_id",
		"intent_receipt_sha256", "launch_token", "gate_hmac_key",
		"pause_ready_path", "pause_release_path",
		"after_start_ready_path", "after_start_release_path",
	); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan spawn_gate")
	}
	if _, err = ExactObject(top["input_gate"],
		"lock_path", "evidence_path", "active_incarnation_path", "core_session_dir",
		"pause_arm_path", "pause_ready_path", "pause_release_path",
	); err != nil {
		return p, fmt.Errorf("AUSENTE — invalid plan input_gate")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err = dec.Decode(&p); err != nil || dec.Decode(new(any)) != io.EOF {
		return p, fmt.Errorf("AUSENTE — resolved plan decode failed")
	}
	if err = p.Validate(); err != nil {
		return Plan{}, err
	}
	return p, nil
}

func validatePinIdentity(fp FilePin) error {
	if !ValidSafePath(fp.Path) || !sha256RE.MatchString(fp.SHA256) || !uintRE.MatchString(fp.Device) || !posUintRE.MatchString(fp.Inode) || fp.SizeBytes <= 0 {
		return fmt.Errorf("AUSENTE — invalid file pin identity for %s", fp.Path)
	}
	return nil
}

func (p Plan) Validate() error {
	if p.Schema != Schema || (p.Arch != "aarch64" && p.Arch != "x86_64") {
		return fmt.Errorf("AUSENTE — unsupported resolved plan schema or arch")
	}
	if !tokenRE.MatchString(p.ProgramID) || !imageIDRE.MatchString(p.SourceImageID) || !bootIDRE.MatchString(p.BootID) || !tokenRE.MatchString(p.AttemptID) || !tokenRE.MatchString(p.Incarnation) {
		return fmt.Errorf("AUSENTE — invalid resolved plan identity fields")
	}
	if p.CapsuleName != "" && !vmCapsuleRE.MatchString(p.CapsuleName) {
		return fmt.Errorf("AUSENTE — invalid resolved plan capsule_name")
	}
	gid, err := strconv.ParseUint(p.KVMGID, 10, 32)
	if err != nil || !posUintRE.MatchString(p.KVMGID) || gid == 0 || gid >= 1<<32-1 {
		return fmt.Errorf("AUSENTE — invalid resolved plan kvm_gid")
	}
	if p.GuestCPUs < 1 || p.GuestCPUs > 5 || p.GuestMemMiB < 512 || p.GuestMemMiB > 7168 || p.ProfileDiskMiB < 64 || p.ProfileDiskMiB > 4096 {
		return fmt.Errorf("AUSENTE — invalid resolved plan VM resource bounds")
	}
	if !ValidSafePath(p.Scope.Path) || !uintRE.MatchString(p.Scope.Device) || !posUintRE.MatchString(p.Scope.Inode) || !tokenRE.MatchString(p.Scope.InvocationID) {
		return fmt.Errorf("AUSENTE — invalid resolved plan scope identity")
	}
	for _, fp := range []FilePin{
		p.EntryBinary,
		p.GuestFiles.Image,
		p.GuestFiles.RootRaw,
		p.GuestFiles.Manifest,
		{Path: p.QEMU.LoaderPath, SHA256: p.QEMU.LoaderSHA256, Device: p.QEMU.LoaderDevice, Inode: p.QEMU.LoaderInode, SizeBytes: p.QEMU.LoaderSizeBytes},
		{Path: p.QEMU.BinaryPath, SHA256: p.QEMU.BinarySHA256, Device: p.QEMU.BinaryDevice, Inode: p.QEMU.BinaryInode, SizeBytes: p.QEMU.BinarySizeBytes},
	} {
		if err := validatePinIdentity(fp); err != nil {
			return err
		}
	}
	if p.GuestFiles.Image.SHA256 != p.GuestDigests.Image || p.GuestFiles.RootRaw.SHA256 != p.GuestDigests.RootRaw || p.GuestFiles.Manifest.SHA256 != p.GuestDigests.Manifest {
		return fmt.Errorf("AUSENTE — guest_files sha256 disagrees with guest_digests")
	}
	for _, reqPath := range []string{
		p.GuestDir, p.QEMU.LibraryPath,
		p.WritableDisk.Path, p.RuntimeDir, p.ViewSocket,
		p.ReadyLog, p.HoldersPath, p.ExitPath,
		p.SpawnGate.LockPath, p.SpawnGate.OutcomePath, p.SpawnGate.IntentJournalPath,
		p.InputGate.LockPath, p.InputGate.EvidencePath,
	} {
		if !ValidSafePath(reqPath) {
			return fmt.Errorf("AUSENTE — unsafe path in resolved plan: %s", reqPath)
		}
	}
	if p.QEMU.DataDir != "" && !ValidSafePath(p.QEMU.DataDir) {
		return fmt.Errorf("AUSENTE — invalid QEMU data_dir")
	}
	for _, optPath := range []string{
		p.SpawnGate.PauseReadyPath, p.SpawnGate.PauseReleasePath,
		p.SpawnGate.AfterStartReadyPath, p.SpawnGate.AfterStartReleasePath,
		p.InputGate.ActiveIncarnationPath, p.InputGate.CoreSessionDir,
		p.InputGate.PauseArmPath, p.InputGate.PauseReadyPath, p.InputGate.PauseReleasePath,
	} {
		if optPath != "" && !ValidSafePath(optPath) {
			return fmt.Errorf("AUSENTE — invalid optional gate path")
		}
	}
	for _, sf := range p.SpawnGate.StopFences {
		if !ValidSafePath(sf) {
			return fmt.Errorf("AUSENTE — invalid spawn_gate stop fence path")
		}
	}
	for _, hexDigest := range []string{
		p.GuestDigests.Image, p.GuestDigests.RootRaw, p.GuestDigests.Manifest,
		p.QEMU.LoaderSHA256, p.QEMU.BinarySHA256, p.EntryBinary.SHA256,
		p.SpawnGate.IntentReceiptSHA256, p.SpawnGate.GateHMACKey,
	} {
		if !sha256RE.MatchString(hexDigest) {
			return fmt.Errorf("AUSENTE — invalid sha256 pin in resolved plan")
		}
	}
	if p.WritableDisk.HeaderSHA256 != "" && !sha256RE.MatchString(p.WritableDisk.HeaderSHA256) {
		return fmt.Errorf("AUSENTE — invalid writable_disk header_sha256")
	}
	if p.WritableDisk.Format != "qcow2" && p.WritableDisk.Format != "raw" {
		return fmt.Errorf("AUSENTE — unsupported writable_disk format")
	}
	if p.WritableDisk.SizeBytes != int64(p.ProfileDiskMiB)*1024*1024 || !uintRE.MatchString(p.WritableDisk.Device) || !posUintRE.MatchString(p.WritableDisk.Inode) {
		return fmt.Errorf("AUSENTE — invalid writable_disk size or inode binding")
	}
	if !posUintRE.MatchString(p.SpawnGate.GrantExpiresMonoNS) || !posUintRE.MatchString(p.SpawnGate.IntentExpiresMonoNS) || !tokenRE.MatchString(p.SpawnGate.IntentTransactionID) || !tokenRE.MatchString(p.SpawnGate.LaunchToken) {
		return fmt.Errorf("AUSENTE — invalid spawn_gate deadlines or tokens")
	}
	if (p.CapsuleName != "" && len(p.ExpectedEntryArgv) == 0) || (len(p.ExpectedEntryArgv) > 0 && p.ExpectedEntryArgv[0] != p.EntryBinary.Path) {
		return fmt.Errorf("AUSENTE — missing or mismatched expected_entry_argv")
	}
	if (p.CapsuleName != "" && len(p.ExpectedQEMUArgv) < 7) || (len(p.ExpectedQEMUArgv) > 0 && (len(p.ExpectedQEMUArgv) < 7 || p.ExpectedQEMUArgv[0] != p.QEMU.LoaderPath || p.ExpectedQEMUArgv[6] != p.QEMU.BinaryPath)) {
		return fmt.Errorf("AUSENTE — missing or mismatched expected_qemu_argv")
	}
	for _, pid := range p.AllowedScopePIDs {
		if pid <= 1 {
			return fmt.Errorf("AUSENTE — invalid allowed_scope_pids entry")
		}
	}
	return nil
}

// SealGateOutcome computes HMAC-SHA256 over canonical sorted-key JSON of a flat
// spawn-gate outcome map (excluding "gate_hmac"), matching RFC 8785 JCS.
func SealGateOutcome(hmacKeyHex string, outcome map[string]any) (string, error) {
	keyBytes, err := hex.DecodeString(hmacKeyHex)
	if err != nil || len(keyBytes) != 32 {
		return "", fmt.Errorf("invalid gate_hmac_key")
	}
	clean := make(map[string]any, len(outcome))
	for k, v := range outcome {
		if k != "gate_hmac" {
			clean[k] = v
		}
	}
	buf := &bytes.Buffer{}
	enc := json.NewEncoder(buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(clean); err != nil {
		return "", err
	}
	canonical := bytes.TrimSuffix(buf.Bytes(), []byte("\n"))
	mac := hmac.New(sha256.New, keyBytes)
	_, _ = mac.Write(canonical)
	return hex.EncodeToString(mac.Sum(nil)), nil
}

// CheckAccountedScope verifies that scope.Path matches (Device, Inode) and contains
// no unaccounted helper processes outside allowedPIDs (plus optional extras).
func CheckAccountedScope(scope Scope, allowedPIDs []int, extraPIDs ...int) error {
	fd, err := syscall.Open(scope.Path, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — owned scope unavailable")
	}
	defer syscall.Close(fd)
	var st syscall.Stat_t
	if err = syscall.Fstat(fd, &st); err != nil {
		return fmt.Errorf("AUSENTE — owned scope fstat failed")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != scope.Device || strconv.FormatUint(st.Ino, 10) != scope.Inode {
		return fmt.Errorf("AUSENTE — owned scope inode mismatch")
	}
	procsFD, err := syscall.Openat(fd, "cgroup.procs", syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — owned scope cgroup.procs unreadable")
	}
	procsFile := os.NewFile(uintptr(procsFD), "cgroup.procs")
	procsRaw, rErr := io.ReadAll(io.LimitReader(procsFile, 256*1024))
	_ = procsFile.Close()
	if rErr != nil {
		return fmt.Errorf("AUSENTE — owned scope cgroup.procs unreadable")
	}
	allowed := make(map[int]bool, len(allowedPIDs)+len(extraPIDs))
	for _, pid := range allowedPIDs {
		allowed[pid] = true
	}
	for _, pid := range extraPIDs {
		if pid > 1 {
			allowed[pid] = true
		}
	}
	for _, tok := range strings.Fields(string(procsRaw)) {
		pid, pErr := strconv.Atoi(tok)
		if pErr != nil || pid <= 1 {
			return fmt.Errorf("AUSENTE — malformed PID in owned scope")
		}
		if !allowed[pid] {
			return fmt.Errorf("AUSENTE — unaccounted helper PID %d in owned scope", pid)
		}
	}
	return nil
}

var jcsIntRE = regexp.MustCompile(`^-?(0|[1-9][0-9]*)$`)

func utf16Less(a, b string) bool {
	ua := utf16.Encode([]rune(a))
	ub := utf16.Encode([]rune(b))
	for i := 0; i < len(ua) && i < len(ub); i++ {
		if ua[i] != ub[i] {
			return ua[i] < ub[i]
		}
	}
	return len(ua) < len(ub)
}

func writeJCSString(buf *bytes.Buffer, s string) {
	buf.WriteByte('"')
	for i := 0; i < len(s); {
		b := s[i]
		if b < 0x20 {
			switch b {
			case '\b':
				buf.WriteString(`\b`)
			case '\t':
				buf.WriteString(`\t`)
			case '\n':
				buf.WriteString(`\n`)
			case '\f':
				buf.WriteString(`\f`)
			case '\r':
				buf.WriteString(`\r`)
			default:
				fmt.Fprintf(buf, `\u%04x`, b)
			}
			i++
			continue
		}
		if b == '"' {
			buf.WriteString(`\"`)
			i++
			continue
		}
		if b == '\\' {
			buf.WriteString(`\\`)
			i++
			continue
		}
		_, size := utf8.DecodeRuneInString(s[i:])
		buf.WriteString(s[i : i+size])
		i += size
	}
	buf.WriteByte('"')
}

func writeJCSNumber(buf *bytes.Buffer, num json.Number) error {
	s := num.String()
	if jcsIntRE.MatchString(s) {
		v, err := strconv.ParseInt(s, 10, 64)
		if err != nil || v < -9007199254740991 || v > 9007199254740991 {
			return fmt.Errorf("integer outside RFC 8785 safe domain: %s", s)
		}
		if v == 0 {
			buf.WriteByte('0')
			return nil
		}
		buf.WriteString(strconv.FormatInt(v, 10))
		return nil
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || math.IsNaN(f) || math.IsInf(f, 0) {
		return fmt.Errorf("invalid RFC 8785 number: %s", s)
	}
	if f == 0 {
		buf.WriteByte('0')
		return nil
	}
	abs := math.Abs(f)
	if abs >= 1e-6 && abs < 1e21 {
		buf.WriteString(strconv.FormatFloat(f, 'f', -1, 64))
		return nil
	}
	sci := strconv.FormatFloat(f, 'e', -1, 64)
	// strconv uses e+02 / e-07; RFC 8785 strips leading zero in exponent digits.
	if idx := strings.IndexByte(sci, 'e'); idx >= 0 && idx+2 < len(sci) {
		sign := sci[idx+1]
		expDigits := strings.TrimLeft(sci[idx+2:], "0")
		if expDigits == "" {
			expDigits = "0"
		}
		sci = sci[:idx+1] + string(sign) + expDigits
	}
	buf.WriteString(sci)
	return nil
}

func decodeJCSNode(dec *json.Decoder, tok json.Token, depth int) ([]byte, error) {
	if depth > 32 {
		return nil, fmt.Errorf("JSON nesting depth exceeded")
	}
	var buf bytes.Buffer
	switch v := tok.(type) {
	case json.Delim:
		switch v {
		case '{':
			type kv struct {
				k   string
				val []byte
			}
			seen := map[string]bool{}
			var pairs []kv
			for dec.More() {
				kt, err := dec.Token()
				if err != nil {
					return nil, err
				}
				ks, ok := kt.(string)
				if !ok || seen[ks] {
					return nil, fmt.Errorf("duplicate or non-string object key %v", kt)
				}
				seen[ks] = true
				vt, err := dec.Token()
				if err != nil {
					return nil, err
				}
				vb, err := decodeJCSNode(dec, vt, depth+1)
				if err != nil {
					return nil, err
				}
				pairs = append(pairs, kv{k: ks, val: vb})
			}
			endTok, err := dec.Token()
			if err != nil || endTok != json.Delim('}') {
				return nil, fmt.Errorf("unterminated JSON object")
			}
			sort.Slice(pairs, func(i, j int) bool { return utf16Less(pairs[i].k, pairs[j].k) })
			buf.WriteByte('{')
			for i, p := range pairs {
				if i > 0 {
					buf.WriteByte(',')
				}
				writeJCSString(&buf, p.k)
				buf.WriteByte(':')
				buf.Write(p.val)
			}
			buf.WriteByte('}')
			return buf.Bytes(), nil
		case '[':
			buf.WriteByte('[')
			first := true
			for dec.More() {
				et, err := dec.Token()
				if err != nil {
					return nil, err
				}
				eb, err := decodeJCSNode(dec, et, depth+1)
				if err != nil {
					return nil, err
				}
				if !first {
					buf.WriteByte(',')
				}
				first = false
				buf.Write(eb)
			}
			endTok, err := dec.Token()
			if err != nil || endTok != json.Delim(']') {
				return nil, fmt.Errorf("unterminated JSON array")
			}
			buf.WriteByte(']')
			return buf.Bytes(), nil
		default:
			return nil, fmt.Errorf("unexpected delimiter %v", v)
		}
	case string:
		writeJCSString(&buf, v)
		return buf.Bytes(), nil
	case json.Number:
		if err := writeJCSNumber(&buf, v); err != nil {
			return nil, err
		}
		return buf.Bytes(), nil
	case bool:
		if v {
			return []byte("true"), nil
		}
		return []byte("false"), nil
	case nil:
		return []byte("null"), nil
	default:
		return nil, fmt.Errorf("unsupported JSON token %T", tok)
	}
}

// CanonicalJCSBytes strictly parses UTF-8 JSON (rejecting duplicate keys and unsafe integers)
// and emits canonical RFC 8785 JCS bytes without trailing newline.
func CanonicalJCSBytes(raw []byte) ([]byte, error) {
	if len(raw) == 0 || !utf8.Valid(raw) {
		return nil, fmt.Errorf("invalid UTF-8 JSON input")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	tok, err := dec.Token()
	if err != nil {
		return nil, err
	}
	out, err := decodeJCSNode(dec, tok, 0)
	if err != nil {
		return nil, err
	}
	if _, err := dec.Token(); err != io.EOF {
		return nil, fmt.Errorf("trailing JSON tokens")
	}
	return out, nil
}

// VerifyCustodyHMAC verifies a canonical vp.qemu_desk_custody/v2 JSON object and its custody_hmac.
func VerifyCustodyHMAC(raw []byte) (map[string]json.RawMessage, error) {
	trimmed := bytes.TrimSuffix(raw, []byte("\n"))
	jcsAll, err := CanonicalJCSBytes(trimmed)
	if err != nil {
		return nil, err
	}
	if !bytes.Equal(trimmed, jcsAll) {
		return nil, fmt.Errorf("non-canonical desk-custody.json bytes")
	}
	dec := json.NewDecoder(bytes.NewReader(trimmed))
	tok, err := dec.Token()
	if err != nil || tok != json.Delim('{') {
		return nil, fmt.Errorf("desk-custody.json must be a JSON object")
	}
	fields := map[string]json.RawMessage{}
	for dec.More() {
		kt, err := dec.Token()
		if err != nil {
			return nil, err
		}
		ks, ok := kt.(string)
		if !ok || fields[ks] != nil {
			return nil, fmt.Errorf("duplicate key in desk-custody.json")
		}
		var rm json.RawMessage
		if err := dec.Decode(&rm); err != nil {
			return nil, err
		}
		fields[ks] = rm
	}
	if _, err := dec.Token(); err != nil {
		return nil, err
	}
	var secretHex, macHex string
	if json.Unmarshal(fields["control_secret"], &secretHex) != nil || !sha256RE.MatchString(secretHex) {
		return nil, fmt.Errorf("missing or invalid control_secret in desk-custody.json")
	}
	if json.Unmarshal(fields["custody_hmac"], &macHex) != nil || !sha256RE.MatchString(macHex) {
		return nil, fmt.Errorf("missing or invalid custody_hmac in desk-custody.json")
	}
	var bodyBuf bytes.Buffer
	bodyBuf.WriteByte('{')
	keys := make([]string, 0, len(fields))
	for k := range fields {
		if k != "custody_hmac" {
			keys = append(keys, k)
		}
	}
	sort.Slice(keys, func(i, j int) bool { return utf16Less(keys[i], keys[j]) })
	for i, k := range keys {
		if i > 0 {
			bodyBuf.WriteByte(',')
		}
		writeJCSString(&bodyBuf, k)
		bodyBuf.WriteByte(':')
		bodyBuf.Write(fields[k])
	}
	bodyBuf.WriteByte('}')
	bodyJCS, err := CanonicalJCSBytes(bodyBuf.Bytes())
	if err != nil {
		return nil, err
	}
	secretBytes, err := hex.DecodeString(secretHex)
	if err != nil || len(secretBytes) != 32 {
		return nil, fmt.Errorf("invalid control_secret hex")
	}
	wantMACBytes, err := hex.DecodeString(macHex)
	if err != nil || len(wantMACBytes) != 32 {
		return nil, fmt.Errorf("invalid custody_hmac hex")
	}
	mac := hmac.New(sha256.New, secretBytes)
	_, _ = mac.Write(bodyJCS)
	if !hmac.Equal(mac.Sum(nil), wantMACBytes) {
		return nil, fmt.Errorf("desk-custody.json custody_hmac mismatch")
	}
	return fields, nil
}
