package dockermanaged

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"syscall"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const QualificationSchema = "docker_capsule_qualification/v1"

const refusedBeforeReservation = "refused_before_reservation"

type QualificationRequest struct {
	Schema          string                         `json:"schema"`
	QualificationID string                         `json:"qualification_id"`
	CaseID          string                         `json:"case_id"`
	Phase           string                         `json:"phase"`
	Case            string                         `json:"case"`
	Retry           int                            `json:"retry"`
	Profiles        int                            `json:"profiles"`
	Memory          *uint64                        `json:"memory_max_bytes"`
	Swap            uint64                         `json:"memory_swap_max_bytes"`
	Pids            uint64                         `json:"pids_max"`
	Perception      int                            `json:"perception_level"`
	Network         string                         `json:"network_policy"`
	Boundary        dockercapsule.RecoveryBoundary `json:"boundary"`
}

type QualificationConfig struct {
	Root, Docker, Image, VolumeImage, EgressURL, Witness, LedgerScript, LedgerRoot string
	MeasurementRoot                                                                string
	PIDBudget                                                                      uint64
	OfflineTelemetry, FakeState                                                    string
}

type QualificationReceipt struct {
	Schema          string          `json:"schema"`
	QualificationID string          `json:"qualification_id"`
	CaseID          string          `json:"case_id"`
	Phase           string          `json:"phase"`
	Retry           int             `json:"retry"`
	Status          string          `json:"status"`
	Cleanup         string          `json:"cleanup_state"`
	Uncapped        *bool           `json:"uncapped_observed"`
	Residuals       *int            `json:"residual_count"`
	Checks          map[string]bool `json:"checks"`
	Measurements    map[string]any  `json:"measurements,omitempty"`
	Error           string          `json:"error,omitempty"`
}

type qualificationCase struct {
	config  QualificationConfig
	request QualificationRequest
	root    string
	manager *Manager
	ledger  *PythonLedger
}

var qualificationID = regexp.MustCompile(`^[0-9a-f]{32}$`)

func RunQualificationCase(ctx context.Context, cfg QualificationConfig, req QualificationRequest, child bool) QualificationReceipt {
	report := QualificationReceipt{
		Schema: QualificationSchema, QualificationID: req.QualificationID, CaseID: req.CaseID,
		Phase: req.Phase, Retry: req.Retry, Status: "stopped", Cleanup: "held_unknown",
		Checks: make(map[string]bool), Measurements: make(map[string]any),
	}
	q, err := openQualification(cfg, req, child)
	if err == nil {
		var status, cleanup string
		status, cleanup, err = q.run(ctx, child, &report)
		if err == nil || cleanup == refusedBeforeReservation {
			uncapped, residuals := false, 0
			report.Status, report.Cleanup = status, cleanup
			report.Uncapped, report.Residuals = &uncapped, &residuals
		}
	}
	if err != nil {
		report.Error = err.Error()
	}
	return report
}

func openQualification(cfg QualificationConfig, req QualificationRequest, child bool) (*qualificationCase, error) {
	baseline := req.Phase == "L0" && req.Case == "baseline"
	if req.Schema != QualificationSchema || !qualificationID.MatchString(req.QualificationID) ||
		!qualificationID.MatchString(req.CaseID) || req.Retry < 0 || req.Retry > 2 ||
		req.Profiles < 1 || (req.Phase != "L5" && req.Profiles != 1) || req.Pids == 0 ||
		req.Perception != 0 || req.Swap != 0 || (req.Memory == nil) != (baseline || (req.Phase == "L2" && req.Case == "missing_caps")) {
		return nil, errors.New("invalid qualification request")
	}
	if req.Phase == "L0" && !baseline && req.Case != "owned-probe" {
		return nil, errors.New("unknown L0 qualification case")
	}
	if req.Memory != nil && dockercapsule.ValidateResourceCaps(dockercapsule.ResourceCaps{MemoryMaxBytes: *req.Memory, PidsMax: req.Pids}) != nil {
		return nil, errors.New("invalid qualification caps")
	}
	measurement := req.Phase == measurementPhase
	if measurement != (cfg.MeasurementRoot != "") ||
		(measurement && (cfg.FakeState != "" || req.Case != "lifecycle")) {
		return nil, errors.New("measurement requires an explicit live measurement root and lifecycle case")
	}
	bridge := (req.Phase == "L2" || req.Phase == "L4") && req.Case == "default-bridge"
	if bridge || (req.Phase == "L2" && req.Case == "none-no-egress") {
		probe, err := url.ParseRequestURI(cfg.EgressURL)
		if err != nil || (probe.Scheme != "http" && probe.Scheme != "https") ||
			probe.Hostname() == "" || probe.User != nil {
			return nil, errors.New("egress qualification requires a credential-free HTTP(S) endpoint")
		}
	}
	if bridge && req.Network != "" {
		return nil, errors.New("default bridge qualification requires omitted network policy")
	}
	if !bridge && req.Network != dockercapsule.NetworkNone && !(measurement && req.Network == "") {
		return nil, errors.New("this case requires explicit network none")
	}
	if req.Phase == "L3" {
		if req.Boundary < dockercapsule.BoundaryB1 || req.Boundary > dockercapsule.BoundaryB8 || req.Case != string(req.Boundary) {
			return nil, errors.New("invalid crash checkpoint")
		}
	} else if child || req.Boundary != "" {
		return nil, errors.New("crash checkpoints are only available in L3")
	}
	if (cfg.FakeState == "") != (cfg.OfflineTelemetry == "") {
		return nil, errors.New("fake Docker and fixture telemetry must be configured together")
	}
	if err := checkPrivateDir(cfg.Root); err != nil {
		return nil, err
	}
	root := filepath.Join(cfg.Root, req.CaseID+"-"+strconv.Itoa(req.Retry))
	if !child {
		if err := os.Mkdir(root, 0700); err != nil {
			return nil, err
		}
		for _, name := range []string{"state", "ram"} {
			if err := os.Mkdir(filepath.Join(root, name), 0700); err != nil {
				return nil, err
			}
		}
	}
	q := &qualificationCase{config: cfg, request: req, root: root}
	ledger, err := NewPythonLedger(PythonLedgerConfig{
		Root: cfg.LedgerRoot, ProfileRoot: filepath.Join(cfg.Root, "profiles"),
		Script: cfg.LedgerScript, PIDBudget: cfg.PIDBudget,
	})
	if err != nil {
		return nil, err
	}
	q.ledger = ledger
	var env []string
	if cfg.FakeState != "" {
		ledger.offlineTelemetry = cfg.OfflineTelemetry
		env = []string{"MV_DOCKER_FAKE_STATE=" + cfg.FakeState, "MV_DOCKER_FAKE_QUALIFICATION=1",
			"MV_DOCKER_FAKE_VOLUME_IMAGE=" + cfg.VolumeImage}
	}
	m, err := NewManager(DefaultCapability("aarch64"), cfg.Docker, filepath.Join(root, "state"), filepath.Join(root, "ram"),
		env, CapsuleConfig{Ledger: ledger, WitnessScript: cfg.Witness})
	if err != nil {
		return nil, err
	}
	q.manager = m
	if cfg.FakeState != "" {
		q.bindFakeObservers()
	}
	return q, nil
}

func (q *qualificationCase) spec(index int, child bool) (CreateRequest, error) {
	digest := sha256Hex([]byte(fmt.Sprintf("%s/%d", q.root, index)))[:32]
	profile := "qual-" + digest
	payload := filepath.Join(q.ledger.config.ProfileRoot, profile)
	exchange := filepath.Join(payload, "exchange")
	if !child {
		for _, path := range []string{payload, exchange} {
			if err := os.Mkdir(path, 0700); err != nil {
				return CreateRequest{}, err
			}
		}
	}
	req := CreateRequest{
		AttemptID: digest, CapsuleID: "capsule-" + digest, SurfaceID: "surface-" + digest,
		ProfileID: profile, OwnerID: "actor-qualification", Generation: 1, ImageID: q.config.Image,
		ExchangeDir: exchange, NetworkPolicy: q.request.Network,
	}
	if q.request.Memory != nil {
		req.ResourceCaps = dockercapsule.ResourceCaps{MemoryMaxBytes: *q.request.Memory, PidsMax: q.request.Pids}
	}
	return req, nil
}

func (q *qualificationCase) run(ctx context.Context, child bool, report *QualificationReceipt) (string, string, error) {
	if q.request.Phase == "L0" && q.request.Case == "baseline" {
		if err := q.ledger.CheckPSI(ctx); err != nil {
			if errors.Is(err, dockercapsule.ErrPSIPressureExceeded) {
				return "stopped", refusedBeforeReservation, err
			}
			return "", "", err
		}
	}
	req, err := q.spec(0, child)
	if err != nil {
		return "", "", err
	}
	switch q.request.Phase {
	case "L0":
		if q.request.Case == "owned-probe" {
			return q.lifecycle(ctx, req, report)
		}
		if err := q.witnessControl(ctx, req, false, report); err != nil {
			return "", "", err
		}
		report.Measurements["pid_budget"] = q.config.PIDBudget
		report.Measurements["baseline_residuals"] = 0
		return "pass", "released_never_allocated", nil
	case "L1", "L4", "L5", measurementPhase:
		return q.lifecycle(ctx, req, report)
	case "L2":
		if q.request.Case == "default-bridge" || q.request.Case == "none-no-egress" {
			return q.lifecycle(ctx, req, report)
		}
		if err := q.negative(ctx, req, report); err != nil {
			return "", "", err
		}
		return "pass", "released_never_allocated", nil
	case "L3":
		return q.crash(ctx, req, child, report)
	default:
		return "", "", errors.New("unknown qualification phase")
	}
}

func (q *qualificationCase) lifecycle(ctx context.Context, req CreateRequest, report *QualificationReceipt) (status, cleanup string, err error) {
	m := q.manager
	if q.request.Phase == measurementPhase {
		m.measurement, err = openMeasurement(q.config.MeasurementRoot, req)
		if err != nil {
			return "", "", err
		}
		defer func() { err = errors.Join(err, m.measurement.finish()) }()
		m.measurement.mark("create")
		report.Measurements["attempt_id"] = req.AttemptID
		report.Measurements["capsule_id"] = req.CapsuleID
	}
	var sessions []*ManagedSession
	defer func() {
		order := make([]int, 0, len(sessions))
		interleave := q.request.Phase == "L5" && strings.HasSuffix(q.request.Case, "-round-2")
		for i := range sessions {
			index := i
			if interleave {
				index = i / 2
				if i%2 != 0 {
					index = len(sessions) - 1 - index
				}
			}
			order = append(order, index)
			session := sessions[index]
			summary, teardownErr := m.Teardown(context.WithoutCancel(ctx), session.Binding.CapsuleID)
			if teardownErr != nil || summary == nil || !summary.Retired || !session.ledgerReleased || session.witnessProof == nil {
				err = errors.Join(err, errors.New("qualification cleanup unproven"), teardownErr)
				continue
			}
			m.measurement.mark("retire")
			sealDone := m.measurement.span("seal_evidence")
			sealed, sealErr := m.SealAttempt(session)
			if sealErr == nil {
				sealErr = writeAtomicPrivate(filepath.Join(q.root, session.Binding.AttemptID+".json"), sealed.JSON)
			}
			sealDone()
			if sealErr != nil {
				err = errors.Join(err, sealErr)
			}
		}
		if q.request.Phase == "L5" {
			report.Measurements["teardown_order"] = order
		}
		if err == nil {
			for _, check := range []string{"retirement", "w0", "ledger_release", "evidence"} {
				report.Checks[check] = true
			}
		}
	}()
	profiles := make([]string, 0, q.request.Profiles)
	var oomTotal uint64
	for i := 0; i < q.request.Profiles; i++ {
		if i > 0 {
			req, err = q.spec(i, false)
			if err != nil {
				return "", "", err
			}
		}
		wire, marshalErr := json.Marshal(req.runSpec())
		if marshalErr != nil {
			return "", "", marshalErr
		}
		session, createErr := m.CreateRunSpec(ctx, wire)
		if createErr != nil {
			var refusal *LedgerRefusal
			if q.request.Phase == "L5" && errors.As(createErr, &refusal) &&
				(refusal.Code == "PID_CAPACITY_EXCEEDED" || refusal.Code == "CAPACITY_BELOW_FLOOR") {
				return "ledger_refused", releaseState(len(sessions)), nil
			}
			var managed *RefusalError
			if errors.As(createErr, &managed) && managed.Code == dockercapsule.ErrPSIPressureExceeded.Error() {
				if q.request.Phase == "L5" {
					return "psi_refused", releaseState(len(sessions)), nil
				}
				if len(sessions) == 0 {
					return "stopped", refusedBeforeReservation, createErr
				}
			}
			return "", "", createErr
		}
		sessions = append(sessions, session)
		profiles = append(profiles, req.ProfileID)
	}
	if q.request.Phase == "L0" {
		// CreateRunSpec already sampled the running capsule's bound PID, cgroup
		// limits, and loopback-only proc inventory before returning the session.
		report.Measurements["owned_probe"] = sessions[0].capProof
		for _, check := range []string{"configured_caps", "kernel_caps", "network_lo_only", "rootful_readability"} {
			report.Checks[check] = true
		}
		return "pass", "retired", nil
	}
	bridge := q.request.Case == "default-bridge"
	isolated := q.request.Case == "none-no-egress"
	for _, s := range sessions {
		argv := []string{"/bin/true"}
		if bridge || isolated {
			argv = []string{"/usr/bin/curl", "--fail", "--silent", "--show-error", "--output", "/dev/null",
				"--noproxy", "*", "--max-time", "5", "--", q.config.EgressURL}
		}
		m.measurement.mark("work_start")
		workDone := m.measurement.span("command_and_capture")
		result, _, commandErr := m.RunCommand(ctx, s.Binding.CapsuleID, CommandRequest{
			JobID: "job-qualification", Argv: argv, Cwd: "/profile", TimeoutMS: 10000,
		})
		workDone()
		m.measurement.mark("work_end")
		if result != nil && result.Cause == "timeout" {
			return "infra_retryable", "retired", nil
		}
		if commandErr != nil || result == nil || result.ExitCode == nil ||
			!result.OutputComplete || s.capProof.ResourceCaps.MemorySwapMaxBytes != 0 {
			return "", "", errors.Join(errors.New("qualification command or caps unproven"), commandErr)
		}
		exit := *result.ExitCode
		if (!isolated && exit != 0) || (isolated && exit != 7) {
			return "", "", fmt.Errorf("qualification command exited with unexpected status %d", exit)
		}
		report.Measurements["kernel_caps"] = s.capProof.ResourceCaps
		if q.request.Phase == "L5" {
			oom, err := q.oomKills(s.capProof)
			if err != nil {
				return "", "", err
			}
			oomTotal += oom
		}
	}
	report.Measurements["profiles"] = profiles
	report.Checks["configured_caps"], report.Checks["kernel_caps"], report.Checks["argv_receipt"] = true, true, true
	if bridge {
		report.Checks["default_bridge"] = sessions[0].Binding.networkPolicy == dockercapsule.NetworkBridge
		report.Checks["egress"] = true
	} else if q.request.Phase == measurementPhase {
		report.Checks["network_policy"] = sessions[0].Binding.networkPolicy == m.measurement.network
	} else {
		report.Checks["network_lo_only"] = true
		if isolated {
			report.Checks["none_no_egress"] = true
		}
	}
	if q.request.Phase == "L5" {
		report.Measurements["oom_kill"] = oomTotal
		if oomTotal > 0 {
			return "c01_regressed", "retired", nil
		}
		report.Checks["medicion_c01"], report.Checks["medicion_c03"] = true, true
		report.Checks["no_oom"], report.Checks["distinct_profiles"] = true, true
	}
	return "pass", "retired", nil
}

func releaseState(sessions int) string {
	if sessions == 0 {
		return "released_never_allocated"
	}
	return "retired"
}

func (q *qualificationCase) oomKills(proof dockercapsule.KernelCapProof) (uint64, error) {
	if q.config.FakeState != "" {
		record, err := q.fakeContainer(proof.CID)
		if err != nil || record.Kernel.OOMKills == nil {
			return 0, errors.Join(errors.New("fake memory.events is unproven"), err)
		}
		return *record.Kernel.OOMKills, nil
	}
	raw, err := os.ReadFile(filepath.Join("/sys/fs/cgroup", proof.Scope, "memory.events"))
	if err != nil {
		return 0, err
	}
	for _, line := range strings.Split(string(raw), "\n") {
		fields := strings.Fields(line)
		if len(fields) == 2 && fields[0] == "oom_kill" {
			return strconv.ParseUint(fields[1], 10, 64)
		}
	}
	return 0, errors.New("memory.events has no oom_kill counter")
}

func (q *qualificationCase) crash(ctx context.Context, req CreateRequest, child bool, report *QualificationReceipt) (string, string, error) {
	journal := filepath.Join(q.root, "checkpoint.json")
	boundary := q.request.Boundary
	if child {
		q.manager.qualificationCheckpoint = func(at dockercapsule.RecoveryRequest) {
			if at.Boundary != boundary {
				return
			}
			raw, err := json.Marshal(at)
			if err == nil {
				err = writeAtomicPrivate(journal, raw)
			}
			if err != nil {
				fmt.Fprintln(os.Stderr, err)
				os.Exit(1)
			}
			_ = syscall.Kill(os.Getpid(), syscall.SIGKILL)
		}
		session, err := q.manager.Create(ctx, req)
		if err == nil && boundary == dockercapsule.BoundaryB6 {
			_, _, err = q.manager.RunCommand(ctx, req.CapsuleID, CommandRequest{
				JobID: "job-crash", Argv: []string{"/bin/sleep", "20"}, Cwd: "/profile", TimeoutMS: 25000,
			})
		}
		if err == nil {
			_, err = q.manager.Teardown(ctx, session.Binding.CapsuleID)
		}
		return "", "", errors.Join(errors.New("owner did not reach crash checkpoint"), err)
	}
	exe, err := os.Executable()
	if err != nil {
		return "", "", err
	}
	raw, err := json.Marshal(q.request)
	if err != nil {
		return "", "", err
	}
	cmd := exec.CommandContext(ctx, exe, "--crash-child")
	cmd.Stdin = bytes.NewReader(raw)
	cmd.Env = os.Environ()
	cmd.Stderr = os.Stderr
	err = cmd.Run()
	var exit *exec.ExitError
	if !errors.As(err, &exit) || exit.Sys().(syscall.WaitStatus).Signal() != syscall.SIGKILL {
		return "", "", errors.Join(errors.New("checkpoint owner was not killed"), err)
	}
	var checkpoint dockercapsule.RecoveryRequest
	if err := readCustodyRecord(journal, &checkpoint); err != nil || checkpoint.Boundary != boundary {
		return "", "", errors.Join(errors.New("missing or mismatched crash checkpoint"), err)
	}
	result, err := q.manager.Recover(ctx, checkpoint, req.runSpec())
	if err != nil {
		return "", "", err
	}
	for _, check := range []string{"crash_boundary_witnessed", "recovery_fenced", "w0", "ledger_release"} {
		report.Checks[check] = true
	}
	return "pass", string(result.State), nil
}

func (q *qualificationCase) witnessControl(ctx context.Context, req CreateRequest, plant bool, report *QualificationReceipt) error {
	spec := req.runSpec()
	o, err := q.manager.beginCleanupObservation(ctx, spec)
	if err != nil {
		return err
	}
	r := dockercapsule.Reservation{ID: "qualification-control-" + req.AttemptID,
		ReservationRequest: dockercapsule.ReservationRequest{AttemptID: req.AttemptID, Generation: req.Generation}}
	o.binding.ReservationID = r.ID
	if plant {
		p := filepath.Join(req.ExchangeDir, "qualification-plant")
		if err := writeAtomicPrivate(p, []byte("W0 negative control")); err != nil {
			return err
		}
		verdict, err := o.VerifyCleanup(ctx, r)
		removeErr := os.Remove(p)
		var residual *witnessResidualError
		if verdict != nil || !errors.As(err, &residual) || !residual.has("payload", p) || removeErr != nil {
			return errors.Join(errors.New("W0 did not identify the planted payload"), err, removeErr)
		}
		report.Checks["plant_detected"], report.Checks["plant_removed"] = true, true
	}
	final, err := o.VerifyCleanup(ctx, r)
	if err != nil || final == nil || !final.CleanupProven {
		return errors.Join(errors.New("qualification control witness unproven"), err)
	}
	report.Checks["w0"] = true
	if q.request.Phase == "L0" {
		report.Checks["w0_baseline"], report.Checks["medicion_c01_baseline"], report.Checks["medicion_c03_baseline"] = true, true, true
	}
	return nil
}

func (q *qualificationCase) negative(ctx context.Context, req CreateRequest, report *QualificationReceipt) error {
	m := q.manager
	switch q.request.Case {
	case "w0_planted_residual":
		return q.witnessControl(ctx, req, true, report)
	case "missing_caps", "image_volume":
		if q.request.Case == "image_volume" {
			req.ImageID = q.config.VolumeImage
		}
		session, err := m.Create(ctx, req)
		expected := "resource_caps"
		if q.request.Case == "image_volume" {
			expected = "declares Config.Volumes"
		}
		var refusal *RefusalError
		if session != nil || !errors.As(err, &refusal) || refusal.Code != CodeIncompatibleCapability ||
			!strings.Contains(refusal.Detail, expected) {
			return errors.Join(errors.New("expected pre-allocation refusal"), err)
		}
		if err := q.witnessControl(ctx, req, false, report); err != nil {
			return err
		}
		report.Checks["refused_before_create"] = true
		return nil
	case "labelled_foreign", "unlabelled_foreign":
		return q.foreignControl(ctx, req, report)
	default:
		return errors.New("unknown qualification negative case")
	}
}

func (q *qualificationCase) foreignControl(ctx context.Context, req CreateRequest, report *QualificationReceipt) (err error) {
	m := q.manager
	name := "srf-dk-" + req.ProfileID
	ids, err := m.listMatchingContainers(ctx, "name=^/"+name+"$")
	if err != nil || len(ids) != 0 {
		return errors.Join(errors.New("foreign plant name is occupied or unproven"), err)
	}
	memory := strconv.FormatUint(req.ResourceCaps.MemoryMaxBytes, 10)
	args := []string{"create", "--pull", "never", "--name", name, "--network", "none", "--memory", memory,
		"--memory-swap", memory, "--pids-limit", strconv.FormatUint(req.ResourceCaps.PidsMax, 10),
		"--restart", "no", "--user", "10001:10001", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges"}
	const plantLabel = "org.metaviewer.qualification-plant"
	ownership := plantLabel + "=" + req.AttemptID
	args = append(args, "--label", ownership)
	label := q.request.Case == "labelled_foreign"
	if label {
		args = append(args, "--label", "metaviewer.plant="+req.AttemptID, "--label", "metaviewer.owner_id=actor-foreign")
	}
	var cid string
	defer func() {
		cleanupCtx := context.WithoutCancel(ctx)
		owned, labelErr := m.listMatchingContainers(cleanupCtx, "label="+ownership)
		var lookupErr error
		if cid == "" {
			// Docker may allocate before failing to return a full ID.
			var named []string
			named, lookupErr = m.listMatchingContainers(cleanupCtx, "name=^/"+name+"$")
			for _, candidate := range named {
				if slices.Contains(owned, candidate) {
					cid = candidate
					break
				}
			}
		}
		var rmErr, inventoryErr error
		var still []string
		if cid != "" {
			if labelErr == nil && slices.Contains(owned, cid) {
				_, _, rmErr = m.runCLI(cleanupCtx, "rm", "-f", "-v", cid)
			}
			still, inventoryErr = m.listMatchingContainers(cleanupCtx, "id="+cid)
		} else {
			inventoryErr = errors.Join(labelErr, lookupErr)
		}
		if inventoryErr != nil || len(still) != 0 {
			residuals := 1
			report.Residuals = &residuals
			err = errors.Join(err, errors.New("foreign plant removal unproven"), labelErr, rmErr, inventoryErr)
			return
		}
		report.Checks["plant_removed"] = true
		if err == nil {
			err = q.witnessControl(cleanupCtx, req, false, report)
		}
	}()
	output, _, err := m.runCLI(ctx, append(args, req.ImageID)...)
	if returned := strings.TrimSpace(string(output)); reHex64.MatchString(returned) {
		cid = returned
	}
	if err != nil || cid == "" {
		return errors.Join(errors.New("foreign plant create is unproven"), err)
	}
	inspect := func() ([]byte, error) {
		data, _, err := m.runCLI(ctx, "inspect", "--type", "container", cid)
		if err != nil {
			return nil, err
		}
		p, err := parseDockerInspect(data)
		if err != nil || p.ID != cid || p.Name != "/"+name || p.Image != req.ImageID || p.Running || p.PID != 0 ||
			p.NetworkMode != dockercapsule.NetworkNone || p.Labels[plantLabel] != req.AttemptID ||
			(label && (p.Labels["metaviewer.plant"] != req.AttemptID || p.Labels["metaviewer.owner_id"] != "actor-foreign")) {
			return nil, errors.Join(errors.New("foreign plant identity or isolation mismatch"), err)
		}
		if !label {
			for key := range p.Labels {
				if strings.HasPrefix(key, "metaviewer.") {
					return nil, errors.New("unlabelled plant carries a managed ownership label")
				}
			}
		}
		configured, err := p.configuredCaps()
		if err != nil {
			return nil, err
		}
		return data, configured.validateConfiguredCaps(req.ResourceCaps.MemoryMaxBytes, req.ResourceCaps.PidsMax)
	}
	before, err := inspect()
	if err != nil {
		return err
	}
	session, refusalErr := m.Create(ctx, req)
	after, err := inspect()
	if err != nil || !bytes.Equal(before, after) {
		return errors.Join(errors.New("foreign plant was modified"), err)
	}
	var refusal *RefusalError
	if session != nil || !errors.As(refusalErr, &refusal) || refusal.Code != CodeForeignContainer {
		return errors.Join(errors.New("expected foreign container refusal"), refusalErr)
	}
	if report.Measurements == nil {
		report.Measurements = make(map[string]any)
	}
	report.Measurements["foreign_plant_cid"] = cid
	report.Checks["foreign_refused"], report.Checks["foreign_preserved"] = true, true
	return nil
}

type fakeQualificationContainer struct {
	Running bool
	PID     uint64 `json:"Pid"`
	Kernel  struct {
		Memory     string   `json:"memory.max"`
		Swap       string   `json:"memory.swap.max"`
		Pids       string   `json:"pids.max"`
		Ticks      uint64   `json:"start_ticks"`
		Boot       string   `json:"boot_id"`
		Interfaces []string `json:"interfaces"`
		OOMKills   *uint64  `json:"oom_kill"`
	} `json:"KernelView"`
}

func (q *qualificationCase) fakeInventory() (map[string]fakeQualificationContainer, error) {
	rows := make(map[string]fakeQualificationContainer)
	file, err := os.ReadFile(filepath.Join(q.config.FakeState, "containers.json"))
	if errors.Is(err, os.ErrNotExist) {
		return rows, nil
	}
	if err != nil {
		return nil, err
	}
	return rows, json.Unmarshal(file, &rows)
}

func (q *qualificationCase) fakeContainer(cid string) (fakeQualificationContainer, error) {
	rows, err := q.fakeInventory()
	row, ok := rows[cid]
	if !ok || !row.Running {
		return row, errors.Join(errors.New("fake capsule is not running"), err)
	}
	return row, err
}

func fakeScope(cid string) string {
	return "/system.slice/docker-" + cid + ".scope"
}

func (q *qualificationCase) bindFakeObservers() {
	q.manager.pidObserver = func(pid uint64) (*PIDIdentity, error) {
		rows, err := q.fakeInventory()
		for _, row := range rows {
			if row.Running && row.PID == pid {
				return &PIDIdentity{pid, row.Kernel.Ticks}, err
			}
		}
		return nil, err
	}
	q.manager.proveCaps = func(req dockercapsule.KernelCapRequest) (*dockercapsule.KernelCapProof, error) {
		row, err := q.fakeContainer(req.ContainerID)
		kernel := row.Kernel
		if err != nil || row.PID != req.PID ||
			kernel.Memory != strconv.FormatUint(req.ResourceCaps.MemoryMaxBytes, 10) ||
			kernel.Swap != "0" || kernel.Pids != strconv.FormatUint(req.ResourceCaps.PidsMax, 10) {
			return nil, errors.Join(dockercapsule.ErrMismatchedContainer, err)
		}
		return &dockercapsule.KernelCapProof{
			Schema: "metaviewer.docker_capsule_contract/v0.4", Kind: "cap_proof",
			Mode: "kernel", CID: req.ContainerID, PID: req.PID, StartTicks: kernel.Ticks,
			BootID: kernel.Boot, Scope: fakeScope(req.ContainerID), ResourceCaps: req.ResourceCaps,
		}, nil
	}
	q.manager.qualificationNetwork = func(proof dockercapsule.KernelCapProof) error {
		row, err := q.fakeContainer(proof.CID)
		if err != nil || len(row.Kernel.Interfaces) != 1 || row.Kernel.Interfaces[0] != "lo" ||
			row.PID != proof.PID || row.Kernel.Ticks != proof.StartTicks {
			return errors.Join(errors.New("network none has an unproven or non-loopback interface"), err)
		}
		return nil
	}
	q.manager.witnessHost = func(_ context.Context, inventory witnessInventory) error {
		boot, err := readBootID()
		if err != nil {
			return err
		}
		inventory["proc"] = append(inventory["proc"], witnessProcess{Boot: boot, Namespace: "pid:[fixture-host]", PID: 1, Ticks: 1})
		rows, err := q.fakeInventory()
		for cid, row := range rows {
			if row.Running {
				scope := fakeScope(cid)
				inventory["scopes"] = append(inventory["scopes"], []string{scope, cid[:32]})
				inventory["proc"] = append(inventory["proc"], witnessProcess{boot, "pid:[fixture-capsule]", row.PID, row.Kernel.Ticks, &scope})
			}
		}
		return err
	}
}
