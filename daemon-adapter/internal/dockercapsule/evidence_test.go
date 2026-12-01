package dockercapsule_test

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"metaviewer/daemon-adapter/internal/dockercapsule"
	"metaviewer/daemon-adapter/internal/dockermanaged"
)

func capsuleEvidenceFixture() dockercapsule.AttemptEvidence {
	const capsuleSchema = "metaviewer.docker_capsule_contract/v0.4"
	spec := dockercapsule.RunSpec{
		Schema: capsuleSchema, Kind: "run_spec", AttemptID: strings.Repeat("b", 32),
		CapsuleID: "capsule-demo", SurfaceID: "surface-demo", ProfileID: "demo", OwnerID: "actor-demo",
		Generation: 3, ImageID: "sha256:" + strings.Repeat("c", 64), NetworkPolicy: "none",
		ResourceCaps: dockercapsule.ResourceCaps{MemoryMaxBytes: 8 << 30, PidsMax: 64},
		ExchangeDir:  "/tmp/demo/exchange", RequireRecording: true,
		RecordingID: "rec-demo", TraceDestination: "/tmp/traces",
	}
	reservationID := "demo-reservation"
	intent := &dockercapsule.Intent{
		AttemptID: spec.AttemptID, CapsuleID: spec.CapsuleID, SurfaceID: spec.SurfaceID,
		ProfileID: spec.ProfileID, OwnerID: spec.OwnerID, Generation: spec.Generation,
		ContainerName: "srf-dk-demo", ImageID: spec.ImageID, ResourceCaps: spec.ResourceCaps,
		NetworkPolicy: spec.NetworkPolicy, ReservationID: reservationID,
		BootID: "c0b44eac-1560-4a4a-9a41-20e7e496abc0", OwnerPID: dockercapsule.IntentPID{PID: 12, StartTicks: 13},
	}
	container := &dockercapsule.ContainerEvidence{
		AttemptID: spec.AttemptID, CapsuleID: spec.CapsuleID, SurfaceID: spec.SurfaceID,
		ProfileID: spec.ProfileID, OwnerID: spec.OwnerID, Generation: spec.Generation,
		ContainerName: intent.ContainerName, CID: strings.Repeat("a", 64), RunID: "srf-dk-demo", ImageID: spec.ImageID,
		Labels: map[string]string{
			"metaviewer.managed": "true", "metaviewer.attempt_id": spec.AttemptID,
			"metaviewer.capsule_id": spec.CapsuleID, "metaviewer.surface_id": spec.SurfaceID,
			"metaviewer.profile_id": spec.ProfileID, "metaviewer.owner_id": spec.OwnerID,
			"metaviewer.run_id": "srf-dk-demo", "metaviewer.generation": "3",
		},
		NativePID:   dockercapsule.IntentPID{PID: 14, StartTicks: 15},
		ExchangeDir: spec.ExchangeDir, ExchangeDevice: 3, ExchangeInode: 4,
	}
	proof := &dockercapsule.KernelCapProof{
		Schema: capsuleSchema, Kind: "cap_proof", Mode: "kernel", CID: container.CID,
		ResourceCaps: spec.ResourceCaps, PID: container.NativePID.PID, StartTicks: container.NativePID.StartTicks,
		BootID: intent.BootID, Scope: "/system.slice/docker-" + container.CID + ".scope",
	}
	exit := 0
	return dockercapsule.AttemptEvidence{
		RunSpec: spec, Intent: intent, ReservationID: &reservationID,
		Binding: &dockercapsule.AttemptBinding{Container: container, Kernel: proof},
		Receipts: []dockercapsule.CommandCapture{{
			Summary: dockercapsule.CommandSummary{
				JobID: "job-demo", Argv: []string{"/usr/bin/printf", "%s", "hello"},
				Cwd: "/profile", TimeoutMS: 1000, Cause: "exit", ExitCode: &exit, OutputComplete: true,
				ExecPID: &dockercapsule.IntentPID{PID: 21, StartTicks: 22},
			},
			Stdout: []byte("hello"), Stderr: []byte{},
			Artifacts: []dockercapsule.ArtifactCapture{{
				Ref: dockercapsule.ArtifactRef{
					Relpath: "result.txt", HostPath: "/tmp/demo/exchange/result.txt",
					Device: 3, Inode: 6, CapsuleID: spec.CapsuleID, CID: container.CID, JobID: "job-demo",
				},
				Bytes: []byte("artifact bytes"),
			}},
		}},
		Recording: &dockercapsule.RecordingCapture{
			Summary: dockercapsule.RecordingSummary{
				RecordingID: spec.RecordingID, DestinationPath: "/tmp/traces/demo/rec-demo.jsonl", State: "stopped", EventCount: 1,
			},
			Bytes: []byte("{\"event\":\"recording_stopped\"}\n"),
		},
		Events: []dockercapsule.CustodyEvent{{
			Schema: "metaviewer.docker_managed_contract/v0.3", Kind: "custody_event", Seq: 7, Stage: "command_finished",
			AttemptID: spec.AttemptID, CapsuleID: spec.CapsuleID, SurfaceID: spec.SurfaceID,
			ProfileID: spec.ProfileID, OwnerID: spec.OwnerID, Generation: spec.Generation,
		}},
	}
}

func TestSealAttemptEvidence(t *testing.T) {
	input := capsuleEvidenceFixture()
	sealed, err := dockercapsule.SealAttemptEvidence(input)
	if err != nil {
		t.Fatal(err)
	}
	if want := fmt.Sprintf("%x", sha256.Sum256(sealed.JSON)); sealed.SHA256 != want {
		t.Fatalf("bundle digest = %s, want %s", sealed.SHA256, want)
	}
	var result struct {
		Binding struct {
			CapProof dockercapsule.KernelCapProof `json:"cap_proof"`
		} `json:"binding"`
		Receipts []struct {
			Command   dockercapsule.CommandSummary
			Artifacts []dockercapsule.ArtifactRef
		}
		Recording dockercapsule.RecordingSummary
	}
	if err := json.Unmarshal(sealed.JSON, &result); err != nil {
		t.Fatal(err)
	}
	if result.Binding.CapProof != *input.Binding.Kernel {
		t.Fatal("kernel cap proof was not preserved")
	}
	command := result.Receipts[0].Command
	artifact := result.Receipts[0].Artifacts[0]
	data := input.Receipts[0]
	for _, stream := range []struct {
		name string
		got  string
		raw  []byte
	}{
		{"stdout", command.StdoutSHA256, data.Stdout},
		{"stderr", command.StderrSHA256, data.Stderr},
		{"artifact", artifact.SHA256, data.Artifacts[0].Bytes},
		{"recording", result.Recording.TraceSHA256, input.Recording.Bytes},
	} {
		if want := fmt.Sprintf("%x", sha256.Sum256(stream.raw)); stream.got != want {
			t.Errorf("%s digest = %s, want %s", stream.name, stream.got, want)
		}
	}
	if artifact.ByteCount != len(data.Artifacts[0].Bytes) || result.Recording.ByteCount != len(input.Recording.Bytes) {
		t.Fatal("sealed byte counts differ from capture")
	}
	receipt, err := dockercapsule.SealCommandReceipt(data, *input.Binding.Container)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("U1_JSON attempt %s", sealed.JSON)
	t.Logf("U1_JSON receipt %s", receipt.JSON)
}

func TestSealAttemptEvidenceConfigOnly(t *testing.T) {
	input := capsuleEvidenceFixture()
	input.Binding = &dockercapsule.AttemptBinding{Config: &dockercapsule.ConfigCapProof{
		CID: input.Binding.Container.CID, ResourceCaps: input.RunSpec.ResourceCaps,
	}}
	input.Receipts, input.Recording, input.Events = nil, nil, nil
	sealed, err := dockercapsule.SealAttemptEvidence(input)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("U1_JSON config_only %s", sealed.JSON)
}

func TestSealAttemptEvidenceReleaseAndRecovery(t *testing.T) {
	input := capsuleEvidenceFixture()
	spec := input.RunSpec
	input.Witness = &dockercapsule.W0Evidence{
		Verdict: "cleanup_verified",
		Proof: &dockercapsule.WitnessVerdict{CleanupProven: true, Reservation: dockercapsule.Reservation{
			ID: *input.ReservationID,
			ReservationRequest: dockercapsule.ReservationRequest{
				AttemptID: spec.AttemptID, ProfileID: spec.ProfileID, SurfaceID: spec.SurfaceID, CapsuleID: spec.CapsuleID,
				Generation: spec.Generation, MemoryBytes: spec.ResourceCaps.MemoryMaxBytes, Pids: spec.ResourceCaps.PidsMax,
			},
		}},
	}
	input.Teardown = &dockercapsule.TeardownSummary{
		ContainerAbsent: true, PIDAbsent: true, StateAbsent: true, RAMDirAbsent: true,
		QuarantineReleased: true, Retired: true,
	}
	input.LedgerReleased = true
	data := &input.Receipts[0]
	data.Summary.Cause, data.Summary.ExitCode, data.Summary.OutputComplete = "recovered", nil, false
	data.Artifacts = nil
	sealed, err := dockercapsule.SealAttemptEvidence(input)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("U1_JSON recovered %s", sealed.JSON)
	t.Run("stale fence", func(t *testing.T) {
		input.Witness.Proof.Reservation.Generation++
		defer func() { input.Witness.Proof.Reservation.Generation-- }()
		if _, err := dockercapsule.SealAttemptEvidence(input); err == nil {
			t.Fatal("release sealed with stale witness fence")
		}
	})
	t.Run("held unknown", func(t *testing.T) {
		input.Witness.Verdict = "held_unknown"
		if _, err := dockercapsule.SealAttemptEvidence(input); err == nil {
			t.Fatal("release sealed with held_unknown witness")
		}
	})
}

func TestSealAttemptEvidenceRefusesUnprovenEvidence(t *testing.T) {
	for _, tc := range []struct {
		name string
		edit func(*dockercapsule.AttemptEvidence)
	}{
		{"no kernel proof", func(in *dockercapsule.AttemptEvidence) { in.Binding = nil }},
		{"config-only work", func(in *dockercapsule.AttemptEvidence) {
			in.Binding = &dockercapsule.AttemptBinding{Config: &dockercapsule.ConfigCapProof{
				CID: in.Binding.Container.CID, ResourceCaps: in.RunSpec.ResourceCaps,
			}}
		}},
		{"mount-prefixed scope", func(in *dockercapsule.AttemptEvidence) {
			in.Binding.Kernel.Scope = "/sys/fs/cgroup" + in.Binding.Kernel.Scope
		}},
		{"scope CID drift", func(in *dockercapsule.AttemptEvidence) {
			in.Binding.Kernel.Scope = "/system.slice/docker-" + strings.Repeat("d", 64) + ".scope"
		}},
		{"cap drift", func(in *dockercapsule.AttemptEvidence) { in.Binding.Kernel.ResourceCaps.MemoryMaxBytes-- }},
		{"label drift", func(in *dockercapsule.AttemptEvidence) { in.Binding.Container.Labels["metaviewer.generation"] = "2" }},
		{"intent fence drift", func(in *dockercapsule.AttemptEvidence) { in.Intent.Generation++ }},
		{"no stdout bytes", func(in *dockercapsule.AttemptEvidence) { in.Receipts[0].Stdout = nil }},
		{"stdout digest mismatch", func(in *dockercapsule.AttemptEvidence) {
			in.Receipts[0].Summary.StdoutSHA256 = strings.Repeat("0", 64)
		}},
		{"oversized stderr", func(in *dockercapsule.AttemptEvidence) { in.Receipts[0].Stderr = make([]byte, 65537) }},
		{"artifact job drift", func(in *dockercapsule.AttemptEvidence) { in.Receipts[0].Artifacts[0].Ref.JobID = "job-other" }},
		{"artifact digest mismatch", func(in *dockercapsule.AttemptEvidence) {
			art := &in.Receipts[0].Artifacts[0]
			art.Ref.SHA256 = strings.Repeat("0", 64)
			art.Ref.ByteCount = len(art.Bytes)
		}},
		{"recording digest mismatch", func(in *dockercapsule.AttemptEvidence) {
			in.Recording.Summary.TraceSHA256 = strings.Repeat("0", 64)
			in.Recording.Summary.ByteCount = len(in.Recording.Bytes)
		}},
		{"recovered complete", func(in *dockercapsule.AttemptEvidence) { in.Receipts[0].Summary.Cause = "recovered" }},
		{"foreign event", func(in *dockercapsule.AttemptEvidence) { in.Events[0].AttemptID = strings.Repeat("e", 32) }},
		{"repeated custody sequence", func(in *dockercapsule.AttemptEvidence) { in.Events = append(in.Events, in.Events[0]) }},
		{"release without witness", func(in *dockercapsule.AttemptEvidence) { in.LedgerReleased = true }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			input := capsuleEvidenceFixture()
			tc.edit(&input)
			if sealed, err := dockercapsule.SealAttemptEvidence(input); err == nil || len(sealed.JSON) != 0 {
				t.Fatalf("unproven evidence sealed: err=%v", err)
			}
		})
	}
}

type psiRefusalLedger struct {
	checked bool
}

func (l *psiRefusalLedger) CheckPSI(context.Context) error {
	l.checked = true
	return dockercapsule.ErrPSIPressureExceeded
}

func (*psiRefusalLedger) Reserve(context.Context, dockercapsule.ReservationRequest) (dockercapsule.Reservation, error) {
	panic("reserve must not run after a PSI refusal")
}

func (*psiRefusalLedger) Release(context.Context, dockercapsule.Reservation) error {
	panic("release must not run without a reservation")
}

func TestManagedAdmissionRefusalsSealAsEvidence(t *testing.T) {
	for _, mode := range []string{"nil_ledger", "psi_refusal"} {
		t.Run(mode, func(t *testing.T) {
			root := t.TempDir()
			req := dockermanaged.CreateRequest{
				AttemptID: strings.Repeat("c", 32), ImageID: "sha256:" + strings.Repeat("a", 64),
				CapsuleID: "capsule-admission", SurfaceID: "surface-admission", ProfileID: "demo", OwnerID: "actor-admission",
				Generation: 1, ExchangeDir: filepath.Join(root, "profile", "exchange"),
				ResourceCaps: dockercapsule.ResourceCaps{MemoryMaxBytes: 8 << 30, PidsMax: 64},
			}
			state, ram := filepath.Join(root, "state"), filepath.Join(root, "ram")
			for _, dir := range []string{req.ExchangeDir, state, ram} {
				if err := os.MkdirAll(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			cli, log := filepath.Join(root, "fake-docker"), filepath.Join(root, "argv.log")
			fake := `#!/bin/sh
printf '%s\n' "$1" >> "$MV_DOCKER_FAKE_LOG"
case "$1" in
  image) printf '[{"Id":"%s","Config":{}}]\n' "$3" ;;
  info) printf '%s\n' systemd ;;
  *) exit 91 ;;
esac
`
			if err := os.WriteFile(cli, []byte(fake), 0700); err != nil {
				t.Fatal(err)
			}
			callerCode := dockermanaged.CodeIncompatibleCapability
			config := dockermanaged.CapsuleConfig{}
			ledger := &psiRefusalLedger{}
			if mode == "psi_refusal" {
				config.Ledger = ledger
				callerCode = dockercapsule.ErrPSIPressureExceeded.Error()
			}
			manager, err := dockermanaged.NewManager(dockermanaged.DefaultCapability("aarch64"), cli, state, ram,
				[]string{"MV_DOCKER_FAKE_LOG=" + log}, config)
			if err != nil {
				t.Fatal(err)
			}
			session, err := manager.Create(context.Background(), req)
			var refusal *dockermanaged.RefusalError
			if session != nil || !errors.As(err, &refusal) || refusal.Code != callerCode {
				t.Fatalf("create session=%v err=%v, want %s", session, err, callerCode)
			}
			events := manager.Events()
			if len(events) != 1 || events[0].Stage != "preflight_refused" || events[0].RefusalCode == nil ||
				*events[0].RefusalCode != dockermanaged.CodeIncompatibleCapability {
				t.Fatalf("expected one schema-compatible preflight_refused, got %#v", events)
			}
			calls, err := os.ReadFile(log)
			if mode == "psi_refusal" {
				if !ledger.checked || err != nil || string(calls) != "image\ninfo\n" {
					t.Fatalf("PSI check=%t, offline CLI reads=%q, err=%v", ledger.checked, calls, err)
				}
			} else if !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("nil ledger unexpectedly dispatched CLI: %q, err=%v", calls, err)
			}
			sealed, err := dockercapsule.SealAttemptEvidence(dockercapsule.AttemptEvidence{
				RunSpec: dockercapsule.RunSpec{
					Schema: "metaviewer.docker_capsule_contract/v0.4", Kind: "run_spec",
					AttemptID: req.AttemptID, CapsuleID: req.CapsuleID, ProfileID: req.ProfileID,
					OwnerID: req.OwnerID, SurfaceID: req.SurfaceID, Generation: req.Generation,
					ImageID: req.ImageID, ResourceCaps: req.ResourceCaps, ExchangeDir: "/tmp/demo/exchange",
				},
				Events: []dockercapsule.CustodyEvent{dockercapsule.CustodyEvent(events[0])},
			})
			if err != nil {
				t.Fatal(err)
			}
			t.Logf("U1_JSON %s %s", mode, sealed.JSON)
		})
	}
}
