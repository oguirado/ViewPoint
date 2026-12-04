package surface

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
	"opensuperficies.local/srf/src/vmsurface/resolvedplan"
)

const directVMPlanLeaf = "direct-vm-plan.json"

type directVMInstance struct {
	Schema          string             `json:"schema"`
	Capsule         string             `json:"capsule"`
	PlanPath        string             `json:"plan_path"`
	BootID          string             `json:"boot_id"`
	Scope           resolvedplan.Scope `json:"scope"`
	EntryPID        int                `json:"entry_pid"`
	EntryStartTicks string             `json:"entry_start_ticks"`
	QEMUPID         int                `json:"qemu_pid"`
	QEMUStartTicks  string             `json:"qemu_start_ticks"`
}

func (t Tool) directVMPlanPath() string {
	cand := filepath.Join(t.root(), directVMPlanLeaf)
	if fi, err := os.Lstat(cand); err == nil && fi.Mode().IsRegular() {
		return cand
	}
	if envPath := os.Getenv("SRF_VM_RESOLVED_PLAN"); envPath != "" {
		return envPath
	}
	return ""
}

func (t Tool) loadDirectVMPlan() (resolvedplan.Plan, string, error) {
	path := t.directVMPlanPath()
	if path == "" {
		return resolvedplan.Plan{}, "", fail(3, "AUSENTE — direct VM resolved plan unavailable")
	}
	plan, err := resolvedplan.Load(path)
	if err != nil {
		return resolvedplan.Plan{}, "", fail(3, err.Error())
	}
	return plan, path, nil
}

func (t Tool) vmInstancePath(c string) string {
	return filepath.Join(t.root(), c+".vm-instance.json")
}

func (t Tool) profileForKind(id, kind string) (string, error) {
	if kind != "vm" || t.ProfileCheck != nil || t.directVMPlanPath() == "" {
		return t.profile(id)
	}
	if !filepath.IsAbs(t.StoreRoot) {
		return "", fail(3, "absolute store root required")
	}
	p := filepath.Join(t.StoreRoot, "profiles", id)
	if strings.ContainsAny(p, ",\n\r") {
		return "", fail(3, "profile mount path cannot contain mount delimiters")
	}
	resolved, e := filepath.EvalSymlinks(filepath.Dir(p))
	if e != nil || resolved != filepath.Clean(filepath.Dir(p)) {
		return "", fail(4, "unsafe profile parent")
	}
	var st unix.Stat_t
	if unix.Lstat(p, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFDIR || st.Mode&0777 != 0700 || st.Uid != uint32(os.Geteuid()) {
		return "", fail(4, "direct VM profile must be private 0700 and owned by custodian uid")
	}
	return p, nil
}

func (t Tool) translateDirectVMExec(ctx context.Context, c string, dockerArgv []string) (context.Context, context.CancelFunc, []string, error) {
	noop := func() {}
	if !vmCapsuleRE.MatchString(c) {
		return ctx, noop, dockerArgv, nil
	}
	plan, _, err := t.loadDirectVMPlan()
	if err != nil {
		return ctx, noop, nil, err
	}
	if len(dockerArgv) < 5 || dockerArgv[0] != "docker" || dockerArgv[1] != "exec" {
		return ctx, noop, nil, fail(2, "invalid capsule exec builder")
	}
	var envKV []string
	i := 2
	for i < len(dockerArgv) {
		switch dockerArgv[i] {
		case "-i":
			i++
		case "-u":
			if i+1 >= len(dockerArgv) {
				return ctx, noop, nil, fail(2, "invalid capsule exec user")
			}
			i += 2
		case "-e":
			if i+1 >= len(dockerArgv) {
				return ctx, noop, nil, fail(2, "invalid capsule exec env")
			}
			envKV = append(envKV, dockerArgv[i+1])
			i += 2
		default:
			goto foundCapsule
		}
	}
foundCapsule:
	if i >= len(dockerArgv) || dockerArgv[i] != c {
		return ctx, noop, nil, fail(2, "capsule exec target mismatch")
	}
	i++
	cancel := noop
	if i+4 <= len(dockerArgv) && dockerArgv[i] == "timeout" {
		dur, pErr := time.ParseDuration(dockerArgv[i+3])
		if pErr != nil || dur <= 0 {
			return ctx, noop, nil, fail(2, "invalid capsule exec timeout")
		}
		ctx, cancel = context.WithTimeout(ctx, dur)
		i += 4
	}
	if i >= len(dockerArgv) {
		cancel()
		return ctx, noop, nil, fail(2, "missing capsule exec command")
	}
	argv := []string{plan.EntryBinary.Path, "--shim", filepath.Join(plan.RuntimeDir, "vm-agent.sock")}
	for _, kv := range envKV {
		argv = append(argv, "--shim-env", kv)
	}
	argv = append(argv, "--", filepath.Base(dockerArgv[i]))
	argv = append(argv, dockerArgv[i+1:]...)
	return ctx, cancel, argv, nil
}

func readHostBootID() (string, error) {
	raw, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		return "", err
	}
	return strings.TrimSpace(string(raw)), nil
}

func procStateAndStartTicks(pid int) (string, string, bool) {
	return resolvedplan.ProcStateAndStartTicks("/proc", pid)
}

func procStartTicks(pid int) (string, bool) {
	_, ticks, ok := procStateAndStartTicks(pid)
	return ticks, ok
}

func openVerifiedFilePin(pin resolvedplan.FilePin) (*os.File, error) {
	fd, err := unix.Open(pin.Path, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return nil, fmt.Errorf("artifact unavailable")
	}
	f := os.NewFile(uintptr(fd), pin.Path)
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG {
		_ = f.Close()
		return nil, fmt.Errorf("artifact not regular")
	}
	if strconv.FormatUint(uint64(st.Dev), 10) != pin.Device || strconv.FormatUint(st.Ino, 10) != pin.Inode || st.Size != pin.SizeBytes {
		_ = f.Close()
		return nil, fmt.Errorf("artifact identity substituted")
	}
	h := sha256.New()
	n, cErr := io.Copy(h, f)
	if cErr != nil || n != st.Size {
		_ = f.Close()
		return nil, fmt.Errorf("artifact read failed")
	}
	var after unix.Stat_t
	if unix.Fstat(fd, &after) != nil || after.Dev != st.Dev || after.Ino != st.Ino || after.Size != st.Size || after.Mtim != st.Mtim {
		_ = f.Close()
		return nil, fmt.Errorf("artifact mutated during verification")
	}
	if _, sErr := f.Seek(0, io.SeekStart); sErr != nil {
		_ = f.Close()
		return nil, fmt.Errorf("artifact seek failed")
	}
	if !strings.EqualFold(hex.EncodeToString(h.Sum(nil)), pin.SHA256) {
		_ = f.Close()
		return nil, fmt.Errorf("artifact sha256 mismatch")
	}
	return f, nil
}

func verifyPathMatchesPin(pin resolvedplan.FilePin) error {
	var lst unix.Stat_t
	if unix.Lstat(pin.Path, &lst) != nil || lst.Mode&unix.S_IFMT != unix.S_IFREG {
		return fmt.Errorf("artifact path missing or non-regular")
	}
	if strconv.FormatUint(uint64(lst.Dev), 10) != pin.Device || strconv.FormatUint(lst.Ino, 10) != pin.Inode || lst.Size != pin.SizeBytes {
		return fmt.Errorf("artifact path replaced after verification")
	}
	return nil
}

func extractPlanFlag(argv []string) string {
	for i := 0; i+1 < len(argv); i++ {
		if argv[i] == "--resolved-plan" {
			return argv[i+1]
		}
	}
	return ""
}

func startDirectVMCapsule(ctx context.Context, root string, p Launch) error {
	if !vmCapsuleRE.MatchString(p.Container) || len(p.Argv) < 5 || p.Argv[0] == "docker" {
		return fail(2, "invalid direct VM launch plan")
	}
	planPath := extractPlanFlag(p.Argv)
	plan, err := resolvedplan.Load(planPath)
	if err != nil {
		return fail(3, err.Error())
	}
	if p.Argv[0] != plan.EntryBinary.Path {
		return fail(2, "direct VM entry binary mismatch")
	}
	if len(plan.ExpectedEntryArgv) > 0 && !reflect.DeepEqual(p.Argv, plan.ExpectedEntryArgv) {
		return fail(2, "direct VM entry argv disagrees with sealed plan")
	}
	entryFile, err := openVerifiedFilePin(plan.EntryBinary)
	if err != nil {
		return fail(3, "direct VM entry binary verification failed")
	}
	defer func() {
		if entryFile != nil {
			_ = entryFile.Close()
		}
	}()
	bootID, err := readHostBootID()
	if err != nil || bootID != plan.BootID {
		return fail(3, "direct VM boot_id mismatch")
	}
	if !resolvedplan.PIDInVerifiedScope(os.Getpid(), plan.Scope) {
		return fail(3, "direct VM launcher outside owned scope")
	}
	if err := resolvedplan.CheckAccountedScope(plan.Scope, plan.AllowedScopePIDs, os.Getpid(), os.Getppid()); err != nil {
		return fail(3, err.Error())
	}
	if err := os.MkdirAll(plan.RuntimeDir, 0700); err != nil {
		return fail(4, "direct VM runtime dir unavailable")
	}
	// Never unlink prior birth records: preserve HoldersPath and OutcomePath across retries/crashes.
	for _, birthRec := range []string{plan.HoldersPath, plan.SpawnGate.OutcomePath} {
		if _, lErr := os.Lstat(birthRec); lErr == nil || !errors.Is(lErr, os.ErrNotExist) {
			return fail(6, "existing VM birth record present; refusing duplicate spawn")
		}
	}
	if fi, lErr := os.Lstat(plan.ReadyLog); lErr == nil && !fi.Mode().IsRegular() {
		return fail(4, "unsafe VM ready log path")
	}
	if err := verifyPathMatchesPin(plan.EntryBinary); err != nil {
		return fail(3, "direct VM entry binary replaced before launch")
	}
	readyFD, err := unix.Open(plan.ReadyLog, unix.O_CREAT|unix.O_TRUNC|unix.O_WRONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0600)
	if err != nil {
		return fail(4, "direct VM ready log unavailable")
	}
	readyFile := os.NewFile(uintptr(readyFD), plan.ReadyLog)
	nullFile, err := os.OpenFile("/dev/null", os.O_RDONLY, 0)
	if err != nil {
		readyFile.Close()
		return fail(4, "/dev/null unavailable")
	}

	// Execute retained verified entry descriptor (/proc/self/fd/3) while preserving sealed argv[0].
	cmd := exec.Command("/proc/self/fd/3", p.Argv[1:]...)
	cmd.Path = "/proc/self/fd/3"
	cmd.Args = append([]string(nil), p.Argv...)
	cmd.ExtraFiles = []*os.File{entryFile}
	cmd.Stdin = nullFile
	cmd.Stdout = readyFile
	cmd.Stderr = readyFile
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "HOME=" + plan.RuntimeDir}
	startErr := cmd.Start()
	_ = nullFile.Close()
	_ = readyFile.Close()
	_ = entryFile.Close()
	entryFile = nil
	if startErr != nil {
		return fail(6, "direct VM entry launch failed")
	}

	entryTicks, hasEntryTicks := procStartTicks(cmd.Process.Pid)
	entryPidfd := -1
	if hasEntryTicks {
		if pfd, pErr := resolvedplan.OpenVerifiedPidfd("/proc", cmd.Process.Pid, entryTicks); pErr == nil {
			entryPidfd = pfd
		}
	}
	defer func() {
		if entryPidfd >= 0 {
			_ = unix.Close(entryPidfd)
		}
	}()

	waitCh := make(chan error, 1)
	go func() {
		waitCh <- cmd.Wait()
	}()

	stateRoot := root
	if stateRoot == "" {
		stateRoot = filepath.Dir(planPath)
	}

	for {
		if raw, rErr := readPrivate(plan.HoldersPath, 64*1024); rErr == nil {
			var holders struct {
				Phase           string `json:"phase"`
				BootID          string `json:"boot_id"`
				EntryPID        int    `json:"entry_pid"`
				EntryStartTicks string `json:"entry_start_ticks"`
				QEMUPID         int    `json:"qemu_pid"`
				QEMUStartTicks  string `json:"qemu_start_ticks"`
			}
			if json.Unmarshal(raw, &holders) != nil || holders.BootID != plan.BootID || holders.EntryPID != cmd.Process.Pid {
				killVerifiedScopedProcess(holders.EntryPID, holders.EntryStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
				killVerifiedScopedProcess(holders.QEMUPID, holders.QEMUStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
				return fail(6, "invalid direct VM holders record")
			}
			if (holders.Phase == "spawning" || holders.Phase == "aborted_unspawned") && holders.QEMUPID == 0 {
				// Pre-start durable intent or pre-birth gate closure recorded; wait for post-start birth or entry exit.
			} else if holders.QEMUPID <= 1 || holders.QEMUStartTicks == "" {
				killVerifiedScopedProcess(holders.EntryPID, holders.EntryStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
				killVerifiedScopedProcess(holders.QEMUPID, holders.QEMUStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
				return fail(6, "invalid direct VM holders record")
			} else {
				if err := resolvedplan.CheckAccountedScope(plan.Scope, plan.AllowedScopePIDs, os.Getpid(), os.Getppid(), holders.EntryPID, holders.QEMUPID); err != nil {
					killVerifiedScopedProcess(holders.EntryPID, holders.EntryStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
					killVerifiedScopedProcess(holders.QEMUPID, holders.QEMUStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
					return fail(6, "unaccounted helper detected in direct VM scope")
				}
				inst := directVMInstance{
					Schema:          "vp.srf_vm_instance/v1",
					Capsule:         p.Container,
					PlanPath:        planPath,
					BootID:          plan.BootID,
					Scope:           plan.Scope,
					EntryPID:        holders.EntryPID,
					EntryStartTicks: holders.EntryStartTicks,
					QEMUPID:         holders.QEMUPID,
					QEMUStartTicks:  holders.QEMUStartTicks,
				}
				if err := atomicJSON(filepath.Join(stateRoot, p.Container+".vm-instance.json"), inst); err != nil {
					killVerifiedScopedProcess(holders.EntryPID, holders.EntryStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
					killVerifiedScopedProcess(holders.QEMUPID, holders.QEMUStartTicks, plan.BootID, plan.Scope, unix.SIGKILL)
					return err
				}
				return nil
			}
		}
		select {
		case <-waitCh:
			return fail(6, "direct VM entry exited before birth")
		case <-ctx.Done():
			if entryPidfd >= 0 && hasEntryTicks {
				_, _ = resolvedplan.AC10SignalScopedHolder("/proc", "", cmd.Process.Pid, entryPidfd, entryTicks, plan.BootID, &plan.Scope, unix.SIGKILL)
			}
			return fail(6, "direct VM birth cancelled")
		case <-time.After(20 * time.Millisecond):
		}
	}
}

func killVerifiedScopedProcess(pid int, wantTicks, wantBootID string, scope resolvedplan.Scope, sig syscall.Signal) {
	if pid <= 1 || wantTicks == "" || wantBootID == "" {
		return
	}
	pidfd, err := resolvedplan.OpenVerifiedPidfd("/proc", pid, wantTicks)
	if err != nil {
		return
	}
	defer unix.Close(pidfd)
	_, _ = resolvedplan.AC10SignalScopedHolder("/proc", "", pid, pidfd, wantTicks, wantBootID, &scope, sig)
}

func incarnatePIDAlive(pid int, wantTicks string) bool {
	state, ticks, ok := procStateAndStartTicks(pid)
	if !ok || wantTicks == "" || ticks != wantTicks {
		return false
	}
	return state != "Z" && state != "X" && state != "x"
}

func removeDirectVMCapsule(ctx context.Context, root string, c string) error {
	if !vmCapsuleRE.MatchString(c) {
		return fail(2, "invalid VM capsule")
	}
	instPath := filepath.Join(root, c+".vm-instance.json")
	raw, err := readPrivate(instPath, 64*1024)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return fail(6, "direct VM instance state unreadable")
	}
	var inst directVMInstance
	if json.Unmarshal(raw, &inst) != nil || inst.Capsule != c || inst.EntryPID <= 1 || inst.QEMUPID <= 1 {
		return fail(6, "direct VM instance state corrupt")
	}
	bootID, bErr := readHostBootID()
	if bErr != nil {
		return fail(6, "host boot_id unreadable")
	}
	if bootID != inst.BootID {
		_ = os.Remove(instPath)
		return nil
	}
	killVerifiedScopedProcess(inst.EntryPID, inst.EntryStartTicks, inst.BootID, inst.Scope, unix.SIGTERM)
	waitUntil := time.Now().Add(12 * time.Second)
	for time.Now().Before(waitUntil) {
		if !incarnatePIDAlive(inst.EntryPID, inst.EntryStartTicks) && !incarnatePIDAlive(inst.QEMUPID, inst.QEMUStartTicks) {
			break
		}
		select {
		case <-ctx.Done():
			return fail(6, "direct VM stop wait cancelled")
		case <-time.After(25 * time.Millisecond):
		}
	}
	if incarnatePIDAlive(inst.EntryPID, inst.EntryStartTicks) || incarnatePIDAlive(inst.QEMUPID, inst.QEMUStartTicks) {
		killVerifiedScopedProcess(inst.EntryPID, inst.EntryStartTicks, inst.BootID, inst.Scope, unix.SIGKILL)
		killVerifiedScopedProcess(inst.QEMUPID, inst.QEMUStartTicks, inst.BootID, inst.Scope, unix.SIGKILL)
		if !resolvedplan.PIDInVerifiedScope(os.Getpid(), inst.Scope) {
			_ = resolvedplan.RetireVerifiedScopeHierarchy("", inst.BootID, inst.Scope)
		}
		killUntil := time.Now().Add(5 * time.Second)
		for time.Now().Before(killUntil) {
			if !incarnatePIDAlive(inst.EntryPID, inst.EntryStartTicks) && !incarnatePIDAlive(inst.QEMUPID, inst.QEMUStartTicks) {
				break
			}
			time.Sleep(25 * time.Millisecond)
		}
	}
	if incarnatePIDAlive(inst.EntryPID, inst.EntryStartTicks) || incarnatePIDAlive(inst.QEMUPID, inst.QEMUStartTicks) {
		return fail(6, "direct VM processes survived retirement")
	}
	if err := os.Remove(instPath); err != nil && !errors.Is(err, os.ErrNotExist) {
		return fail(6, "direct VM instance cleanup failed")
	}
	return nil
}

func (t Tool) verifyDirectVMRemoved(c string) error {
	instPath := t.vmInstancePath(c)
	if _, err := os.Lstat(instPath); err == nil {
		return fail(6, "direct VM instance still present; lease retained")
	} else if !errors.Is(err, os.ErrNotExist) {
		return fail(6, "direct VM removal unverified; lease retained")
	}
	return nil
}
