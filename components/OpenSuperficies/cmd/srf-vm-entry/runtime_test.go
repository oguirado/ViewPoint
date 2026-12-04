package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"opensuperficies.local/srf/src/vmsurface/launch"
	"opensuperficies.local/srf/src/vmsurface/proto"
	"opensuperficies.local/srf/src/vmsurface/resolvedplan"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"
)

func TestProfileAtomicAndJournal(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "disk.ext4")
	var calls []string
	run := func(_ context.Context, name string, args ...string) error {
		calls = append(calls, name+" "+strings.Join(args, " "))
		if name == "mke2fs" {
			if _, e := os.Lstat(path); !os.IsNotExist(e) {
				t.Fatal("published before format")
			}
			st, e := os.Stat(args[len(args)-1])
			if e != nil || st.Size() != 64*1024*1024 {
				t.Fatal(st, e)
			}
			writeProfileHeader(t, args[len(args)-1], bareProfileHeader())
		}
		return nil
	}
	if e := prepareProfile(context.Background(), path, 64, run); e != nil {
		t.Fatal(e)
	}
	if len(calls) != 2 || !strings.Contains(calls[0], "-O has_journal") || !strings.Contains(calls[0], "-L srf-profile") || !strings.HasPrefix(calls[1], "e2fsck -p ") {
		t.Fatal(calls)
	}
	calls = nil
	if e := prepareProfile(context.Background(), path, 64, run); e != nil {
		t.Fatal(e)
	}
	if len(calls) != 1 || !strings.HasPrefix(calls[0], "e2fsck") {
		t.Fatal("reformatted existing", calls)
	}
}
func TestProfileFailureNeverPublishes(t *testing.T) {
	path := filepath.Join(t.TempDir(), "disk.ext4")
	if e := prepareProfile(context.Background(), path, 64, func(context.Context, string, ...string) error { return fmt.Errorf("fake format failed") }); e == nil {
		t.Fatal("format error accepted")
	}
	if _, e := os.Stat(path); !os.IsNotExist(e) {
		t.Fatal("published failed disk")
	}
	if e := os.Symlink("missing", path); e != nil {
		t.Fatal(e)
	}
	if e := prepareProfile(context.Background(), path, 64, func(context.Context, string, ...string) error { t.Fatal("followed symlink"); return nil }); e == nil {
		t.Fatal("accepted symlink")
	}
}
func TestGuestManifest(t *testing.T) {
	dir := t.TempDir()
	data := []byte("offline fake guest")
	sha := fmt.Sprintf("%x", sha256.Sum256(data))
	manifest := sha + "  Image\n" + sha + "  root.raw\n"
	for _, name := range []string{"Image", "root.raw"} {
		if e := os.WriteFile(filepath.Join(dir, name), data, 0600); e != nil {
			t.Fatal(e)
		}
	}
	p := filepath.Join(dir, "MANIFEST.sha256")
	_ = os.WriteFile(p, []byte(manifest), 0600)
	if e := verifyGuest(dir); e != nil {
		t.Fatal(e)
	}
	_ = os.WriteFile(filepath.Join(dir, "root.raw"), []byte("changed"), 0600)
	if e := verifyGuest(dir); e == nil {
		t.Fatal("changed guest accepted")
	}
	_ = os.WriteFile(p, []byte(manifest+sha+"  ../outside\n"), 0600)
	if e := verifyGuest(dir); e == nil {
		t.Fatal("outside manifest accepted")
	}
}

func TestGuestManifestExactBoundedEntries(t *testing.T) {
	dir := t.TempDir()
	data := []byte("offline manifest fixture")
	sha := fmt.Sprintf("%x", sha256.Sum256(data))
	image, root := sha+"  Image\n", sha+"  root.raw\n"
	for _, name := range []string{"Image", "root.raw"} {
		if err := os.WriteFile(filepath.Join(dir, name), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	valid := image + root
	tests := []struct {
		name, text string
		accept     bool
	}{
		{"valid", valid, true},
		{"at limit", strings.TrimSuffix(valid, "\n") + strings.Repeat(" ", 4096-len(valid)+1), true},
		{"one byte over", strings.TrimSuffix(valid, "\n") + strings.Repeat(" ", 4097-len(valid)+1), false},
		{"hidden trailing entry", strings.TrimSuffix(valid, "\n") + strings.Repeat(" ", 4097-len(valid)+1) + "\n" + sha + "  extra\n", false},
		{"image only", image, false}, {"root only", root, false},
		{"duplicate image", image + image, false}, {"duplicate root", root + root, false},
		{"extra entry", valid + sha + "  extra\n", false},
		{"duplicate third", valid + image, false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if err := os.WriteFile(filepath.Join(dir, "MANIFEST.sha256"), []byte(tt.text), 0600); err != nil {
				t.Fatal(err)
			}
			err := verifyGuest(dir)
			if (err == nil) != tt.accept {
				t.Fatalf("accepted=%v want %v: %v", err == nil, tt.accept, err)
			}
		})
	}
}

// Header fixtures exercise the host check without mounting or formatting a disk.
func bareProfileHeader() []byte {
	b := make([]byte, 8192)
	b[1080], b[1081] = 0x53, 0xef
	copy(b[1024+0x78:1024+0x88], "srf-profile")
	return b
}
func writeProfileHeader(t *testing.T, path string, b []byte) {
	t.Helper()
	f, err := os.OpenFile(path, os.O_WRONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if _, err = f.WriteAt(b, 0); err != nil {
		t.Fatal(err)
	}
}
func TestProfileRejectsPartitionTablesAndInvalidExt4(t *testing.T) {
	tests := []struct {
		name   string
		alter  func([]byte)
		accept bool
	}{
		{"labelled bare ext4", func([]byte) {}, true},
		{"GPT 512 with root PARTUUID", func(b []byte) {
			copy(b[512:], "EFI PART")
			copy(b[1040:], []byte{0x00, 0xee, 0xff, 0xc0, 0x1e, 0x5a, 0x0e, 0x4d, 0x9e, 0x00, 0x0e, 0x5f, 0x0a, 0x70, 0xc0, 0x01})
		}, false},
		{"GPT 4096", func(b []byte) { copy(b[4096:], "EFI PART") }, false},
		{"wrong label", func(b []byte) { b[1144] = 'x' }, false},
		{"label suffix", func(b []byte) { b[1155] = 'x' }, false},
		{"wrong magic", func(b []byte) { b[1080] = 0 }, false},
		{"MBR signature without partition", func(b []byte) { b[510], b[511] = 0x55, 0xaa }, true},
	}
	for entry := 0; entry < 4; entry++ {
		entry := entry
		tests = append(tests, struct {
			name   string
			alter  func([]byte)
			accept bool
		}{
			fmt.Sprintf("MBR partition %d", entry), func(b []byte) { b[510], b[511] = 0x55, 0xaa; b[446+16*entry+4] = 0x83 }, false,
		})
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "disk.ext4")
			f, err := os.Create(path)
			if err != nil {
				t.Fatal(err)
			}
			if err = f.Truncate(64 * 1024 * 1024); err != nil {
				t.Fatal(err)
			}
			f.Close()
			b := bareProfileHeader()
			tt.alter(b)
			writeProfileHeader(t, path, b)
			calls := 0
			err = prepareProfile(context.Background(), path, 64, func(_ context.Context, name string, _ ...string) error {
				calls++
				if name != "e2fsck" {
					t.Fatalf("unexpected command: %s", name)
				}
				return nil
			})
			if tt.accept {
				if err != nil || calls != 1 {
					t.Fatalf("valid profile: %v, calls=%d", err, calls)
				}
				return
			}
			var refusal *proto.Error
			if !errors.As(err, &refusal) || refusal.Code != 6 || !strings.HasPrefix(err.Error(), "AUSENTE —") {
				t.Fatalf("want refusal rc 6, got %v", err)
			}
			if calls != 0 {
				t.Fatalf("unsafe profile reached fsck: %d", calls)
			}
		})
	}
}

func TestProfileFormatInvalidHeaderNeverPublishes(t *testing.T) {
	path := filepath.Join(t.TempDir(), "disk.ext4")
	err := prepareProfile(context.Background(), path, 64, func(_ context.Context, name string, _ ...string) error {
		if name != "mke2fs" {
			t.Fatalf("invalid format reached %s", name)
		}
		return nil
	})
	var refusal *proto.Error
	if !errors.As(err, &refusal) || refusal.Code != 6 {
		t.Fatalf("want rc 6, got %v", err)
	}
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Fatalf("invalid format published: %v", err)
	}
}

func TestProfileRecheckedAfterFsck(t *testing.T) {
	path := filepath.Join(t.TempDir(), "disk.ext4")
	err := prepareProfile(context.Background(), path, 64, func(_ context.Context, name string, args ...string) error {
		if name == "mke2fs" {
			writeProfileHeader(t, args[len(args)-1], bareProfileHeader())
		}
		if name == "e2fsck" {
			b := bareProfileHeader()
			copy(b[4096:], "EFI PART")
			writeProfileHeader(t, path, b)
		}
		return nil
	})
	var refusal *proto.Error
	if !errors.As(err, &refusal) || refusal.Code != 6 {
		t.Fatalf("post-fsck partition table accepted: %v", err)
	}
}

func makeQCOW2Fixture(t *testing.T, path string, virtualBytes uint64, backingOffset uint64) resolvedplan.WritableDisk {
	t.Helper()
	buf := make([]byte, 65536)
	copy(buf[0:4], "QFI\xfb")
	binary.BigEndian.PutUint32(buf[4:8], 3)
	binary.BigEndian.PutUint64(buf[8:16], backingOffset)
	binary.BigEndian.PutUint64(buf[24:32], virtualBytes)
	if err := os.WriteFile(path, buf, 0600); err != nil {
		t.Fatal(err)
	}
	var st syscall.Stat_t
	if err := syscall.Stat(path, &st); err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(buf)
	return resolvedplan.WritableDisk{
		Path:         path,
		Format:       "qcow2",
		SizeBytes:    int64(virtualBytes),
		Device:       strconv.FormatUint(uint64(st.Dev), 10),
		Inode:        strconv.FormatUint(st.Ino, 10),
		HeaderSHA256: hex.EncodeToString(sum[:]),
	}
}

func writePinnedArtifact(t *testing.T, path string, content []byte, mode os.FileMode) resolvedplan.FilePin {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, content, mode); err != nil {
		t.Fatal(err)
	}
	var st syscall.Stat_t
	if err := syscall.Stat(path, &st); err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(content)
	return resolvedplan.FilePin{
		Path:      path,
		SHA256:    hex.EncodeToString(sum[:]),
		Device:    strconv.FormatUint(uint64(st.Dev), 10),
		Inode:     strconv.FormatUint(st.Ino, 10),
		SizeBytes: st.Size,
	}
}

func writeIntentJournalFixture(t *testing.T, path, attemptID, bootID, txID, token, expMonoNS string) string {
	t.Helper()
	receiptMap := map[string]any{
		"attempt_id":      attemptID,
		"boot_id":         bootID,
		"expires_mono_ns": expMonoNS,
		"launch_token":    token,
		"schema":          "vp.desk_launch_intent_receipt/v1",
		"signer": map[string]string{
			"iss": "tools-test",
			"kid": "k1",
			"sig": "ed25519sig",
		},
		"transaction_id": txID,
	}
	recBuf := &bytes.Buffer{}
	enc := json.NewEncoder(recBuf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(receiptMap); err != nil {
		t.Fatal(err)
	}
	recBytes := bytes.TrimSuffix(recBuf.Bytes(), []byte("\n"))
	sum := sha256.Sum256(recBytes)
	journalBytes := []byte(`{"claim":{"attempt_id":"` + attemptID + `","boot_id":"` + bootID + `"},"intent_receipt":` + string(recBytes) + "}\n")
	if err := os.WriteFile(path, journalBytes, 0600); err != nil {
		t.Fatal(err)
	}
	return hex.EncodeToString(sum[:])
}

// entryToolsInvocation is the Tools InvocationID carried by the production attempt header.
const entryToolsInvocation = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"

func writeCustodyFixture(t *testing.T, attemptDir string, p *resolvedplan.Plan) {
	t.Helper()
	writeCustodyFixtureWith(t, attemptDir, p, nil, nil)
}

// writeCustodyFixtureWith writes the production attempt header and an authenticated
// vp.qemu_desk_custody/v2 record. Each mutate hook removes or alters one binding only,
// so every negative control changes a single variable against an otherwise valid record.
func writeCustodyFixtureWith(t *testing.T, attemptDir string, p *resolvedplan.Plan, mutateBody func(map[string]any), mutateHeader func(map[string]any)) {
	t.Helper()
	secretHex := strings.Repeat("cd", 32)
	body := map[string]any{
		"attempt_id":            p.AttemptID,
		"boot_id":               p.BootID,
		"claim":                 map[string]any{"attempt_id": p.AttemptID, "boot_id": p.BootID},
		"control_secret":        secretHex,
		"gate_hmac_key":         p.SpawnGate.GateHMACKey,
		"incarnation":           p.Incarnation,
		"intent_receipt_sha256": p.SpawnGate.IntentReceiptSHA256,
		"intent_transaction_id": p.SpawnGate.IntentTransactionID,
		"launch_token":          p.SpawnGate.LaunchToken,
		"phase":                 "birthing",
		"schema":                "vp.qemu_desk_custody/v2",
		"scope":                 p.Scope,
		"tools_invocation_id":   entryToolsInvocation,
	}
	dirLeaf := filepath.Base(attemptDir)
	if strings.HasPrefix(dirLeaf, "desk-") && len(dirLeaf) == 37 {
		body["run_id"] = dirLeaf[5:]
	}
	if mutateBody != nil {
		mutateBody(body)
	}
	rawBody, err := json.Marshal(body)
	if err != nil {
		t.Fatal(err)
	}
	jcsBody, err := resolvedplan.CanonicalJCSBytes(rawBody)
	if err != nil {
		t.Fatal(err)
	}
	secBytes, _ := hex.DecodeString(secretHex)
	mac := hmac.New(sha256.New, secBytes)
	_, _ = mac.Write(jcsBody)
	body["custody_hmac"] = hex.EncodeToString(mac.Sum(nil))
	rawFull, err := json.Marshal(body)
	if err != nil {
		t.Fatal(err)
	}
	jcsFull, err := resolvedplan.CanonicalJCSBytes(rawFull)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(attemptDir, "desk-custody.json"), append(jcsFull, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	if _, lErr := os.Lstat(filepath.Join(attemptDir, "attempt.json")); lErr == nil && mutateHeader == nil {
		// A control that writes its own header keeps it.
		return
	}
	WriteAttemptHeaderFixture(t, attemptDir, mutateHeader)
}

// WriteAttemptHeaderFixture writes the canonical production attempt header for one run.
func WriteAttemptHeaderFixture(t *testing.T, attemptDir string, mutate func(map[string]any)) {
	t.Helper()
	leaf := filepath.Base(attemptDir)
	if !strings.HasPrefix(leaf, "desk-") || len(leaf) != 37 {
		// Only a production attempt directory carries the production attempt header.
		return
	}
	header := map[string]any{"run": leaf[5:], "tools_invocation_id": entryToolsInvocation}
	if mutate != nil {
		mutate(header)
	}
	rawHeader, err := json.Marshal(header)
	if err != nil {
		t.Fatal(err)
	}
	jcsHeader, err := resolvedplan.CanonicalJCSBytes(rawHeader)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(attemptDir, "attempt.json"), append(jcsHeader, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
}

func buildTestPlan(t *testing.T, base string, disk resolvedplan.WritableDisk) (string, resolvedplan.Plan, []string) {
	t.Helper()
	scopeDir := filepath.Join(base, "attempt.scope")
	if err := os.MkdirAll(scopeDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(scopeDir, "cgroup.procs"), []byte(strconv.Itoa(os.Getpid())+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(base, "vmrt"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(base, "qemu/share/qemu"), 0700); err != nil {
		t.Fatal(err)
	}
	var st syscall.Stat_t
	if err := syscall.Stat(scopeDir, &st); err != nil {
		t.Fatal(err)
	}
	bootRaw, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		t.Fatal(err)
	}
	bootStr := strings.TrimSpace(string(bootRaw))
	h := strings.Repeat("b", 64)

	imgPin := writePinnedArtifact(t, filepath.Join(base, "guest/Image"), []byte("guest-kernel"), 0600)
	rootPin := writePinnedArtifact(t, filepath.Join(base, "guest/root.raw"), []byte("guest-rootfs"), 0600)
	manContent := []byte(imgPin.SHA256 + "  Image\n" + rootPin.SHA256 + "  root.raw\n")
	manPin := writePinnedArtifact(t, filepath.Join(base, "guest/MANIFEST.sha256"), manContent, 0600)

	markerFile := filepath.Join(base, "qemu-ran.marker")
	ldrScript := []byte("#!/bin/sh\necho ran > " + markerFile + "\nsleep 2\n")
	ldrPin := writePinnedArtifact(t, filepath.Join(base, "qemu/lib/ld-linux-aarch64.so.1"), ldrScript, 0700)
	binPin := writePinnedArtifact(t, filepath.Join(base, "qemu/bin/qemu-system-aarch64"), []byte("fake-qemu-elf"), 0700)
	entryPin := writePinnedArtifact(t, filepath.Join(base, "bin/srf-vm-entry"), []byte("fake-entry-elf"), 0700)

	origSelfExe := selfExePath
	selfExePath = entryPin.Path
	t.Cleanup(func() { selfExePath = origSelfExe })

	intentPath := filepath.Join(base, "launch-intent.json")
	expMono := "999999999999999999"
	intentSHA := writeIntentJournalFixture(t, intentPath, "att-entry-1", bootStr, "tx-entry-1", "ltok-entry-1", expMono)

	fdArgs, err := launch.BoundFDArgs(launch.Config{
		CPUs:          4,
		MemoryMiB:     6144,
		RuntimeDir:    filepath.Join(base, "vmrt"),
		Profile:       disk.Path,
		GuestDir:      filepath.Join(base, "guest"),
		ProfileFormat: disk.Format,
		DataDir:       filepath.Join(base, "qemu/share/qemu"),
	})
	if err != nil {
		t.Fatal(err)
	}
	expectedQEMU := append([]string{
		ldrPin.Path,
		"--inhibit-cache",
		"--library-path", filepath.Join(base, "qemu/lib"),
		"--argv0", "qemu-system-aarch64",
		binPin.Path,
	}, fdArgs...)

	plan := resolvedplan.Plan{
		Schema:         resolvedplan.Schema,
		ProgramID:      "notepad-vm",
		CapsuleName:    "srf-vm-test",
		Arch:           "aarch64",
		SourceImageID:  "sha256:" + h,
		BootID:         bootStr,
		AttemptID:      "att-entry-1",
		Incarnation:    "1",
		KVMGID:         "109",
		GuestCPUs:      4,
		GuestMemMiB:    6144,
		ProfileDiskMiB: int(disk.SizeBytes / (1024 * 1024)),
		Scope: resolvedplan.Scope{
			Path:         scopeDir,
			Device:       strconv.FormatUint(uint64(st.Dev), 10),
			Inode:        strconv.FormatUint(st.Ino, 10),
			InvocationID: "inv-entry-1",
		},
		GuestDir:     filepath.Join(base, "guest"),
		GuestDigests: resolvedplan.GuestDigests{Image: imgPin.SHA256, RootRaw: rootPin.SHA256, Manifest: manPin.SHA256},
		GuestFiles: resolvedplan.GuestFilePins{
			Image:    imgPin,
			RootRaw:  rootPin,
			Manifest: manPin,
		},
		QEMU: resolvedplan.QEMURuntime{
			LoaderPath:      ldrPin.Path,
			LoaderSHA256:    ldrPin.SHA256,
			LoaderDevice:    ldrPin.Device,
			LoaderInode:     ldrPin.Inode,
			LoaderSizeBytes: ldrPin.SizeBytes,
			LibraryPath:     filepath.Join(base, "qemu/lib"),
			BinaryPath:      binPin.Path,
			BinarySHA256:    binPin.SHA256,
			BinaryDevice:    binPin.Device,
			BinaryInode:     binPin.Inode,
			BinarySizeBytes: binPin.SizeBytes,
			DataDir:         filepath.Join(base, "qemu/share/qemu"),
		},
		EntryBinary:  entryPin,
		WritableDisk: disk,
		RuntimeDir:   filepath.Join(base, "vmrt"),
		ViewSocket:   filepath.Join(base, "view/xpra.sock"),
		ReadyLog:     filepath.Join(base, "vmrt/ready.log"),
		HoldersPath:  filepath.Join(base, "vmrt/vm-holders.json"),
		ExitPath:     filepath.Join(base, "vmrt/vm-exit.json"),
		SpawnGate: resolvedplan.SpawnGate{
			LockPath:            filepath.Join(base, "spawn-gate.lock"),
			OutcomePath:         filepath.Join(base, "spawn-gate-outcome.json"),
			StopFences:          []string{filepath.Join(base, "stop.fence")},
			GrantExpiresMonoNS:  expMono,
			IntentExpiresMonoNS: expMono,
			IntentJournalPath:   intentPath,
			IntentTransactionID: "tx-entry-1",
			IntentReceiptSHA256: intentSHA,
			LaunchToken:         "ltok-entry-1",
			GateHMACKey:         h,
		},
		InputGate: resolvedplan.InputGate{
			LockPath:     filepath.Join(base, "input-gate.lock"),
			EvidencePath: filepath.Join(base, "guest-input-gate.json"),
		},
		ExpectedEntryArgv: []string{entryPin.Path, "--native-vm-capsule", "srf-vm-test"},
		ExpectedQEMUArgv:  expectedQEMU,
		AllowedScopePIDs:  []int{os.Getpid()},
	}
	planPath := filepath.Join(base, "direct-vm-plan.json")
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(planPath, raw, 0600); err != nil {
		t.Fatal(err)
	}
	writeCustodyFixture(t, base, &plan)
	return planPath, plan, fdArgs
}

func TestSettingsAlignedWithResolvedPlan(t *testing.T) {
	base := t.TempDir()
	disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 1024*1024*1024, 0)
	planPath, plan, _ := buildTestPlan(t, base, disk)
	env := map[string]string{
		"SRF_PROGRAM":          "notepad-vm",
		"SRF_WINDOWS":          "1",
		"SRF_TILES":            `[{"id":"w1","x":0,"y":0,"w":400,"h":300}]`,
		"SRF_GUEST_CPUS":       "4",
		"SRF_GUEST_MEM_MIB":    "6144",
		"SRF_PROFILE_DISK_MIB": "1024",
		"NO_AT_BRIDGE":         "0",
		"SRF_VM_RESOLVED_PLAN": planPath,
	}
	cfg, err := settings(env)
	if err != nil {
		t.Fatal(err)
	}
	if cfg.Profile != plan.WritableDisk.Path || cfg.ProfileFormat != "qcow2" || cfg.GuestDir != plan.GuestDir || cfg.RuntimeDir != plan.RuntimeDir || cfg.ViewSocket != plan.ViewSocket || cfg.DataDir != plan.QEMU.DataDir {
		t.Fatalf("settings did not align with resolved plan: %+v", cfg)
	}
	env["SRF_PROFILE_DISK_MIB"] = "512"
	if _, err := settings(env); err == nil {
		t.Fatal("accepted mismatched SRF_PROFILE_DISK_MIB against resolved plan")
	}
}

func TestWritableDiskIdentityAndSubstitutionRejected(t *testing.T) {
	base := t.TempDir()
	diskPath := filepath.Join(base, "private.qcow2")
	disk := makeQCOW2Fixture(t, diskPath, 64*1024*1024, 0)
	f, err := verifyOpenedWritableDisk(disk)
	if err != nil {
		t.Fatal(err)
	}
	f.Close()

	subTmp := filepath.Join(base, "sub.qcow2")
	_ = makeQCOW2Fixture(t, subTmp, 64*1024*1024, 0)
	if err := os.Rename(subTmp, diskPath); err != nil {
		t.Fatal(err)
	}
	if _, err := verifyOpenedWritableDisk(disk); err == nil {
		t.Fatal("accepted substituted writable disk inode")
	}

	backedPath := filepath.Join(base, "backed.qcow2")
	backed := makeQCOW2Fixture(t, backedPath, 64*1024*1024, 512)
	if _, err := verifyOpenedWritableDisk(backed); err == nil {
		t.Fatal("accepted QCOW2 backing file chain")
	}

	hlPath := filepath.Join(base, "orig.qcow2")
	hlDisk := makeQCOW2Fixture(t, hlPath, 64*1024*1024, 0)
	if err := os.Link(hlPath, filepath.Join(base, "alias.qcow2")); err != nil {
		t.Fatal(err)
	}
	if _, err := verifyOpenedWritableDisk(hlDisk); err == nil {
		t.Fatal("accepted hardlinked writable disk")
	}
}

func TestSpawnGateZeroBirthsOnStopOrExpiryAndPostPrepHold(t *testing.T) {
	for _, tc := range []struct {
		name       string
		setup      func(*testing.T, string, *resolvedplan.Plan)
		wantCode   int
		wantReason string
	}{
		{
			name: "stop_fence",
			setup: func(t *testing.T, _ string, p *resolvedplan.Plan) {
				if err := os.WriteFile(p.SpawnGate.StopFences[0], []byte("stop\n"), 0600); err != nil {
					t.Fatal(err)
				}
			},
			wantCode:   4,
			wantReason: "stop_fence",
		},
		{
			name: "grant_expired_after_prep_pause",
			setup: func(t *testing.T, base string, p *resolvedplan.Plan) {
				p.SpawnGate.GrantExpiresMonoNS = strconv.FormatUint(monoNowNS()+120_000_000, 10)
				p.SpawnGate.PauseReadyPath = filepath.Join(base, "paused.json")
				p.SpawnGate.PauseReleasePath = filepath.Join(base, "release.json")
				go func() {
					for i := 0; i < 200; i++ {
						if _, err := os.Lstat(p.SpawnGate.PauseReadyPath); err == nil {
							time.Sleep(160 * time.Millisecond)
							_ = os.WriteFile(p.SpawnGate.PauseReleasePath, []byte("{}\n"), 0600)
							return
						}
						time.Sleep(5 * time.Millisecond)
					}
				}()
			},
			wantCode:   4,
			wantReason: "grant_expired",
		},
		{
			name: "intent_expired_after_prep_pause",
			setup: func(t *testing.T, base string, p *resolvedplan.Plan) {
				exp := strconv.FormatUint(monoNowNS()+120_000_000, 10)
				p.SpawnGate.IntentExpiresMonoNS = exp
				p.SpawnGate.IntentReceiptSHA256 = writeIntentJournalFixture(
					t, p.SpawnGate.IntentJournalPath, p.AttemptID, p.BootID,
					p.SpawnGate.IntentTransactionID, p.SpawnGate.LaunchToken, exp,
				)
				writeCustodyFixture(t, base, p)
				p.SpawnGate.PauseReadyPath = filepath.Join(base, "paused.json")
				p.SpawnGate.PauseReleasePath = filepath.Join(base, "release.json")
				go func() {
					for i := 0; i < 200; i++ {
						if _, err := os.Lstat(p.SpawnGate.PauseReadyPath); err == nil {
							time.Sleep(160 * time.Millisecond)
							_ = os.WriteFile(p.SpawnGate.PauseReleasePath, []byte("{}\n"), 0600)
							return
						}
						time.Sleep(5 * time.Millisecond)
					}
				}()
			},
			wantCode:   4,
			wantReason: "intent_expired",
		},
		{
			name: "binary_substituted_between_verification_and_use",
			setup: func(t *testing.T, base string, p *resolvedplan.Plan) {
				p.SpawnGate.PauseReadyPath = filepath.Join(base, "paused.json")
				p.SpawnGate.PauseReleasePath = filepath.Join(base, "release.json")
				go func() {
					for i := 0; i < 200; i++ {
						if _, err := os.Lstat(p.SpawnGate.PauseReadyPath); err == nil {
							sub := filepath.Join(base, "sub-qemu")
							_ = os.WriteFile(sub, []byte("substituted-qemu-elf"), 0700)
							_ = os.Rename(sub, p.QEMU.BinaryPath)
							_ = os.WriteFile(p.SpawnGate.PauseReleasePath, []byte("{}\n"), 0600)
							return
						}
						time.Sleep(5 * time.Millisecond)
					}
				}()
			},
			wantCode:   6,
			wantReason: "artifact_substituted",
		},
		{
			name: "authority_tampered_between_verification_and_use",
			setup: func(t *testing.T, base string, p *resolvedplan.Plan) {
				p.SpawnGate.PauseReadyPath = filepath.Join(base, "paused.json")
				p.SpawnGate.PauseReleasePath = filepath.Join(base, "release.json")
				go func() {
					for i := 0; i < 200; i++ {
						if _, err := os.Lstat(p.SpawnGate.PauseReadyPath); err == nil {
							_ = writeIntentJournalFixture(
								t, p.SpawnGate.IntentJournalPath, p.AttemptID, p.BootID,
								p.SpawnGate.IntentTransactionID, "wrong-token", p.SpawnGate.IntentExpiresMonoNS,
							)
							_ = os.WriteFile(p.SpawnGate.PauseReleasePath, []byte("{}\n"), 0600)
							return
						}
						time.Sleep(5 * time.Millisecond)
					}
				}()
			},
			wantCode:   6,
			wantReason: "authority_mismatch",
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			base := t.TempDir()
			disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
			_, plan, fdArgs := buildTestPlan(t, base, disk)
			tc.setup(t, base, &plan)

			var ra retainedArtifacts
			defer ra.closeAll()
			sq, err := enterSpawnGateAndStartQEMU(context.Background(), &plan, fdArgs, &ra)
			if err == nil || sq != nil {
				t.Fatalf("expected spawn gate refusal, got sq=%v err=%v", sq, err)
			}
			var refusal *proto.Error
			if !errors.As(err, &refusal) || refusal.Code != tc.wantCode {
				t.Fatalf("want code %d, got %v", tc.wantCode, err)
			}
			if _, mErr := os.Stat(filepath.Join(base, "qemu-ran.marker")); !os.IsNotExist(mErr) {
				t.Fatalf("QEMU marker created despite closed gate!")
			}
			raw, rErr := os.ReadFile(plan.SpawnGate.OutcomePath)
			if rErr != nil {
				t.Fatal(rErr)
			}
			var outcome map[string]any
			if err := json.Unmarshal(raw, &outcome); err != nil {
				t.Fatal(err)
			}
			if outcome["gate_closed"] != true || outcome["spawned"] != false || outcome["spawn_in_progress"] != false || outcome["reason"] != tc.wantReason {
				t.Fatalf("unexpected outcome: %+v", outcome)
			}
			wantHMAC, hErr := resolvedplan.SealGateOutcome(plan.SpawnGate.GateHMACKey, outcome)
			if hErr != nil || outcome["gate_hmac"] != wantHMAC {
				t.Fatalf("invalid gate_hmac: got=%v want=%v err=%v", outcome["gate_hmac"], wantHMAC, hErr)
			}
			if _, fErr := os.Stat(filepath.Join(base, "qemu-ran.marker")); !os.IsNotExist(fErr) {
				t.Fatalf("QEMU ran despite the %s fence", tc.wantReason)
			}
			t.Logf("F4_FENCE_CONTROL fence=%s authenticated=true spawned=false gate_closed=true qemu_births=0", tc.wantReason)
			if tc.wantReason == "grant_expired" || tc.wantReason == "intent_expired" {
				if outcome["pre_birth_persisted"] != true {
					t.Fatalf("expected pre_birth_persisted=true on deadline closure: %+v", outcome)
				}
				preSHA, _ := outcome["pre_birth_outcome_sha256"].(string)
				if len(preSHA) != 64 {
					t.Fatalf("expected 64-hex pre_birth_outcome_sha256, got %q", preSHA)
				}
				hRaw, hErr := os.ReadFile(plan.HoldersPath)
				if hErr != nil {
					t.Fatalf("expected closed aborted_unspawned holders after pre-birth persistence: %v", hErr)
				}
				var closedH map[string]any
				if err := json.Unmarshal(hRaw, &closedH); err != nil {
					t.Fatal(err)
				}
				if closedH["phase"] != "aborted_unspawned" || closedH["pre_birth_phase"] != "spawning" || closedH["qemu_pid"] != float64(0) {
					t.Fatalf("unexpected closed holders: %+v", closedH)
				}
				preRaw, preErr := os.ReadFile(filepath.Join(filepath.Dir(plan.SpawnGate.OutcomePath), "pre-birth-holders.json"))
				if preErr != nil {
					t.Fatalf("expected preserved pre-birth-holders.json: %v", preErr)
				}
				var preH map[string]any
				if err := json.Unmarshal(preRaw, &preH); err != nil {
					t.Fatal(err)
				}
				if preH["phase"] != "spawning" || preH["qemu_pid"] != float64(0) {
					t.Fatalf("unexpected preserved pre-birth holders: %+v", preH)
				}
			} else {
				if _, sErr := os.Stat(plan.HoldersPath); !os.IsNotExist(sErr) {
					t.Fatalf("holders published despite pre-persistence closed gate: %v", sErr)
				}
			}
		})
	}
}

func TestSpawnGateLateExpiryAfterPreBirthPersistence(t *testing.T) {
	for _, kind := range []string{"grant_expired", "intent_expired"} {
		t.Run(kind, func(t *testing.T) {
			base := t.TempDir()
			disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
			_, plan, fdArgs := buildTestPlan(t, base, disk)
			attemptDir := filepath.Dir(plan.SpawnGate.OutcomePath)
			if err := os.WriteFile(filepath.Join(attemptDir, "pause-after-prebirth.json"), []byte("{}\n"), 0600); err != nil {
				t.Fatal(err)
			}
			shortExp := strconv.FormatUint(monoNowNS()+220_000_000, 10)
			if kind == "grant_expired" {
				plan.SpawnGate.GrantExpiresMonoNS = shortExp
			} else {
				plan.SpawnGate.IntentExpiresMonoNS = shortExp
				plan.SpawnGate.IntentReceiptSHA256 = writeIntentJournalFixture(
					t, plan.SpawnGate.IntentJournalPath, plan.AttemptID, plan.BootID,
					plan.SpawnGate.IntentTransactionID, plan.SpawnGate.LaunchToken, shortExp,
				)
				writeCustodyFixture(t, attemptDir, &plan)
			}
			var observedSpawning bool
			go func() {
				pausedPath := filepath.Join(attemptDir, "after-prebirth-paused.json")
				releasePath := filepath.Join(attemptDir, "after-prebirth-release.json")
				for i := 0; i < 400; i++ {
					if _, err := os.Lstat(pausedPath); err == nil {
						outRaw, oErr := os.ReadFile(plan.SpawnGate.OutcomePath)
						hRaw, hErr := os.ReadFile(plan.HoldersPath)
						if oErr == nil && hErr == nil {
							var outDoc, hDoc map[string]any
							if json.Unmarshal(outRaw, &outDoc) == nil && json.Unmarshal(hRaw, &hDoc) == nil {
								observedSpawning = outDoc["spawn_in_progress"] == true && hDoc["phase"] == "spawning"
							}
						}
						time.Sleep(260 * time.Millisecond)
						_ = os.WriteFile(releasePath, []byte("{}\n"), 0600)
						return
					}
					time.Sleep(5 * time.Millisecond)
				}
			}()

			var ra retainedArtifacts
			defer ra.closeAll()
			sq, err := enterSpawnGateAndStartQEMU(context.Background(), &plan, fdArgs, &ra)
			if err == nil || sq != nil {
				t.Fatalf("expected late %s refusal, got sq=%v err=%v", kind, sq, err)
			}
			if !observedSpawning {
				t.Fatal("did not observe synced pre-birth spawning records before final deadline sample")
			}
			if _, mErr := os.Stat(filepath.Join(base, "qemu-ran.marker")); !os.IsNotExist(mErr) {
				t.Fatal("QEMU ran despite deadline passing during pre-birth persistence")
			}
			raw, err := os.ReadFile(plan.SpawnGate.OutcomePath)
			if err != nil {
				t.Fatal(err)
			}
			var outcome map[string]any
			if err := json.Unmarshal(raw, &outcome); err != nil {
				t.Fatal(err)
			}
			if outcome["gate_closed"] != true || outcome["spawned"] != false || outcome["reason"] != kind || outcome["pre_birth_persisted"] != true {
				t.Fatalf("unexpected late-expiry outcome: %+v", outcome)
			}
			// The winning fence leaves authenticated evidence of zero QEMU births.
			assertAuthenticatedFenceControl(t, &plan, outcome, kind)
		})
	}
}

// assertAuthenticatedFenceControl re-seals a gate outcome without its tag and requires the
// recorded tag, then reports the fence as one authenticated zero-birth control.
func assertAuthenticatedFenceControl(t *testing.T, plan *resolvedplan.Plan, outcome map[string]any, fence string) {
	t.Helper()
	recorded, _ := outcome["gate_hmac"].(string)
	delete(outcome, "gate_hmac")
	resealed, err := resolvedplan.SealGateOutcome(plan.SpawnGate.GateHMACKey, outcome)
	if err != nil || recorded == "" || recorded != resealed {
		t.Fatalf("gate outcome for %s is not authenticated: recorded=%q err=%v", fence, recorded, err)
	}
	if _, mErr := os.Stat(filepath.Join(filepath.Dir(plan.SpawnGate.OutcomePath), "qemu-ran.marker")); !os.IsNotExist(mErr) {
		t.Fatalf("QEMU ran despite the %s fence", fence)
	}
	t.Logf("F4_FENCE_CONTROL fence=%s authenticated=true spawned=false gate_closed=true qemu_births=0", fence)
}

func TestPreStartDurabilityFailureAbortsBeforeQEMUStart(t *testing.T) {
	base := t.TempDir()
	disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
	_, plan, fdArgs := buildTestPlan(t, base, disk)

	origSync := resolvedplan.SyncDirectoryFn
	resolvedplan.SyncDirectoryFn = func(string) error { return errors.New("simulated_dir_fsync_failure") }
	defer func() { resolvedplan.SyncDirectoryFn = origSync }()

	var ra retainedArtifacts
	defer ra.closeAll()
	sq, err := enterSpawnGateAndStartQEMU(context.Background(), &plan, fdArgs, &ra)
	if err == nil || sq != nil {
		t.Fatalf("expected pre-start durability refusal, got sq=%v err=%v", sq, err)
	}
	if _, mErr := os.Stat(filepath.Join(base, "qemu-ran.marker")); !os.IsNotExist(mErr) {
		t.Fatal("QEMU started despite pre-start birth durability failure!")
	}
}

func TestSupervisedQEMUNeverSignalsAfterWaiterReapsChild(t *testing.T) {
	bootID, err := readBootID()
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command("/bin/sh", "-c", "exit 0")
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	// Hold child briefly? No: use a child that waits on stdin so OpenVerifiedPidfd binds while alive, then closes stdin!
	inR, inW, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	_ = cmd.Wait()
	cmd2 := exec.Command("/bin/sh", "-c", "read _ || true")
	cmd2.Stdin = inR
	if err := cmd2.Start(); err != nil {
		t.Fatal(err)
	}
	_ = inR.Close()
	sq, err := newSupervisedQEMU(cmd2, bootID, nil)
	if err != nil {
		_ = inW.Close()
		_ = cmd2.Wait()
		t.Fatal(err)
	}
	sq.startWaiter(nil)
	_ = inW.Close()
	<-sq.exited
	if !sq.isReaped() {
		t.Fatal("expected sq.isReaped() == true after <-sq.exited")
	}
	sent, sigErr := sq.signal(syscall.SIGKILL)
	if sent || sigErr != nil {
		t.Fatalf("expected zero signals after reap, got sent=%v err=%v", sent, sigErr)
	}
	sq.shutdown(nil)
}

func TestNativeAuthorityRejectsWhitespaceReceiptAndMismatchedCustodyJoin(t *testing.T) {
	for _, tc := range []struct {
		name   string
		mutate func(*testing.T, string, *resolvedplan.Plan)
	}{
		{
			name: "whitespace_padded_intent_receipt",
			mutate: func(t *testing.T, _ string, p *resolvedplan.Plan) {
				raw, err := os.ReadFile(p.SpawnGate.IntentJournalPath)
				if err != nil {
					t.Fatal(err)
				}
				// Insert surrounding whitespace around intent_receipt while keeping its trimmed SHA-256 unchanged.
				padded := strings.Replace(string(raw), `"intent_receipt":{`, `"intent_receipt":  {`, 1)
				padded = strings.TrimSuffix(padded, "}\n") + "  }\n"
				if err := os.WriteFile(p.SpawnGate.IntentJournalPath, []byte(padded), 0600); err != nil {
					t.Fatal(err)
				}
			},
		},
		{
			name: "interior_whitespace_in_intent_receipt",
			mutate: func(t *testing.T, _ string, p *resolvedplan.Plan) {
				raw, err := os.ReadFile(p.SpawnGate.IntentJournalPath)
				if err != nil {
					t.Fatal(err)
				}
				padded := strings.Replace(string(raw), `"schema":"`, `"schema": "`, 1)
				if err := os.WriteFile(p.SpawnGate.IntentJournalPath, []byte(padded), 0600); err != nil {
					t.Fatal(err)
				}
			},
		},
		{
			name: "stale_or_mismatched_invocation_id_vs_custody",
			mutate: func(_ *testing.T, _ string, p *resolvedplan.Plan) {
				p.Scope.InvocationID = "inv-stale-other"
			},
		},
		{
			name: "mismatched_incarnation_vs_custody",
			mutate: func(_ *testing.T, _ string, p *resolvedplan.Plan) {
				p.Incarnation = "inc-other-99"
			},
		},
		{
			name: "mismatched_attempt_run_vs_directory",
			mutate: func(t *testing.T, base string, _ *resolvedplan.Plan) {
				attHdr := []byte(`{"run":"` + strings.Repeat("9", 32) + `"}` + "\n")
				if err := os.WriteFile(filepath.Join(base, "attempt.json"), attHdr, 0600); err != nil {
					t.Fatal(err)
				}
			},
		},
		{
			name: "missing_durable_desk_custody",
			mutate: func(t *testing.T, base string, _ *resolvedplan.Plan) {
				if err := os.Remove(filepath.Join(base, "desk-custody.json")); err != nil {
					t.Fatal(err)
				}
			},
		},
		// Each binding below is removed on its own from an otherwise authenticated record.
		{
			name: "missing_production_attempt_header",
			mutate: func(t *testing.T, base string, _ *resolvedplan.Plan) {
				if err := os.Remove(filepath.Join(base, "attempt.json")); err != nil {
					t.Fatal(err)
				}
			},
		},
		{
			name: "attempt_header_without_tools_invocation_id",
			mutate: func(t *testing.T, base string, _ *resolvedplan.Plan) {
				WriteAttemptHeaderFixture(t, base, func(header map[string]any) { delete(header, "tools_invocation_id") })
			},
		},
		{
			name: "custody_without_tools_invocation_id",
			mutate: func(t *testing.T, base string, plan *resolvedplan.Plan) {
				writeCustodyFixtureWith(t, base, plan, func(body map[string]any) { delete(body, "tools_invocation_id") }, nil)
			},
		},
		{
			name: "custody_disagrees_with_attempt_header_tools_invocation_id",
			mutate: func(t *testing.T, base string, plan *resolvedplan.Plan) {
				writeCustodyFixtureWith(t, base, plan, nil, func(header map[string]any) { header["tools_invocation_id"] = "ffffffffffffffffffffffffffffffff" })
			},
		},
		{
			name: "custody_without_intent_receipt_sha256",
			mutate: func(t *testing.T, base string, plan *resolvedplan.Plan) {
				writeCustodyFixtureWith(t, base, plan, func(body map[string]any) { delete(body, "intent_receipt_sha256") }, nil)
			},
		},
		{
			name: "custody_without_intent_transaction_id",
			mutate: func(t *testing.T, base string, plan *resolvedplan.Plan) {
				writeCustodyFixtureWith(t, base, plan, func(body map[string]any) { delete(body, "intent_transaction_id") }, nil)
			},
		},
		{
			name: "custody_without_launch_token",
			mutate: func(t *testing.T, base string, plan *resolvedplan.Plan) {
				writeCustodyFixtureWith(t, base, plan, func(body map[string]any) { delete(body, "launch_token") }, nil)
			},
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			base := filepath.Join(t.TempDir(), "desk-"+strings.Repeat("1", 32))
			if err := os.MkdirAll(base, 0700); err != nil {
				t.Fatal(err)
			}
			disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
			_, plan, fdArgs := buildTestPlan(t, base, disk)
			tc.mutate(t, base, &plan)

			var ra retainedArtifacts
			defer ra.closeAll()
			sq, err := enterSpawnGateAndStartQEMU(context.Background(), &plan, fdArgs, &ra)
			if err == nil || sq != nil {
				t.Fatalf("expected native authority refusal for %s, got sq=%v err=%v", tc.name, sq, err)
			}
			var refusal *proto.Error
			if !errors.As(err, &refusal) || refusal.Code != 6 {
				t.Fatalf("want rc 6 for %s, got %v", tc.name, err)
			}
			if _, mErr := os.Stat(filepath.Join(base, "qemu-ran.marker")); !os.IsNotExist(mErr) {
				t.Fatalf("QEMU started despite authority failure %s!", tc.name)
			}
			// The refused attempt keeps its charge: the gate never records a birth for it.
			if outcomeRaw, oErr := os.ReadFile(plan.SpawnGate.OutcomePath); oErr == nil {
				var outcome struct {
					Spawned    *bool  `json:"spawned"`
					GateClosed *bool  `json:"gate_closed"`
					GateHMAC   string `json:"gate_hmac"`
				}
				if json.Unmarshal(outcomeRaw, &outcome) != nil || outcome.Spawned == nil || *outcome.Spawned || outcome.GateHMAC == "" {
					t.Fatalf("refused attempt %s must not record a spawned or unauthenticated gate outcome: %s", tc.name, outcomeRaw)
				}
			}
		})
	}
}

func writeCoreSessionFixture(t *testing.T, sessDir string, state map[string]any) {
	t.Helper()
	evDir := filepath.Join(sessDir, "events")
	if err := os.MkdirAll(evDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(sessDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := resolvedplan.AtomicWritePrivateJSON(filepath.Join(sessDir, "checkpoint.json"), map[string]any{
		"schema":  "metaviewer.checkpoint/v1",
		"count":   1,
		"tail":    strings.Repeat("a", 64),
		"archive": strings.Repeat("b", 64),
		"genesis": strings.Repeat("c", 64),
	}); err != nil {
		t.Fatal(err)
	}
	if err := resolvedplan.AtomicWritePrivateJSON(filepath.Join(evDir, "1.json"), map[string]any{
		"schema": "metaviewer.event/v1",
		"state":  state,
	}); err != nil {
		t.Fatal(err)
	}
}

func TestGuestInputGateHandoffLockCoreStateAndAuthorizedVsDelivered(t *testing.T) {
	base := t.TempDir()
	disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
	_, plan, _ := buildTestPlan(t, base, disk)
	sessDir := filepath.Join(base, "core-session")
	activeIncPath := filepath.Join(base, "active-desk-incarnation-slot1.json")
	plan.InputGate.CoreSessionDir = sessDir
	plan.InputGate.ActiveIncarnationPath = activeIncPath
	plan.InputGate.LockPath = filepath.Join(base, "input-gate.lock")
	plan.InputGate.EvidencePath = filepath.Join(base, "guest-input-gate.json")

	activeRaw, err := resolvedplan.CanonicalJCSBytes([]byte(fmt.Sprintf(
		`{"attempt_id":%q,"boot_id":%q,"incarnation":%q,"launch_receipt_sha256":"%s","logical_desk_id":"slot-slot-entry-1","slot_id":"slot-entry-1"}`,
		plan.AttemptID, plan.BootID, plan.Incarnation, strings.Repeat("a", 64),
	)))
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(activeIncPath, append(activeRaw, '\n'), 0600); err != nil {
		t.Fatal(err)
	}

	validState := map[string]any{
		"surfaces": map[string]any{
			"surf-1": map[string]any{"agent_controlled": true, "live": true},
		},
		"leases": map[string]any{"surf-1": "prop-1"},
		"pending": map[string]any{
			"prop-1": map[string]any{"dispatched": true, "unknown": false},
		},
		"draining":      map[string]any{},
		"human_roles":   []string{},
		"role_switches": map[string]any{},
	}
	writeCoreSessionFixture(t, sessDir, validState)

	slotLockPath := activeIncPath + ".lock"
	if err := os.WriteFile(slotLockPath, nil, 0600); err != nil {
		t.Fatal(err)
	}
	var slotStat syscall.Stat_t
	if err := syscall.Stat(slotLockPath, &slotStat); err != nil {
		t.Fatal(err)
	}
	binding := []byte(fmt.Sprintf("%d:%d\n", slotStat.Dev, slotStat.Ino))
	if err := os.WriteFile(filepath.Join(sessDir, "delivery-fence-bound"), binding, 0600); err != nil {
		t.Fatal(err)
	}
	gate := makeGuestInputGate(&plan)
	checkGate := func(ctx context.Context, open proto.Open, commit func() error) (func(bool), error) {
		return gate(ctx, open, guestInputDelivery{reserve: func() error { return nil }, commit: commit})
	}
	openKey := proto.Open{Argv: []string{"xdotool", "key", "--clearmodifiers", "Return"}, TimeoutMS: 5000}

	lockHeldInsideSend := false
	slotLockHeldInsideSend := false
	authorizedBeforeEmission := false
	done1, err := checkGate(context.Background(), openKey, func() error {
		probeFD, oErr := syscall.Open(plan.InputGate.LockPath, syscall.O_RDWR|syscall.O_CLOEXEC, 0600)
		if oErr != nil {
			return oErr
		}
		defer syscall.Close(probeFD)
		if fErr := syscall.Flock(probeFD, syscall.LOCK_EX|syscall.LOCK_NB); fErr != nil {
			lockHeldInsideSend = true
		} else {
			_ = syscall.Flock(probeFD, syscall.LOCK_UN)
		}
		slotFD, oErr := syscall.Open(slotLockPath, syscall.O_RDWR|syscall.O_CLOEXEC, 0600)
		if oErr != nil {
			return oErr
		}
		defer syscall.Close(slotFD)
		if fErr := syscall.Flock(slotFD, syscall.LOCK_EX|syscall.LOCK_NB); fErr != nil {
			slotLockHeldInsideSend = errors.Is(fErr, syscall.EWOULDBLOCK)
		} else {
			_ = syscall.Flock(slotFD, syscall.LOCK_UN)
		}
		if rawPre, rErr := os.ReadFile(plan.InputGate.EvidencePath); rErr == nil {
			var preDoc map[string]any
			if json.Unmarshal(rawPre, &preDoc) == nil && preDoc["authorized_mutating_opens"] == float64(1) && preDoc["delivered_mutating_opens"] == float64(0) {
				authorizedBeforeEmission = true
			}
		}
		return nil
	})
	if err != nil || done1 == nil || !lockHeldInsideSend || !slotLockHeldInsideSend || !authorizedBeforeEmission {
		t.Fatalf("expected persisted authorization and both locks at commit, got err=%v done=%v inputLock=%v slotLock=%v authBefore=%v", err, done1 != nil, lockHeldInsideSend, slotLockHeldInsideSend, authorizedBeforeEmission)
	}

	readGateDoc := func() map[string]any {
		raw, rErr := os.ReadFile(plan.InputGate.EvidencePath)
		if rErr != nil {
			t.Fatal(rErr)
		}
		var doc map[string]any
		if uErr := json.Unmarshal(raw, &doc); uErr != nil {
			t.Fatal(uErr)
		}
		return doc
	}

	docBefore := readGateDoc()
	if docBefore["authorized_mutating_opens"] != float64(1) || docBefore["delivered_mutating_opens"] != float64(0) {
		t.Fatalf("before guest TExit, authorized must be 1 and delivered 0: %+v", docBefore)
	}
	done1(true)
	docAfter := readGateDoc()
	if docAfter["authorized_mutating_opens"] != float64(1) || docAfter["delivered_mutating_opens"] != float64(1) {
		t.Fatalf("after guest TExit(0), authorized and delivered must both be 1: %+v", docAfter)
	}

	// Non-zero guest exit increments authorized + undelivered without incrementing delivered.
	done2, err := checkGate(context.Background(), openKey, func() error { return nil })
	if err != nil || done2 == nil {
		t.Fatalf("second handoff failed: %v", err)
	}
	done2(false)
	docUndeliv := readGateDoc()
	if docUndeliv["authorized_mutating_opens"] != float64(2) ||
		docUndeliv["delivered_mutating_opens"] != float64(1) ||
		docUndeliv["undelivered_mutating_opens"] != float64(1) {
		t.Fatalf("unexpected counts after non-zero guest exit: %+v", docUndeliv)
	}

	// Corrupt events/1.json MUST fail closed (control_revoked) without calling send().
	if err := os.WriteFile(filepath.Join(sessDir, "events", "1.json"), []byte("{corrupt"), 0600); err != nil {
		t.Fatal(err)
	}
	sendCalled := false
	if _, err := checkGate(context.Background(), openKey, func() error { sendCalled = true; return nil }); err == nil || sendCalled {
		t.Fatalf("expected fail-closed refusal on corrupt events/1.json, got err=%v sendCalled=%v", err, sendCalled)
	}

	// Missing lease or role_switches human takeover MUST fail closed.
	writeCoreSessionFixture(t, sessDir, map[string]any{
		"surfaces":      map[string]any{"surf-1": map[string]any{"agent_controlled": true, "live": true}},
		"leases":        map[string]any{},
		"pending":       map[string]any{},
		"draining":      map[string]any{},
		"role_switches": map[string]any{"surf-1": map[string]any{"human": true}},
	})
	if _, err := checkGate(context.Background(), openKey, func() error { sendCalled = true; return nil }); err == nil || sendCalled {
		t.Fatalf("expected refusal when Core lease absent / role_switches active, got err=%v", err)
	}

	// Specific lease/surface binding and 100,000-record Core journal support (no 4097 Readdirnames cap).
	if err := os.MkdirAll(filepath.Join(sessDir, "events"), 0700); err != nil {
		t.Fatal(err)
	}
	ev100k, _ := json.Marshal(map[string]any{"schema": "metaviewer.event/v1", "state": validState})
	if err := os.WriteFile(filepath.Join(sessDir, "events", "100000.json"), append(ev100k, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	cp100k, _ := json.Marshal(map[string]any{"schema": "metaviewer.checkpoint/v1", "count": 100000})
	if err := os.WriteFile(filepath.Join(sessDir, "checkpoint.json"), append(cp100k, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	done100k, err := checkGate(context.Background(), openKey, func() error { return nil })
	if err != nil || done100k == nil {
		t.Fatalf("expected 100,000th Core journal record to succeed without Readdirnames cap, got %v", err)
	}
	done100k(true)

	// Bind active-input-handoff.json to prop-other -> must refuse when Core holds prop-1!
	writeHandoff := func(t *testing.T, propID, surfID, deadline string) {
		t.Helper()
		keyBytes, kErr := hex.DecodeString(plan.SpawnGate.GateHMACKey)
		if kErr != nil {
			t.Fatal(kErr)
		}
		unsigned := fmt.Sprintf(
			`{"action_type":"key","attempt_id":%q,"boot_id":%q,"expires_mono_ns":%q,"incarnation":%q,"proposal_id":%q,"schema":"vp.qemu_desk_input_handoff/v1","slot_id":"slot-entry-1","surface_id":%q}`,
			plan.AttemptID, plan.BootID, deadline, plan.Incarnation, propID, surfID,
		)
		uJCS, jErr := resolvedplan.CanonicalJCSBytes([]byte(unsigned))
		if jErr != nil {
			t.Fatal(jErr)
		}
		mac := hmac.New(sha256.New, keyBytes)
		_, _ = mac.Write(uJCS)
		macHex := hex.EncodeToString(mac.Sum(nil))
		signed := fmt.Sprintf(
			`{"action_type":"key","attempt_id":%q,"boot_id":%q,"expires_mono_ns":%q,"gate_hmac":%q,"incarnation":%q,"proposal_id":%q,"schema":"vp.qemu_desk_input_handoff/v1","slot_id":"slot-entry-1","surface_id":%q}`,
			plan.AttemptID, plan.BootID, deadline, macHex, plan.Incarnation, propID, surfID,
		)
		sJCS, jErr := resolvedplan.CanonicalJCSBytes([]byte(signed))
		if jErr != nil {
			t.Fatal(jErr)
		}
		if wErr := os.WriteFile(filepath.Join(base, "active-input-handoff.json"), append(sJCS, '\n'), 0600); wErr != nil {
			t.Fatal(wErr)
		}
	}
	writeHandoff(t, "prop-other", "surf-1", plan.SpawnGate.GrantExpiresMonoNS)
	if _, err := checkGate(context.Background(), openKey, func() error { sendCalled = true; return nil }); err == nil || sendCalled {
		t.Fatalf("expected refusal when active-input-handoff.json proposal_id disagrees with Core lease, got err=%v", err)
	}
	writeHandoff(t, "prop-1", "surf-other", plan.SpawnGate.GrantExpiresMonoNS)
	if _, err := checkGate(context.Background(), openKey, func() error { sendCalled = true; return nil }); err == nil || sendCalled {
		t.Fatalf("expected refusal when active-input-handoff.json surface_id disagrees with Core surface, got err=%v", err)
	}
	writeHandoff(t, "prop-1", "surf-1", plan.SpawnGate.GrantExpiresMonoNS)
	doneBound, err := checkGate(context.Background(), openKey, func() error { return nil })
	if err != nil || doneBound == nil {
		t.Fatalf("expected matching proposal_id + surface_id handoff to succeed, got %v", err)
	}
	doneBound(true)

	for _, cause := range []string{"grant-expiry", "handoff-expiry", "replacement", "core-fence", "authorized"} {
		t.Run("wire-backpressure-"+cause, func(t *testing.T) {
			fds, err := syscall.Socketpair(syscall.AF_UNIX, syscall.SOCK_STREAM|syscall.SOCK_CLOEXEC, 0)
			if err != nil {
				t.Fatal(err)
			}
			var conns [2]net.Conn
			for i, fd := range fds {
				file := os.NewFile(uintptr(fd), "staged-input-test")
				conns[i], err = net.FileConn(file)
				file.Close()
				if err != nil {
					t.Fatal(err)
				}
				defer conns[i].Close()
			}
			peer := conns[1]
			ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
			defer cancel()
			if deadline, ok := ctx.Deadline(); ok {
				if err := peer.SetDeadline(deadline); err != nil {
					t.Fatal(err)
				}
			}

			trial := plan
			deadline := monoNowNS() + uint64(2*time.Second)
			deadlineString := strconv.FormatUint(deadline, 10)
			pending := filepath.Join(sessDir, "delivery-fence-pending")
			t.Cleanup(func() {
				if err := os.WriteFile(activeIncPath, append(activeRaw, '\n'), 0600); err != nil {
					t.Error(err)
				}
				if err := os.Remove(pending); err != nil && !os.IsNotExist(err) {
					t.Error(err)
				}
				writeHandoff(t, "prop-1", "surf-1", plan.SpawnGate.GrantExpiresMonoNS)
			})
			if cause == "grant-expiry" {
				trial.SpawnGate.GrantExpiresMonoNS = deadlineString
			}
			if cause == "handoff-expiry" {
				writeHandoff(t, "prop-1", "surf-1", deadlineString)
			}
			hub := newHub(conns[0], 2)
			defer hub.close()
			stream, err := hub.openContext(ctx)
			if err != nil {
				t.Fatal(err)
			}
			defer hub.remove(stream)
			done := make(chan struct{})
			var result error
			go func() {
				defer close(done)
				delivery, release := hub.stageInput(ctx, stream, proto.StagedInput{Open: openKey})
				finish, err := makeGuestInputGate(&trial)(ctx, openKey, delivery)
				release()
				if finish != nil {
					finish(err == nil)
				}
				result = err
			}()
			defer func() {
				cancel()
				hub.close()
				<-done
			}()

			stage, err := proto.ReadFrame(peer)
			var staged proto.StagedInput
			if err != nil || stage.Type != proto.TInputStage || stage.Stream != stream.id ||
				json.Unmarshal(stage.Payload, &staged) != nil ||
				!slices.Equal(staged.Open.Argv, openKey.Argv) || staged.Open.TimeoutMS != openKey.TimeoutMS {
				t.Fatalf("receiver did not stage the complete input: type=%d stream=%d error=%v", stage.Type, stage.Stream, err)
			}

			// The receiver withholds capacity while the competing boundary wins.
			var reason string
			switch cause {
			case "grant-expiry", "handoff-expiry":
				if now := monoNowNS(); now <= deadline {
					time.Sleep(time.Duration(deadline - now + 1))
				}
				reason = "grant_expired"
			case "replacement":
				if err := os.WriteFile(activeIncPath, []byte(`{"attempt_id":"replacement"}`), 0600); err != nil {
					t.Fatal(err)
				}
				reason = "desk_replaced"
			case "core-fence":
				if err := os.WriteFile(pending, nil, 0600); err != nil {
					t.Fatal(err)
				}
				reason = "control_revoked"
			}
			if err := proto.WriteFrame(peer, proto.Frame{Type: proto.TInputReady, Stream: stream.id}); err != nil {
				t.Fatal(err)
			}
			want := byte(0)
			if cause == "authorized" {
				want = 1
				reason = "ok"
			}
			decision, err := proto.ReadFrame(peer)
			if err != nil || decision.Type != proto.TInputCommit || decision.Stream != stream.id ||
				len(decision.Payload) != 1 || decision.Payload[0] != want {
				t.Fatalf("receiver decision %v error=%v, want byte %d", decision, err, want)
			}
			<-done
			if (result == nil) != (want == 1) {
				t.Fatalf("unexpected input result: %v", result)
			}
			events := readGateDoc()["events"].([]any)
			if got := events[len(events)-1].(map[string]any)["reason"]; got != reason {
				t.Fatalf("delivery evidence reason=%v, want %s", got, reason)
			}
		})
	}

	// Withhold receiver capacity until the revoked state is visible.
	reservationStarted := make(chan struct{})
	reservationReleased := make(chan struct{})
	writeMuErrCh := make(chan error, 1)
	go func() {
		_, gErr := gate(context.Background(), openKey, guestInputDelivery{
			reserve: func() error {
				close(reservationStarted)
				<-reservationReleased
				return nil
			},
			commit: func() error {
				sendCalled = true
				return nil
			},
		})
		writeMuErrCh <- gErr
	}()
	select {
	case <-reservationStarted:
	case <-time.After(time.Second):
		t.Fatal("sender did not enter capacity reservation")
	}
	revokedEv, _ := json.Marshal(map[string]any{
		"schema": "metaviewer.event/v1",
		"state": map[string]any{
			"surfaces":      map[string]any{"surf-1": map[string]any{"agent_controlled": false, "live": true}},
			"leases":        map[string]any{"surf-1": "prop-1"},
			"pending":       map[string]any{"prop-1": map[string]any{"dispatched": true, "unknown": false}},
			"draining":      map[string]any{"surf-1": "prop-1"},
			"human_roles":   []string{"surf-1"},
			"role_switches": map[string]any{},
		},
	})
	if err := os.WriteFile(filepath.Join(sessDir, "events", "100000.json"), append(revokedEv, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	close(reservationReleased)
	if wErr := <-writeMuErrCh; wErr == nil || sendCalled {
		t.Fatalf("expected revocation during writeMu contention to refuse before emission, got err=%v sendCalled=%v", wErr, sendCalled)
	}

	// Restore valid Core lease, then replace active incarnation -> refuses with desk_replaced over relayOne with zero guest frames!
	writeCoreSessionFixture(t, sessDir, validState)
	repRaw, _ := resolvedplan.CanonicalJCSBytes([]byte(fmt.Sprintf(
		`{"attempt_id":"other-attempt","boot_id":%q,"incarnation":"other-inc"}`, plan.BootID,
	)))
	if err := os.WriteFile(activeIncPath, append(repRaw, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	guestClient, guestServer := net.Pipe()
	defer guestClient.Close()
	defer guestServer.Close()
	guestBytes := make(chan int, 1)
	go func() {
		buf := make([]byte, 64)
		_ = guestServer.SetReadDeadline(time.Now().Add(250 * time.Millisecond))
		n, _ := guestServer.Read(buf)
		guestBytes <- n
	}()
	h := newGatedHub(guestClient, 8, gate)
	defer h.close()
	shimClient, shimServer := net.Pipe()
	go relayOne(context.Background(), shimServer, h)
	openPayload, _ := json.Marshal(proto.Open{
		Argv:      []string{"xdotool", "type", "--clearmodifiers", "--delay", "0", "--file", "-"},
		StdinCap:  8000,
		TimeoutMS: 5000,
	})
	_ = proto.WriteFrame(shimClient, proto.Frame{Type: proto.TOpen, Stream: 1, Payload: openPayload})
	_ = proto.WriteFrame(shimClient, proto.Frame{Type: proto.TStdin, Stream: 1, Payload: []byte("NOREP")})
	_ = proto.WriteFrame(shimClient, proto.Frame{Type: proto.TStdinEOF, Stream: 1})
	exitFrame, fErr := proto.ReadFrame(shimClient)
	_ = shimClient.Close()
	if fErr != nil || exitFrame.Type != proto.TExit || string(exitFrame.Payload) != `{"rc":6}` {
		t.Fatalf("expected TExit rc=6 on replaced incarnation, got frame=%+v err=%v", exitFrame, fErr)
	}
	if n := <-guestBytes; n != 0 {
		t.Fatalf("guest connection received %d bytes despite handoff gate refusal!", n)
	}
}

func TestSpawnGateNormalPathPostFsyncInvariantRevalidationAndPostFenceDeadline(t *testing.T) {
	for _, tc := range []struct {
		name       string
		mutateAtFS func(*testing.T, string, *resolvedplan.Plan)
		wantReason string
	}{
		{
			name: "normal_path_intent_tampered_during_prebirth_fsync",
			mutateAtFS: func(t *testing.T, _ string, p *resolvedplan.Plan) {
				_ = writeIntentJournalFixture(
					t, p.SpawnGate.IntentJournalPath, p.AttemptID, p.BootID,
					p.SpawnGate.IntentTransactionID, "tampered-after-precheck", p.SpawnGate.IntentExpiresMonoNS,
				)
			},
			wantReason: "authority_mismatch",
		},
		{
			name: "normal_path_disk_substituted_during_prebirth_fsync",
			mutateAtFS: func(t *testing.T, base string, p *resolvedplan.Plan) {
				sub := makeQCOW2Fixture(t, filepath.Join(base, "sub-post-fsync.qcow2"), 64*1024*1024, 0)
				if err := os.Rename(sub.Path, p.WritableDisk.Path); err != nil {
					t.Fatal(err)
				}
			},
			wantReason: "artifact_substituted",
		},
		{
			name: "normal_path_grant_expired_after_prebirth_fsync",
			mutateAtFS: func(_ *testing.T, _ string, _ *resolvedplan.Plan) {
				time.Sleep(160 * time.Millisecond)
			},
			wantReason: "grant_expired",
		},
		{
			name: "normal_path_intent_expired_after_prebirth_fsync",
			mutateAtFS: func(_ *testing.T, _ string, _ *resolvedplan.Plan) {
				time.Sleep(160 * time.Millisecond)
			},
			wantReason: "intent_expired",
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			base := t.TempDir()
			disk := makeQCOW2Fixture(t, filepath.Join(base, "private.qcow2"), 64*1024*1024, 0)
			_, plan, fdArgs := buildTestPlan(t, base, disk)
			if tc.wantReason == "grant_expired" {
				plan.SpawnGate.GrantExpiresMonoNS = strconv.FormatUint(monoNowNS()+100_000_000, 10)
			} else if tc.wantReason == "intent_expired" {
				exp := strconv.FormatUint(monoNowNS()+100_000_000, 10)
				plan.SpawnGate.IntentExpiresMonoNS = exp
				plan.SpawnGate.IntentReceiptSHA256 = writeIntentJournalFixture(
					t, plan.SpawnGate.IntentJournalPath, plan.AttemptID, plan.BootID,
					plan.SpawnGate.IntentTransactionID, plan.SpawnGate.LaunchToken, exp,
				)
				writeCustodyFixture(t, base, &plan)
			}

			origSync := resolvedplan.SyncDirectoryFn
			fired := false
			resolvedplan.SyncDirectoryFn = func(dir string) error {
				err := origSync(dir)
				if err == nil && !fired && filepath.Clean(dir) == filepath.Clean(filepath.Dir(plan.HoldersPath)) {
					fired = true
					tc.mutateAtFS(t, base, &plan)
				}
				return err
			}
			defer func() { resolvedplan.SyncDirectoryFn = origSync }()

			var ra retainedArtifacts
			defer ra.closeAll()
			sq, err := enterSpawnGateAndStartQEMU(context.Background(), &plan, fdArgs, &ra)
			if sq != nil {
				sq.shutdown(nil)
				t.Fatalf("QEMU spawned despite %s!", tc.name)
			}
			if err == nil || !fired {
				t.Fatalf("expected post-fsync refusal (%s), got err=%v fired=%v", tc.wantReason, err, fired)
			}
			rawOut, rErr := os.ReadFile(plan.SpawnGate.OutcomePath)
			if rErr != nil {
				t.Fatal(rErr)
			}
			var outDoc map[string]any
			if uErr := json.Unmarshal(rawOut, &outDoc); uErr != nil {
				t.Fatal(uErr)
			}
			if outDoc["gate_closed"] != true || outDoc["spawned"] != false || outDoc["pre_birth_persisted"] != true || outDoc["reason"] != tc.wantReason {
				t.Fatalf("unexpected post-fsync closed outcome for %s: %+v", tc.name, outDoc)
			}
		})
	}
}
