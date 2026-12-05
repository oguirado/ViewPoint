package resolvedplan

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
)

func samplePin(path, sha string) FilePin {
	return FilePin{Path: path, SHA256: sha, Device: "1", Inode: "42", SizeBytes: 4096}
}

func TestParseAndCheckAccountedScope(t *testing.T) {
	base := t.TempDir()
	scopeDir := filepath.Join(base, "user@1000.service/desks/attempt.scope")
	if err := os.MkdirAll(scopeDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(scopeDir, "cgroup.procs"), []byte(strconv.Itoa(os.Getpid())+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	var st syscall.Stat_t
	if err := syscall.Stat(scopeDir, &st); err != nil {
		t.Fatal(err)
	}
	h := strings.Repeat("d", 64)
	ldrPath := filepath.Join(base, "qemu/lib/ld-linux-aarch64.so.1")
	binPath := filepath.Join(base, "qemu/bin/qemu-system-aarch64")
	entryPath := filepath.Join(base, "bin/srf-vm-entry")
	p := Plan{
		Schema:         Schema,
		ProgramID:      "notepad-vm",
		Arch:           "aarch64",
		SourceImageID:  "sha256:" + h,
		BootID:         "11111111-2222-3333-4444-555555555555",
		AttemptID:      "att-1",
		Incarnation:    "1",
		KVMGID:         "109",
		GuestCPUs:      4,
		GuestMemMiB:    6144,
		ProfileDiskMiB: 1024,
		Scope: Scope{
			Path:         scopeDir,
			Device:       strconv.FormatUint(uint64(st.Dev), 10),
			Inode:        strconv.FormatUint(st.Ino, 10),
			InvocationID: "inv-1",
		},
		GuestDir:     filepath.Join(base, "guest"),
		GuestDigests: GuestDigests{Image: h, RootRaw: h, Manifest: h},
		GuestFiles: GuestFilePins{
			Image:    samplePin(filepath.Join(base, "guest/Image"), h),
			RootRaw:  samplePin(filepath.Join(base, "guest/root.raw"), h),
			Manifest: samplePin(filepath.Join(base, "guest/MANIFEST.sha256"), h),
		},
		QEMU: QEMURuntime{
			LoaderPath:      ldrPath,
			LoaderSHA256:    h,
			LoaderDevice:    "1",
			LoaderInode:     "10",
			LoaderSizeBytes: 4096,
			LibraryPath:     filepath.Join(base, "qemu/lib"),
			BinaryPath:      binPath,
			BinarySHA256:    h,
			BinaryDevice:    "1",
			BinaryInode:     "11",
			BinarySizeBytes: 8192,
			DataDir:         filepath.Join(base, "qemu/share/qemu"),
		},
		EntryBinary: samplePin(entryPath, h),
		WritableDisk: WritableDisk{
			Path:         filepath.Join(base, "private.qcow2"),
			Format:       "qcow2",
			SizeBytes:    1024 * 1024 * 1024,
			Device:       "1",
			Inode:        "42",
			HeaderSHA256: h,
		},
		RuntimeDir:  filepath.Join(base, "vmrt"),
		ViewSocket:  filepath.Join(base, "view/xpra.sock"),
		ReadyLog:    filepath.Join(base, "vmrt/ready.log"),
		HoldersPath: filepath.Join(base, "vmrt/vm-holders.json"),
		ExitPath:    filepath.Join(base, "vmrt/vm-exit.json"),
		SpawnGate: SpawnGate{
			LockPath:            filepath.Join(base, "spawn-gate.lock"),
			OutcomePath:         filepath.Join(base, "spawn-gate-outcome.json"),
			StopFences:          []string{filepath.Join(base, "stop.fence")},
			GrantExpiresMonoNS:  "1000000",
			IntentExpiresMonoNS: "1000000",
			IntentJournalPath:   filepath.Join(base, "launch-intent.json"),
			IntentTransactionID: "tx-intent-1",
			IntentReceiptSHA256: h,
			LaunchToken:         "ltok-1",
			GateHMACKey:         h,
		},
		InputGate: InputGate{
			LockPath:     filepath.Join(base, "input-gate.lock"),
			EvidencePath: filepath.Join(base, "guest-input-gate.json"),
		},
		ExpectedEntryArgv: []string{entryPath, "--native-vm-capsule", "srf-vm-test"},
		ExpectedQEMUArgv:  []string{ldrPath, "--inhibit-cache", "--library-path", filepath.Join(base, "qemu/lib"), "--argv0", "qemu-system-aarch64", binPath},
		AllowedScopePIDs:  []int{os.Getpid()},
	}
	raw, err := json.Marshal(p)
	if err != nil {
		t.Fatal(err)
	}
	planPath := filepath.Join(base, "plan.json")
	if err := os.WriteFile(planPath, raw, 0600); err != nil {
		t.Fatal(err)
	}
	loaded, err := Load(planPath)
	if err != nil {
		t.Fatal(err)
	}
	if err := CheckAccountedScope(loaded.Scope, loaded.AllowedScopePIDs); err != nil {
		t.Fatal(err)
	}
	// Duplicate JSON key must fail closed.
	dup := strings.Replace(string(raw), `"arch":"aarch64"`, `"arch":"aarch64","arch":"aarch64"`, 1)
	if _, err := Parse([]byte(dup)); err == nil {
		t.Fatal("accepted duplicate key")
	}
	// Unaccounted helper PID must fail closed.
	if err := os.WriteFile(filepath.Join(scopeDir, "cgroup.procs"), []byte(strconv.Itoa(os.Getpid())+"\n999999\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := CheckAccountedScope(loaded.Scope, loaded.AllowedScopePIDs); err == nil {
		t.Fatal("accepted unaccounted helper PID")
	}
}

func TestAtomicWritePrivateJSONPropagatesDirSyncFailure(t *testing.T) {
	base := t.TempDir()
	orig := SyncDirectoryFn
	SyncDirectoryFn = func(string) error { return errors.New("injected_dir_fsync_eio") }
	defer func() { SyncDirectoryFn = orig }()
	if err := AtomicWritePrivateJSON(filepath.Join(base, "record.json"), map[string]any{"ok": true}); err == nil {
		t.Fatal("AtomicWritePrivateJSON ignored directory fsync failure")
	}
}

func TestCanonicalJCSBytesAndVerifyCustodyHMAC(t *testing.T) {
	raw := []byte(`{ "z": 1, "a": {"k2": "v2", "k1": "v1"} }`)
	got, err := CanonicalJCSBytes(raw)
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != `{"a":{"k1":"v1","k2":"v2"},"z":1}` {
		t.Fatalf("unexpected JCS bytes: %s", string(got))
	}
	if _, err := CanonicalJCSBytes([]byte(`{"a":1,"a":2}`)); err == nil {
		t.Fatal("accepted duplicate JSON key in CanonicalJCSBytes")
	}
	secret := strings.Repeat("a1", 32)
	doc := map[string]any{
		"attempt_id":     "att-1",
		"boot_id":        "11111111-2222-3333-4444-555555555555",
		"control_secret": secret,
		"phase":          "birthing",
		"schema":         "vp.qemu_desk_custody/v2",
	}
	bodyRaw, _ := json.Marshal(doc)
	bodyJCS, err := CanonicalJCSBytes(bodyRaw)
	if err != nil {
		t.Fatal(err)
	}
	mac, err := SealGateOutcome(secret, map[string]any{
		"attempt_id":     "att-1",
		"boot_id":        "11111111-2222-3333-4444-555555555555",
		"control_secret": secret,
		"phase":          "birthing",
		"schema":         "vp.qemu_desk_custody/v2",
	})
	if err != nil {
		t.Fatal(err)
	}
	_ = bodyJCS
	doc["custody_hmac"] = mac
	fullRaw, _ := json.Marshal(doc)
	fullJCS, _ := CanonicalJCSBytes(fullRaw)
	if _, err := VerifyCustodyHMAC(append(fullJCS, '\n')); err != nil {
		t.Fatalf("VerifyCustodyHMAC rejected valid JCS custody record: %v", err)
	}
	if _, err := VerifyCustodyHMAC(append([]byte(" "), fullJCS...)); err == nil {
		t.Fatal("VerifyCustodyHMAC accepted leading whitespace")
	}
}

func TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT(t *testing.T) {
	base := t.TempDir()
	attDir := filepath.Join(base, "desk-"+strings.Repeat("a", 32))
	if err := os.MkdirAll(attDir, 0700); err != nil {
		t.Fatal(err)
	}
	bootID := "11111111-2222-3333-4444-555555555555"
	bootPath := filepath.Join(base, "boot_id")
	if err := os.WriteFile(bootPath, []byte(bootID+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	scopeMeta := Scope{
		Path:         filepath.Join(base, "absent-attempt.scope"),
		Device:       "42",
		Inode:        "9001",
		InvocationID: strings.Repeat("b", 32),
	}
	plan := Plan{
		BootID:      bootID,
		AttemptID:   strings.Repeat("a", 32),
		Incarnation: "inc-h3",
		Scope:       scopeMeta,
		SpawnGate: SpawnGate{
			OutcomePath:         filepath.Join(attDir, "spawn-gate-outcome.json"),
			IntentTransactionID: strings.Repeat("c", 32),
			IntentReceiptSHA256: strings.Repeat("d", 64),
			LaunchToken:         strings.Repeat("e", 32),
		},
	}
	secret := strings.Repeat("12", 32)
	secBytes, _ := hex.DecodeString(secret)
	popBody := map[string]any{
		"attempt_id":       plan.AttemptID,
		"boot_id":          plan.BootID,
		"events_sha256":    strings.Repeat("f", 64),
		"frozen":           0,
		"incarnation":      plan.Incarnation,
		"observed_mono_ns": "12345",
		"populated":        0,
		"schema":           "vp.qemu_desk_scope_populated_zero/v1",
		"scope":            scopeMeta,
	}
	popRaw, _ := json.Marshal(popBody)
	popJCS, err := CanonicalJCSBytes(popRaw)
	if err != nil {
		t.Fatal(err)
	}
	mac := hmac.New(sha256.New, secBytes)
	_, _ = mac.Write(popJCS)
	popBody["custody_hmac"] = hex.EncodeToString(mac.Sum(nil))
	popFullRaw, _ := json.Marshal(popBody)
	popFullJCS, _ := CanonicalJCSBytes(popFullRaw)
	popPath := filepath.Join(attDir, "scope-populated-zero.json")
	if err := os.WriteFile(popPath, append(popFullJCS, '\n'), 0600); err != nil {
		t.Fatal(err)
	}

	// Absent desk-custody.json MUST fail closed even with a structurally valid scope-populated-zero.json!
	if err := RetireVerifiedPlanScope(bootPath, plan); err == nil {
		t.Fatal("accepted scope-populated-zero.json when desk-custody.json was absent")
	}

	toolsInvocation := strings.Repeat("7", 32)
	attHdrPath := filepath.Join(attDir, "attempt.json")
	writeAttemptHeader := func(missing bool, invocation string) {
		if missing {
			_ = os.Remove(attHdrPath)
			return
		}
		header := map[string]any{"run": plan.AttemptID}
		if invocation != "" {
			header["tools_invocation_id"] = invocation
		}
		raw, _ := json.Marshal(header)
		jcs, _ := CanonicalJCSBytes(raw)
		if wErr := os.WriteFile(attHdrPath, append(jcs, '\n'), 0600); wErr != nil {
			t.Fatal(wErr)
		}
	}
	// drop names one custody binding a negative control removes; every other field stays.
	writeCustody := func(invID string, drop ...string) {
		cust := map[string]any{
			"attempt_id":            plan.AttemptID,
			"boot_id":               plan.BootID,
			"control_secret":        secret,
			"incarnation":           plan.Incarnation,
			"intent_receipt_sha256": plan.SpawnGate.IntentReceiptSHA256,
			"intent_transaction_id": plan.SpawnGate.IntentTransactionID,
			"launch_token":          plan.SpawnGate.LaunchToken,
			"phase":                 "ready",
			"run_id":                plan.AttemptID,
			"schema":                "vp.qemu_desk_custody/v2",
			"scope": Scope{
				Path:         scopeMeta.Path,
				Device:       scopeMeta.Device,
				Inode:        scopeMeta.Inode,
				InvocationID: invID,
			},
			"tools_invocation_id": toolsInvocation,
		}
		for _, name := range drop {
			delete(cust, name)
		}
		cBodyRaw, _ := json.Marshal(cust)
		cBodyJCS, jErr := CanonicalJCSBytes(cBodyRaw)
		if jErr != nil {
			t.Fatal(jErr)
		}
		cMac := hmac.New(sha256.New, secBytes)
		_, _ = cMac.Write(cBodyJCS)
		cust["custody_hmac"] = hex.EncodeToString(cMac.Sum(nil))
		cRaw, _ := json.Marshal(cust)
		cJCS, _ := CanonicalJCSBytes(cRaw)
		if wErr := os.WriteFile(filepath.Join(attDir, "desk-custody.json"), append(cJCS, '\n'), 0600); wErr != nil {
			t.Fatal(wErr)
		}
	}

	// Mismatched invocation_id in desk-custody.json MUST fail closed!
	writeCustody(strings.Repeat("9", 32))
	if err := RetireVerifiedPlanScope(bootPath, plan); err == nil {
		t.Fatal("accepted scope retirement with mismatched invocation_id in desk-custody.json")
	}

	// The production attempt header joins the custody record: one binding removed at a time,
	// each record re-authenticated over its own body, must fail closed before any retirement.
	writeAttemptHeader(false, toolsInvocation)
	for name, step := range map[string]func(){
		"missing_attempt_header":                     func() { writeAttemptHeader(true, "") },
		"attempt_header_without_tools_invocation_id": func() { writeAttemptHeader(false, "") },
		"custody_without_tools_invocation_id":        func() { writeCustody(scopeMeta.InvocationID, "tools_invocation_id") },
		"custody_and_header_disagree_on_tools_invocation_id": func() {
			writeCustody(scopeMeta.InvocationID)
			writeAttemptHeader(false, strings.Repeat("8", 32))
		},
		"custody_without_intent_receipt_sha256": func() { writeCustody(scopeMeta.InvocationID, "intent_receipt_sha256") },
		"custody_without_intent_transaction_id": func() { writeCustody(scopeMeta.InvocationID, "intent_transaction_id") },
		"custody_without_launch_token":          func() { writeCustody(scopeMeta.InvocationID, "launch_token") },
	} {
		step()
		if err := RetireVerifiedPlanScope(bootPath, plan); err == nil {
			t.Fatalf("accepted scope retirement with %s", name)
		}
	}

	// Matching authenticated desk-custody.json + attempt header + HMAC-bound scope-populated-zero.json succeeds!
	writeCustody(scopeMeta.InvocationID)
	writeAttemptHeader(false, toolsInvocation)
	if err := RetireVerifiedPlanScope(bootPath, plan); err != nil {
		t.Fatalf("expected authenticated custody + populated-zero to succeed, got %v", err)
	}
}
