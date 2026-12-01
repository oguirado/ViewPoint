package dockermanaged

import (
	"errors"
	"maps"
	"slices"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

func containerEvidence(b ContainerBinding) dockercapsule.ContainerEvidence {
	return dockercapsule.ContainerEvidence{
		CapsuleID: b.CapsuleID, SurfaceID: b.SurfaceID, ProfileID: b.ProfileID, AttemptID: b.AttemptID,
		OwnerID: b.OwnerID, Generation: b.Generation, ContainerName: b.ContainerName, CID: b.CID,
		RunID: b.RunID, ImageID: b.ImageID, Labels: maps.Clone(b.Labels),
		NativePID: dockercapsule.IntentPID(b.NativePID), ExchangeDir: b.ExchangeDir,
		ExchangeDevice: b.ExchangeDevice, ExchangeInode: b.ExchangeInode,
	}
}

func captureCommand(s *CommandSummary, a *ArtifactRef) dockercapsule.CommandCapture {
	c := dockercapsule.CommandCapture{
		Summary: dockercapsule.CommandSummary{
			JobID: s.JobID, Argv: slices.Clone(s.Argv), Cwd: s.Cwd, TimeoutMS: s.TimeoutMS,
			Cause: s.Cause, OutputComplete: s.OutputComplete,
			StdoutSHA256: s.StdoutSHA256, StderrSHA256: s.StderrSHA256,
		},
		Stdout: append([]byte{}, s.Stdout...), Stderr: append([]byte{}, s.Stderr...),
	}
	if s.ExitCode != nil {
		value := *s.ExitCode
		c.Summary.ExitCode = &value
	}
	if s.Signal != nil {
		value := *s.Signal
		c.Summary.Signal = &value
	}
	if s.ExecPID != nil {
		value := dockercapsule.IntentPID(*s.ExecPID)
		c.Summary.ExecPID = &value
	}
	if a != nil {
		c.Artifacts = []dockercapsule.ArtifactCapture{{
			Ref: dockercapsule.ArtifactRef{
				Relpath: a.Relpath, HostPath: a.HostPath, SHA256: a.SHA256, ByteCount: a.ByteCount,
				Device: a.Device, Inode: a.Inode, CapsuleID: a.CapsuleID, CID: a.CID, JobID: a.JobID,
			},
			Bytes: a.raw,
		}}
	}
	return c
}

// SealAttempt snapshots the manager's observations for this session. It can
// attest to a completed ledger release only after retirement and W0.
func (m *Manager) SealAttempt(sess *ManagedSession) (dockercapsule.SealedEvidence, error) {
	if sess == nil || sess.manager != m {
		return dockercapsule.SealedEvidence{}, errors.New("evidence requires a session from this manager")
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if sess.running != nil {
		return dockercapsule.SealedEvidence{}, errors.New("attempt evidence cannot be sealed during an active command")
	}
	binding := containerEvidence(sess.Binding)
	evidence := dockercapsule.AttemptEvidence{
		RunSpec: sess.runSpec, Intent: &sess.intent,
		ReservationID: &sess.Reservation.ID,
		Binding:       &dockercapsule.AttemptBinding{Container: &binding, Kernel: &sess.capProof},
		Receipts:      sess.receipts, LedgerReleased: sess.ledgerReleased,
	}
	if sess.Recording != nil {
		evidence.Recording = &dockercapsule.RecordingCapture{
			Summary: dockercapsule.RecordingSummary(*sess.Recording), Bytes: sess.traceCapture,
		}
	}
	for _, event := range m.events {
		if event.AttemptID == sess.runSpec.AttemptID && event.Generation == sess.runSpec.Generation {
			evidence.Events = append(evidence.Events, dockercapsule.CustodyEvent(event))
		}
	}
	if sess.Teardown != nil {
		value := dockercapsule.TeardownSummary(*sess.Teardown)
		evidence.Teardown = &value
		if sess.witness != nil {
			evidence.Witness = &dockercapsule.W0Evidence{Verdict: "held_unknown"}
		}
	}
	if sess.witnessProof != nil {
		evidence.Witness = &dockercapsule.W0Evidence{Verdict: "settled", Proof: sess.witnessProof}
	}
	return dockercapsule.SealAttemptEvidence(evidence)
}
