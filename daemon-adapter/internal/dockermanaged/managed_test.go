package dockermanaged

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const fakeCLIScript = `#!/usr/bin/env python3
import hashlib, json, os, signal, subprocess, sys, time
from pathlib import Path

store = Path(os.environ["MV_DOCKER_FAKE_STATE"])
store.mkdir(mode=0o700, exist_ok=True)
db_path = store / "containers.json"
calls_path = store / "calls.jsonl"
inspect_counts_path = store / "post_start_inspects.json"
fault = os.environ.get("MV_DOCKER_FAKE_FAULT", "")

def load_db():
    if not db_path.exists():
        return {}
    return json.loads(db_path.read_text())

def save_db(db):
    db_path.write_text(json.dumps(db, sort_keys=True))

def proc_ticks(pid):
    txt = Path(f"/proc/{pid}/stat").read_text()
    return int(txt[txt.rfind(") ") + 2:].split()[19])

with calls_path.open("a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")

op = sys.argv[1] if len(sys.argv) > 1 else ""
args = sys.argv[2:]

if op == "image" and args[0] == "inspect":
    volumes = {"/declared": {}} if fault == "image_volume" else None
    print(json.dumps([{"Id": args[1], "Config": {"Volumes": volumes}}]))
    sys.exit(0)

if op == "info":
    print("systemd")
    sys.exit(0)

if op == "create":
    if fault == "create_no_allocation":
        sys.exit(2)
    name = ""
    user = ""
    net = ""
    limits = {}
    restart = ""
    pull = ""
    ro = False
    cap_drops = []
    sec_opts = []
    workdir = ""
    labels = {"org.opencontainers.image.title": "Fixture image"} if fault == "inherited_labels" else {}
    mounts = []
    i = 0
    image = args[-1]
    while i < len(args) - 1:
        a = args[i]
        if a == "--name":
            name = args[i + 1]; i += 2
        elif a == "--user":
            user = args[i + 1]; i += 2
        elif a == "--network":
            net = args[i + 1]; i += 2
        elif a in ("--memory", "--memory-swap", "--pids-limit"):
            fields = {"--memory": "Memory", "--memory-swap": "MemorySwap", "--pids-limit": "PidsLimit"}
            limits[fields[a]] = int(args[i + 1]); i += 2
        elif a == "--restart":
            restart = args[i + 1]; i += 2
        elif a == "--pull":
            pull = args[i + 1]; i += 2
        elif a == "--read-only":
            ro = True; i += 1
        elif a == "--init":
            i += 1
        elif a == "--cap-drop":
            cap_drops.append(args[i + 1]); i += 2
        elif a == "--security-opt":
            sec_opts.append(args[i + 1]); i += 2
        elif a == "--workdir":
            workdir = args[i + 1]; i += 2
        elif a == "--volume":
            src, dst, mode = args[i + 1].split(":")
            mounts.append({"Source": src, "Destination": dst, "RW": mode == "rw"})
            i += 2
        elif a == "--label":
            k, v = args[i + 1].split("=", 1)
            labels[k] = v
            i += 2
        else:
            i += 1
    cid = hashlib.sha256((name + ":" + labels.get("metaviewer.attempt_id", "")).encode()).hexdigest()
    if fault == "foreign_container":
        labels["metaviewer.owner_id"] = "actor-foreign-99"
    if fault == "mismatched_label":
        labels["metaviewer.capsule_id"] = "capsule-wrong-target"
    if fault == "wrong_network":
        net = "host"
    if fault == "mismatched_mount":
        mounts = [{"Source": "/tmp", "Destination": "/profile", "RW": True}]
    if fault == "writable_rootfs":
        ro = False
    partial_running = fault in (
        "partial_crash",
        "partial_unremovable",
        "partial_inventory_fail",
        "partial_inspect_fail",
        "partial_pid_observe_fail",
        "create_premature_start",
    )
    if "metaviewer.attempt_id" in labels:
        intent_file = Path(os.environ["MV_DOCKER_FAKE_NATIVE_STATE"]) / (name + ".intent.json")
        intent = json.loads(intent_file.read_text())
        if (intent["container_name"] != name or intent["attempt_id"] != labels["metaviewer.attempt_id"]
            or intent["network_policy"] != net and fault != "wrong_network"
            or not intent["reservation_id"] or restart != "no" or pull != "never"):
            sys.exit("create before durable intent or without required policy flags")
    db = load_db()
    if any(rec["Name"] == "/" + name for rec in db.values()):
        sys.exit("container name already in use")
    db[cid] = {
        "Id": cid,
        "Name": "/" + name,
        "Image": image if fault != "wrong_image" else "sha256:" + "f" * 64,
        "Running": partial_running,
        "Pid": 42420 if partial_running else 0,
        "StartTicks": 777001 if partial_running else 0,
        "NetworkMode": net,
        "ReadonlyRootfs": ro,
        "CapDropAll": ("ALL" in cap_drops) and fault != "missing_cap_drop",
        "NoNewPrivileges": any(x in ("no-new-privileges", "no-new-privileges:true") for x in sec_opts) and fault != "missing_no_new_privs",
        "User": user,
        "Workdir": workdir,
        "Labels": labels,
        "Mounts": mounts,
        **limits,
    }
    save_db(db)
    if fault in (
        "partial_crash",
        "partial_unremovable",
        "partial_inventory_fail",
        "partial_inspect_fail",
        "partial_pid_observe_fail",
    ):
        sys.stderr.write("simulated daemon crash after partial container allocation\n")
        sys.exit(1)
    if fault == "wrong_returned_cid":
        print("e" * 64)
        sys.exit(0)
    if fault == "invalid_returned_cid":
        print("invalid-cid")
        sys.exit(0)
    print(cid)
    sys.exit(0)

if op == "start":
    target = args[-1] if args else ""
    db = load_db()
    rec = db.get(target)
    if rec is None:
        sys.stderr.write("No such container\n")
        sys.exit(1)
    if fault == "start_fail":
        sys.stderr.write("simulated start failure\n")
        sys.exit(1)
    rec["Running"] = True
    rec["Pid"] = next(pid for pid in range(42420, 42520) if pid not in {row["Pid"] for row in db.values()})
    rec["StartTicks"] = 777001
    save_db(db)
    if fault == "start_partial_running_fail":
        sys.stderr.write("simulated start failure after spawning runtime process\n")
        sys.exit(1)
    if fault == "wrong_start_cid":
        print("f" * 64)
        sys.exit(0)
    print(target)
    sys.exit(0)

if op == "inspect":
    if fault in ("inspect_fail", "partial_inspect_fail"):
        sys.stderr.write("simulated inspect failure\n")
        sys.exit(2)
    if args[:2] != ["--type", "container"]:
        sys.exit("inspect must be typed")
    target = args[2]
    db = load_db()
    for cid, rec in db.items():
        if cid == target or rec["Name"] == "/" + target:
            out_rec = json.loads(json.dumps(rec))
            if fault == "foreign_after_inspect" and "metaviewer.attempt_id" not in out_rec["Labels"]:
                calls = [json.loads(line) for line in calls_path.read_text().splitlines()]
                if sum(call[0] == "inspect" and call[-1] == cid for call in calls) == 3:
                    sys.exit(2)
            if out_rec.get("Running"):
                counts = json.loads(inspect_counts_path.read_text()) if inspect_counts_path.exists() else {}
                count = int(counts.get(cid, 0)) + 1
                counts[cid] = count
                inspect_counts_path.write_text(json.dumps(counts, sort_keys=True))
                if count == 2:
                    if fault == "second_inspect_label_drift":
                        out_rec["Labels"]["metaviewer.surface_id"] = "surface-drifted-99"
                    elif fault == "second_inspect_mount_drift":
                        out_rec["Mounts"] = [{"Source": "/tmp", "Destination": "/profile", "RW": True}]
                    elif fault == "second_inspect_security_drift":
                        out_rec["ReadonlyRootfs"] = False
                    elif fault == "second_inspect_pid_drift":
                        out_rec["Pid"] = 49999
                    elif fault == "second_inspect_cid_drift":
                        out_rec["Id"] = "d" * 64
            phase = f"running-{count}" if out_rec.get("Running") else "stopped"
            for field in ("CapDropAll", "NoNewPrivileges"):
                if fault == f"omit-{phase}-{field}":
                    del out_rec[field]
            host = {
                "NetworkMode": out_rec["NetworkMode"],
                "ReadonlyRootfs": out_rec["ReadonlyRootfs"],
                "CapDrop": ["ALL"] if out_rec.get("CapDropAll") else [],
                "SecurityOpt": ["no-new-privileges"] if out_rec.get("NoNewPrivileges") else [],
                "CgroupParent": out_rec.get("CgroupParent", ""),
            }
            for field in ("Memory", "MemorySwap", "PidsLimit"):
                if field in out_rec:
                    host[field] = out_rec[field]
            if fault == "uncapped":
                host["Memory"] = 0
            elif fault == "swap_nonzero":
                host["MemorySwap"] = host["Memory"] + 1
            elif fault == "cap_max_literal":
                host["PidsLimit"] = "max"
            elif fault == "missing_caps":
                host.pop("PidsLimit", None)
            print(json.dumps([{
                "Id": out_rec["Id"], "Name": out_rec["Name"], "Image": out_rec["Image"],
                "State": {"Running": out_rec["Running"], "Pid": out_rec["Pid"]},
                "Config": {"Labels": out_rec["Labels"], "User": out_rec["User"], "WorkingDir": out_rec["Workdir"]},
                "HostConfig": host, "Mounts": out_rec["Mounts"],
                "NetworkSettings": {"Networks": {out_rec["NetworkMode"]: {}, **out_rec.get("ExtraNetworks", {})}},
            }]))
            sys.exit(0)
    sys.exit(1)

if op in ("volume", "network") and args[:1] == ["ls"]:
    if op == "network":
        print("b" * 64 + " none")
    sys.exit(0)

if op == "ps":
    if not all(flag in args for flag in ("--all", "--quiet", "--no-trunc")):
        sys.exit("inventory requires full container IDs")
    if fault in ("partial_inventory_fail", "ps_fail"):
        sys.stderr.write("simulated inventory ps failure\n")
        sys.exit(1)
    flt = ""
    for i, a in enumerate(args):
        if a == "--filter" and i + 1 < len(args):
            flt = args[i + 1]
    db = load_db()
    for cid, rec in db.items():
        if flt.startswith("id="):
            if cid == flt[3:]:
                print(cid)
        elif flt.startswith("name="):
            if flt == "name=^" + rec["Name"] + "$":
                print(cid)
        elif flt.startswith("label="):
            kv = flt[6:]
            k, v = kv.split("=", 1)
            if (rec["Labels"] or {}).get(k) == v:
                print(cid)
        else:
            print(cid)
    sys.exit(0)

if op in ("stop", "rm"):
    if op == "rm" and fault in ("partial_unremovable", "teardown_leak", "foreign_rm_fail"):
        sys.stderr.write("simulated rm refusal\n")
        sys.exit(1)
    target = args[-1]
    db = load_db()
    if op == "rm" and args[:-1] != ["-f", "-v"]:
        sys.exit("rm requires -f -v")
    if op == "stop":
        if fault == "stop_timeout":
            time.sleep(30)
        if target in db and fault != "teardown_stop_and_rm_leak":
            db[target]["Running"] = False
            db[target]["Pid"] = 0
            db[target]["StartTicks"] = 0
            if fault == "owner_drift_after_stop":
                db[target]["Labels"]["metaviewer.owner_id"] = "actor-foreign-after-stop"
            save_db(db)
    else:
        if fault == "teardown_stop_and_rm_leak":
            sys.stderr.write("simulated rm refusal with running pid\n")
            sys.exit(1)
        db.pop(target, None)
        save_db(db)
    print(target)
    sys.exit(0)

if op == "exec":
    sep = args.index("--")
    opts = args[:sep]
    cid = opts[-1]
    cmd_argv = args[sep + 1:]
    cwd = "/profile"
    env_over = {}
    i = 0
    while i < len(opts) - 1:
        if opts[i] == "--workdir":
            cwd = opts[i + 1]; i += 2
        elif opts[i] == "--user":
            i += 2
        elif opts[i] == "--env":
            k, v = opts[i + 1].split("=", 1)
            env_over[k] = v; i += 2
        else:
            i += 1
    db = load_db()
    rec = db.get(cid)
    if not rec or not rec["Running"]:
        sys.exit(125)
    prof_src = rec["Mounts"][0]["Source"]
    rel = cwd[len("/profile"):].lstrip("/")
    host_cwd = Path(prof_src) / rel if rel else Path(prof_src)
    child_env = {"PATH": "/usr/bin:/bin", **env_over}
    proc = subprocess.Popen(cmd_argv, cwd=str(host_cwd), env=child_env)
    rec_payload = {
        "pid": proc.pid,
        "start_ticks": proc_ticks(proc.pid),
        "wrapper_pid": {"pid": os.getpid(), "start_ticks": proc_ticks(os.getpid())},
    }
    encoded_rec = json.dumps(rec_payload, sort_keys=True)
    (store / f"exec_pid_{os.getpid()}.json").write_text(encoded_rec)
    (store / "last_exec_pid.json").write_text(encoded_rec)
    if fault == "exec_wrapper_drop_payload":
        def drop_and_exit(_sig, _frame):
            os._exit(143)
        signal.signal(signal.SIGTERM, drop_and_exit)
    else:
        def forward(_sig, _frame):
            proc.terminate()
        signal.signal(signal.SIGTERM, forward)
    sys.exit(proc.wait())

sys.exit(2)
`

type managerTestLedger struct {
	psiErr     error
	requests   []dockercapsule.ReservationRequest
	released   bool
	releaseErr error
}

func (l *managerTestLedger) CheckPSI(context.Context) error { return l.psiErr }

func (l *managerTestLedger) Reserve(_ context.Context, request dockercapsule.ReservationRequest) (dockercapsule.Reservation, error) {
	l.requests = append(l.requests, request)
	return dockercapsule.Reservation{ID: "lease-" + request.AttemptID, ReservationRequest: request}, nil
}

func (l *managerTestLedger) Release(context.Context, dockercapsule.Reservation) error {
	if l.releaseErr != nil {
		return l.releaseErr
	}
	l.released = true
	return nil
}

type harness struct {
	root      string
	cliPath   string
	stateDir  string
	ramDir    string
	traceDir  string
	fakeState string
	exchange  string
	ledger    *managerTestLedger
}

func newHarness(t *testing.T, fault string) (*harness, *Manager) {
	t.Helper()
	root := t.TempDir()
	if err := os.Chmod(root, 0700); err != nil {
		t.Fatal(err)
	}
	mk := func(rel string) string {
		p := filepath.Join(root, rel)
		if err := os.MkdirAll(p, 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(p, 0700); err != nil {
			t.Fatal(err)
		}
		return p
	}
	binDir := mk("bin")
	stateDir := mk("state")
	ramDir := mk("ram")
	traceDir := mk("traces")
	fakeState := mk("fake-docker")
	_ = mk("profiles/alpha-prof")
	exchange := mk("profiles/alpha-prof/exchange")

	cliPath := filepath.Join(binDir, "docker-fake")
	if err := os.WriteFile(cliPath, []byte(fakeCLIScript), 0700); err != nil {
		t.Fatal(err)
	}
	extra := []string{
		"MV_DOCKER_FAKE_STATE=" + fakeState,
		"MV_DOCKER_FAKE_NATIVE_STATE=" + filepath.Join(stateDir, "native-state"),
	}
	if fault != "" {
		extra = append(extra, "MV_DOCKER_FAKE_FAULT="+fault)
	}
	ledger := &managerTestLedger{}
	mgr, err := NewManager(DefaultCapability("aarch64"), cliPath, stateDir, ramDir, extra, CapsuleConfig{Ledger: ledger})
	if err != nil {
		t.Fatalf("NewManager: %v", err)
	}
	mgr.pidObserver = func(pid uint64) (*PIDIdentity, error) {
		if fault == "partial_pid_observe_fail" || fault == "pid_observe_fail" {
			return nil, errors.New("simulated PID observation failure")
		}
		if (pid >= 42420 && pid < 42520) || pid == 49999 {
			raw, err := os.ReadFile(filepath.Join(fakeState, "containers.json"))
			if errors.Is(err, os.ErrNotExist) {
				return nil, nil
			}
			if err != nil {
				return nil, err
			}
			var db map[string]struct {
				Running    bool   `json:"Running"`
				PID        uint64 `json:"Pid"`
				StartTicks uint64 `json:"StartTicks"`
			}
			if uErr := json.Unmarshal(raw, &db); uErr != nil {
				return nil, uErr
			}
			for _, rec := range db {
				if rec.PID == pid && rec.Running {
					ticks := rec.StartTicks
					if ticks == 0 {
						ticks = 777001
					}
					return &PIDIdentity{PID: pid, StartTicks: ticks}, nil
				}
			}
			return nil, nil
		}
		return ReadProcPID(pid)
	}
	boot, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		t.Fatal(err)
	}
	mgr.proveCaps = func(request dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) {
		if !request.Running || request.CgroupDriver != "systemd" || request.PID < 42420 || request.PID >= 42520 {
			return nil, errors.New("fake kernel proof request is unbound")
		}
		return &dockercapsule.KernelCapProof{
			Schema: "metaviewer.docker_capsule_contract/v0.4", Kind: "cap_proof", Mode: "kernel",
			CID: request.ContainerID, ResourceCaps: request.ResourceCaps,
			PID: request.PID, StartTicks: 777001, BootID: strings.TrimSpace(string(boot)),
			Scope: "/sys/fs/cgroup/system.slice/docker-" + request.ContainerID + ".scope",
		}, nil
	}
	return &harness{
		root: root, cliPath: cliPath, stateDir: stateDir, ramDir: ramDir,
		traceDir: traceDir, fakeState: fakeState, exchange: exchange, ledger: ledger,
	}, mgr
}

func readFakeCalls(t *testing.T, h *harness) [][]string {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(h.fakeState, "calls.jsonl"))
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		t.Fatalf("read calls.jsonl: %v", err)
	}
	var calls [][]string
	for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var item []string
		if err := json.Unmarshal([]byte(line), &item); err != nil {
			t.Fatalf("unmarshal call: %v", err)
		}
		calls = append(calls, item)
	}
	return calls
}

func baseCreateReq(h *harness) CreateRequest {
	return CreateRequest{
		AttemptID:        strings.Repeat("a", 32),
		CapsuleID:        "capsule-alpha-01",
		SurfaceID:        "surface-alpha-01",
		ProfileID:        "alpha-prof",
		OwnerID:          "actor-owner-01",
		Generation:       1,
		ImageID:          "sha256:" + strings.Repeat("2", 64),
		ResourceCaps:     dockercapsule.ResourceCaps{MemoryMaxBytes: 64 << 20, PidsMax: 64},
		ExchangeDir:      h.exchange,
		RequireRecording: true,
		RecordingID:      "rec-alpha-01",
		TraceDestination: h.traceDir,
	}
}

func TestManagedLifecycleBindCommandRecordingArtifactAndTeardown(t *testing.T) {
	h, mgr := newHarness(t, "")
	ctx := context.Background()
	req := baseCreateReq(h)

	sess, err := mgr.Create(ctx, req)
	if err != nil {
		t.Fatalf("Create failed: %v", err)
	}
	cid := sess.Binding.CID
	if sess.Binding.Labels["metaviewer.capsule_id"] != req.CapsuleID ||
		sess.Binding.Labels["metaviewer.attempt_id"] != req.AttemptID ||
		sess.Binding.NativePID != (PIDIdentity{PID: 42420, StartTicks: 777001}) {
		t.Fatalf("unexpected binding: %+v", sess.Binding)
	}

	cmdSum, art, err := mgr.RunCommand(ctx, req.CapsuleID, CommandRequest{
		JobID: "job-write-01",
		Argv: []string{
			"/usr/bin/python3", "-c",
			"from pathlib import Path; Path('proof.txt').write_text('managed-ok\\n')",
		},
		Cwd:                     "/profile/exchange",
		Env:                     map[string]string{"MV_TEST_TAG": "alpha"},
		TimeoutMS:               5000,
		ExpectedArtifactRelpath: "proof.txt",
	})
	if err != nil {
		t.Fatalf("RunCommand failed: %v", err)
	}
	if cmdSum.Cause != "exit" || cmdSum.ExitCode == nil || *cmdSum.ExitCode != 0 {
		t.Fatalf("unexpected command summary: %+v", cmdSum)
	}
	if art == nil || art.ByteCount != 11 || art.CapsuleID != req.CapsuleID || art.CID != cid || art.Device != sess.Binding.ExchangeDevice {
		t.Fatalf("unexpected artifact_ref: %+v", art)
	}

	td, err := mgr.Teardown(ctx, req.CapsuleID)
	if err != nil {
		t.Fatalf("Teardown failed: %v", err)
	}
	if !td.Retired || !td.ContainerAbsent || !td.PIDAbsent || !td.StateAbsent || !td.RAMDirAbsent {
		t.Fatalf("teardown incomplete: %+v", td)
	}
	if sess.Recording == nil || sess.Recording.State != "stopped" || sess.Recording.EventCount != 4 {
		t.Fatalf("unexpected recording summary: %+v", sess.Recording)
	}
	if mgr.IsQuarantined(req.ProfileID) {
		t.Fatal("profile still quarantined after verified teardown")
	}

	// Assert explicit CLI order and binding to returned CID across create -> start -> exec -> stop -> rm -> ps.
	calls := readFakeCalls(t, h)
	var ops []string
	for _, c := range calls {
		ops = append(ops, c[0])
	}
	wantOps := []string{"image", "info", "create", "inspect", "inspect", "start", "inspect", "inspect", "inspect", "exec", "inspect", "inspect", "stop", "inspect", "rm", "ps"}
	if !reflect.DeepEqual(ops, wantOps) {
		t.Fatalf("CLI op order = %v, want %v", ops, wantOps)
	}
	if !reflect.DeepEqual(calls[5], []string{"start", cid}) {
		t.Fatalf("start call = %v, want [start %s]", calls[5], cid)
	}
	if !slices.Contains(calls[2], "--init") {
		t.Fatalf("create call lacks --init: %v", calls[2])
	}
	wantCleanup := [][]string{{"inspect", "--type", "container", cid}, {"stop", "--time", "2", cid}, {"inspect", "--type", "container", cid}, {"rm", "-f", "-v", cid}}
	if !reflect.DeepEqual(calls[11:15], wantCleanup) {
		t.Fatalf("teardown calls = %v, want %v", calls[11:15], wantCleanup)
	}
}

func TestTeardownReportsDockerStopTimeout(t *testing.T) {
	h, mgr := newHarness(t, "stop_timeout")
	configureIntegratedWitness(t, h, mgr)
	req := baseCreateReq(h)
	req.RequireRecording = false
	sess, err := mgr.Create(t.Context(), req)
	if err != nil {
		t.Fatal(err)
	}

	td, err := mgr.Teardown(t.Context(), sess.Binding.CapsuleID)
	if !errors.Is(err, context.DeadlineExceeded) || !strings.Contains(err.Error(), "DOCKER_STOP_TIMEOUT") {
		t.Fatalf("expected the Docker stop deadline as the teardown reason, got %v", err)
	}
	if td == nil || td.Retired || h.ledger.released || !mgr.IsQuarantined(req.ProfileID) {
		t.Fatalf("timeout must retain custody and admission, got teardown %+v", td)
	}
	for _, call := range readFakeCalls(t, h) {
		if call[0] == "rm" {
			t.Fatalf("removal attempted after unproven stop: %v", call)
		}
	}
}

func TestStartFailureReturnedCIDMismatchAndSecondInspectDrift(t *testing.T) {
	for _, fault := range []string{"start_fail", "start_partial_running_fail"} {
		t.Run(fault, func(t *testing.T) {
			h, mgr := newHarness(t, fault)
			configureIntegratedWitness(t, h, mgr)
			req := baseCreateReq(h)
			req.RequireRecording = false
			_, err := mgr.Create(context.Background(), req)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodePartialCreationLeak || len(re.Leaked) == 0 {
				t.Fatalf("expected PARTIAL_CREATION_LEAK with leaked entries, got %v", err)
			}
			rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if strings.TrimSpace(string(rawDB)) != "{}" {
				t.Fatalf("expected container cleaned up after %s: %s", fault, string(rawDB))
			}
			if mgr.IsQuarantined(req.ProfileID) {
				t.Fatalf("expected quarantine released after verified cleanup on %s", fault)
			}
		})
	}

	for _, fault := range []string{"wrong_returned_cid", "invalid_returned_cid", "create_premature_start", "wrong_start_cid"} {
		t.Run(fault, func(t *testing.T) {
			h, mgr := newHarness(t, fault)
			configureIntegratedWitness(t, h, mgr)
			req := baseCreateReq(h)
			req.RequireRecording = false
			_, err := mgr.Create(context.Background(), req)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodeMismatchedContainer {
				t.Fatalf("expected MISMATCHED_CONTAINER on %s, got %v", fault, err)
			}
			if fault != "wrong_start_cid" {
				for _, c := range readFakeCalls(t, h) {
					if c[0] == "start" {
						t.Fatalf("start must not run on pre-start CID/posture mismatch (%s)", fault)
					}
				}
			}
			rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if strings.TrimSpace(string(rawDB)) != "{}" {
				t.Fatalf("expected owned container cleaned up on %s: %s", fault, string(rawDB))
			}
			if mgr.IsQuarantined(req.ProfileID) {
				t.Fatalf("expected quarantine released on %s", fault)
			}
		})
	}

	for _, fault := range []string{
		"second_inspect_label_drift",
		"second_inspect_mount_drift",
		"second_inspect_security_drift",
		"second_inspect_pid_drift",
		"second_inspect_cid_drift",
	} {
		t.Run(fault, func(t *testing.T) {
			h, mgr := newHarness(t, fault)
			configureIntegratedWitness(t, h, mgr)
			req := baseCreateReq(h)
			req.RequireRecording = false
			_, err := mgr.Create(context.Background(), req)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodeMismatchedContainer {
				t.Fatalf("expected MISMATCHED_CONTAINER on %s, got %v", fault, err)
			}
			rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if strings.TrimSpace(string(rawDB)) != "{}" {
				t.Fatalf("expected owned container cleaned up on %s: %s", fault, string(rawDB))
			}
			if mgr.IsQuarantined(req.ProfileID) {
				t.Fatalf("expected quarantine released on %s", fault)
			}
		})
	}
}

func TestRefuseMissingNoClobberAndWriteFailTraceDestinationWithoutOrphan(t *testing.T) {
	h, mgr := newHarness(t, "")
	ctx := context.Background()

	// 1. Preflight refusal before any CLI invocation.
	req := baseCreateReq(h)
	req.TraceDestination = ""
	if _, err := mgr.Create(ctx, req); err == nil {
		t.Fatal("expected TRACE_DESTINATION_UNSET")
	} else {
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTraceDestinationUnset {
			t.Fatalf("wrong refusal error: %v", err)
		}
	}
	if len(readFakeCalls(t, h)) != 0 {
		t.Fatal("CLI should not be invoked when trace destination is unset in preflight")
	}
	if mgr.IsQuarantined(req.ProfileID) {
		t.Fatal("preflight refusal must not leave profile quarantined")
	}

	// 2. Post-bind failure (destination loses 0700 right before recording starts) retires container.
	configureIntegratedWitness(t, h, mgr)
	req2 := baseCreateReq(h)
	mgr.PostBindHook = func() error {
		return os.Chmod(h.traceDir, 0755)
	}
	if _, err := mgr.Create(ctx, req2); err == nil {
		t.Fatal("expected post-bind trace refusal")
	} else {
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTraceDestinationUnset {
			t.Fatalf("expected TRACE_DESTINATION_UNSET, got %v", err)
		}
	}
	_ = os.Chmod(h.traceDir, 0700)
	mgr.PostBindHook = nil
	rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
	if strings.TrimSpace(string(rawDB)) != "{}" {
		t.Fatalf("post-bind refusal left orphan container: %s", string(rawDB))
	}
	if mgr.IsQuarantined(req2.ProfileID) {
		t.Fatal("compensated post-bind refusal should clear quarantine")
	}

	// 3. Pre-existing trace filename (O_EXCL no-clobber collision) returns typed TRACE_DESTINATION_INVALID,
	// preserves existing file, removes owned container/state/RAM dir, and clears quarantine.
	h, mgr = newHarness(t, "")
	configureIntegratedWitness(t, h, mgr)
	profTrace := filepath.Join(h.traceDir, req.ProfileID)
	if err := os.MkdirAll(profTrace, 0700); err != nil {
		t.Fatal(err)
	}
	_ = os.Chmod(profTrace, 0700)
	collideFile := filepath.Join(profTrace, "rec-collide-01.jsonl")
	if err := os.WriteFile(collideFile, []byte("{\"keep\":true}\n"), 0600); err != nil {
		t.Fatal(err)
	}
	req3 := baseCreateReq(h)
	req3.AttemptID = strings.Repeat("b", 32)
	req3.RecordingID = "rec-collide-01"
	if _, err := mgr.Create(ctx, req3); err == nil {
		t.Fatal("expected TRACE_DESTINATION_INVALID on pre-existing trace file")
	} else {
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTraceDestinationInvalid {
			t.Fatalf("expected TRACE_DESTINATION_INVALID, got %v", err)
		}
	}
	gotCollide, _ := os.ReadFile(collideFile)
	if string(gotCollide) != "{\"keep\":true}\n" {
		t.Fatalf("existing trace file was clobbered: %q", string(gotCollide))
	}
	rawDB, _ = os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
	if strings.TrimSpace(string(rawDB)) != "{}" {
		t.Fatalf("no-clobber refusal left orphan container: %s", string(rawDB))
	}
	if mgr.IsQuarantined(req3.ProfileID) {
		t.Fatal("compensated no-clobber refusal should clear quarantine")
	}

	// 4. Post-bind trace write failure returns typed TRACE_DESTINATION_INVALID, unlinks partial file, and retires container.
	h, mgr = newHarness(t, "")
	configureIntegratedWitness(t, h, mgr)
	profTrace = filepath.Join(h.traceDir, req.ProfileID)
	mgr.TraceWriteHook = func(_ *os.File) error {
		return errors.New("simulated EIO on trace write")
	}
	req4 := baseCreateReq(h)
	req4.AttemptID = strings.Repeat("c", 32)
	req4.RecordingID = "rec-wfail-01"
	if _, err := mgr.Create(ctx, req4); err == nil {
		t.Fatal("expected TRACE_DESTINATION_INVALID on trace write failure")
	} else {
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTraceDestinationInvalid {
			t.Fatalf("expected TRACE_DESTINATION_INVALID, got %v", err)
		}
	}
	if _, stErr := os.Lstat(filepath.Join(profTrace, "rec-wfail-01.jsonl")); !errors.Is(stErr, os.ErrNotExist) {
		t.Fatalf("partial trace file was not removed: %v", stErr)
	}
	rawDB, _ = os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
	if strings.TrimSpace(string(rawDB)) != "{}" {
		t.Fatalf("write-failure refusal left orphan container: %s", string(rawDB))
	}
	if mgr.IsQuarantined(req4.ProfileID) {
		t.Fatal("compensated write-failure refusal should clear quarantine")
	}

	// 5. Post-bind trace write failure when container rm ALSO fails retains quarantine!
	hStuck, mgrStuck := newHarness(t, "teardown_stop_and_rm_leak")
	mgrStuck.TraceWriteHook = func(_ *os.File) error {
		return errors.New("simulated EIO")
	}
	req5 := baseCreateReq(hStuck)
	req5.AttemptID = strings.Repeat("d", 32)
	_, err5 := mgrStuck.Create(ctx, req5)
	var re5 *RefusalError
	if !errors.As(err5, &re5) || re5.Code != CodeTraceDestinationInvalid {
		t.Fatalf("expected TRACE_DESTINATION_INVALID, got %v", err5)
	}
	if !mgrStuck.IsQuarantined(req5.ProfileID) {
		t.Fatal("failed post-bind compensation must retain quarantine")
	}
}

func TestRefuseMismatchedAndForeignContainers(t *testing.T) {
	for _, fault := range []string{
		"wrong_image",
		"wrong_network",
		"mismatched_mount",
		"writable_rootfs",
		"missing_cap_drop",
		"missing_no_new_privs",
	} {
		t.Run(fault, func(t *testing.T) {
			h, mgr := newHarness(t, fault)
			configureIntegratedWitness(t, h, mgr)
			req := baseCreateReq(h)
			req.RequireRecording = false
			_, err := mgr.Create(context.Background(), req)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodeMismatchedContainer {
				t.Fatalf("expected MISMATCHED_CONTAINER on %s, got %v", fault, err)
			}
			rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if strings.TrimSpace(string(rawDB)) != "{}" {
				t.Fatalf("owned mismatched container not cleaned up: %s", string(rawDB))
			}
			if mgr.IsQuarantined(req.ProfileID) {
				t.Fatal("verified compensation must clear quarantine")
			}
		})
	}

	t.Run("foreign_container_refused_before_start_and_preserved", func(t *testing.T) {
		h, mgr := newHarness(t, "foreign_container")
		req := baseCreateReq(h)
		_, err := mgr.Create(context.Background(), req)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeForeignContainer {
			t.Fatalf("expected FOREIGN_CONTAINER, got %v", err)
		}
		for _, c := range readFakeCalls(t, h) {
			if c[0] == "start" {
				t.Fatal("foreign container must never be started")
			}
		}
		rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
		if !strings.Contains(string(rawDB), "actor-foreign-99") {
			t.Fatalf("foreign container must never be deleted: %s", string(rawDB))
		}
		if !mgr.IsQuarantined(req.ProfileID) {
			t.Fatal("foreign collision must keep profile quarantined")
		}
	})
}

func TestDetectLeakedResourcesAndObservationErrorsRetainQuarantine(t *testing.T) {
	t.Run("partial_crash_detected_and_remediated", func(t *testing.T) {
		h, mgr := newHarness(t, "partial_crash")
		configureIntegratedWitness(t, h, mgr)
		req := baseCreateReq(h)
		_, err := mgr.Create(context.Background(), req)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodePartialCreationLeak || len(re.Leaked) == 0 {
			t.Fatalf("expected PARTIAL_CREATION_LEAK with leaked entries, got %v", err)
		}
		for _, item := range re.Leaked {
			if !item.Remediated {
				t.Fatalf("expected remediated leak item: %+v", item)
			}
		}
		if mgr.IsQuarantined(req.ProfileID) {
			t.Fatal("verified compensation should release quarantine")
		}
	})

	t.Run("partial_unremovable_leak_retains_quarantine", func(t *testing.T) {
		h, mgr := newHarness(t, "partial_unremovable")
		req := baseCreateReq(h)
		_, err := mgr.Create(context.Background(), req)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodePartialCreationLeak {
			t.Fatalf("expected PARTIAL_CREATION_LEAK, got %v", err)
		}
		hasUnremediated := false
		for _, item := range re.Leaked {
			if !item.Remediated && item.RetainedQuarantine {
				hasUnremediated = true
			}
		}
		if !hasUnremediated || !mgr.IsQuarantined(req.ProfileID) {
			t.Fatalf("expected retained quarantine on unremovable partial leak: %+v", re.Leaked)
		}
		req.AttemptID = strings.Repeat("b", 32)
		_, err2 := mgr.Create(context.Background(), req)
		if !errors.As(err2, &re) || re.Code != CodeProfileQuarantined {
			t.Fatalf("expected PROFILE_QUARANTINED on retry, got %v", err2)
		}
	})

	t.Run("partial_create_with_inventory_failure_retains_quarantine_and_keeps_container", func(t *testing.T) {
		h, mgr := newHarness(t, "partial_inventory_fail")
		req := baseCreateReq(h)
		req.RequireRecording = false
		_, err := mgr.Create(context.Background(), req)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodePartialCreationLeak {
			t.Fatalf("expected PARTIAL_CREATION_LEAK, got %v", err)
		}
		rawDB, _ := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
		if !strings.Contains(string(rawDB), req.AttemptID) {
			t.Fatalf("expected fake container still present when inventory failed: %s", string(rawDB))
		}
		hasUnknownContainer := false
		for _, item := range re.Leaked {
			if item.ResourceKind == "container" && !item.Remediated && item.RetainedQuarantine {
				hasUnknownContainer = true
			}
		}
		if !hasUnknownContainer || !mgr.IsQuarantined(req.ProfileID) {
			t.Fatalf("inventory failure must retain quarantine and report unremediated container: %+v", re.Leaked)
		}
	})

	for _, obsFault := range []string{"partial_inspect_fail", "partial_pid_observe_fail"} {
		t.Run(obsFault, func(t *testing.T) {
			h, mgr := newHarness(t, obsFault)
			req := baseCreateReq(h)
			req.RequireRecording = false
			_, err := mgr.Create(context.Background(), req)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodePartialCreationLeak {
				t.Fatalf("expected PARTIAL_CREATION_LEAK on %s, got %v", obsFault, err)
			}
			if !mgr.IsQuarantined(req.ProfileID) {
				t.Fatalf("%s must retain quarantine", obsFault)
			}
		})
	}

	t.Run("teardown_pid_observation_error_retains_quarantine", func(t *testing.T) {
		h, mgr := newHarness(t, "")
		ctx := context.Background()
		req := baseCreateReq(h)
		req.RequireRecording = false
		if _, err := mgr.Create(ctx, req); err != nil {
			t.Fatal(err)
		}
		mgr.pidObserver = func(uint64) (*PIDIdentity, error) {
			return nil, errors.New("procfs unavailable")
		}
		td, err := mgr.Teardown(ctx, req.CapsuleID)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTeardownIncomplete || td.Retired || td.PIDAbsent {
			t.Fatalf("expected TEARDOWN_INCOMPLETE with PIDAbsent=false, got td=%+v err=%v", td, err)
		}
		if !mgr.IsQuarantined(req.ProfileID) {
			t.Fatal("PID observation error on teardown must retain quarantine")
		}
	})

	t.Run("teardown_inventory_error_retains_quarantine", func(t *testing.T) {
		h, mgr := newHarness(t, "")
		ctx := context.Background()
		req := baseCreateReq(h)
		req.RequireRecording = false
		if _, err := mgr.Create(ctx, req); err != nil {
			t.Fatal(err)
		}
		mgr.cliEnv = append(mgr.cliEnv, "MV_DOCKER_FAKE_FAULT=ps_fail")
		td, err := mgr.Teardown(ctx, req.CapsuleID)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != CodeTeardownIncomplete || td.Retired || td.ContainerAbsent {
			t.Fatalf("expected TEARDOWN_INCOMPLETE with ContainerAbsent=false, got td=%+v err=%v", td, err)
		}
		if !mgr.IsQuarantined(req.ProfileID) {
			t.Fatal("inventory ps error on teardown must retain quarantine")
		}
	})
}

func TestUnownedCreateLabelsDoNotAuthorizeCompensation(t *testing.T) {
	h, mgr := newHarness(t, "mismatched_label")
	req := baseCreateReq(h)
	req.RequireRecording = false
	_, err := mgr.Create(context.Background(), req)
	var re *RefusalError
	if !errors.As(err, &re) || re.Code != CodeMismatchedContainer || !mgr.IsQuarantined(req.ProfileID) {
		t.Fatalf("expected mismatch with retained quarantine, got %v", err)
	}
	for _, call := range readFakeCalls(t, h) {
		if call[0] == "start" || call[0] == "stop" || call[0] == "rm" {
			t.Fatalf("unowned container was acted on: %v", call)
		}
	}
}

func TestMissingSecurityPostureFieldsRefuseAtEachInspection(t *testing.T) {
	for _, phase := range []string{"stopped", "running-1", "running-2"} {
		for _, field := range []string{"CapDropAll", "NoNewPrivileges"} {
			fault := "omit-" + phase + "-" + field
			t.Run(fault, func(t *testing.T) {
				h, mgr := newHarness(t, fault)
				configureIntegratedWitness(t, h, mgr)
				req := baseCreateReq(h)
				req.RequireRecording = false
				sess, err := mgr.Create(context.Background(), req)
				var re *RefusalError
				if sess != nil || !errors.As(err, &re) || re.Code != CodeMismatchedContainer ||
					!strings.Contains(re.Detail, "security posture") {
					t.Fatalf("expected explicit posture refusal, session=%v, err=%v", sess, err)
				}
				started := false
				for _, call := range readFakeCalls(t, h) {
					started = started || call[0] == "start"
					if call[0] == "exec" {
						t.Fatal("invalid posture allowed command dispatch")
					}
				}
				if started != (phase != "stopped") {
					t.Fatalf("start observed=%v for %s", started, phase)
				}
				db, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
				if err != nil || string(db) != "{}" || mgr.IsQuarantined(req.ProfileID) {
					t.Fatalf("owned allocation not retired: db=%s err=%v", db, err)
				}
			})
		}
	}
}

func TestTraceFailureAtEachLifecycleBoundaryRefusesAndChecksRetirement(t *testing.T) {
	for _, tc := range []struct {
		event string
		fail  int
		fault string
	}{
		{"command_started", 2, ""},
		{"command_finished", 3, ""},
		{"recording_stopped", 4, ""},
		{"command_finished", 3, "teardown_stop_and_rm_leak"},
	} {
		t.Run(tc.event+tc.fault, func(t *testing.T) {
			h, mgr := newHarness(t, tc.fault)
			req := baseCreateReq(h)
			ctx := context.Background()
			writes := 0
			mgr.TraceWriteHook = func(_ *os.File) error {
				writes++
				if writes == tc.fail {
					return fmt.Errorf("failed %s", tc.event)
				}
				return nil
			}
			sess, err := mgr.Create(ctx, req)
			if err != nil {
				t.Fatal(err)
			}
			sum, artifact, err := mgr.RunCommand(ctx, req.CapsuleID, CommandRequest{
				JobID: "job-trace", Argv: []string{"/bin/true"}, Cwd: "/profile", TimeoutMS: 2000,
			})
			if tc.event == "recording_stopped" {
				if err != nil {
					t.Fatal(err)
				}
				_, err = mgr.Teardown(ctx, req.CapsuleID)
			} else if sum != nil || artifact != nil {
				t.Fatalf("failed trace returned a successful command or artifact: %+v %+v", sum, artifact)
			}
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodeTraceDestinationInvalid || !strings.Contains(re.Detail, tc.event) {
				t.Fatalf("expected typed trace refusal for %s, got %v", tc.event, err)
			}
			if writes != tc.fail || sess.Recording != nil || sess.LastArtifact != nil {
				t.Fatalf("incomplete trace was retried or sealed: writes=%d record=%+v", writes, sess.Recording)
			}
			raw, err := os.ReadFile(sess.TracePath)
			if err != nil || bytes.Contains(raw, []byte(`"event":"`+tc.event+`"`)) ||
				bytes.Contains(raw, []byte(`"event":"recording_stopped"`)) {
				t.Fatalf("invalid trace unexpectedly completed: %v %s", err, raw)
			}
			dispatched := false
			for _, call := range readFakeCalls(t, h) {
				dispatched = dispatched || call[0] == "exec"
			}
			if dispatched != (tc.event != "command_started") {
				t.Fatalf("unexpected dispatch=%v for %s", dispatched, tc.event)
			}
			clean := tc.fault == ""
			td := sess.Teardown
			if td == nil || td.Retired != clean || td.QuarantineReleased != clean ||
				td.ContainerAbsent != clean || td.PIDAbsent != clean ||
				td.StateAbsent != clean || td.RAMDirAbsent != clean || mgr.IsQuarantined(req.ProfileID) == clean {
				t.Fatalf("custody does not match observed cleanup: %+v", td)
			}
			db, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
			if err != nil || (string(db) == "{}") != clean {
				t.Fatalf("unexpected fake inventory: %s %v", db, err)
			}
		})
	}
}

func TestTeardownPreservesContainerWhenCIDOrOwnershipDrifts(t *testing.T) {
	for field, value := range map[string]string{
		"Id": strings.Repeat("d", 64), "metaviewer.owner_id": "actor-foreign-other", "metaviewer.surface_id": "surface-different",
	} {
		t.Run(field, func(t *testing.T) {
			h, mgr := newHarness(t, "")
			req := baseCreateReq(h)
			req.RequireRecording = false
			ctx := context.Background()
			sess, err := mgr.Create(ctx, req)
			if err != nil {
				t.Fatal(err)
			}
			dbPath := filepath.Join(h.fakeState, "containers.json")
			raw, err := os.ReadFile(dbPath)
			if err != nil {
				t.Fatal(err)
			}
			var db map[string]map[string]any
			if err := json.Unmarshal(raw, &db); err != nil {
				t.Fatal(err)
			}
			target := db[sess.Binding.CID]
			if strings.HasPrefix(field, "metaviewer.") {
				target = target["Labels"].(map[string]any)
			}
			target[field] = value
			tampered, err := json.Marshal(db)
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(dbPath, tampered, 0600); err != nil {
				t.Fatal(err)
			}
			td, err := mgr.Teardown(ctx, req.CapsuleID)
			var re *RefusalError
			if !errors.As(err, &re) || re.Code != CodeTeardownIncomplete || td == nil || td.Retired ||
				!mgr.IsQuarantined(req.ProfileID) {
				t.Fatalf("expected teardown hold on ownership drift: td=%+v err=%v", td, err)
			}
			for _, call := range readFakeCalls(t, h) {
				if call[0] == "stop" || call[0] == "rm" {
					t.Fatalf("drifted container was acted on: %v", call)
				}
			}
			after, err := os.ReadFile(dbPath)
			if err != nil || !bytes.Equal(tampered, after) || td.StateAbsent || td.RAMDirAbsent {
				t.Fatalf("foreign or unresolved resources changed: td=%+v err=%v", td, err)
			}
		})
	}
}

func TestTeardownRechecksOwnershipAfterStopBeforeRemove(t *testing.T) {
	h, mgr := newHarness(t, "owner_drift_after_stop")
	ctx := context.Background()
	req := baseCreateReq(h)
	req.RequireRecording = false
	if _, err := mgr.Create(ctx, req); err != nil {
		t.Fatal(err)
	}
	td, err := mgr.Teardown(ctx, req.CapsuleID)
	var re *RefusalError
	if !errors.As(err, &re) || re.Code != CodeTeardownIncomplete || td.Retired ||
		td.StateAbsent || !mgr.IsQuarantined(req.ProfileID) {
		t.Fatalf("expected custody hold after stop: td=%+v err=%v", td, err)
	}
	stopped := false
	for _, call := range readFakeCalls(t, h) {
		stopped = stopped || call[0] == "stop"
		if call[0] == "rm" {
			t.Fatal("container removed without current ownership")
		}
	}
	db, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
	if err != nil || !stopped || !bytes.Contains(db, []byte("actor-foreign-after-stop")) {
		t.Fatalf("ownership-change contrast did not run: stopped=%v db=%s err=%v", stopped, db, err)
	}
}

func TestPartialCreationPreservesReservationWhenPIDAppearsAfterRemove(t *testing.T) {
	h, mgr := newHarness(t, "partial_crash")
	req := baseCreateReq(h)
	req.RequireRecording = false
	var observations []bool
	mgr.pidObserver = func(pid uint64) (*PIDIdentity, error) {
		removed := false
		for _, call := range readFakeCalls(t, h) {
			removed = removed || call[0] == "rm"
		}
		observations = append(observations, removed)
		if removed {
			return &PIDIdentity{PID: pid, StartTicks: 827221}, nil
		}
		return nil, nil
	}
	_, err := mgr.Create(context.Background(), req)
	var re *RefusalError
	if !errors.As(err, &re) || re.Code != CodePartialCreationLeak || !mgr.IsQuarantined(req.ProfileID) {
		t.Fatalf("expected partial creation hold, got %v", err)
	}
	if len(observations) != 2 || observations[0] || !observations[1] {
		t.Fatalf("observer did not contrast before and after removal: %v", observations)
	}
	db, err := os.ReadFile(filepath.Join(h.fakeState, "containers.json"))
	if err != nil || string(db) != "{}" {
		t.Fatalf("container removal was not shown: %s %v", db, err)
	}
	var unresolvedProcess bool
	for _, item := range re.Leaked {
		unresolvedProcess = unresolvedProcess || item.ResourceKind == "process" && !item.Remediated && item.RetainedQuarantine
	}
	if !unresolvedProcess {
		t.Fatalf("late PID observation missing from leak evidence: %+v", re.Leaked)
	}
	if _, err := os.Stat(filepath.Join(h.ramDir, "srf-dk-"+req.ProfileID)); err != nil {
		t.Fatalf("unresolved attempt lost RAM custody path: %v", err)
	}
	req.AttemptID = strings.Repeat("b", 32)
	if _, err := mgr.Create(context.Background(), req); !errors.As(err, &re) || re.Code != CodeProfileQuarantined {
		t.Fatalf("retry entered unresolved reservation: %v", err)
	}
}

func TestStaleRenameAndIncompleteExchangeProvenanceRefuse(t *testing.T) {
	h, mgr := newHarness(t, "")
	req := baseCreateReq(h)
	req.RequireRecording = false
	ctx := context.Background()
	if _, err := mgr.Create(ctx, req); err != nil {
		t.Fatal(err)
	}
	defer mgr.Teardown(ctx, req.CapsuleID)
	stale := filepath.Join(h.exchange, "z-stale.txt")
	out := filepath.Join(h.exchange, "out.txt")
	if err := os.WriteFile(stale, []byte("prior job"), 0600); err != nil {
		t.Fatal(err)
	}
	spec := CommandRequest{
		JobID: "job-rename", Argv: []string{"/bin/mv", "z-stale.txt", "out.txt"},
		Cwd: "/profile/exchange", TimeoutMS: 2000, ExpectedArtifactRelpath: "out.txt",
	}
	var re *RefusalError
	if _, art, err := mgr.RunCommand(ctx, req.CapsuleID, spec); !errors.As(err, &re) || re.Code != CodeArtifactMismatch || art != nil {
		t.Fatalf("expected stale inode refusal below scan cap, art=%+v err=%v", art, err)
	}
	if err := os.Rename(out, stale); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 256; i++ {
		if err := os.WriteFile(filepath.Join(h.exchange, fmt.Sprintf("a-%03d", i)), nil, 0600); err != nil {
			t.Fatal(err)
		}
	}
	countExec := func() int {
		n := 0
		for _, call := range readFakeCalls(t, h) {
			if call[0] == "exec" {
				n++
			}
		}
		return n
	}
	before := countExec()
	if _, _, err := mgr.RunCommand(ctx, req.CapsuleID, spec); !errors.As(err, &re) || re.Code != CodeArtifactMismatch ||
		!strings.Contains(re.Detail, "entry limit") {
		t.Fatalf("expected incomplete provenance refusal, got %v", err)
	}
	still, err := os.ReadFile(stale)
	if countExec() != before || err != nil || string(still) != "prior job" {
		t.Fatalf("incomplete scan dispatched or changed stale source: %s %v", still, err)
	}
	if _, err := os.Stat(out); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("incomplete scan did not preserve output absence: %v", err)
	}
	if err := os.Remove(filepath.Join(h.exchange, "a-000")); err != nil {
		t.Fatal(err)
	}
	spec.JobID = "job-at-limit"
	spec.Argv = []string{"/usr/bin/touch", "out.txt"}
	_, artifact, err := mgr.RunCommand(ctx, req.CapsuleID, spec)
	if err != nil || artifact == nil || artifact.JobID != spec.JobID {
		t.Fatalf("complete scan at bound did not attribute new file, art=%+v err=%v", artifact, err)
	}
}

func TestMidSessionFullBindingDriftRefusedBeforeCommand(t *testing.T) {
	cases := []struct {
		name   string
		mutate func(rec map[string]any)
	}{
		{"start_ticks", func(rec map[string]any) { rec["StartTicks"] = 999999 }},
		{"image", func(rec map[string]any) { rec["Image"] = "sha256:" + strings.Repeat("9", 64) }},
		{"network", func(rec map[string]any) { rec["NetworkMode"] = "host" }},
		{"additional-network", func(rec map[string]any) { rec["ExtraNetworks"] = map[string]any{"other": map[string]any{}} }},
		{"readonly_rootfs", func(rec map[string]any) { rec["ReadonlyRootfs"] = false }},
		{"mount_source", func(rec map[string]any) {
			rec["Mounts"] = []map[string]any{{"Source": "/tmp", "Destination": "/profile", "RW": true}}
		}},
		{"extra_label", func(rec map[string]any) {
			lbls := rec["Labels"].(map[string]any)
			lbls["metaviewer.injected"] = "bad"
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			h, mgr := newHarness(t, "")
			ctx := context.Background()
			req := baseCreateReq(h)
			req.RequireRecording = false
			sess, err := mgr.Create(ctx, req)
			if err != nil {
				t.Fatal(err)
			}
			dbFile := filepath.Join(h.fakeState, "containers.json")
			raw, err := os.ReadFile(dbFile)
			if err != nil {
				t.Fatal(err)
			}
			var db map[string]map[string]any
			if err := json.Unmarshal(raw, &db); err != nil {
				t.Fatal(err)
			}
			tc.mutate(db[sess.Binding.CID])
			updated, _ := json.Marshal(db)
			if err := os.WriteFile(dbFile, updated, 0600); err != nil {
				t.Fatal(err)
			}
			_, _, runErr := mgr.RunCommand(ctx, req.CapsuleID, CommandRequest{
				JobID:     "job-drift-check",
				Argv:      []string{"/bin/true"},
				Cwd:       "/profile",
				TimeoutMS: 2000,
			})
			var re *RefusalError
			if !errors.As(runErr, &re) || re.Code != CodeMismatchedContainer {
				t.Fatalf("expected MISMATCHED_CONTAINER on %s drift, got %v", tc.name, runErr)
			}
		})
	}
}

func TestBoundedArgvCwdEnvStaleArtifactAndExchangeReplacementControls(t *testing.T) {
	h, mgr := newHarness(t, "")
	ctx := context.Background()
	req := baseCreateReq(h)
	sess, err := mgr.Create(ctx, req)
	if err != nil {
		t.Fatal(err)
	}
	defer mgr.Teardown(ctx, req.CapsuleID)

	badSpecs := []struct {
		spec CommandRequest
		code string
	}{
		{CommandRequest{JobID: "job-bad-1", Argv: nil, Cwd: "/profile", TimeoutMS: 1000}, CodeInvalidArgv},
		{CommandRequest{JobID: "job-bad-2", Argv: []string{"python3"}, Cwd: "/profile", TimeoutMS: 1000}, CodeInvalidArgv},
		{CommandRequest{JobID: "job-bad-3", Argv: []string{"/bin/echo", "a\x00b"}, Cwd: "/profile", TimeoutMS: 1000}, CodeInvalidArgv},
		{CommandRequest{JobID: "job-bad-4", Argv: []string{"/bin/echo"}, Cwd: "/etc", TimeoutMS: 1000}, CodeInvalidCwd},
		{CommandRequest{JobID: "job-bad-5", Argv: []string{"/bin/echo"}, Cwd: "/profile/../etc", TimeoutMS: 1000}, CodeInvalidCwd},
		{CommandRequest{JobID: "job-bad-6", Argv: []string{"/bin/echo"}, Cwd: "exchange", TimeoutMS: 1000}, CodeInvalidCwd},
		{CommandRequest{JobID: "job-bad-7", Argv: []string{"/bin/echo"}, Cwd: "/profile", Env: map[string]string{"LD_PRELOAD": "/x.so"}, TimeoutMS: 1000}, CodeInvalidEnv},
		{CommandRequest{JobID: "job-bad-8", Argv: []string{"/bin/echo"}, Cwd: "/profile", Env: map[string]string{"DOCKER_HOST": "unix:///var/run/docker.sock"}, TimeoutMS: 1000}, CodeInvalidEnv},
	}
	for _, tc := range badSpecs {
		_, _, err := mgr.RunCommand(ctx, sess.Binding.CapsuleID, tc.spec)
		var re *RefusalError
		if !errors.As(err, &re) || re.Code != tc.code {
			t.Fatalf("spec %+v: want %s, got %v", tc.spec, tc.code, err)
		}
	}

	// Symlink artifact escape must be refused.
	outside := filepath.Join(h.root, "outside.txt")
	_ = os.WriteFile(outside, []byte("secret"), 0600)
	_ = os.Symlink(outside, filepath.Join(h.exchange, "sym.txt"))
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID:                   "job-sym-1",
		Argv:                    []string{"/bin/true"},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               2000,
		ExpectedArtifactRelpath: "sym.txt",
	})
	var re *RefusalError
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on symlink artifact, got %v", err)
	}

	// Pre-existing stale artifact on a no-op command must be refused!
	stalePath := filepath.Join(h.exchange, "stale.txt")
	if err := os.WriteFile(stalePath, []byte("stale-preexisting\n"), 0600); err != nil {
		t.Fatal(err)
	}
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID:                   "job-stale-1",
		Argv:                    []string{"/bin/true"},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               2000,
		ExpectedArtifactRelpath: "stale.txt",
	})
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on stale pre-existing artifact, got %v", err)
	}

	// Prior job artifact cannot be re-claimed by a subsequent no-op job!
	_, art1, err := mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID: "job-prod-1",
		Argv: []string{
			"/usr/bin/python3", "-c",
			"from pathlib import Path; Path('job1.txt').write_text('fresh\\n')",
		},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               5000,
		ExpectedArtifactRelpath: "job1.txt",
	})
	if err != nil || art1 == nil || art1.JobID != "job-prod-1" {
		t.Fatalf("expected job-prod-1 artifact, got art=%+v err=%v", art1, err)
	}
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID:                   "job-prod-2-noop",
		Argv:                    []string{"/bin/true"},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               2000,
		ExpectedArtifactRelpath: "job1.txt",
	})
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on reused prior-job artifact, got %v", err)
	}

	// Exchange directory inode replacement (pre-command and mid-command) must be refused!
	oldEx := h.exchange + "-bak"
	if err := os.Rename(h.exchange, oldEx); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(h.exchange, 0700); err != nil {
		t.Fatal(err)
	}
	_ = os.Chmod(h.exchange, 0700)
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID: "job-ex-replaced-pre",
		Argv: []string{
			"/usr/bin/python3", "-c",
			"from pathlib import Path; Path('out.txt').write_text('x\\n')",
		},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               3000,
		ExpectedArtifactRelpath: "out.txt",
	})
	_ = os.RemoveAll(h.exchange)
	_ = os.Rename(oldEx, h.exchange)
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on replaced exchange dir, got %v", err)
	}

	// Mid-command exchange directory replacement before host artifact read must also be refused!
	swapScript := filepath.Join(h.root, "swap_ex.py")
	scriptBody := "from pathlib import Path\n" +
		"ex = Path(" + strconvQuote(h.exchange) + ")\n" +
		"bak = Path(" + strconvQuote(h.exchange+"-midbak") + ")\n" +
		"ex.rename(bak)\n" +
		"ex.mkdir(mode=0o700)\n" +
		"ex.chmod(0o700)\n" +
		"(ex / 'forged.txt').write_text('forged\\n')\n"
	if err := os.WriteFile(swapScript, []byte(scriptBody), 0600); err != nil {
		t.Fatal(err)
	}
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID:                   "job-ex-replaced-mid",
		Argv:                    []string{"/usr/bin/python3", swapScript},
		Cwd:                     "/profile",
		TimeoutMS:               3000,
		ExpectedArtifactRelpath: "forged.txt",
	})
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on mid-command replaced exchange dir, got %v", err)
	}
	// Restore original exchange dir and verify a failing command cannot claim an artifact.
	_ = os.RemoveAll(h.exchange)
	_ = os.Rename(h.exchange+"-midbak", h.exchange)
	_, _, err = mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
		JobID: "job-nonzero-art",
		Argv: []string{
			"/usr/bin/python3", "-c",
			"from pathlib import Path; Path('bad.txt').write_text('partial\\n'); raise SystemExit(3)",
		},
		Cwd:                     "/profile/exchange",
		TimeoutMS:               3000,
		ExpectedArtifactRelpath: "bad.txt",
	})
	if !errors.As(err, &re) || re.Code != CodeArtifactMismatch {
		t.Fatalf("expected ARTIFACT_MISMATCH on non-zero exit command, got %v", err)
	}
}

func strconvQuote(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

func TestCommandCancellationInsideUnsharePIDNamespace(t *testing.T) {
	if os.Getenv("MV_IN_UNSHARE_PIDNS") == "1" {
		for _, fault := range []string{"", "exec_wrapper_drop_payload", "trace_cancel"} {
			h, mgr := newHarness(t, fault)
			ctx := context.Background()
			req := baseCreateReq(h)
			sess, err := mgr.Create(ctx, req)
			if err != nil {
				t.Fatalf("Create in pidns (%q): %v", fault, err)
			}
			traceWrites := 0
			if fault == "trace_cancel" {
				mgr.TraceWriteHook = func(_ *os.File) error {
					traceWrites++
					if traceWrites == 2 {
						return errors.New("simulated command_cancelled write failure")
					}
					return nil
				}
			}
			payloadArgv := []string{"/bin/sleep", "30"}
			if fault == "exec_wrapper_drop_payload" {
				payloadArgv = []string{
					"/usr/bin/python3", "-c",
					"import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)",
				}
			}
			type res struct {
				sum *CommandSummary
				err error
			}
			ch := make(chan res, 1)
			go func() {
				sum, _, rErr := mgr.RunCommand(ctx, sess.Binding.CapsuleID, CommandRequest{
					JobID:     "job-cancel-ns",
					Argv:      payloadArgv,
					Cwd:       "/profile",
					TimeoutMS: 10000,
				})
				ch <- res{sum, rErr}
			}()

			lastExecFile := filepath.Join(h.fakeState, "last_exec_pid.json")
			deadline := time.Now().Add(3 * time.Second)
			cancelled := false
			for time.Now().Before(deadline) {
				if _, stErr := os.Stat(lastExecFile); stErr == nil {
					if err := mgr.CancelCommand(sess.Binding.CapsuleID, "job-cancel-ns"); err == nil {
						cancelled = true
						break
					}
				}
				time.Sleep(20 * time.Millisecond)
			}
			if !cancelled {
				t.Fatalf("failed to issue CancelCommand while payload was running (%q)", fault)
			}
			out := <-ch
			if fault == "trace_cancel" {
				var re *RefusalError
				if !errors.As(out.err, &re) || re.Code != CodeTraceDestinationInvalid || out.sum != nil ||
					traceWrites != 2 || sess.Recording != nil || sess.Teardown == nil || !sess.Teardown.Retired {
					t.Fatalf("failed cancellation event escaped as success: result=%+v session=%+v", out, sess)
				}
				raw, err := os.ReadFile(lastExecFile)
				if err != nil {
					t.Fatal(err)
				}
				var observed struct {
					PIDIdentity
					Wrapper PIDIdentity `json:"wrapper_pid"`
				}
				if err := json.Unmarshal(raw, &observed); err != nil {
					t.Fatal(err)
				}
				if observed.PID == 0 || observed.StartTicks == 0 || observed.PID == observed.Wrapper.PID ||
					observed.Wrapper.PID == 0 || observed.Wrapper.StartTicks == 0 {
					t.Fatalf("invalid independently recorded process identities: %+v", observed)
				}
				for _, identity := range []PIDIdentity{observed.PIDIdentity, observed.Wrapper} {
					if alive, err := ReadProcPID(identity.PID); err != nil || (alive != nil && *alive == identity) {
						t.Fatalf("process retirement unverified for %+v: %+v %v", identity, alive, err)
					}
				}
				trace, err := os.ReadFile(sess.TracePath)
				if err != nil || bytes.Contains(trace, []byte("command_cancelled")) || bytes.Contains(trace, []byte("recording_stopped")) {
					t.Fatalf("incomplete trace sealed: %v %s", err, trace)
				}
				continue
			}
			if out.err != nil || out.sum == nil || out.sum.Cause != "cancel" || out.sum.ExecPID == nil || out.sum.WrapperPID == nil {
				t.Fatalf("unexpected cancel result (%q): sum=%+v err=%v", fault, out.sum, out.err)
			}
			if out.sum.ExecPID.PID == out.sum.WrapperPID.PID {
				t.Fatalf("expected separately recorded payload PID != wrapper PID (%q): payload=%+v wrapper=%+v", fault, out.sum.ExecPID, out.sum.WrapperPID)
			}
			// Verify BOTH separately recorded payload PID and CLI wrapper PID are retired in /proc inside isolated PID namespace.
			if alivePayload, _ := ReadProcPID(out.sum.ExecPID.PID); alivePayload != nil && *alivePayload == *out.sum.ExecPID {
				t.Fatalf("cancelled payload process still alive (%q): %+v", fault, alivePayload)
			}
			if aliveWrapper, _ := ReadProcPID(out.sum.WrapperPID.PID); aliveWrapper != nil && *aliveWrapper == *out.sum.WrapperPID {
				t.Fatalf("cancelled wrapper process still alive (%q): %+v", fault, aliveWrapper)
			}
			td, err := mgr.Teardown(ctx, sess.Binding.CapsuleID)
			if err != nil || !td.Retired {
				t.Fatalf("Teardown after cancel (%q): td=%+v err=%v", fault, td, err)
			}
		}
		return
	}

	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command("unshare", "-Urpf", "--mount-proc", exe, "-test.run=^TestCommandCancellationInsideUnsharePIDNamespace$")
	cmd.Env = append(os.Environ(), "MV_IN_UNSHARE_PIDNS=1")
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("unshare cancellation test failed: %v\n%s", err, string(out))
	}
}
