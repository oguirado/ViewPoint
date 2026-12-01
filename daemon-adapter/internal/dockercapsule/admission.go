package dockercapsule

import (
	"context"
	"errors"
	"fmt"
	"strings"
)

var (
	ErrPSIPressureExceeded = errors.New("PSI_PRESSURE_EXCEEDED")
	ErrCleanupUnproven     = errors.New("Docker capsule cleanup witness is absent, unproven or mismatched")
)

// ReservationRequest carries the full resource demand, lease key and fence.
type ReservationRequest struct {
	AttemptID   string
	ProfileID   string
	SurfaceID   string
	CapsuleID   string
	Generation  uint64
	MemoryBytes uint64
	Pids        uint64
}

// Reservation binds the ledger-generated ID to the fenced demand.
type Reservation struct {
	ID string
	ReservationRequest
}

// AdmissionLedger is the capsule's ledger boundary. Reserve applies host
// budgets atomically, leases by attempt ID and fences by generation. Release
// verifies the same fenced reservation before returning capacity.
type AdmissionLedger interface {
	CheckPSI(context.Context) error
	Reserve(context.Context, ReservationRequest) (Reservation, error)
	Release(context.Context, Reservation) error
}

// WitnessVerdict binds the independent W0 cleanup proof to its reservation.
// CleanupProven includes the witness's planted-residual control.
type WitnessVerdict struct {
	Reservation   Reservation
	CleanupProven bool
}

type CleanupWitness interface {
	VerifyCleanup(context.Context, Reservation) (*WitnessVerdict, error)
}

// ReserveCapsule gates pressure before the ledger can acquire a lease.
func ReserveCapsule(ctx context.Context, ledger AdmissionLedger, spec RunSpec) (Reservation, error) {
	if err := ValidateRunSpec(spec); err != nil {
		return Reservation{}, err
	}
	if ledger == nil {
		return Reservation{}, errors.New("Docker capsule admission ledger is unavailable")
	}
	if err := ledger.CheckPSI(ctx); err != nil {
		return Reservation{}, fmt.Errorf("Docker capsule PSI admission: %w", err)
	}
	request := ReservationRequest{
		AttemptID: spec.AttemptID, ProfileID: spec.ProfileID, SurfaceID: spec.SurfaceID, CapsuleID: spec.CapsuleID,
		Generation: spec.Generation, MemoryBytes: spec.ResourceCaps.MemoryMaxBytes, Pids: spec.ResourceCaps.PidsMax,
	}
	reservation, err := ledger.Reserve(ctx, request)
	if err != nil {
		return Reservation{}, err
	}
	if strings.TrimSpace(reservation.ID) == "" || reservation.ReservationRequest != request {
		return Reservation{}, errors.New("unproven Docker capsule ledger reservation")
	}
	return reservation, nil
}

// ReleaseCapsule obtains a positive, matching W0 verdict before releasing the
// fenced reservation. Ledger or witness errors leave cleanup unconfirmed.
func ReleaseCapsule(ctx context.Context, ledger AdmissionLedger, reservation Reservation, witness CleanupWitness) error {
	if ledger == nil || witness == nil || strings.TrimSpace(reservation.ID) == "" ||
		!attemptIDPattern.MatchString(reservation.AttemptID) ||
		reservation.Generation == 0 || reservation.Generation > maxGeneration {
		return ErrCleanupUnproven
	}
	verdict, err := witness.VerifyCleanup(ctx, reservation)
	if err != nil {
		return errors.Join(ErrCleanupUnproven, err)
	}
	if verdict == nil || !verdict.CleanupProven || verdict.Reservation != reservation {
		return ErrCleanupUnproven
	}
	if aware, ok := ledger.(interface {
		ReleaseWithWitness(context.Context, WitnessVerdict) error
	}); ok {
		return aware.ReleaseWithWitness(ctx, *verdict)
	}
	return ledger.Release(ctx, reservation)
}
