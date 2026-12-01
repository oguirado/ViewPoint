package dockercapsule

import (
	"context"
	"errors"
	"fmt"
	"maps"
	"regexp"
	"strconv"
	"strings"
)

type RecoveryBoundary string

const (
	BoundaryB1 RecoveryBoundary = "B1"
	BoundaryB2 RecoveryBoundary = "B2"
	BoundaryB3 RecoveryBoundary = "B3"
	BoundaryB4 RecoveryBoundary = "B4"
	BoundaryB5 RecoveryBoundary = "B5"
	BoundaryB6 RecoveryBoundary = "B6"
	BoundaryB7 RecoveryBoundary = "B7"
	BoundaryB8 RecoveryBoundary = "B8"
)

type RecoveryState string

const (
	RecoveryReleasedNeverAllocated RecoveryState = "released_never_allocated"
	RecoveryAllocated              RecoveryState = "allocated"
	RecoveryRetired                RecoveryState = "retired"
	RecoveryHeldUnknown            RecoveryState = "held_unknown"
)

var ErrRecoveryHeld = errors.New("Docker capsule recovery held_unknown")

type RecoveryRequest struct {
	Boundary    RecoveryBoundary
	PriorState  RecoveryState
	Reservation Reservation
	// IssuedCID is an independently recorded create result when available.
	IssuedCID string
	// Binding is the durable kernel proof from the persisted state, or its
	// custody copy when local state has already been removed.
	Binding *KernelCapProof
	JobID   string // durable command-port job at B6
}

type RecoveryResult struct {
	Boundary     RecoveryBoundary
	InitialState RecoveryState // allocated when native allocation is proven
	State        RecoveryState
}

// CanRetry permits at most two infrastructure retries after verified release.
func (r RecoveryResult) CanRetry(completedRetries uint) bool {
	return completedRetries < 2 &&
		(r.State == RecoveryRetired || r.State == RecoveryReleasedNeverAllocated)
}

type RecoveryFiles struct {
	// Intent is the decoded intent at the exact attempt path. A missing or
	// unreadable view must return an error unless absence is proven.
	Intent           *Intent
	StatePresent     bool
	RAMMarkerPresent bool
}

type RecoveryContainer struct {
	CID, Name, ImageID string
	Labels             map[string]string
	Running            bool
	PID, StartTicks    uint64
	BootID             string
}

type RecoveredCommand struct {
	JobID          string
	Cause          string
	OutputComplete bool
}

// RecoveryBackend supplies effectors for the pinned local daemon and custody
// roots. LockRecovery verifies the current reservation fence and proves the
// owner is gone. It excludes dispatch and other recovery for the profile
// through release. File methods use the exact owned paths and are idempotent.
// RetireContainer rechecks identity, labels, posture and running PID before
// stop and again before rm -f -v, using the full CID and Docker operations only.
// CancelCommand cancels through the port and persists the supplied receipt
// idempotently for the fenced job.
type RecoveryBackend interface {
	LockRecovery(context.Context, Reservation) (state RecoveryState, unlock func(), err error)
	// HoldRecovery persists held_unknown under the acquired fence so another
	// automated caller cannot resume the quarantined attempt.
	HoldRecovery(context.Context, Reservation) error
	ReadRecoveryFiles(context.Context, Reservation) (RecoveryFiles, error)
	// ListContainers returns a complete, successful inventory for the exact
	// Docker filter. For running containers it samples the host boot ID
	// and PID start ticks. An unavailable view is an error.
	ListContainers(ctx context.Context, filter string) ([]RecoveryContainer, error)
	PreviewPreDispatchReclaim(context.Context, Reservation) (action string, err error)
	// ProveNeverAllocated is needed when create was issued and empty
	// inventory alone does not establish its outcome.
	ProveNeverAllocated(context.Context, Reservation) (bool, error)
	RetireContainer(context.Context, Reservation, RecoveryContainer) error
	CancelCommand(context.Context, Reservation, RecoveredCommand) error
	RemoveLocalFiles(context.Context, Reservation) error
	RemoveIntent(context.Context, Reservation, Intent) error
}

// RecoveryWitness also verifies cleanup while the exact, fenced intent is
// retained as the write-ahead anchor. Every other residual is a refusal.
// VerifyCleanup is the final W0 sample and requires the intent to be absent.
type RecoveryWitness interface {
	CleanupWitness
	VerifyCleanupWithIntent(context.Context, Reservation, Intent) (*WitnessVerdict, error)
}

// RecoverDockerCapsule settles a crash boundary using the supplied offline
// or native backend. On uncertainty it keeps the reservation and quarantine.
// An existing held_unknown requires an operator decision outside this resolver.
func RecoverDockerCapsule(ctx context.Context, req RecoveryRequest, backend RecoveryBackend, ledger AdmissionLedger, witness RecoveryWitness) (RecoveryResult, error) {
	result := RecoveryResult{Boundary: req.Boundary, State: RecoveryHeldUnknown}
	if err := recoverDockerCapsule(ctx, req, backend, ledger, witness, &result); err != nil {
		return result, errors.Join(ErrRecoveryHeld, err)
	}
	return result, nil
}

func recoverDockerCapsule(ctx context.Context, req RecoveryRequest, backend RecoveryBackend, ledger AdmissionLedger, witness RecoveryWitness, result *RecoveryResult) (err error) {
	if req.PriorState != "" && req.PriorState != RecoveryAllocated {
		return errors.New("prior recovery state requires operator review")
	}
	if backend == nil || ledger == nil || witness == nil {
		return errors.New("recovery backend, ledger or witness unavailable")
	}
	name, knownCID, err := recoveryCoordinates(req)
	if err != nil {
		return err
	}
	res := req.Reservation
	state, unlock, err := backend.LockRecovery(ctx, res)
	if err != nil {
		return err
	}
	if unlock == nil {
		return errors.New("recovery fence was not acquired")
	}
	defer unlock()
	if state != "" && state != RecoveryAllocated {
		return errors.New("ledger recovery state requires operator review")
	}
	defer func() {
		if err != nil {
			err = errors.Join(err, backend.HoldRecovery(context.WithoutCancel(ctx), res))
		}
	}()

	files, err := backend.ReadRecoveryFiles(ctx, res)
	if err != nil {
		return err
	}
	if files.Intent != nil && !matchesRecoveryIntent(*files.Intent, res, name) {
		return errors.New("intent does not match the reservation")
	}
	if err := checkRecoveryFiles(req.Boundary, files); err != nil {
		return err
	}
	container, err := inventoryRecoveryContainer(ctx, backend, res, files.Intent, name, knownCID)
	if err != nil {
		return err
	}
	if container != nil && (req.Boundary == BoundaryB1 || req.Boundary == BoundaryB2 || req.Boundary == BoundaryB8) {
		return errors.New("unexpected container at this recovery boundary")
	}
	if container == nil && knownCID == "" && req.Boundary >= BoundaryB4 {
		return errors.New("allocated container has no recoverable identity")
	}
	allocated := container != nil || knownCID != ""
	if allocated {
		result.InitialState = RecoveryAllocated
	} else if state == RecoveryAllocated || req.PriorState == RecoveryAllocated {
		return errors.New("prior allocation has no recoverable identity")
	}
	if req.Boundary == BoundaryB1 {
		action, err := backend.PreviewPreDispatchReclaim(ctx, res)
		if err != nil || action != "would_remove" {
			return errors.Join(errors.New("pre-dispatch reclaim was not proven"), err)
		}
	}
	if req.Boundary == BoundaryB3 && !allocated {
		never, err := backend.ProveNeverAllocated(ctx, res)
		if err != nil || !never {
			return errors.Join(errors.New("create outcome remains unknown"), err)
		}
	}
	if container != nil && req.Binding != nil && container.Running &&
		container.BootID == req.Binding.BootID && container.PID != req.Binding.PID {
		return errors.New("running container PID differs from the durable binding")
	}
	if req.Boundary == BoundaryB6 {
		receipt := RecoveredCommand{JobID: req.JobID, Cause: "recovered", OutputComplete: false}
		if err := backend.CancelCommand(ctx, res, receipt); err != nil {
			return err
		}
	}
	if container != nil {
		// A persisted PID can be reused after this process or boot. It is
		// never a signal target. W0 compares the full recorded identity.
		if err := backend.RetireContainer(ctx, res, *container); err != nil {
			return err
		}
		still, err := inventoryRecoveryContainer(ctx, backend, res, files.Intent, name, container.CID)
		if err != nil || still != nil {
			return errors.Join(errors.New("container absence was not proven"), err)
		}
	}
	if files.StatePresent || files.RAMMarkerPresent {
		if err := backend.RemoveLocalFiles(ctx, res); err != nil {
			return err
		}
	}
	if files.Intent != nil {
		verdict, err := witness.VerifyCleanupWithIntent(ctx, res, *files.Intent)
		if err != nil || verdict == nil || !verdict.CleanupProven || verdict.Reservation != res {
			return errors.Join(ErrCleanupUnproven, err)
		}
		if err := backend.RemoveIntent(ctx, res, *files.Intent); err != nil {
			return err
		}
	}
	if err := ReleaseCapsule(ctx, ledger, res, witness); err != nil {
		return err
	}
	result.State = RecoveryReleasedNeverAllocated
	if allocated {
		result.State = RecoveryRetired
	}
	return nil
}

func recoveryCoordinates(req RecoveryRequest) (name, cid string, err error) {
	switch req.Boundary {
	case BoundaryB1, BoundaryB2, BoundaryB3, BoundaryB4, BoundaryB5, BoundaryB6, BoundaryB7, BoundaryB8:
	default:
		return "", "", errors.New("unknown recovery boundary")
	}
	r := req.Reservation
	if strings.TrimSpace(r.ID) == "" || !attemptIDPattern.MatchString(r.AttemptID) ||
		!profileIDPattern.MatchString(r.ProfileID) || strings.HasPrefix(r.ProfileID, "srf-id-cuentas-") ||
		strings.HasPrefix(r.ProfileID, "srf-id-perplexity-") || strings.HasPrefix(r.ProfileID, "srf-pg-") ||
		!capsuleIDPattern.MatchString(r.CapsuleID) || !surfaceIDPattern.MatchString(r.SurfaceID) ||
		r.Generation == 0 || r.Generation > maxGeneration ||
		ValidateResourceCaps(ResourceCaps{MemoryMaxBytes: r.MemoryBytes, PidsMax: r.Pids}) != nil {
		return "", "", errors.New("invalid recovery reservation")
	}
	if (req.Boundary == BoundaryB6) != (strings.TrimSpace(req.JobID) != "") {
		return "", "", errors.New("recovery job identity does not match the boundary")
	}
	if req.Boundary <= BoundaryB2 && (req.IssuedCID != "" || req.Binding != nil) ||
		req.Boundary < BoundaryB5 && req.Binding != nil ||
		req.Boundary >= BoundaryB5 && req.Binding == nil {
		return "", "", errors.New("allocation evidence does not match the boundary")
	}
	cid = req.IssuedCID
	if req.Binding != nil {
		b := req.Binding
		if (cid != "" && cid != b.CID) || b.PID == 0 || b.StartTicks == 0 ||
			!kernelBootID.MatchString(b.BootID) || b.ResourceCaps != (ResourceCaps{MemoryMaxBytes: r.MemoryBytes, PidsMax: r.Pids}) {
			return "", "", errors.New("invalid recovery binding")
		}
		cid = b.CID
	}
	if (cid != "" || req.Binding != nil) && !fullContainerID.MatchString(cid) {
		return "", "", errors.New("recovery requires a full container ID")
	}
	return "srf-dk-" + r.ProfileID, cid, nil
}

func checkRecoveryFiles(boundary RecoveryBoundary, files RecoveryFiles) error {
	switch boundary {
	case BoundaryB1:
		if files.Intent != nil || files.StatePresent || files.RAMMarkerPresent {
			return errors.New("pre-dispatch recovery found a custody file")
		}
	case BoundaryB2, BoundaryB3, BoundaryB4:
		if files.Intent == nil || files.StatePresent {
			return errors.New("pre-bind recovery has inconsistent custody files")
		}
	case BoundaryB5, BoundaryB6:
		if files.Intent == nil || !files.StatePresent {
			return errors.New("post-bind recovery lacks durable custody files")
		}
	case BoundaryB7:
		if files.Intent == nil && (files.StatePresent || files.RAMMarkerPresent) {
			return errors.New("retirement lost the durable intent")
		}
	case BoundaryB8:
		if files.StatePresent || files.RAMMarkerPresent {
			return errors.New("custody files remain after witness")
		}
	}
	return nil
}

func matchesRecoveryIntent(i Intent, r Reservation, name string) bool {
	return i.AttemptID == r.AttemptID && i.ProfileID == r.ProfileID && i.CapsuleID == r.CapsuleID &&
		i.SurfaceID == r.SurfaceID && i.Generation == r.Generation && i.ReservationID == r.ID &&
		i.ContainerName == name && ownerIDPattern.MatchString(i.OwnerID) && imageIDPattern.MatchString(i.ImageID) &&
		i.ResourceCaps == (ResourceCaps{MemoryMaxBytes: r.MemoryBytes, PidsMax: r.Pids}) &&
		(i.NetworkPolicy == NetworkNone || i.NetworkPolicy == NetworkBridge) &&
		(i.PerceptionLabel == "" || i.PerceptionLabel == "0") &&
		kernelBootID.MatchString(i.BootID) && i.OwnerPID.PID > 0 && i.OwnerPID.StartTicks > 0
}

func inventoryRecoveryContainer(ctx context.Context, backend RecoveryBackend, r Reservation, intent *Intent, name, cid string) (*RecoveryContainer, error) {
	filters := []string{"label=metaviewer.attempt_id=" + r.AttemptID, "name=^/" + regexp.QuoteMeta(name) + "$"}
	if cid != "" {
		filters = append(filters, "id="+cid)
	}
	var candidate *RecoveryContainer
	matchedViews := 0
	for _, filter := range filters {
		rows, err := backend.ListContainers(ctx, filter)
		if err != nil {
			return nil, fmt.Errorf("%s inventory: %w", filter, err)
		}
		if len(rows) > 1 {
			return nil, errors.New("ambiguous recovery inventory")
		}
		if len(rows) == 0 {
			continue
		}
		row := rows[0]
		if candidate != nil && (row.CID != candidate.CID || row.Name != candidate.Name ||
			row.ImageID != candidate.ImageID || row.Running != candidate.Running ||
			row.PID != candidate.PID || row.StartTicks != candidate.StartTicks || row.BootID != candidate.BootID ||
			!maps.Equal(row.Labels, candidate.Labels)) {
			return nil, errors.New("inconsistent recovery inventory")
		}
		candidate = &row
		matchedViews++
	}
	if candidate == nil {
		return nil, nil
	}
	if intent == nil || !fullContainerID.MatchString(candidate.CID) || (cid != "" && candidate.CID != cid) ||
		candidate.Name != name || candidate.ImageID != intent.ImageID || candidate.Running != (candidate.PID != 0) {
		return nil, errors.New("foreign or unverified container")
	}
	if candidate.Running && (candidate.StartTicks == 0 || !kernelBootID.MatchString(candidate.BootID)) {
		return nil, errors.New("running container lacks a kernel process identity")
	}
	if !candidate.Running && (candidate.StartTicks != 0 || candidate.BootID != "") {
		return nil, errors.New("stopped container has an inconsistent process identity")
	}
	labels := map[string]string{
		"metaviewer.managed":    "true",
		"metaviewer.capsule_id": r.CapsuleID,
		"metaviewer.surface_id": r.SurfaceID,
		"metaviewer.profile_id": r.ProfileID,
		"metaviewer.attempt_id": r.AttemptID,
		"metaviewer.owner_id":   intent.OwnerID,
		"metaviewer.run_id":     name,
		"metaviewer.generation": strconv.FormatUint(r.Generation, 10),
	}
	if intent.PerceptionLabel != "" {
		labels[PerceptionLevelLabel] = intent.PerceptionLabel
	}
	if !maps.Equal(candidate.Labels, labels) {
		return nil, errors.New("foreign or unverified container labels")
	}
	if matchedViews != len(filters) {
		return nil, errors.New("owned container was missing from a recovery inventory view")
	}
	return candidate, nil
}
