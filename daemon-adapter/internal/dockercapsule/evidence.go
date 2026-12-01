package dockercapsule

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"
)

const managedContractSchema = "metaviewer.docker_managed_contract/v0.3"

var (
	proofScopePattern  = regexp.MustCompile(`^/(?:[A-Za-z0-9_.-]+[.]slice/)*docker-[0-9a-f]{64}[.]scope$`)
	runIDPattern       = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{3,127}$`)
	evidenceCWDPattern = regexp.MustCompile(`^/profile(?:/[A-Za-z0-9._-]+)*$`)
	artifactPattern    = regexp.MustCompile(`^[A-Za-z0-9_][A-Za-z0-9._/-]{0,511}$`)
)

// ContainerEvidence is the v0.3 container_binding shared by U1.
type ContainerEvidence struct {
	CapsuleID      string            `json:"capsule_id"`
	SurfaceID      string            `json:"surface_id"`
	ProfileID      string            `json:"profile_id"`
	AttemptID      string            `json:"attempt_id"`
	OwnerID        string            `json:"owner_id"`
	Generation     uint64            `json:"generation"`
	ContainerName  string            `json:"container_name"`
	CID            string            `json:"cid"`
	RunID          string            `json:"run_id"`
	ImageID        string            `json:"image_id"`
	Labels         map[string]string `json:"labels"`
	NativePID      IntentPID         `json:"native_pid"`
	ExchangeDir    string            `json:"exchange_dir"`
	ExchangeDevice uint64            `json:"exchange_device"`
	ExchangeInode  uint64            `json:"exchange_inode"`
}

// ConfigCapProof records observed pre-start configuration. It cannot prove work.
type ConfigCapProof struct {
	CID          string       `json:"cid"`
	ResourceCaps ResourceCaps `json:"resource_caps"`
}

// AttemptBinding carries exactly one proof. Only a kernel proof has a container.
type AttemptBinding struct {
	Container *ContainerEvidence
	Kernel    *KernelCapProof
	Config    *ConfigCapProof
}

// CommandSummary uses the v0.3 command fields, with "recovered" added by U1.
type CommandSummary struct {
	JobID          string     `json:"job_id"`
	Argv           []string   `json:"argv"`
	Cwd            string     `json:"cwd"`
	TimeoutMS      int        `json:"timeout_ms"`
	Cause          string     `json:"cause"`
	ExitCode       *int       `json:"exit_code"`
	Signal         *int       `json:"signal"`
	OutputComplete bool       `json:"output_complete"`
	StdoutSHA256   string     `json:"stdout_sha256"`
	StderrSHA256   string     `json:"stderr_sha256"`
	ExecPID        *IntentPID `json:"exec_pid"`
}

type ArtifactRef struct {
	Relpath   string `json:"relpath"`
	HostPath  string `json:"host_path"`
	SHA256    string `json:"sha256"`
	ByteCount int    `json:"byte_count"`
	Device    uint64 `json:"device"`
	Inode     uint64 `json:"inode"`
	CapsuleID string `json:"capsule_id"`
	CID       string `json:"cid"`
	JobID     string `json:"job_id"`
}

type RecordingSummary struct {
	RecordingID     string `json:"recording_id"`
	DestinationPath string `json:"destination_path"`
	TraceSHA256     string `json:"trace_sha256"`
	ByteCount       int    `json:"byte_count"`
	EventCount      int    `json:"event_count"`
	State           string `json:"state"`
}

type CustodyEvent struct {
	Schema      string  `json:"schema"`
	Kind        string  `json:"kind"`
	Seq         uint64  `json:"seq"`
	Stage       string  `json:"stage"`
	AttemptID   string  `json:"attempt_id"`
	CapsuleID   string  `json:"capsule_id"`
	SurfaceID   string  `json:"surface_id"`
	ProfileID   string  `json:"profile_id"`
	OwnerID     string  `json:"owner_id"`
	Generation  uint64  `json:"generation"`
	RefusalCode *string `json:"refusal_code"`
	Detail      string  `json:"detail"`
}

type TeardownSummary struct {
	ContainerAbsent    bool `json:"container_absent"`
	PIDAbsent          bool `json:"pid_absent"`
	StateAbsent        bool `json:"state_absent"`
	RAMDirAbsent       bool `json:"ram_dir_absent"`
	QuarantineReleased bool `json:"quarantine_released"`
	Retired            bool `json:"retired"`
}

// Capture bytes come from the adapter and are never serialized. An empty,
// non-nil slice denotes an observed empty stream, artifact or recording.
type CommandCapture struct {
	Summary   CommandSummary
	Stdout    []byte
	Stderr    []byte
	Artifacts []ArtifactCapture
}

type ArtifactCapture struct {
	Ref   ArtifactRef
	Bytes []byte
}

type RecordingCapture struct {
	Summary RecordingSummary
	Bytes   []byte
}

type W0Evidence struct {
	Verdict string          `json:"verdict"`
	Proof   *WitnessVerdict `json:"-"`
}

// AttemptEvidence contains the inputs needed to seal one attempt.
// LedgerReleased attests a completed
// release of the matching fenced reservation.
type AttemptEvidence struct {
	RunSpec        RunSpec
	Intent         *Intent
	ReservationID  *string
	Binding        *AttemptBinding
	Receipts       []CommandCapture
	Recording      *RecordingCapture
	Events         []CustodyEvent
	Teardown       *TeardownSummary
	Witness        *W0Evidence
	LedgerReleased bool
}

// SealedEvidence contains U1 JSON and its SHA-256 over the exact emitted bytes.
type SealedEvidence struct {
	JSON   []byte
	SHA256 string
}

type bindingEvidence struct {
	Container *ContainerEvidence `json:"container"`
	CapProof  any                `json:"cap_proof"`
}

type commandReceipt struct {
	Schema    string         `json:"schema"`
	Kind      string         `json:"kind"`
	Command   CommandSummary `json:"command"`
	Artifacts []ArtifactRef  `json:"artifacts"`
}

type attemptEvidenceWire struct {
	Schema         string            `json:"schema"`
	Kind           string            `json:"kind"`
	RunSpec        RunSpec           `json:"run_spec"`
	Intent         *Intent           `json:"intent"`
	ReservationID  *string           `json:"reservation_id"`
	Binding        *bindingEvidence  `json:"binding"`
	Receipts       []commandReceipt  `json:"receipts"`
	Recording      *RecordingSummary `json:"recording"`
	Events         []CustodyEvent    `json:"events"`
	Teardown       *TeardownSummary  `json:"teardown"`
	Witness        *W0Evidence       `json:"witness"`
	LedgerReleased bool              `json:"ledger_released"`
}

// ValidateKernelCapProof checks the U1 proof shape and the scope's CID. It
// validates a previously observed proof without re-sampling a retired capsule.
func ValidateKernelCapProof(proof KernelCapProof) error {
	if proof.Schema != contractSchema || proof.Kind != "cap_proof" || proof.Mode != "kernel" ||
		!fullContainerID.MatchString(proof.CID) || !kernelBootID.MatchString(proof.BootID) ||
		proof.PID == 0 || proof.StartTicks == 0 || !proofScopePattern.MatchString(proof.Scope) ||
		filepath.Base(proof.Scope) != "docker-"+proof.CID+".scope" {
		return fmt.Errorf("%w: invalid kernel cap proof identity or scope", ErrMismatchedContainer)
	}
	return ValidateResourceCaps(proof.ResourceCaps)
}

// SealAttemptEvidence verifies the relationships U1 cannot express and seals
// the bundle using digests derived from captured bytes.
func SealAttemptEvidence(input AttemptEvidence) (SealedEvidence, error) {
	spec := input.RunSpec
	if err := ValidateRunSpec(spec); err != nil {
		return SealedEvidence{}, err
	}
	if (spec.TraceDestination != "" && !utf8.ValidString(spec.TraceDestination)) ||
		!utf8.ValidString(spec.ExchangeDir) {
		return SealedEvidence{}, errors.New("run_spec evidence contains an invalid UTF-8 path")
	}
	if input.ReservationID != nil && !nonemptyEvidenceText(*input.ReservationID) {
		return SealedEvidence{}, errors.New("invalid evidence reservation ID")
	}
	network, _ := ResolveNetworkPolicy(spec.NetworkPolicy)
	if intent := input.Intent; intent != nil {
		if input.ReservationID == nil || intent.ReservationID != *input.ReservationID ||
			intent.AttemptID != spec.AttemptID || intent.CapsuleID != spec.CapsuleID ||
			intent.SurfaceID != spec.SurfaceID || intent.ProfileID != spec.ProfileID ||
			intent.OwnerID != spec.OwnerID || intent.Generation != spec.Generation ||
			intent.ContainerName != "srf-dk-"+spec.ProfileID || intent.ImageID != spec.ImageID ||
			intent.ResourceCaps != spec.ResourceCaps || intent.NetworkPolicy != network ||
			(intent.PerceptionLabel != "" && intent.PerceptionLabel != "0") ||
			!kernelBootID.MatchString(intent.BootID) || !validEvidencePID(intent.OwnerPID) {
			return SealedEvidence{}, errors.New("intent does not match the run_spec and reservation")
		}
	}
	binding, err := buildEvidenceBinding(spec, input.Intent, input.Binding)
	if err != nil {
		return SealedEvidence{}, err
	}
	if len(input.Receipts) != 0 && (binding == nil || binding.Container == nil) {
		return SealedEvidence{}, errors.New("receipts require a bound kernel cap proof")
	}
	receipts := make([]commandReceipt, 0, len(input.Receipts))
	for _, capture := range input.Receipts {
		receipt, err := buildCommandReceipt(capture, binding.Container)
		if err != nil {
			return SealedEvidence{}, fmt.Errorf("receipt %q: %w", capture.Summary.JobID, err)
		}
		receipts = append(receipts, receipt)
	}
	recording, err := buildEvidenceRecording(spec, input.Recording)
	if err != nil {
		return SealedEvidence{}, err
	}
	var seq uint64
	for _, event := range input.Events {
		if err := validateEvidenceEvent(spec, seq, event); err != nil {
			return SealedEvidence{}, err
		}
		seq = event.Seq
	}
	if td := input.Teardown; td != nil &&
		td.Retired != (td.ContainerAbsent && td.PIDAbsent && td.StateAbsent && td.RAMDirAbsent && td.QuarantineReleased) {
		return SealedEvidence{}, errors.New("teardown retirement does not match absence checks")
	}
	if input.Witness != nil && !nonemptyEvidenceText(input.Witness.Verdict) {
		return SealedEvidence{}, errors.New("empty or invalid W0 verdict")
	}
	if input.LedgerReleased && !provesEvidenceRelease(input) {
		return SealedEvidence{}, ErrCleanupUnproven
	}
	return sealEvidence(attemptEvidenceWire{
		Schema: contractSchema, Kind: "attempt_evidence", RunSpec: spec, Intent: input.Intent,
		ReservationID: input.ReservationID, Binding: binding, Receipts: receipts, Recording: recording,
		Events: append([]CustodyEvent{}, input.Events...), Teardown: input.Teardown,
		Witness: input.Witness, LedgerReleased: input.LedgerReleased,
	})
}

func buildEvidenceBinding(spec RunSpec, intent *Intent, binding *AttemptBinding) (*bindingEvidence, error) {
	if binding == nil {
		return nil, nil
	}
	if intent == nil || (binding.Kernel == nil) == (binding.Config == nil) {
		return nil, errors.New("binding requires a matching intent and exactly one cap proof")
	}
	if proof := binding.Config; proof != nil {
		if binding.Container != nil || !fullContainerID.MatchString(proof.CID) || proof.ResourceCaps != spec.ResourceCaps {
			return nil, errors.New("config-only caps do not match the run_spec")
		}
		return &bindingEvidence{CapProof: struct {
			Schema string `json:"schema"`
			Kind   string `json:"kind"`
			Mode   string `json:"mode"`
			ConfigCapProof
		}{contractSchema, "cap_proof", "config_only", *proof}}, nil
	}

	proof := *binding.Kernel
	if err := ValidateKernelCapProof(proof); err != nil {
		return nil, err
	}
	container := binding.Container
	if container == nil || container.CID != proof.CID || container.AttemptID != spec.AttemptID ||
		container.CapsuleID != spec.CapsuleID || container.SurfaceID != spec.SurfaceID ||
		container.ProfileID != spec.ProfileID || container.OwnerID != spec.OwnerID ||
		container.Generation != spec.Generation || container.ContainerName != intent.ContainerName ||
		container.ImageID != spec.ImageID || container.ExchangeDir != spec.ExchangeDir ||
		container.ExchangeDevice > maxGeneration || container.ExchangeInode == 0 || container.ExchangeInode > maxGeneration ||
		!runIDPattern.MatchString(container.RunID) || !validEvidencePID(container.NativePID) ||
		container.NativePID != (IntentPID{PID: proof.PID, StartTicks: proof.StartTicks}) ||
		proof.BootID != intent.BootID || proof.ResourceCaps != spec.ResourceCaps {
		return nil, errors.New("kernel proof and container do not match the run_spec and intent")
	}
	labels := map[string]string{
		"metaviewer.managed": "true", "metaviewer.attempt_id": spec.AttemptID,
		"metaviewer.capsule_id": spec.CapsuleID, "metaviewer.surface_id": spec.SurfaceID,
		"metaviewer.profile_id": spec.ProfileID, "metaviewer.owner_id": spec.OwnerID,
		"metaviewer.run_id": container.RunID, "metaviewer.generation": strconv.FormatUint(spec.Generation, 10),
	}
	if intent.PerceptionLabel != "" {
		labels[PerceptionLevelLabel] = intent.PerceptionLabel
	}
	if !maps.Equal(container.Labels, labels) {
		return nil, errors.New("container labels do not match the attempt binding")
	}
	return &bindingEvidence{Container: container, CapProof: proof}, nil
}

// SealCommandReceipt seals a single v0.4 receipt for use before attempt closure.
func SealCommandReceipt(capture CommandCapture, binding ContainerEvidence) (SealedEvidence, error) {
	if !capsuleIDPattern.MatchString(binding.CapsuleID) || !fullContainerID.MatchString(binding.CID) ||
		!validAbsolutePath(binding.ExchangeDir) || !utf8.ValidString(binding.ExchangeDir) {
		return SealedEvidence{}, errors.New("receipt requires a valid container evidence identity")
	}
	receipt, err := buildCommandReceipt(capture, &binding)
	if err != nil {
		return SealedEvidence{}, err
	}
	return sealEvidence(receipt)
}

func buildCommandReceipt(capture CommandCapture, container *ContainerEvidence) (commandReceipt, error) {
	cmd := capture.Summary
	if !jobIDPattern.MatchString(cmd.JobID) || len(cmd.Argv) == 0 || len(cmd.Argv) > 64 ||
		cmd.TimeoutMS < 1 || cmd.TimeoutMS > 60000 || len(cmd.Cwd) > 1024 ||
		!evidenceCWDPattern.MatchString(cmd.Cwd) || filepath.Clean(cmd.Cwd) != cmd.Cwd {
		return commandReceipt{}, errors.New("command receipt has invalid job, argv, timeout or cwd")
	}
	if !filepath.IsAbs(cmd.Argv[0]) || filepath.Clean(cmd.Argv[0]) != cmd.Argv[0] ||
		strings.Contains(cmd.Argv[0], "..") {
		return commandReceipt{}, errors.New("receipt executable must be a canonical absolute path")
	}
	total := 0
	for _, arg := range cmd.Argv {
		if arg == "" || len(arg) > 4096 || strings.ContainsRune(arg, 0) || !utf8.ValidString(arg) {
			return commandReceipt{}, errors.New("malformed receipt argv item")
		}
		total += len(arg)
	}
	if total > 16384 {
		return commandReceipt{}, errors.New("receipt exceeds argv byte limit")
	}
	switch cmd.Cause {
	case "exit", "cancel", "timeout":
	case "recovered":
		if cmd.OutputComplete {
			return commandReceipt{}, errors.New("recovered output cannot be complete")
		}
	default:
		return commandReceipt{}, errors.New("invalid receipt cause")
	}
	if (cmd.ExitCode != nil && (*cmd.ExitCode < 0 || *cmd.ExitCode > 255 || cmd.Signal != nil)) ||
		(cmd.Signal != nil && (*cmd.Signal < 1 || *cmd.Signal > 64)) ||
		(cmd.ExecPID != nil && !validEvidencePID(*cmd.ExecPID)) {
		return commandReceipt{}, errors.New("invalid receipt exit, signal or exec PID")
	}
	var err error
	cmd.StdoutSHA256, err = verifiedDigest(capture.Stdout, 65536, cmd.StdoutSHA256)
	if err != nil {
		return commandReceipt{}, fmt.Errorf("stdout: %w", err)
	}
	cmd.StderrSHA256, err = verifiedDigest(capture.Stderr, 65536, cmd.StderrSHA256)
	if err != nil {
		return commandReceipt{}, fmt.Errorf("stderr: %w", err)
	}
	if len(capture.Artifacts) > 256 {
		return commandReceipt{}, errors.New("receipt exceeds artifact entry limit")
	}
	artifacts := make([]ArtifactRef, 0, len(capture.Artifacts))
	seen := make(map[string]bool, len(capture.Artifacts))
	for _, captured := range capture.Artifacts {
		ref := captured.Ref
		if cmd.Cause != "exit" || cmd.ExitCode == nil || *cmd.ExitCode != 0 ||
			ref.JobID != cmd.JobID || ref.CapsuleID != container.CapsuleID || ref.CID != container.CID ||
			!artifactPattern.MatchString(ref.Relpath) || strings.Contains(ref.Relpath, "..") ||
			filepath.Clean(ref.Relpath) != ref.Relpath || !validAbsolutePath(ref.HostPath) ||
			ref.HostPath != filepath.Join(container.ExchangeDir, ref.Relpath) ||
			ref.Device > maxGeneration || ref.Inode == 0 || ref.Inode > maxGeneration || seen[ref.Relpath] {
			return commandReceipt{}, errors.New("artifact does not match the successful job and exchange binding")
		}
		if ref.SHA256 != "" && ref.ByteCount != len(captured.Bytes) {
			return commandReceipt{}, errors.New("artifact byte count differs from capture")
		}
		ref.SHA256, err = verifiedDigest(captured.Bytes, 16<<20, ref.SHA256)
		if err != nil {
			return commandReceipt{}, fmt.Errorf("artifact digest: %w", err)
		}
		ref.ByteCount = len(captured.Bytes)
		seen[ref.Relpath] = true
		artifacts = append(artifacts, ref)
	}
	return commandReceipt{Schema: contractSchema, Kind: "command_receipt", Command: cmd, Artifacts: artifacts}, nil
}

func buildEvidenceRecording(spec RunSpec, capture *RecordingCapture) (*RecordingSummary, error) {
	if capture == nil {
		return nil, nil
	}
	recording := capture.Summary
	if !recordingIDPattern.MatchString(recording.RecordingID) ||
		(spec.RecordingID != "" && recording.RecordingID != spec.RecordingID) ||
		!validAbsolutePath(recording.DestinationPath) || !utf8.ValidString(recording.DestinationPath) ||
		(spec.TraceDestination != "" &&
			recording.DestinationPath != filepath.Join(spec.TraceDestination, spec.ProfileID, recording.RecordingID+".jsonl")) ||
		recording.EventCount < 0 || recording.EventCount > 100000 ||
		(recording.State != "stopped" && recording.State != "refused") {
		return nil, errors.New("recording metadata does not match the attempt")
	}
	if recording.TraceSHA256 != "" && recording.ByteCount != len(capture.Bytes) {
		return nil, errors.New("recording byte count differs from capture")
	}
	var err error
	recording.TraceSHA256, err = verifiedDigest(capture.Bytes, 50<<20, recording.TraceSHA256)
	if err != nil {
		return nil, fmt.Errorf("recording digest: %w", err)
	}
	recording.ByteCount = len(capture.Bytes)
	return &recording, nil
}

func validateEvidenceEvent(spec RunSpec, previous uint64, event CustodyEvent) error {
	if event.Schema != managedContractSchema || event.Kind != "custody_event" ||
		event.Seq <= previous || event.Seq > maxGeneration || event.AttemptID != spec.AttemptID ||
		event.CapsuleID != spec.CapsuleID || event.SurfaceID != spec.SurfaceID || event.ProfileID != spec.ProfileID ||
		event.OwnerID != spec.OwnerID || event.Generation != spec.Generation ||
		!utf8.ValidString(event.Detail) || utf8.RuneCountInString(event.Detail) > 512 ||
		strings.ContainsAny(event.Detail, "\x00\r\n") {
		return errors.New("invalid custody event sequence, identity or detail")
	}
	switch event.Stage {
	case "preflight_refused", "pending", "bound", "recording_started", "command_started", "command_cancelled",
		"command_finished", "recording_stopped", "closed", "leak_detected", "unknown", "foreign_refused":
	default:
		return fmt.Errorf("unrecognized custody stage %q", event.Stage)
	}
	if event.RefusalCode != nil {
		switch *event.RefusalCode {
		case "TRACE_DESTINATION_UNSET", "TRACE_DESTINATION_INVALID", "MISMATCHED_CONTAINER",
			"FOREIGN_CONTAINER", "INVALID_ARGV", "INVALID_CWD", "INVALID_ENV", "INCOMPATIBLE_CAPABILITY",
			"PROFILE_QUARANTINED", "PARTIAL_CREATION_LEAK", "ARTIFACT_MISMATCH", "TEARDOWN_INCOMPLETE":
		default:
			return fmt.Errorf("custody refusal code %q is outside v0.3", *event.RefusalCode)
		}
	}
	return nil
}

func provesEvidenceRelease(input AttemptEvidence) bool {
	witness := input.Witness
	if witness == nil || witness.Verdict == "held_unknown" || witness.Proof == nil ||
		!witness.Proof.CleanupProven || input.ReservationID == nil {
		return false
	}
	spec := input.RunSpec
	return witness.Proof.Reservation == (Reservation{
		ID: *input.ReservationID,
		ReservationRequest: ReservationRequest{
			AttemptID: spec.AttemptID, ProfileID: spec.ProfileID, CapsuleID: spec.CapsuleID,
			SurfaceID: spec.SurfaceID, Generation: spec.Generation,
			MemoryBytes: spec.ResourceCaps.MemoryMaxBytes, Pids: spec.ResourceCaps.PidsMax,
		},
	})
}

func validEvidencePID(pid IntentPID) bool {
	return pid.PID > 0 && pid.PID <= maxGeneration && pid.StartTicks > 0 && pid.StartTicks <= maxGeneration
}

func nonemptyEvidenceText(value string) bool {
	return value != "" && value == strings.TrimSpace(value) && utf8.ValidString(value) && !strings.ContainsRune(value, 0)
}

func verifiedDigest(data []byte, limit int, expected string) (string, error) {
	if data == nil || len(data) > limit {
		return "", errors.New("capture bytes missing or exceed the contract limit")
	}
	got := digestBytes(data)
	if expected != "" && expected != got {
		return "", errors.New("capture digest differs from the recorded digest")
	}
	return got, nil
}

func sealEvidence(value any) (SealedEvidence, error) {
	data, err := json.Marshal(value)
	if err != nil {
		return SealedEvidence{}, err
	}
	return SealedEvidence{JSON: data, SHA256: digestBytes(data)}, nil
}

func digestBytes(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}
