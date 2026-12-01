package dockermanaged

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

func TestPythonLedgerFencesProofAndPIDCapacity(t *testing.T) {
	root := t.TempDir()
	mk := func(name string) string {
		t.Helper()
		path := filepath.Join(root, name)
		if err := os.Mkdir(path, 0700); err != nil {
			t.Fatal(err)
		}
		return path
	}
	profiles := mk("profiles")
	mk("profiles/first-profile")
	mk("profiles/second-profile")
	script, err := filepath.Abs("../../../tools/docker_capsule_ledger.py")
	if err != nil {
		t.Fatal(err)
	}
	ledger, err := NewPythonLedger(PythonLedgerConfig{
		Root: mk("ledger"), ProfileRoot: profiles, Script: script, PIDBudget: 64,
	})
	if err != nil {
		t.Fatal(err)
	}
	telemetry := filepath.Join(root, "telemetry.json")
	payload := `{"schema":"admission_telemetry_snapshot/v0.2","captured_mono_ns":0,"host_arch":"aarch64","meminfo_raw":"MemTotal: 104857600 kB\nMemAvailable: 83886080 kB\n","psi_memory_raw":"some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n","psi_cpu_raw":"","psi_io_raw":"","scope":null}`
	if err := os.WriteFile(telemetry, []byte(payload), 0600); err != nil {
		t.Fatal(err)
	}
	ledger.offlineTelemetry = telemetry
	req := dockercapsule.ReservationRequest{
		AttemptID: strings.Repeat("a", 32), ProfileID: "first-profile",
		SurfaceID: "surface-first", CapsuleID: "capsule-first",
		Generation: 1, MemoryBytes: dockercapsule.DefaultMemoryBytes, Pids: 64,
	}
	reservation, err := ledger.Reserve(t.Context(), req)
	if err != nil || reservation.ID == "" {
		t.Fatalf("reservation: %+v, %v", reservation, err)
	}
	if err := ledger.Release(t.Context(), reservation); !errors.Is(err, dockercapsule.ErrCleanupUnproven) {
		t.Fatalf("unwitnessed release accepted: %v", err)
	}
	if err := ledger.ReleaseWithWitness(t.Context(), dockercapsule.WitnessVerdict{Reservation: reservation}); err == nil {
		t.Fatal("negative cleanup verdict accepted")
	}
	forged := reservation
	forged.Generation++
	var refusal *LedgerRefusal
	if err := ledger.ReleaseWithWitness(t.Context(), dockercapsule.WitnessVerdict{Reservation: forged, CleanupProven: true}); !errors.As(err, &refusal) ||
		refusal.Code != "STALE_LEASE_GENERATION" {
		t.Fatalf("stale release did not fail at the fence: %v", err)
	}
	_, unlock, err := ledger.LockRecovery(t.Context(), reservation)
	if err == nil || unlock != nil {
		t.Fatal("recovery admitted the live reservation owner")
	}
	second := req
	second.AttemptID, second.ProfileID = strings.Repeat("b", 32), "second-profile"
	second.SurfaceID, second.CapsuleID = "surface-second", "capsule-second"
	if _, err := ledger.Reserve(t.Context(), second); !errors.As(err, &refusal) || refusal.Code != "PID_CAPACITY_EXCEEDED" {
		t.Fatalf("held PID reservation did not count against total capacity: %v", err)
	}
	if err := ledger.ReleaseWithWitness(t.Context(), dockercapsule.WitnessVerdict{Reservation: reservation, CleanupProven: true}); err != nil {
		t.Fatal(err)
	}
	secondReservation, err := ledger.Reserve(t.Context(), second)
	if err != nil {
		t.Fatalf("released PID capacity was not reusable: %v", err)
	}
	if err := ledger.handoffCreate(t.Context(), secondReservation); err != nil {
		t.Fatal(err)
	}
	state, unlock, err := ledger.LockRecovery(t.Context(), secondReservation)
	if err != nil || unlock == nil || state != "" {
		t.Fatalf("live owner could not hand off the exact failed-create fence: state=%q, %v", state, err)
	}
	defer unlock()
	if err := ledger.ReleaseWithWitness(t.Context(), dockercapsule.WitnessVerdict{
		Reservation: secondReservation, CleanupProven: true,
	}); err != nil {
		t.Fatal(err)
	}
}
