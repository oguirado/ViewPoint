package dockermanaged

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"maps"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const maxCustodyRecord = 1 << 20

// RecoveryLedger holds the durable generation fence across recovery and release.
// Its lock must exclude competing dispatch and prove that the old owner is gone.
type RecoveryLedger interface {
	dockercapsule.AdmissionLedger
	LockRecovery(context.Context, dockercapsule.Reservation) (dockercapsule.RecoveryState, func(), error)
	HoldRecovery(context.Context, dockercapsule.Reservation) error
	PreviewPreDispatchReclaim(context.Context, dockercapsule.Reservation) (string, error)
	ProveNeverAllocated(context.Context, dockercapsule.Reservation) (bool, error)
}

type managerRecovery struct {
	RecoveryLedger
	m           *Manager
	spec        dockercapsule.RunSpec
	request     dockercapsule.RecoveryRequest
	observation *cleanupObservation
	intent      *dockercapsule.Intent
}

var _ dockercapsule.RecoveryBackend = (*managerRecovery)(nil)

// Recover joins the durable custody records with independent Docker and kernel
// views. Only the ledger supplying the original fence may authorize effects.
func (m *Manager) Recover(ctx context.Context, req dockercapsule.RecoveryRequest, spec dockercapsule.RunSpec) (dockercapsule.RecoveryResult, error) {
	held := dockercapsule.RecoveryResult{Boundary: req.Boundary, State: dockercapsule.RecoveryHeldUnknown}
	ledger, ok := m.capsule.Ledger.(RecoveryLedger)
	r := req.Reservation
	if !ok || m.capsule.WitnessScript == "" ||
		dockercapsule.ValidateRunSpec(spec) != nil || dockercapsule.ValidatePerceptionLevel(spec.PerceptionLevel) != nil ||
		r.AttemptID != spec.AttemptID || r.ProfileID != spec.ProfileID ||
		r.CapsuleID != spec.CapsuleID || r.SurfaceID != spec.SurfaceID ||
		r.Generation != spec.Generation || r.MemoryBytes != spec.ResourceCaps.MemoryMaxBytes || r.Pids != spec.ResourceCaps.PidsMax {
		return held, errors.Join(dockercapsule.ErrRecoveryHeld, errors.New("fenced recovery inputs are unavailable or mismatched"))
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	for _, sess := range m.sessions {
		if sess.Binding.ProfileID == spec.ProfileID {
			return held, errors.Join(dockercapsule.ErrRecoveryHeld, errors.New("profile still has an active manager session"))
		}
	}
	m.quarantined[spec.ProfileID] = true
	o := &cleanupObservation{
		manager: m, spec: spec, allowed: make(map[string]bool), owned: [][]any{},
		binding: witnessBinding{AttemptID: r.AttemptID, ContainerName: "srf-dk-" + r.ProfileID, Generation: r.Generation, ReservationID: r.ID},
	}
	o.hostInventory = o.collectHost
	if m.witnessHost != nil {
		o.hostInventory = m.witnessHost
	}
	rollbackPath := m.createRollbackPath(o.binding.ContainerName)
	var rollback createRollbackRecord
	rollbackErr := readCustodyRecord(rollbackPath, &rollback)
	if rollbackErr == nil {
		saved, current := rollback.RunSpec, spec
		saved.NetworkPolicy, _ = dockercapsule.ResolveNetworkPolicy(saved.NetworkPolicy)
		current.NetworkPolicy, _ = dockercapsule.ResolveNetworkPolicy(current.NetworkPolicy)
		if rollback.Reservation != r || saved != current {
			return held, errors.Join(dockercapsule.ErrRecoveryHeld, errors.New("create rollback custody differs from the recovery request"))
		}
		if rollback.NativeRetired || !rollback.Dispatched {
			return m.recoverRetiredCreate(ctx, ledger, o, rollback, held)
		}
	} else if !errors.Is(rollbackErr, os.ErrNotExist) {
		return held, errors.Join(dockercapsule.ErrRecoveryHeld, rollbackErr)
	}
	if req.Boundary >= dockercapsule.BoundaryB5 && req.Binding == nil {
		var saved witnessCustody
		if err := readCustodyRecord(o.evidencePath(".binding"), &saved); err != nil {
			return held, errors.Join(dockercapsule.ErrRecoveryHeld, err)
		}
		req.Binding = &saved.Kernel
	}
	backend := &managerRecovery{RecoveryLedger: ledger, m: m, spec: spec, request: req, observation: o}
	result, err := dockercapsule.RecoverDockerCapsule(ctx, req, backend, ledger, o)
	if err == nil && rollbackErr == nil {
		if err := removeCreateRollback(rollbackPath, rollback); err != nil {
			return held, errors.Join(dockercapsule.ErrRecoveryHeld, err)
		}
	}
	if err == nil {
		delete(m.quarantined, spec.ProfileID)
	}
	return result, err
}

func (m *Manager) createRollbackPath(name string) string {
	return filepath.Join(m.stateRoot, "native-state", name+".rollback.json")
}

func removeCreateRollback(path string, expected createRollbackRecord) error {
	var got createRollbackRecord
	if err := readCustodyRecord(path, &got); err != nil {
		return err
	}
	if got != expected {
		return errors.New("create rollback custody changed before removal")
	}
	if err := os.Remove(path); err != nil {
		return err
	}
	return syncDir(filepath.Dir(path))
}

func (m *Manager) recoverRetiredCreate(ctx context.Context, ledger RecoveryLedger, o *cleanupObservation, rollback createRollbackRecord, result dockercapsule.RecoveryResult) (dockercapsule.RecoveryResult, error) {
	r := rollback.Reservation
	state, unlock, err := ledger.LockRecovery(ctx, r)
	if err != nil || unlock == nil {
		return result, errors.Join(dockercapsule.ErrRecoveryHeld, err)
	}
	defer unlock()
	switch state {
	case "", dockercapsule.RecoveryAllocated:
		if err := readCustodyRecord(o.evidencePath(".baseline"), &o.before); err != nil {
			return result, errors.Join(dockercapsule.ErrRecoveryHeld, err)
		}
		if err := m.rollbackCreate(ctx, o, r, rollback.Intent, rollback.IssuedCID); err != nil {
			return result, errors.Join(dockercapsule.ErrRecoveryHeld, err)
		}
	case dockercapsule.RecoveryRetired:
		// The fence proves release committed before the rollback record was removed.
	default:
		return result, dockercapsule.ErrRecoveryHeld
	}
	if err := removeCreateRollback(m.createRollbackPath(o.binding.ContainerName), rollback); err != nil {
		return result, errors.Join(dockercapsule.ErrRecoveryHeld, err)
	}
	delete(m.quarantined, r.ProfileID)
	result.State = dockercapsule.RecoveryReleasedNeverAllocated
	if rollback.IssuedCID != "" {
		result.InitialState, result.State = dockercapsule.RecoveryAllocated, dockercapsule.RecoveryRetired
	}
	return result, nil
}

func readCustodyRecord(path string, target any) error {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0)
	if err != nil {
		return &os.PathError{Op: "open", Path: path, Err: err}
	}
	f := os.NewFile(uintptr(fd), path)
	defer f.Close()
	var st syscall.Stat_t
	if err := syscall.Fstat(fd, &st); err != nil {
		return err
	}
	if st.Mode != syscall.S_IFREG|0600 || st.Uid != uint32(os.Getuid()) || st.Nlink != 1 || st.Size > maxCustodyRecord {
		return errors.New("invalid private Docker custody record")
	}
	raw, err := io.ReadAll(io.LimitReader(f, maxCustodyRecord+1))
	if err != nil || len(raw) > maxCustodyRecord {
		return errors.Join(errors.New("Docker custody record unreadable or oversized"), err)
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	dec.UseNumber()
	if err := dec.Decode(target); err != nil {
		return err
	}
	if dec.Decode(new(any)) != io.EOF {
		return errors.New("trailing Docker custody record data")
	}
	return nil
}

func removeVerifiedIntent(path string, expected dockercapsule.Intent) error {
	var got dockercapsule.Intent
	if err := readCustodyRecord(path, &got); err != nil {
		return err
	}
	if got != expected {
		return errors.New("intent changed before removal")
	}
	if err := os.Remove(path); err != nil {
		return err
	}
	return syncDir(filepath.Dir(path))
}

type boundRecoveryRecord struct {
	Container ContainerBinding             `json:"container"`
	CapProof  dockercapsule.KernelCapProof `json:"cap_proof"`
}

func (b *managerRecovery) ReadRecoveryFiles(_ context.Context, r dockercapsule.Reservation) (dockercapsule.RecoveryFiles, error) {
	o := b.observation
	files := dockercapsule.RecoveryFiles{}
	if err := checkPrivateDir(filepath.Dir(o.evidencePath(".baseline"))); err != nil {
		return files, err
	}
	if err := readCustodyRecord(o.evidencePath(".baseline"), &o.before); err != nil {
		return files, err
	}
	if o.before == nil {
		return files, errors.New("durable W0 baseline is empty")
	}
	var intent dockercapsule.Intent
	err := readCustodyRecord(o.path("intent"), &intent)
	switch {
	case err == nil:
		// Older v0.4 requests omitted the network and persisted none in the intent.
		network, networkErr := dockercapsule.ResolveNetworkPolicy(intent.NetworkPolicy)
		if intent.OwnerID != b.spec.OwnerID || intent.ImageID != b.spec.ImageID || networkErr != nil ||
			network != intent.NetworkPolicy || (b.spec.NetworkPolicy != "" && network != b.spec.NetworkPolicy) {
			return files, errors.New("recovery run spec differs from the intent")
		}
		files.Intent, b.intent = &intent, &intent
		o.spec.NetworkPolicy = network
	case !errors.Is(err, os.ErrNotExist):
		return files, err
	}

	var binding boundRecoveryRecord
	err = readCustodyRecord(o.path("state"), &binding)
	switch {
	case err == nil:
		req := CreateRequest{AttemptID: r.AttemptID, ProfileID: r.ProfileID, CapsuleID: r.CapsuleID,
			SurfaceID: r.SurfaceID, OwnerID: b.spec.OwnerID, Generation: r.Generation}
		native := binding.Container
		labels := expectedLabels(req, o.binding.ContainerName)
		if b.intent == nil || b.intent.PerceptionLabel == "" {
			delete(labels, dockercapsule.PerceptionLevelLabel)
		}
		if b.request.Binding == nil || binding.CapProof != *b.request.Binding ||
			native.CID != binding.CapProof.CID || native.ContainerName != o.binding.ContainerName ||
			native.ExchangeDir != b.spec.ExchangeDir || native.ImageID != b.spec.ImageID ||
			!maps.Equal(native.Labels, labels) {
			return files, errors.New("native state does not match fenced recovery")
		}
		files.StatePresent = true
	case !errors.Is(err, os.ErrNotExist):
		return files, err
	}
	absent, err := isConfirmedAbsent(o.path("ramdir"))
	if err != nil {
		return files, err
	}
	files.RAMMarkerPresent = !absent
	if files.RAMMarkerPresent {
		if err := checkPrivateDir(o.path("ramdir")); err != nil {
			return files, err
		}
	}
	if proof := b.request.Binding; proof != nil {
		var saved witnessCustody
		if err := readCustodyRecord(o.evidencePath(".binding"), &saved); err != nil {
			return files, err
		}
		if saved.Kernel != *proof || dockercapsule.ValidateKernelCapProof(*proof) != nil ||
			saved.Binding.AttemptID != r.AttemptID || saved.Binding.Generation != r.Generation ||
			saved.Binding.ReservationID != r.ID || saved.Binding.ContainerName != o.binding.ContainerName ||
			saved.Binding.ContainerID == nil || *saved.Binding.ContainerID != proof.CID {
			return files, errors.New("durable witness custody does not match the fenced binding")
		}
		o.binding, o.owned, o.network = saved.Binding, saved.Owned, saved.Network
		policy, _ := dockercapsule.ResolveNetworkPolicy(b.spec.NetworkPolicy)
		if b.intent != nil {
			policy = b.intent.NetworkPolicy
		}
		if saved.Network != nil && (!o.scopedNetwork() || !saved.Network.valid(proof.CID, policy)) {
			return files, errors.New("durable W0 network identity does not match the fenced binding")
		}
	} else {
		if b.request.IssuedCID != "" {
			o.binding.ContainerID = &b.request.IssuedCID
			o.owned = append(o.owned, []any{"container", b.request.IssuedCID})
		}
		if files.Intent != nil {
			o.owned = append(o.owned, []any{"intent", o.path("intent")})
		}
		if files.RAMMarkerPresent {
			o.owned = append(o.owned, []any{"ramdir", o.path("ramdir")})
		}
	}
	return files, nil
}

func (b *managerRecovery) ListContainers(ctx context.Context, filter string) ([]dockercapsule.RecoveryContainer, error) {
	ids, err := b.m.listMatchingContainers(ctx, filter)
	if err != nil {
		return nil, err
	}
	var rows []dockercapsule.RecoveryContainer
	for _, cid := range ids {
		p, err := b.m.inspectContainer(ctx, cid)
		if err != nil || p.ID != cid {
			return nil, errors.Join(errors.New("recovery selector returned an unverified container"), err)
		}
		row := dockercapsule.RecoveryContainer{CID: cid, Name: strings.TrimPrefix(p.Name, "/"),
			ImageID: p.Image, Labels: make(map[string]string), Running: p.Running, PID: p.PID}
		for key, value := range p.Labels {
			if strings.HasPrefix(key, "metaviewer.") {
				row.Labels[key] = value
			}
		}
		if row.Running {
			pid, err := b.m.pidObserver(row.PID)
			if err != nil || pid == nil {
				return nil, errors.Join(errors.New("running recovery PID identity unavailable"), err)
			}
			boot, err := readBootID()
			if err != nil {
				return nil, err
			}
			row.BootID, row.StartTicks = boot, pid.StartTicks
		}
		rows = append(rows, row)
	}
	return rows, nil
}

func (b *managerRecovery) RetireContainer(ctx context.Context, _ dockercapsule.Reservation, row dockercapsule.RecoveryContainer) error {
	if b.intent == nil {
		return errors.New("recovery has no matching intent")
	}
	o := b.observation
	if o.binding.ContainerID == nil {
		o.binding.ContainerID = &row.CID
		o.owned = append(o.owned, []any{"container", row.CID})
	}
	if row.Running && b.request.Binding == nil {
		if err := o.rememberProcess(ctx, row.PID, row.StartTicks, row.BootID, row.CID); err != nil {
			return err
		}
	}
	binding := ContainerBinding{ImageID: b.spec.ImageID, ExchangeDir: b.spec.ExchangeDir,
		networkPolicy: b.intent.NetworkPolicy, resourceCaps: b.spec.ResourceCaps}
	var pid *PIDIdentity
	if row.Running {
		boot, err := readBootID()
		if err != nil || boot != row.BootID {
			return errors.Join(errors.New("boot changed during recovery"), err)
		}
		pid = &PIDIdentity{PID: row.PID, StartTicks: row.StartTicks}
	}
	if b.m.fakeStateDir == "" && o.network == nil && (o.scopedNetwork() || binding.networkPolicy == dockercapsule.NetworkBridge) {
		insp, err := b.m.inspectContainer(ctx, row.CID)
		if err != nil || insp.ID != row.CID || insp.Name != "/"+row.Name ||
			!matchesOwnershipLabels(insp.Labels, row.Labels) || insp.Running != row.Running {
			return errors.Join(errors.New("W0 recovery could not recheck network ownership"), err)
		}
		if pid == nil {
			if !insp.neverStarted() {
				return errors.New("W0 recovery lacks network custody for a previously started container")
			}
			o.neverStarted = true
		} else {
			if err := validateCapsulePosture(insp, row.CID, row.Name, binding.ImageID, row.Labels,
				filepath.Dir(binding.ExchangeDir), binding.networkPolicy, true, binding.resourceCaps); err != nil {
				return fmt.Errorf("W0 recovery network posture: %w", err)
			}
			proof, err := b.m.proveBoundCaps(dockercapsule.KernelCapRequest{
				ContainerID: row.CID, PID: row.PID, Running: true, CgroupDriver: "systemd",
				CgroupParent: insp.CgroupParent, ResourceCaps: binding.resourceCaps,
			})
			if err != nil || proof == nil || proof.PID != pid.PID || proof.StartTicks != pid.StartTicks || proof.BootID != row.BootID {
				return errors.Join(errors.New("W0 recovery cannot safely sample the running capsule network"), err)
			}
			binding.CID, binding.NativePID = row.CID, *pid
			if err := o.bindNetwork(ctx, binding, *proof, insp); err != nil {
				return err
			}
			o.before["networks"] = []any{}
			for _, key := range []string{"endpoints", "veths", "netns"} {
				o.before[key] = []any{}
			}
		}
	}
	containerGone, pidGone, _, err := b.m.retireContainer(ctx, row.CID, row.Name, row.Labels, pid, &binding)
	if err != nil || !containerGone || !pidGone {
		return errors.Join(errors.New("Docker recovery retirement unproven"), err)
	}
	return nil
}

func (b *managerRecovery) CancelCommand(ctx context.Context, r dockercapsule.Reservation, receipt dockercapsule.RecoveredCommand) error {
	o := b.observation
	if !reJobID.MatchString(receipt.JobID) {
		return errors.New("invalid fenced recovery job")
	}
	var wrapper jobWrapper
	if err := readCustodyRecord(o.evidencePath(".wrapper-"+receipt.JobID), &wrapper); err != nil {
		return err
	}
	if wrapper.Reservation != r || wrapper.JobID != receipt.JobID || wrapper.PID.PID < 2 || wrapper.PID.StartTicks == 0 {
		return errors.New("command wrapper does not match the recovery job")
	}
	if err := cancelRecoveredWrapper(ctx, wrapper); err != nil {
		return err
	}
	raw, err := json.Marshal(receipt)
	if err != nil {
		return err
	}
	p := o.evidencePath(".recovered-" + receipt.JobID)
	err = writeAtomicPrivate(p, raw)
	if !errors.Is(err, os.ErrExist) {
		return err
	}
	var prior dockercapsule.RecoveredCommand
	if err := readCustodyRecord(p, &prior); err != nil || prior != receipt {
		return errors.Join(errors.New("conflicting recovered command receipt"), err)
	}
	return nil
}

func (b *managerRecovery) RemoveLocalFiles(_ context.Context, _ dockercapsule.Reservation) error {
	o := b.observation
	stateGone, ramGone := retireLocalPaths(o.path("state"), o.path("ramdir"), true)
	if !stateGone || !ramGone {
		return errors.New("Docker recovery paths remain")
	}
	return errors.Join(syncDir(filepath.Dir(o.path("state"))), syncDir(filepath.Dir(o.path("ramdir"))))
}

func (b *managerRecovery) RemoveIntent(_ context.Context, _ dockercapsule.Reservation, intent dockercapsule.Intent) error {
	return removeVerifiedIntent(b.observation.path("intent"), intent)
}

func readBootID() (string, error) {
	raw, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	return strings.TrimSpace(string(raw)), err
}

type jobWrapper struct {
	Reservation dockercapsule.Reservation
	JobID       string
	BootID      string
	PID         PIDIdentity
}

func cancelRecoveredWrapper(ctx context.Context, wrapper jobWrapper) error {
	boot, err := readBootID()
	if err != nil || boot != wrapper.BootID {
		return err
	}
	p, err := os.FindProcess(int(wrapper.PID.PID))
	if errors.Is(err, os.ErrProcessDone) {
		return nil
	}
	if err != nil {
		return err
	}
	defer p.Release()
	now, err := ReadProcPID(wrapper.PID.PID)
	if err != nil || now == nil || *now != wrapper.PID {
		return err
	}
	var signalErr error
	if err := p.WithHandle(func(uintptr) { signalErr = p.Kill() }); err != nil {
		return err
	}
	if signalErr != nil && !errors.Is(signalErr, os.ErrProcessDone) {
		return signalErr
	}
	ctx, cancel := context.WithTimeout(ctx, time.Second)
	defer cancel()
	ticker := time.NewTicker(10 * time.Millisecond)
	defer ticker.Stop()
	for {
		now, err := ReadProcPID(wrapper.PID.PID)
		if err != nil || now == nil || *now != wrapper.PID {
			return err
		}
		select {
		case <-ctx.Done():
			return fmt.Errorf("recovered wrapper remains: %w", ctx.Err())
		case <-ticker.C:
		}
	}
}

func (m *Manager) checkpoint(boundary dockercapsule.RecoveryBoundary, reservation dockercapsule.Reservation, cid, job string) {
	if m.qualificationCheckpoint != nil {
		m.qualificationCheckpoint(dockercapsule.RecoveryRequest{
			Boundary: boundary, Reservation: reservation, IssuedCID: cid, JobID: job,
		})
	}
}
