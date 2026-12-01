package dockercapsule

import (
	"context"
	"errors"
	"reflect"
	"testing"
)

type admissionLedgerFake struct {
	calls   []string
	psiErr  error
	request ReservationRequest
	release Reservation
}

func (f *admissionLedgerFake) CheckPSI(context.Context) error {
	f.calls = append(f.calls, "psi")
	return f.psiErr
}

func (f *admissionLedgerFake) Reserve(_ context.Context, request ReservationRequest) (Reservation, error) {
	f.calls = append(f.calls, "reserve")
	f.request = request
	return Reservation{ID: "lease-1", ReservationRequest: request}, nil
}

func (f *admissionLedgerFake) Release(_ context.Context, reservation Reservation) error {
	f.calls = append(f.calls, "release")
	f.release = reservation
	return nil
}

type witnessFake struct {
	ledger  *admissionLedgerFake
	verdict *WitnessVerdict
	err     error
}

func (w witnessFake) VerifyCleanup(context.Context, Reservation) (*WitnessVerdict, error) {
	w.ledger.calls = append(w.ledger.calls, "witness")
	return w.verdict, w.err
}

func TestAdmissionReservesFullCapsAndFence(t *testing.T) {
	ledger := &admissionLedgerFake{}
	spec := fixtureRunSpec(t)
	lease, err := ReserveCapsule(t.Context(), ledger, spec)
	if err != nil {
		t.Fatal(err)
	}
	want := ReservationRequest{
		AttemptID: spec.AttemptID, ProfileID: spec.ProfileID, SurfaceID: spec.SurfaceID, CapsuleID: spec.CapsuleID,
		Generation: spec.Generation, MemoryBytes: spec.ResourceCaps.MemoryMaxBytes, Pids: spec.ResourceCaps.PidsMax,
	}
	if lease.ID != "lease-1" || lease.ReservationRequest != want || ledger.request != want ||
		!reflect.DeepEqual(ledger.calls, []string{"psi", "reserve"}) {
		t.Fatalf("reservation or call order mismatch: %+v, %+v", lease, ledger)
	}
}

func TestAdmissionPSIRefusesBeforeReservation(t *testing.T) {
	ledger := &admissionLedgerFake{psiErr: ErrPSIPressureExceeded}
	if _, err := ReserveCapsule(t.Context(), ledger, fixtureRunSpec(t)); !errors.Is(err, ErrPSIPressureExceeded) {
		t.Fatalf("PSI refusal = %v", err)
	}
	if !reflect.DeepEqual(ledger.calls, []string{"psi"}) {
		t.Fatalf("reservation reached after PSI refusal: %v", ledger.calls)
	}
}

func TestAdmissionReleaseRequiresMatchingIndependentWitness(t *testing.T) {
	ledger := &admissionLedgerFake{}
	lease, err := ReserveCapsule(t.Context(), ledger, fixtureRunSpec(t))
	if err != nil {
		t.Fatal(err)
	}
	stale := lease
	stale.Generation--
	for _, test := range []struct {
		name    string
		witness CleanupWitness
	}{
		{"missing-witness", nil},
		{"missing-verdict", witnessFake{ledger: ledger}},
		{"held-unknown", witnessFake{ledger: ledger, verdict: &WitnessVerdict{Reservation: lease}}},
		{"stale-generation", witnessFake{ledger: ledger, verdict: &WitnessVerdict{Reservation: stale, CleanupProven: true}}},
		{"read-error", witnessFake{ledger: ledger, err: errors.New("cleanup inventory unavailable")}},
	} {
		t.Run(test.name, func(t *testing.T) {
			if err := ReleaseCapsule(t.Context(), ledger, lease, test.witness); !errors.Is(err, ErrCleanupUnproven) {
				t.Fatalf("release result = %v", err)
			}
			if ledger.release.ID != "" {
				t.Fatalf("unproven cleanup released %+v", ledger.release)
			}
		})
	}
	ledger.calls = nil
	witness := witnessFake{ledger: ledger, verdict: &WitnessVerdict{Reservation: lease, CleanupProven: true}}
	if err := ReleaseCapsule(t.Context(), ledger, lease, witness); err != nil {
		t.Fatal(err)
	}
	if ledger.release != lease || !reflect.DeepEqual(ledger.calls, []string{"witness", "release"}) {
		t.Fatalf("release binding or order mismatch: %+v", ledger)
	}
}
