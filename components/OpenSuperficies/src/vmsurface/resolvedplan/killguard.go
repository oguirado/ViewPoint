package resolvedplan

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"golang.org/x/sys/unix"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// SyncDirectoryFn is overridable in unit tests to simulate directory fsync failure.
var SyncDirectoryFn = syncDirectoryReal

func syncDirectoryReal(dir string) error {
	fd, err := unix.Open(dir, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_CLOEXEC, 0)
	if err != nil {
		return err
	}
	syncErr := unix.Fsync(fd)
	closeErr := unix.Close(fd)
	if syncErr != nil {
		return syncErr
	}
	return closeErr
}

// AtomicWritePrivateJSON writes 0600 JSON atomically and propagates both file
// and parent-directory fsync errors so durable birth/fence state is fail-closed.
func AtomicWritePrivateJSON(path string, v any) error {
	buf := &bytes.Buffer{}
	enc := json.NewEncoder(buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		return err
	}
	raw := buf.Bytes()
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".srf-vm-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName)
	if err = tmp.Chmod(0600); err == nil {
		var n int
		n, err = tmp.Write(raw)
		if err == nil && n != len(raw) {
			err = io.ErrShortWrite
		}
	}
	if err == nil {
		err = tmp.Sync()
	}
	closeErr := tmp.Close()
	if err == nil {
		err = closeErr
	}
	if err == nil {
		err = os.Rename(tmpName, path)
	}
	if err != nil {
		return err
	}
	return SyncDirectoryFn(dir)
}

// ProcStateAndStartTicks parses /proc/<pid>/stat state and field-22 starttime ticks.
func ProcStateAndStartTicks(procRoot string, pid int) (string, string, bool) {
	if pid <= 1 {
		return "", "", false
	}
	if procRoot == "" {
		procRoot = "/proc"
	}
	raw, err := os.ReadFile(filepath.Join(procRoot, strconv.Itoa(pid), "stat"))
	if err != nil {
		return "", "", false
	}
	idx := bytes.LastIndex(raw, []byte(") "))
	if idx < 0 {
		return "", "", false
	}
	fields := strings.Fields(string(raw[idx+2:]))
	if len(fields) <= 19 || !posUintRE.MatchString(fields[19]) {
		return "", "", false
	}
	return fields[0], fields[19], true
}

func fdinfoMatchesPID(procRoot string, pidfd int, wantPID int) bool {
	if pidfd < 0 || wantPID <= 1 {
		return false
	}
	if procRoot == "" {
		procRoot = "/proc"
	}
	raw, err := os.ReadFile(filepath.Join(procRoot, "self", "fdinfo", strconv.Itoa(pidfd)))
	if err != nil {
		return false
	}
	want := strconv.Itoa(wantPID)
	for _, line := range strings.Split(string(raw), "\n") {
		if strings.HasPrefix(line, "Pid:") {
			return strings.TrimSpace(strings.TrimPrefix(line, "Pid:")) == want
		}
	}
	return false
}

// PIDInVerifiedScope checks that scope.Path matches (Device, Inode) and lists pid in cgroup.procs.
func PIDInVerifiedScope(pid int, scope Scope) bool {
	if pid <= 1 {
		return false
	}
	scopeFD, err := unix.Open(scope.Path, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false
	}
	defer unix.Close(scopeFD)
	var st unix.Stat_t
	if unix.Fstat(scopeFD, &st) != nil {
		return false
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != scope.Device || strconv.FormatUint(st.Ino, 10) != scope.Inode {
		return false
	}
	procsFD, err := unix.Openat(scopeFD, "cgroup.procs", unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return false
	}
	procsFile := os.NewFile(uintptr(procsFD), "cgroup.procs")
	procsRaw, rErr := io.ReadAll(io.LimitReader(procsFile, 256*1024))
	_ = procsFile.Close()
	if rErr != nil {
		return false
	}
	want := strconv.Itoa(pid)
	for _, tok := range strings.Fields(string(procsRaw)) {
		if tok == want {
			return true
		}
	}
	return false
}

// AC10SignalScopedHolder sends sig strictly through a verified pidfd after checking
// AC-10 ownership invariants: pid > 1, not self/pgid, boot_id match, fdinfo Pid match,
// live non-zombie /proc/<pid>/stat start_ticks match, and verified scope membership.
func AC10SignalScopedHolder(procRoot, bootIDPath string, pid int, pidfd int, wantTicks, wantBootID string, scope *Scope, sig syscall.Signal) (bool, error) {
	if pid <= 1 || pid == os.Getpid() || pid == unix.Getpgrp() || pidfd < 0 || wantTicks == "" || wantBootID == "" {
		return false, fmt.Errorf("AC-10 rejected target pid=%d", pid)
	}
	if bootIDPath == "" {
		bootIDPath = "/proc/sys/kernel/random/boot_id"
	}
	bootRaw, err := os.ReadFile(bootIDPath)
	if err != nil || strings.TrimSpace(string(bootRaw)) != wantBootID {
		return false, fmt.Errorf("AC-10 boot_id mismatch for pid=%d", pid)
	}
	if !fdinfoMatchesPID(procRoot, pidfd, pid) {
		return false, fmt.Errorf("AC-10 pidfd fdinfo mismatch for pid=%d", pid)
	}
	state, ticks, ok := ProcStateAndStartTicks(procRoot, pid)
	if !ok {
		return false, nil
	}
	if ticks != wantTicks {
		return false, fmt.Errorf("AC-10 start_ticks mismatch for pid=%d", pid)
	}
	if state == "Z" || state == "X" || state == "x" {
		return false, nil
	}
	if scope != nil && !PIDInVerifiedScope(pid, *scope) {
		return false, fmt.Errorf("AC-10 pid=%d outside verified scope %s", pid, scope.Path)
	}
	if err := unix.PidfdSendSignal(pidfd, sig, nil, 0); err != nil {
		if errors.Is(err, unix.ESRCH) {
			return false, nil
		}
		return false, err
	}
	return true, nil
}

// OpenVerifiedPidfd opens a pidfd for pid and verifies start_ticks and fdinfo Pid.
func OpenVerifiedPidfd(procRoot string, pid int, wantTicks string) (int, error) {
	if pid <= 1 || wantTicks == "" {
		return -1, fmt.Errorf("invalid pid or start_ticks")
	}
	pidfd, err := unix.PidfdOpen(pid, 0)
	if err != nil {
		return -1, err
	}
	if !fdinfoMatchesPID(procRoot, pidfd, pid) {
		_ = unix.Close(pidfd)
		return -1, fmt.Errorf("pidfd fdinfo mismatch")
	}
	state, ticks, ok := ProcStateAndStartTicks(procRoot, pid)
	if !ok || ticks != wantTicks || state == "Z" || state == "X" || state == "x" {
		_ = unix.Close(pidfd)
		return -1, fmt.Errorf("process exited or changed identity during pidfd bind")
	}
	return pidfd, nil
}

func readCgroupLeafAt(scopeFD int, leaf string) ([]byte, error) {
	fd, err := unix.Openat(scopeFD, leaf, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return nil, err
	}
	f := os.NewFile(uintptr(fd), leaf)
	raw, rErr := io.ReadAll(io.LimitReader(f, 256*1024))
	_ = f.Close()
	if rErr != nil {
		return nil, rErr
	}
	return raw, nil
}

func parseCgroupEventsPopulated(raw []byte) (int, int, bool) {
	hasPop := false
	popVal := -1
	frozenVal := 0
	for _, line := range strings.Split(string(raw), "\n") {
		parts := strings.Fields(line)
		if len(parts) == 2 {
			v, err := strconv.Atoi(parts[1])
			if err != nil || v < 0 {
				return 0, 0, false
			}
			if parts[0] == "populated" {
				popVal = v
				hasPop = true
			} else if parts[0] == "frozen" {
				frozenVal = v
			}
		}
	}
	return popVal, frozenVal, hasPop
}

// productionAttemptLeafRE matches a production attempt directory: desk- and its 32 hex run id.
var productionAttemptLeafRE = regexp.MustCompile(`^desk-[0-9a-f]{32}$`)

func loadVerifiedAttemptCustody(attemptDir string, plan Plan) (string, error) {
	if attemptDir == "" || !ValidSafePath(attemptDir) {
		return "", fmt.Errorf("AUSENTE — attempt directory missing for custody verification")
	}
	if plan.AttemptID == "" || plan.BootID == "" || plan.Incarnation == "" || plan.Scope.InvocationID == "" {
		return "", fmt.Errorf("AUSENTE — resolved plan missing attempt, boot, incarnation, or invocation binding")
	}
	custPath := filepath.Join(attemptDir, "desk-custody.json")
	cfd, cErr := unix.Open(custPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if cErr != nil {
		return "", fmt.Errorf("AUSENTE — desk-custody.json missing or unavailable for scope retirement")
	}
	cf := os.NewFile(uintptr(cfd), custPath)
	defer cf.Close()
	var cst unix.Stat_t
	if unix.Fstat(cfd, &cst) != nil || cst.Mode&unix.S_IFMT != unix.S_IFREG || cst.Uid != uint32(os.Geteuid()) || cst.Mode&0077 != 0 || cst.Size <= 0 || cst.Size > 131072 {
		return "", fmt.Errorf("AUSENTE — unsafe desk-custody.json during scope retirement")
	}
	custRaw, rErr := io.ReadAll(io.LimitReader(cf, 131073))
	if rErr != nil || int64(len(custRaw)) != cst.Size {
		return "", fmt.Errorf("AUSENTE — desk-custody.json read failed during scope retirement")
	}
	if _, vErr := VerifyCustodyHMAC(custRaw); vErr != nil {
		return "", fmt.Errorf("AUSENTE — desk-custody.json authentication failed during scope retirement")
	}
	var cust struct {
		Schema              string `json:"schema"`
		Phase               string `json:"phase"`
		RunID               string `json:"run_id"`
		ToolsInvocationID   string `json:"tools_invocation_id"`
		AttemptID           string `json:"attempt_id"`
		BootID              string `json:"boot_id"`
		Incarnation         string `json:"incarnation"`
		Scope               Scope  `json:"scope"`
		IntentTransactionID string `json:"intent_transaction_id"`
		IntentReceiptSHA256 string `json:"intent_receipt_sha256"`
		LaunchToken         string `json:"launch_token"`
		ControlSecret       string `json:"control_secret"`
	}
	if json.Unmarshal(bytes.TrimSuffix(custRaw, []byte("\n")), &cust) != nil {
		return "", fmt.Errorf("AUSENTE — desk-custody.json decode failed during scope retirement")
	}
	if cust.Schema != "vp.qemu_desk_custody/v2" ||
		(cust.Phase != "birthing" && cust.Phase != "ready") ||
		cust.AttemptID != plan.AttemptID ||
		cust.BootID != plan.BootID ||
		cust.Incarnation != plan.Incarnation ||
		cust.Scope != plan.Scope ||
		!sha256RE.MatchString(cust.ControlSecret) {
		return "", fmt.Errorf("AUSENTE — desk-custody.json bindings disagree with resolved plan")
	}
	// The durable intent bindings are exact and nonempty on both sides: an absent custody-side
	// digest, transaction or launch token never reaches a retirement signal.
	if cust.IntentTransactionID == "" || cust.IntentTransactionID != plan.SpawnGate.IntentTransactionID {
		return "", fmt.Errorf("AUSENTE — desk-custody.json intent_transaction_id absent from or disagreeing with resolved plan")
	}
	if cust.IntentReceiptSHA256 == "" || !strings.EqualFold(cust.IntentReceiptSHA256, plan.SpawnGate.IntentReceiptSHA256) {
		return "", fmt.Errorf("AUSENTE — desk-custody.json intent_receipt_sha256 absent from or disagreeing with resolved plan")
	}
	if cust.LaunchToken == "" || cust.LaunchToken != plan.SpawnGate.LaunchToken {
		return "", fmt.Errorf("AUSENTE — desk-custody.json launch_token absent from or disagreeing with resolved plan")
	}
	dirLeaf := filepath.Base(attemptDir)
	if strings.HasPrefix(dirLeaf, "desk-") && len(dirLeaf) == 37 && cust.RunID != "" && cust.RunID != dirLeaf[5:] {
		return "", fmt.Errorf("AUSENTE — desk-custody.json run_id disagrees with attempt directory")
	}
	// The production attempt header is required before any retirement signal in a production
	// attempt directory (desk-<32 hex>): its absence never accepts an absent scope. Elsewhere it
	// is optional, but present means fully joined.
	attHdrPath := filepath.Join(attemptDir, "attempt.json")
	productionAttemptDir := productionAttemptLeafRE.MatchString(dirLeaf)
	if _, lErr := os.Lstat(attHdrPath); lErr == nil {
		afd, oErr := unix.Open(attHdrPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
		if oErr != nil {
			return "", fmt.Errorf("AUSENTE — attempt.json open failed during scope retirement")
		}
		af := os.NewFile(uintptr(afd), attHdrPath)
		defer af.Close()
		var ast unix.Stat_t
		if unix.Fstat(afd, &ast) != nil || ast.Mode&unix.S_IFMT != unix.S_IFREG || ast.Uid != uint32(os.Geteuid()) || ast.Mode&0077 != 0 || ast.Size <= 0 || ast.Size > 65536 {
			return "", fmt.Errorf("AUSENTE — unsafe attempt.json during scope retirement")
		}
		attRaw, aErr := io.ReadAll(io.LimitReader(af, 65537))
		if aErr != nil || int64(len(attRaw)) != ast.Size {
			return "", fmt.Errorf("AUSENTE — attempt.json read failed during scope retirement")
		}
		trimmedAtt := bytes.TrimSuffix(attRaw, []byte("\n"))
		jcsAtt, jErr := CanonicalJCSBytes(trimmedAtt)
		if jErr != nil || !bytes.Equal(trimmedAtt, jcsAtt) {
			return "", fmt.Errorf("AUSENTE — attempt.json is not canonical RFC 8785 JCS")
		}
		var attHdr struct {
			Run               string `json:"run"`
			ToolsInvocationID string `json:"tools_invocation_id"`
		}
		if json.Unmarshal(trimmedAtt, &attHdr) != nil || attHdr.Run == "" || dirLeaf != "desk-"+attHdr.Run {
			return "", fmt.Errorf("AUSENTE — attempt.json run binding invalid during scope retirement")
		}
		if cust.RunID != "" && cust.RunID != attHdr.Run {
			return "", fmt.Errorf("AUSENTE — desk-custody.json run_id disagrees with attempt.json")
		}
		// Both sides carry the same nonempty Tools InvocationID before any retirement signal.
		if attHdr.ToolsInvocationID == "" || cust.ToolsInvocationID == "" || cust.ToolsInvocationID != attHdr.ToolsInvocationID {
			return "", fmt.Errorf("AUSENTE — desk-custody.json tools_invocation_id absent from or disagreeing with attempt.json")
		}
	} else if os.IsNotExist(lErr) && productionAttemptDir {
		return "", fmt.Errorf("AUSENTE — attempt.json missing during scope retirement")
	} else if !os.IsNotExist(lErr) {
		return "", fmt.Errorf("AUSENTE — attempt.json stat failed during scope retirement")
	}
	return cust.ControlSecret, nil
}

func verifyBoundPopulatedZero(popPath, attemptDir string, plan Plan) error {
	secretHex, custErr := loadVerifiedAttemptCustody(attemptDir, plan)
	if custErr != nil {
		return custErr
	}
	if popPath == "" || !ValidSafePath(popPath) {
		return fmt.Errorf("AUSENTE — populated-zero path missing for absent scope")
	}
	fd, err := unix.Open(popPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — recorded scope absent without scope-populated-zero.json")
	}
	f := os.NewFile(uintptr(fd), popPath)
	defer f.Close()
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Size <= 0 || st.Size > 65536 {
		return fmt.Errorf("AUSENTE — unsafe scope-populated-zero.json")
	}
	raw, err := io.ReadAll(io.LimitReader(f, 65537))
	if err != nil || int64(len(raw)) != st.Size {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json read failed")
	}
	trimmed := bytes.TrimSuffix(raw, []byte("\n"))
	jcsBytes, err := CanonicalJCSBytes(trimmed)
	if err != nil || !bytes.Equal(trimmed, jcsBytes) {
		return fmt.Errorf("AUSENTE — non-canonical scope-populated-zero.json")
	}
	var doc struct {
		Schema      string `json:"schema"`
		AttemptID   string `json:"attempt_id"`
		BootID      string `json:"boot_id"`
		Incarnation string `json:"incarnation"`
		Scope       Scope  `json:"scope"`
		Populated   *int   `json:"populated"`
		CustodyHMAC string `json:"custody_hmac"`
	}
	if json.Unmarshal(trimmed, &doc) != nil || doc.Populated == nil || *doc.Populated != 0 {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json does not attest populated 0")
	}
	if doc.Schema != "vp.qemu_desk_scope_populated_zero/v1" ||
		doc.AttemptID != plan.AttemptID ||
		doc.BootID != plan.BootID ||
		doc.Incarnation != plan.Incarnation ||
		doc.Scope != plan.Scope ||
		doc.Scope.InvocationID == "" {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json disagrees with resolved plan bindings")
	}
	var rawMap map[string]any
	if json.Unmarshal(trimmed, &rawMap) != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json map decode failed")
	}
	delete(rawMap, "custody_hmac")
	bodyRaw, mErr := json.Marshal(rawMap)
	if mErr != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json marshal failed")
	}
	bodyJCS, bErr := CanonicalJCSBytes(bodyRaw)
	if bErr != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json canonicalization failed")
	}
	secBytes, sErr := hex.DecodeString(secretHex)
	wantBytes, decErr := hex.DecodeString(doc.CustodyHMAC)
	if sErr != nil || len(secBytes) != 32 || decErr != nil || len(wantBytes) != 32 {
		return fmt.Errorf("AUSENTE — missing custody_hmac on scope-populated-zero.json")
	}
	mac := hmac.New(sha256.New, secBytes)
	_, _ = mac.Write(bodyJCS)
	if !hmac.Equal(mac.Sum(nil), wantBytes) {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json custody_hmac mismatch")
	}
	return nil
}

// RetireVerifiedScopeHierarchy terminates an owned cgroup2fs scope via openat(scopeFD, "cgroup.kill")
// after verifying boot_id, (Device, Inode), CGROUP2_SUPER_MAGIC, and that the caller is outside the scope.
// An absent scope without bound populated-zero evidence fails closed.
func RetireVerifiedScopeHierarchy(bootIDPath, wantBootID string, scope Scope) error {
	if bootIDPath == "" {
		bootIDPath = "/proc/sys/kernel/random/boot_id"
	}
	bootRaw, err := os.ReadFile(bootIDPath)
	if err != nil || strings.TrimSpace(string(bootRaw)) != wantBootID {
		return fmt.Errorf("AUSENTE — boot_id mismatch for scope retirement")
	}
	scopeFD, err := unix.Open(scope.Path, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — owned scope unavailable for retirement")
	}
	defer unix.Close(scopeFD)
	var st unix.Stat_t
	if err := unix.Fstat(scopeFD, &st); err != nil {
		return fmt.Errorf("AUSENTE — owned scope fstat failed")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != scope.Device || strconv.FormatUint(st.Ino, 10) != scope.Inode {
		return fmt.Errorf("AUSENTE — owned scope identity substituted")
	}
	var fs unix.Statfs_t
	if err := unix.Fstatfs(scopeFD, &fs); err != nil || int64(fs.Type) != int64(unix.CGROUP2_SUPER_MAGIC) {
		return fmt.Errorf("AUSENTE — owned scope is not kernel cgroup2fs")
	}
	if PIDInVerifiedScope(os.Getpid(), scope) {
		return fmt.Errorf("AUSENTE — caller resides inside target scope; refusing self cgroup.kill")
	}
	if freezeFD, fErr := unix.Openat(scopeFD, "cgroup.freeze", unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); fErr == nil {
		_, _ = unix.Write(freezeFD, []byte("1\n"))
		_ = unix.Close(freezeFD)
	}
	killFD, err := unix.Openat(scopeFD, "cgroup.kill", unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — cgroup.kill unavailable in owned scope")
	}
	defer unix.Close(killFD)
	n, wErr := unix.Write(killFD, []byte("1\n"))
	if wErr != nil || n != 2 {
		return fmt.Errorf("AUSENTE — cgroup.kill write failed")
	}
	return nil
}

// RetireVerifiedPlanScope retires plan.Scope via descriptor-relative cgroup operations and
// persists bound scope-populated-zero.json, or verifies existing bound populated-zero evidence on ENOENT.
func RetireVerifiedPlanScope(bootIDPath string, plan Plan) error {
	if bootIDPath == "" {
		bootIDPath = "/proc/sys/kernel/random/boot_id"
	}
	bootRaw, err := os.ReadFile(bootIDPath)
	if err != nil || strings.TrimSpace(string(bootRaw)) != plan.BootID {
		return fmt.Errorf("AUSENTE — boot_id mismatch for scope retirement")
	}
	attemptDir := filepath.Dir(plan.SpawnGate.OutcomePath)
	secretHex, custErr := loadVerifiedAttemptCustody(attemptDir, plan)
	if custErr != nil {
		return custErr
	}
	popPath := filepath.Join(attemptDir, "scope-populated-zero.json")
	scopeFD, err := unix.Open(plan.Scope.Path, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		if errors.Is(err, unix.ENOENT) {
			return verifyBoundPopulatedZero(popPath, attemptDir, plan)
		}
		return fmt.Errorf("AUSENTE — owned scope unavailable for retirement")
	}
	defer unix.Close(scopeFD)
	var st unix.Stat_t
	if err := unix.Fstat(scopeFD, &st); err != nil {
		return fmt.Errorf("AUSENTE — owned scope fstat failed")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != plan.Scope.Device || strconv.FormatUint(st.Ino, 10) != plan.Scope.Inode {
		return fmt.Errorf("AUSENTE — owned scope identity substituted")
	}
	var fs unix.Statfs_t
	if err := unix.Fstatfs(scopeFD, &fs); err != nil || int64(fs.Type) != int64(unix.CGROUP2_SUPER_MAGIC) {
		return fmt.Errorf("AUSENTE — owned scope is not kernel cgroup2fs")
	}
	if PIDInVerifiedScope(os.Getpid(), plan.Scope) {
		return fmt.Errorf("AUSENTE — caller resides inside target scope; refusing self cgroup.kill")
	}
	if freezeFD, fErr := unix.Openat(scopeFD, "cgroup.freeze", unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); fErr == nil {
		_, _ = unix.Write(freezeFD, []byte("1\n"))
		_ = unix.Close(freezeFD)
	}
	killFD, err := unix.Openat(scopeFD, "cgroup.kill", unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return fmt.Errorf("AUSENTE — cgroup.kill unavailable in owned scope")
	}
	n, wErr := unix.Write(killFD, []byte("1\n"))
	_ = unix.Close(killFD)
	if wErr != nil || n != 2 {
		return fmt.Errorf("AUSENTE — cgroup.kill write failed")
	}
	deadline := time.Now().Add(5 * time.Second)
	var eventsZeroRaw []byte
	var frozenVal int
	for time.Now().Before(deadline) {
		evRaw, eErr := readCgroupLeafAt(scopeFD, "cgroup.events")
		prRaw, pErr := readCgroupLeafAt(scopeFD, "cgroup.procs")
		if eErr == nil && pErr == nil {
			pop, frz, ok := parseCgroupEventsPopulated(evRaw)
			if ok && pop == 0 && len(strings.Fields(string(prRaw))) == 0 {
				eventsZeroRaw = evRaw
				frozenVal = frz
				break
			}
		}
		time.Sleep(15 * time.Millisecond)
	}
	if eventsZeroRaw == nil {
		return fmt.Errorf("AUSENTE — owned scope remained populated after cgroup.kill")
	}
	if freezeFD, fErr := unix.Openat(scopeFD, "cgroup.freeze", unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0); fErr == nil {
		_, _ = unix.Write(freezeFD, []byte("0\n"))
		_ = unix.Close(freezeFD)
	}
	var ts unix.Timespec
	_ = unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts)
	evSum := sha256.Sum256(eventsZeroRaw)
	popDoc := map[string]any{
		"attempt_id":       plan.AttemptID,
		"boot_id":          plan.BootID,
		"events_sha256":    hex.EncodeToString(evSum[:]),
		"frozen":           frozenVal,
		"incarnation":      plan.Incarnation,
		"observed_mono_ns": strconv.FormatUint(uint64(ts.Sec)*1e9+uint64(ts.Nsec), 10),
		"populated":        0,
		"schema":           "vp.qemu_desk_scope_populated_zero/v1",
		"scope":            plan.Scope,
	}
	bRaw, err := json.Marshal(popDoc)
	if err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json body marshal failed")
	}
	bJCS, err := CanonicalJCSBytes(bRaw)
	if err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json body canonicalization failed")
	}
	secB, err := hex.DecodeString(secretHex)
	if err != nil || len(secB) != 32 {
		return fmt.Errorf("AUSENTE — invalid control_secret for scope-populated-zero.json")
	}
	mac := hmac.New(sha256.New, secB)
	_, _ = mac.Write(bJCS)
	popDoc["custody_hmac"] = hex.EncodeToString(mac.Sum(nil))
	pRaw, err := json.Marshal(popDoc)
	if err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json marshal failed")
	}
	pJCS, err := CanonicalJCSBytes(pRaw)
	if err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json canonicalization failed")
	}
	var canonicalMap map[string]any
	if err := json.Unmarshal(pJCS, &canonicalMap); err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json map unmarshal failed")
	}
	if err := AtomicWritePrivateJSON(popPath, canonicalMap); err != nil {
		return fmt.Errorf("AUSENTE — scope-populated-zero.json write failed")
	}
	return nil
}
