package dockermanaged

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

type witnessInventory map[string][]any

type witnessBinding struct {
	AttemptID     string  `json:"attempt_id"`
	ContainerName string  `json:"container_name"`
	ContainerID   *string `json:"container_id"`
	Generation    uint64  `json:"generation"`
	ReservationID string  `json:"reservation_id"`
}

type cleanupObservation struct {
	manager       *Manager
	spec          dockercapsule.RunSpec
	before        witnessInventory
	binding       witnessBinding
	owned         [][]any
	network       *witnessNetwork
	neverStarted  bool
	allowed       map[string]bool
	artifacts     map[string]ArtifactRef
	hostInventory func(context.Context, witnessInventory) error
}

var observerPIDNamespace = regexp.MustCompile(`^pid:\[[0-9]+\]$`)

var witnessScope = regexp.MustCompile(`^/(?:[a-zA-Z0-9_.-]+\.slice/)*docker-[0-9a-f]{64}\.scope$`)

func (m *Manager) beginCleanupObservation(ctx context.Context, spec dockercapsule.RunSpec) (*cleanupObservation, error) {
	if m.capsule.WitnessScript == "" {
		if m.fakeStateDir != "" {
			return nil, nil
		}
		return nil, errors.New("independent W0 witness script is required")
	}
	o := &cleanupObservation{
		manager: m, spec: spec, allowed: make(map[string]bool), owned: [][]any{},
		binding: witnessBinding{AttemptID: spec.AttemptID, ContainerName: "srf-dk-" + spec.ProfileID, Generation: spec.Generation},
	}
	o.hostInventory = o.collectHost
	if m.witnessHost != nil {
		o.hostInventory = m.witnessHost
	}
	before, err := o.inventory(ctx)
	if err != nil {
		return nil, fmt.Errorf("W0 baseline: %w", err)
	}
	if len(before["docker_by_name"]) != 0 || len(before["docker_by_attempt"]) != 0 {
		return nil, refuse(CodeForeignContainer, "capsule name or attempt already exists in the W0 baseline")
	}
	o.before = before
	if err := o.persistBaseline(); err != nil {
		return nil, err
	}
	return o, nil
}

func (o *cleanupObservation) path(kind string) string {
	switch kind {
	case "state":
		return filepath.Join(o.manager.stateRoot, "native-state", o.binding.ContainerName+".json")
	case "intent":
		return filepath.Join(o.manager.stateRoot, "native-state", o.binding.ContainerName+".intent.json")
	default:
		return filepath.Join(o.manager.ramRoot, o.binding.ContainerName)
	}
}

func (o *cleanupObservation) bind(ctx context.Context, r dockercapsule.Reservation, b ContainerBinding, proof dockercapsule.KernelCapProof, insp *parsedDockerInspect) error {
	o.binding.ContainerID = &b.CID
	o.binding.ReservationID = r.ID
	o.owned = append(o.owned, []any{"container", b.CID})
	for _, kind := range []string{"state", "intent", "ramdir"} {
		o.owned = append(o.owned, []any{kind, o.path(kind)})
	}
	if o.manager.fakeStateDir == "" {
		if err := o.bindNetwork(ctx, b, proof, insp); err != nil {
			return err
		}
	}
	host := witnessInventory{"proc": {}, "scopes": {}}
	if err := o.hostInventory(ctx, host); err != nil {
		return err
	}
	for _, row := range host["proc"] {
		p := row.(witnessProcess)
		if p.PID == proof.PID && p.Ticks == proof.StartTicks && p.Boot == proof.BootID &&
			p.Scope != nil && *p.Scope == strings.TrimPrefix(proof.Scope, "/sys/fs/cgroup") {
			o.owned = append(o.owned, []any{"pid", p.Boot, p.PID, p.Ticks})
			return o.persistBinding(proof)
		}
	}
	return errors.New("W0 could not independently bind the kernel process identity")
}

func (o *cleanupObservation) allowArtifact(artifact ArtifactRef) {
	if o.artifacts == nil {
		o.artifacts = make(map[string]ArtifactRef)
	}
	o.artifacts[artifact.Relpath] = artifact
	for p := filepath.Join(o.spec.ExchangeDir, artifact.Relpath); p != o.spec.ExchangeDir; p = filepath.Dir(p) {
		o.allowed[p] = true
	}
}

func (o *cleanupObservation) inventory(ctx context.Context) (witnessInventory, error) {
	s := make(witnessInventory)
	for _, key := range []string{"docker_by_attempt", "docker_by_name", "docker_by_id", "volumes", "networks", "scopes", "proc", "state", "intent", "ramdir", "payload"} {
		s[key] = []any{}
	}
	filters := map[string]string{
		"docker_by_attempt": "label=metaviewer.attempt_id=" + o.binding.AttemptID,
		"docker_by_name":    "name=^/" + regexp.QuoteMeta(o.binding.ContainerName) + "$",
	}
	if o.binding.ContainerID != nil {
		filters["docker_by_id"] = "id=" + *o.binding.ContainerID
	}
	for view, filter := range filters {
		ids, err := o.manager.listMatchingContainers(ctx, filter)
		if err != nil {
			return s, fmt.Errorf("W0 container selector %s: %w", filter, err)
		}
		for _, cid := range ids {
			insp, err := o.manager.inspectContainer(ctx, cid)
			if err != nil || insp.ID != cid {
				return s, errors.Join(fmt.Errorf("W0 container selector %s could not verify %s", filter, cid), err)
			}
			var attempt *string
			if value := insp.Labels["metaviewer.attempt_id"]; value != "" {
				attempt = &value
			}
			s[view] = append(s[view], map[string]any{"id": cid, "name": strings.TrimPrefix(insp.Name, "/"), "attempt_id": attempt})
		}
	}
	for _, view := range []struct{ key, noun, format string }{
		{"volumes", "volume", "{{.Name}} {{.Driver}}"},
		{"networks", "network", "{{.ID}} {{.Name}}"},
	} {
		if view.noun == "network" && o.scopedNetwork() {
			continue // The built-in networks are shared daemon resources.
		}
		args := []string{view.noun, "ls", "--format", view.format}
		if view.noun == "network" {
			args = append(args, "--no-trunc")
		}
		raw, _, err := o.manager.runCLI(ctx, args...)
		if err != nil {
			return s, fmt.Errorf("W0 %s inventory: %w", view.noun, err)
		}
		for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
			if line == "" {
				continue
			}
			fields := strings.Fields(line)
			if len(fields) != 2 {
				return s, fmt.Errorf("invalid W0 %s inventory row %q", view.noun, line)
			}
			s[view.key] = append(s[view.key], fields)
		}
	}
	if o.scopedNetwork() {
		for _, key := range []string{"endpoints", "veths", "netns"} {
			s[key] = []any{}
		}
		if o.network != nil {
			network, err := settleNetwork(ctx, o.observeNetwork)
			for key, rows := range network {
				s[key] = rows
			}
			if err != nil {
				return s, err
			}
		}
	}
	peers, err := o.peerScopes(ctx)
	if err != nil {
		return s, fmt.Errorf("W0 peer scope inventory: %w", err)
	}
	for _, key := range []string{"docker_by_attempt", "docker_by_name", "docker_by_id"} {
		for _, row := range s[key] {
			delete(peers, row.(map[string]any)["id"].(string))
		}
	}
	for _, row := range o.owned {
		if len(row) == 2 && row[0] == "container" {
			delete(peers, row[1].(string))
		}
	}
	if o.manager.witnessHost == nil {
		// Skip already-proven peers before sampling their volatile cgroups.
		err = o.collectHostWithPeers(ctx, s, peers, "/sys/fs/cgroup")
	} else {
		err = o.hostInventory(ctx, s)
		o.excludePeerScopes(s, peers)
	}
	if err != nil {
		return s, fmt.Errorf("W0 host scope or PID inventory: %w", err)
	}
	for _, kind := range []string{"state", "intent", "ramdir"} {
		p := o.path(kind)
		absent, err := isConfirmedAbsent(p)
		if err != nil {
			return s, fmt.Errorf("W0 %s file %s: %w", kind, p, err)
		}
		if !absent {
			s[kind] = append(s[kind], []string{p})
		}
	}
	payload := filepath.Dir(o.spec.ExchangeDir)
	err = filepath.WalkDir(payload, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if p != payload && (!o.allowed[p] || d.Type()&os.ModeSymlink != 0) {
			s["payload"] = append(s["payload"], []string{p})
		}
		if len(s["payload"]) > maxExchangeEntries {
			return errors.New("W0 payload inventory exceeds its bound")
		}
		return nil
	})
	if err != nil {
		return s, fmt.Errorf("W0 payload inventory under %s: %w", payload, err)
	}
	return s, err
}

func (o *cleanupObservation) scopedNetwork() bool {
	_, scoped := o.before["endpoints"]
	return o.before == nil || scoped
}

func (o *cleanupObservation) peerScopes(ctx context.Context) (map[string]string, error) {
	m := o.manager
	peers := make(map[string]string)
	ledger, hasPythonLedger := m.capsule.Ledger.(*PythonLedger)
	if !hasPythonLedger {
		for _, session := range m.sessions {
			if session.Binding.ProfileID != o.spec.ProfileID && session.Reservation.ID != "" && !session.ledgerReleased {
				scope := strings.TrimPrefix(session.capProof.Scope, "/sys/fs/cgroup")
				if witnessScope.MatchString(scope) && filepath.Base(scope) == "docker-"+session.Binding.CID+".scope" {
					peers[session.Binding.CID] = scope
				}
			}
		}
		return peers, nil
	}
	reservations, err := ledger.peerReservations(ctx)
	if err != nil {
		return nil, err
	}
	for _, r := range reservations {
		if r.ProfileID == o.spec.ProfileID || r.AttemptID == o.binding.AttemptID {
			continue
		}
		name := "srf-dk-" + r.ProfileID
		ids, err := m.listMatchingContainers(ctx, "name=^/"+regexp.QuoteMeta(name)+"$")
		if err != nil {
			return nil, err
		}
		if len(ids) != 1 {
			continue
		}
		cid := ids[0]
		container, err := m.inspectContainer(ctx, cid)
		if err != nil {
			// A peer may have retired between these two observations.
			// Any scope actually seen remains subject to W0 unless proven.
			continue
		}
		req := CreateRequest{AttemptID: r.AttemptID, CapsuleID: r.CapsuleID, SurfaceID: r.SurfaceID,
			ProfileID: r.ProfileID, Generation: r.Generation, OwnerID: container.Labels["metaviewer.owner_id"]}
		if container.ID != cid || container.Name != "/"+name || !container.Running || container.PID <= 1 ||
			!reOwnerID.MatchString(req.OwnerID) || !matchesOwnershipLabels(container.Labels, expectedLabels(req, name)) {
			continue
		}
		proof, err := m.proveBoundCaps(dockercapsule.KernelCapRequest{
			ContainerID: cid, PID: container.PID, Running: true, CgroupDriver: "systemd",
			CgroupParent: container.CgroupParent,
			ResourceCaps: dockercapsule.ResourceCaps{MemoryMaxBytes: r.MemoryBytes, PidsMax: r.Pids},
		})
		if err == nil && proof != nil && proof.CID == cid && proof.PID == container.PID && witnessScope.MatchString(proof.Scope) {
			peers[cid] = proof.Scope
		}
	}
	return peers, nil
}

func (o *cleanupObservation) excludePeerScopes(inventory witnessInventory, peers map[string]string) {
	for _, row := range inventory["proc"] {
		p := row.(witnessProcess)
		for _, owned := range o.owned {
			if p.Scope != nil && (len(owned) == 4 || len(owned) == 5) && owned[0] == "pid" && owned[1] == p.Boot &&
				fmt.Sprint(owned[len(owned)-2]) == strconv.FormatUint(p.PID, 10) &&
				fmt.Sprint(owned[len(owned)-1]) == strconv.FormatUint(p.Ticks, 10) {
				// A recorded target PID is a residual even if it migrated.
				delete(peers, scopeCID(*p.Scope))
			}
		}
	}
	scopes := inventory["scopes"]
	inventory["scopes"] = slices.DeleteFunc(scopes, func(row any) bool {
		scope := row.([]string)[0]
		return peers[scopeCID(scope)] == scope
	})
	processes := inventory["proc"]
	inventory["proc"] = slices.DeleteFunc(processes, func(row any) bool {
		p := row.(witnessProcess)
		return p.Scope != nil && peers[scopeCID(*p.Scope)] == *p.Scope
	})
}

func scopeCID(scope string) string {
	return strings.TrimSuffix(strings.TrimPrefix(filepath.Base(scope), "docker-"), ".scope")
}

type witnessProcess struct {
	Boot      string  `json:"boot_id"`
	Namespace string  `json:"pid_namespace,omitempty"`
	PID       uint64  `json:"pid"`
	Ticks     uint64  `json:"start_ticks"`
	Scope     *string `json:"scope"`
}

func (o *cleanupObservation) collectHost(ctx context.Context, s witnessInventory) error {
	return o.collectHostWithPeers(ctx, s, nil, "/sys/fs/cgroup")
}

func (o *cleanupObservation) collectHostWithPeers(ctx context.Context, s witnessInventory, peers map[string]string, cgroupRoot string) error {
	boot, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		return err
	}
	bootID := strings.TrimSpace(string(boot))
	namespace, err := os.Readlink("/proc/self/ns/pid")
	if err != nil || !observerPIDNamespace.MatchString(namespace) {
		return errors.Join(errors.New("W0 observer PID namespace unavailable"), err)
	}
	procs := map[uint64]*string{1: nil}
	err = filepath.WalkDir(cgroupRoot, func(p string, d os.DirEntry, walkErr error) error {
		scope := strings.TrimPrefix(p, cgroupRoot)
		if scope != "" && peers[scopeCID(scope)] == scope {
			return filepath.SkipDir
		}
		if walkErr != nil {
			return walkErr
		}
		if !d.IsDir() {
			return nil
		}
		if !witnessScope.MatchString(scope) {
			return nil
		}
		unit := filepath.Base(p)
		probeCtx, cancel := context.WithTimeout(ctx, o.manager.timeout)
		defer cancel()
		cmd := exec.CommandContext(probeCtx, "/usr/bin/systemctl", "show", "--property=ControlGroup", "--property=InvocationID", "--", unit)
		cmd.Env = []string{"PATH=/usr/bin:/bin"}
		out, err := cmd.Output()
		if err != nil {
			return fmt.Errorf("W0 scope %s systemd lookup: %w", scope, err)
		}
		fields := map[string]string{}
		for _, line := range strings.Split(strings.TrimSpace(string(out)), "\n") {
			key, value, _ := strings.Cut(line, "=")
			fields[key] = value
		}
		if fields["ControlGroup"] != scope || len(fields["InvocationID"]) != 32 {
			return fmt.Errorf("W0 Docker scope identity could not be bound for %s", scope)
		}
		s["scopes"] = append(s["scopes"], []string{scope, fields["InvocationID"]})
		raw, err := os.ReadFile(filepath.Join(p, "cgroup.procs"))
		if err != nil {
			return err
		}
		for _, field := range strings.Fields(string(raw)) {
			pid, err := strconv.ParseUint(field, 10, 64)
			if err != nil || pid < 2 {
				return errors.New("invalid Docker cgroup process inventory")
			}
			if _, exists := procs[pid]; exists {
				return errors.New("duplicate Docker cgroup process")
			}
			procs[pid] = &scope
		}
		return nil
	})
	if err != nil {
		return err
	}
	for _, row := range o.owned {
		if len(row) == 0 || row[0] != "pid" {
			continue
		}
		if len(row) != 4 && len(row) != 5 {
			return errors.New("invalid W0 recorded process identity")
		}
		if row[1] != bootID {
			continue
		}
		pid, err := strconv.ParseUint(fmt.Sprint(row[len(row)-2]), 10, 64)
		if err != nil || pid < 2 {
			return errors.New("invalid W0 recorded process identity")
		}
		if _, exists := procs[pid]; exists {
			continue
		}
		now, err := ReadProcPID(pid)
		if err != nil {
			return err
		}
		if now != nil && fmt.Sprint(now.StartTicks) == fmt.Sprint(row[len(row)-1]) {
			procs[pid] = nil
		}
	}

	for pid, scope := range procs {
		id, err := ReadProcPID(pid)
		if err != nil || id == nil {
			return errors.Join(fmt.Errorf("W0 process %d identity unavailable", pid), err)
		}
		dir := filepath.Join("/proc", strconv.FormatUint(pid, 10))
		var ns string
		if pid == 1 {
			// PID 1 survives a manager restart. The namespace tag identifies
			// the observer's /proc coordinates, not the target's namespace.
			ns = namespace
		}
		if scope != nil {
			cgroups, err := os.ReadFile(filepath.Join(dir, "cgroup"))
			if err != nil || !slices.Contains(strings.Split(string(cgroups), "\n"), "0::"+*scope) {
				return errors.Join(fmt.Errorf("W0 process %d left Docker scope %s", pid, *scope), err)
			}
		}
		rechecked, err := ReadProcPID(pid)
		if err != nil || rechecked == nil || *rechecked != *id {
			return errors.Join(fmt.Errorf("W0 process %d identity changed during inventory", pid), err)
		}
		s["proc"] = append(s["proc"], witnessProcess{bootID, ns, pid, id.StartTicks, scope})
	}
	return nil
}

func (o *cleanupObservation) VerifyCleanup(ctx context.Context, r dockercapsule.Reservation) (*dockercapsule.WitnessVerdict, error) {
	return o.verify(ctx, r, "")
}

func (o *cleanupObservation) VerifyCleanupWithIntent(ctx context.Context, r dockercapsule.Reservation, intent dockercapsule.Intent) (*dockercapsule.WitnessVerdict, error) {
	if intent.ReservationID != r.ID || intent.AttemptID != r.AttemptID || intent.ContainerName != o.binding.ContainerName {
		return nil, fmt.Errorf("%w: W0 retained intent does not match custody", dockercapsule.ErrCleanupUnproven)
	}
	return o.verify(ctx, r, o.path("intent"))
}

func (o *cleanupObservation) verify(ctx context.Context, r dockercapsule.Reservation, retained string) (_ *dockercapsule.WitnessVerdict, err error) {
	phase := "final"
	if retained != "" {
		phase = "retained_intent"
	}
	var after witnessInventory
	defer func() {
		if err == nil {
			return
		}
		record, recordErr := json.Marshal(map[string]any{
			"binding": o.binding, "phase": phase, "verdict": "held_unknown",
			"diagnostic": err.Error(), "before": o.before, "after": after, "recorded_owned": o.owned,
		})
		if recordErr == nil {
			recordErr = writeAtomicPrivate(o.evidencePath(".w0-failure-"+phase), record)
		}
		if recordErr != nil && !errors.Is(recordErr, os.ErrExist) {
			err = errors.Join(err, fmt.Errorf("persist W0 failure: %w", recordErr))
		}
	}()
	if o.binding.ReservationID != r.ID || o.binding.AttemptID != r.AttemptID || o.binding.Generation != r.Generation {
		return nil, fmt.Errorf("%w: W0 reservation does not match custody", dockercapsule.ErrCleanupUnproven)
	}
	policy, policyErr := dockercapsule.ResolveNetworkPolicy(o.spec.NetworkPolicy)
	if o.manager.fakeStateDir == "" && o.binding.ContainerID != nil && (o.scopedNetwork() || policy == dockercapsule.NetworkBridge) && !o.neverStarted &&
		(policyErr != nil || !o.network.valid(*o.binding.ContainerID, policy)) {
		return nil, fmt.Errorf("%w: W0 endpoint, veth or netns binding is absent or invalid for %s",
			dockercapsule.ErrCleanupUnproven, *o.binding.ContainerID)
	}
	after, err = o.inventory(ctx)
	if err != nil {
		return nil, fmt.Errorf("W0 %s inventory: %w", phase, err)
	}
	before := make(witnessInventory, len(o.before))
	for key, rows := range o.before {
		before[key] = rows
	}
	if len(o.allowed) != 0 {
		before["payload"] = []any{}
		for _, row := range o.before["payload"] {
			p := row.([]string)[0]
			if !o.allowed[p] {
				before["payload"] = append(before["payload"], row)
			}
		}
	}
	doc, err := json.Marshal(map[string]any{"binding": o.binding, "before": before, "after": after, "recorded_owned": o.owned})
	if err != nil {
		return nil, err
	}
	timeout, cancel := context.WithTimeout(ctx, o.manager.timeout)
	defer cancel()
	args := []string{"-I", o.manager.capsule.WitnessScript, "/dev/stdin"}
	if retained != "" {
		args = append(args, "--retained-intent", retained)
	}
	cmd := exec.CommandContext(timeout, "/usr/bin/python3", args...)
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	cmd.Stdin = bytes.NewReader(doc)
	out := &cappedBuffer{limit: 1 << 20}
	stderr := &cappedBuffer{limit: 4096}
	cmd.Stdout = out
	cmd.Stderr = stderr
	runErr := cmd.Run()
	if out.overflow || stderr.overflow {
		return nil, fmt.Errorf("%w: W0 verifier output exceeded its bound", dockercapsule.ErrCleanupUnproven)
	}
	if out.buf.Len() == 0 {
		return nil, errors.Join(fmt.Errorf("%w: W0 verifier produced no report (stderr %q)",
			dockercapsule.ErrCleanupUnproven, strings.TrimSpace(stderr.buf.String())), runErr, timeout.Err())
	}
	var report struct {
		Binding   witnessBinding `json:"binding"`
		Phase     string         `json:"phase"`
		Verdict   string         `json:"verdict"`
		Settled   bool           `json:"settled"`
		Missed    []string       `json:"missed_plants"`
		Residuals [][]any        `json:"residuals"`
		Missing   [][]any        `json:"missing_unrelated"`
		Error     string         `json:"error"`
	}
	decoder := json.NewDecoder(bytes.NewReader(out.buf.Bytes()))
	if err := decoder.Decode(&report); err != nil {
		return nil, fmt.Errorf("%w: decode W0 verifier report: %v", dockercapsule.ErrCleanupUnproven, err)
	}
	if decoder.Decode(new(any)) != io.EOF {
		return nil, fmt.Errorf("%w: trailing W0 verifier output", dockercapsule.ErrCleanupUnproven)
	}
	if report.Error != "" || len(report.Missed) != 0 {
		return nil, fmt.Errorf("%w: W0 verifier error=%q missed_plants=%v",
			dockercapsule.ErrCleanupUnproven, report.Error, report.Missed)
	}
	if report.Phase != phase || report.Missed == nil || report.Residuals == nil || report.Missing == nil ||
		report.Binding.AttemptID != r.AttemptID || report.Binding.ReservationID != r.ID ||
		report.Binding.Generation != r.Generation || report.Binding.ContainerName != o.binding.ContainerName ||
		!sameCID(report.Binding.ContainerID, o.binding.ContainerID) {
		return nil, fmt.Errorf("%w: W0 verifier report lacks the expected custody or inventory fields", dockercapsule.ErrCleanupUnproven)
	}
	if len(report.Residuals) != 0 || len(report.Missing) != 0 {
		return nil, &witnessResidualError{residuals: report.Residuals, missing: report.Missing}
	}
	if !report.Settled || report.Verdict != "settled" {
		return nil, fmt.Errorf("%w: W0 verifier returned %q without inventory differences", dockercapsule.ErrCleanupUnproven, report.Verdict)
	}
	if runErr != nil {
		return nil, fmt.Errorf("W0 verifier exited unsuccessfully: %w", errors.Join(dockercapsule.ErrCleanupUnproven, runErr, timeout.Err()))
	}
	return &dockercapsule.WitnessVerdict{Reservation: r, CleanupProven: true}, nil
}

func sameCID(a, b *string) bool {
	if a == nil || b == nil {
		return a == b
	}
	return *a == *b
}

type createRollbackRecord struct {
	Reservation   dockercapsule.Reservation `json:"reservation"`
	RunSpec       dockercapsule.RunSpec     `json:"run_spec"`
	Intent        dockercapsule.Intent      `json:"intent"`
	IssuedCID     string                    `json:"issued_cid"`
	Dispatched    bool                      `json:"dispatched"`
	NativeRetired bool                      `json:"native_retired"`
}

func (m *Manager) rollbackCreate(ctx context.Context, o *cleanupObservation, r dockercapsule.Reservation, intent dockercapsule.Intent, issuedCID string) error {
	o.binding.ReservationID = r.ID
	if issuedCID != "" && o.binding.ContainerID == nil {
		o.binding.ContainerID = &issuedCID
		o.owned = append(o.owned, []any{"container", issuedCID})
	}
	if err := errors.Join(syncDir(filepath.Dir(o.path("state"))), syncDir(filepath.Dir(o.path("ramdir")))); err != nil {
		return err
	}
	var stored dockercapsule.Intent
	p := o.path("intent")
	switch err := readCustodyRecord(p, &stored); {
	case err == nil:
		if stored != intent {
			return errors.New("W0 create rollback intent does not match custody")
		}
		if !slices.ContainsFunc(o.owned, func(row []any) bool {
			return len(row) == 2 && row[0] == "intent" && row[1] == p
		}) {
			o.owned = append(o.owned, []any{"intent", p})
		}
		if _, err := o.VerifyCleanupWithIntent(ctx, r, intent); err != nil {
			return err
		}
		if err := removeVerifiedIntent(p, intent); err != nil {
			return err
		}
	case !errors.Is(err, os.ErrNotExist):
		return err
	}
	return dockercapsule.ReleaseCapsule(ctx, m.capsule.Ledger, r, o)
}

func (m *Manager) settleCleanup(ctx context.Context, sess *ManagedSession) error {
	o := sess.witness
	for _, artifact := range o.artifacts {
		verified, err := verifyHostArtifact(sess.Binding, artifact.JobID, artifact.Relpath, nil)
		if err != nil || verified.Device != artifact.Device || verified.Inode != artifact.Inode ||
			verified.SHA256 != artifact.SHA256 {
			return errors.Join(errors.New("W0 expected artifact lost custody before retirement"), err)
		}
	}
	if err := errors.Join(syncDir(filepath.Dir(o.path("state"))), syncDir(filepath.Dir(o.path("ramdir")))); err != nil {
		return err
	}
	w0Done := m.measurement.span("w0_settle")
	if _, err := o.VerifyCleanupWithIntent(ctx, sess.Reservation, sess.intent); err != nil {
		w0Done()
		return err
	}
	if err := removeVerifiedIntent(o.path("intent"), sess.intent); err != nil {
		w0Done()
		return err
	}
	final, err := o.VerifyCleanup(ctx, sess.Reservation)
	w0Done()
	if err != nil {
		return err
	}
	m.measurement.mark("w0_settle")
	m.checkpoint(dockercapsule.BoundaryB8, sess.Reservation, sess.Binding.CID, "")
	releaseDone := m.measurement.span("ledger_release")
	err = dockercapsule.ReleaseCapsule(ctx, m.capsule.Ledger, sess.Reservation, observedCleanup{final})
	releaseDone()
	if err != nil {
		return err
	}
	m.measurement.mark("ledger_release")
	sess.witnessProof, sess.ledgerReleased = final, true
	return nil
}

type observedCleanup struct{ proof *dockercapsule.WitnessVerdict }

func (o observedCleanup) VerifyCleanup(context.Context, dockercapsule.Reservation) (*dockercapsule.WitnessVerdict, error) {
	return o.proof, nil
}

func (o *cleanupObservation) evidencePath(suffix string) string {
	return filepath.Join(o.manager.stateRoot, "docker-capsule-evidence", o.binding.ContainerName+"."+o.binding.AttemptID+suffix+".json")
}

func (o *cleanupObservation) persistBaseline() error {
	dir := filepath.Dir(o.evidencePath(".baseline"))
	if err := os.Mkdir(dir, 0700); err != nil && !errors.Is(err, os.ErrExist) {
		return err
	}
	if err := checkPrivateDir(dir); err != nil {
		return err
	}
	raw, err := json.Marshal(o.before)
	if err != nil {
		return err
	}
	if len(raw) > maxCustodyRecord {
		return errors.New("W0 baseline exceeds bound")
	}
	return writeAtomicPrivate(o.evidencePath(".baseline"), raw)
}

type witnessCustody struct {
	Binding witnessBinding               `json:"binding"`
	Owned   [][]any                      `json:"recorded_owned"`
	Kernel  dockercapsule.KernelCapProof `json:"cap_proof"`
	Network *witnessNetwork              `json:"network,omitempty"`
}

func (o *cleanupObservation) persistBinding(proof dockercapsule.KernelCapProof) error {
	raw, err := json.Marshal(witnessCustody{o.binding, o.owned, proof, o.network})
	if err != nil {
		return err
	}
	return writeAtomicPrivate(o.evidencePath(".binding"), raw)
}

func (o *cleanupObservation) rememberProcess(ctx context.Context, pid, ticks uint64, boot, cid string) error {
	host := witnessInventory{"proc": {}, "scopes": {}}
	if err := o.hostInventory(ctx, host); err != nil {
		return err
	}
	for _, row := range host["proc"] {
		p := row.(witnessProcess)
		if p.PID == pid && p.Ticks == ticks && p.Boot == boot &&
			p.Scope != nil && filepath.Base(*p.Scope) == "docker-"+cid+".scope" {
			o.owned = append(o.owned, []any{"pid", p.Boot, p.PID, p.Ticks})
			return nil
		}
	}
	return errors.New("W0 could not bind the running recovery process")
}

func (m *Manager) verifyLoopbackOnly(proof dockercapsule.KernelCapProof) error {
	if m.qualificationNetwork != nil {
		return m.qualificationNetwork(proof)
	}
	raw, err := os.ReadFile(filepath.Join("/proc", strconv.FormatUint(proof.PID, 10), "net/dev"))
	if err != nil {
		return err
	}
	lines := strings.Split(strings.TrimSpace(string(raw)), "\n")
	if len(lines) != 3 || !strings.Contains(lines[0], "Inter-") || !strings.Contains(lines[1], "bytes") {
		return errors.New("none network policy has an unverified kernel interface set")
	}
	if name, _, ok := strings.Cut(lines[2], ":"); !ok || strings.TrimSpace(name) != "lo" {
		return errors.New("none network policy has a non-loopback kernel interface")
	}
	now, err := m.pidObserver(proof.PID)
	if err != nil || now == nil || now.StartTicks != proof.StartTicks {
		return errors.Join(errors.New("kernel network proof lost its process identity"), err)
	}
	return nil
}

type observeBeforeReserve struct {
	dockercapsule.AdmissionLedger
	observe func(context.Context) error
}

func (l observeBeforeReserve) Reserve(ctx context.Context, req dockercapsule.ReservationRequest) (dockercapsule.Reservation, error) {
	if err := l.observe(ctx); err != nil {
		return dockercapsule.Reservation{}, err
	}
	return l.AdmissionLedger.Reserve(ctx, req)
}

type witnessResidualError struct{ residuals, missing [][]any }

func (w *witnessResidualError) Error() string {
	detail, err := json.Marshal(map[string]any{"residuals": w.residuals, "missing_unrelated": w.missing})
	if err != nil {
		return "W0 inventory differed and its diagnostic could not be encoded"
	}
	return fmt.Sprintf("%s: W0 inventory %s", dockercapsule.ErrCleanupUnproven, detail)
}
func (w *witnessResidualError) Unwrap() error { return dockercapsule.ErrCleanupUnproven }

func (w *witnessResidualError) has(kind, path string) bool {
	for _, row := range w.residuals {
		if len(row) == 2 && row[0] == kind && row[1] == path {
			return true
		}
	}
	return false
}
