package dockercapsule

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"regexp"
	"strings"
)

const (
	NetworkNone        = "none"
	NetworkBridge      = "bridge"
	DefaultMemoryBytes = 2 << 30
	DefaultPidsMax     = 64
	maxGeneration      = 1<<53 - 1
)

var (
	attemptIDPattern   = regexp.MustCompile(`^[0-9a-f]{32}$`)
	capsuleIDPattern   = regexp.MustCompile(`^capsule-[a-z0-9][a-z0-9._-]{0,63}$`)
	surfaceIDPattern   = regexp.MustCompile(`^surface-[a-z0-9][a-z0-9._-]{0,63}$`)
	profileIDPattern   = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,39}$`)
	ownerIDPattern     = regexp.MustCompile(`^actor-[a-z0-9][a-z0-9._-]{0,63}$`)
	imageIDPattern     = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
	recordingIDPattern = regexp.MustCompile(`^rec-[a-z0-9][a-z0-9._-]{0,63}$`)
)

// RunSpec is the v0.4 request validated before Docker allocation.
type RunSpec struct {
	Schema           string       `json:"schema"`
	Kind             string       `json:"kind"`
	AttemptID        string       `json:"attempt_id"`
	CapsuleID        string       `json:"capsule_id"`
	SurfaceID        string       `json:"surface_id"`
	ProfileID        string       `json:"profile_id"`
	OwnerID          string       `json:"owner_id"`
	Generation       uint64       `json:"generation"`
	ImageID          string       `json:"image_id"`
	ResourceCaps     ResourceCaps `json:"resource_caps"`
	NetworkPolicy    string       `json:"network_policy,omitempty"`
	PerceptionLevel  int          `json:"perception_level"`
	ExchangeDir      string       `json:"exchange_dir"`
	RequireRecording bool         `json:"require_recording"`
	RecordingID      string       `json:"recording_id,omitempty"`
	TraceDestination string       `json:"trace_destination,omitempty"`
}

// ParseRunSpec validates wire fields before applying the network default.
func ParseRunSpec(data []byte) (RunSpec, error) {
	type fields RunSpec
	var wire struct {
		fields
		ResourceCaps struct {
			Memory json.RawMessage `json:"memory_max_bytes"`
			Pids   json.RawMessage `json:"pids_max"`
			Swap   *uint64         `json:"memory_swap_max_bytes"`
		} `json:"resource_caps"`
		NetworkPolicy    json.RawMessage `json:"network_policy"`
		PerceptionLevel  *int            `json:"perception_level"`
		RequireRecording *bool           `json:"require_recording"`
		RecordingID      json.RawMessage `json:"recording_id"`
		TraceDestination json.RawMessage `json:"trace_destination"`
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&wire); err != nil {
		return RunSpec{}, fmt.Errorf("decode run_spec: %w", err)
	}
	if err := dec.Decode(new(json.RawMessage)); !errors.Is(err, io.EOF) {
		return RunSpec{}, errors.New("run_spec contains trailing data")
	}
	if wire.ResourceCaps.Swap == nil || wire.PerceptionLevel == nil || wire.RequireRecording == nil {
		return RunSpec{}, errors.New("run_spec requires memory_swap_max_bytes, perception_level and require_recording")
	}
	spec := RunSpec(wire.fields)
	spec.ResourceCaps = ResourceCaps{MemoryMaxBytes: DefaultMemoryBytes, PidsMax: DefaultPidsMax,
		MemorySwapMaxBytes: *wire.ResourceCaps.Swap}
	for _, field := range []struct {
		name   string
		raw    json.RawMessage
		target *uint64
	}{
		{"memory_max_bytes", wire.ResourceCaps.Memory, &spec.ResourceCaps.MemoryMaxBytes},
		{"pids_max", wire.ResourceCaps.Pids, &spec.ResourceCaps.PidsMax},
	} {
		if len(field.raw) != 0 && (bytes.Equal(field.raw, []byte("null")) || json.Unmarshal(field.raw, field.target) != nil) {
			return RunSpec{}, fmt.Errorf("%s must be a positive integer when supplied", field.name)
		}
	}
	spec.PerceptionLevel = *wire.PerceptionLevel
	spec.RequireRecording = *wire.RequireRecording
	for _, field := range []struct {
		name   string
		raw    json.RawMessage
		target *string
	}{
		{"network_policy", wire.NetworkPolicy, &spec.NetworkPolicy},
		{"recording_id", wire.RecordingID, &spec.RecordingID},
		{"trace_destination", wire.TraceDestination, &spec.TraceDestination},
	} {
		if len(field.raw) != 0 && (json.Unmarshal(field.raw, field.target) != nil || *field.target == "") {
			return RunSpec{}, fmt.Errorf("%s must be a nonempty string when supplied", field.name)
		}
	}
	if err := ValidateRunSpec(spec); err != nil {
		return RunSpec{}, err
	}
	spec.NetworkPolicy, _ = ResolveNetworkPolicy(spec.NetworkPolicy)
	return spec, nil
}

// ValidateRunSpec checks the typed request. Filesystem ownership and mode are
// checked by the allocator against the exchange directory before allocation.
func ValidateRunSpec(spec RunSpec) error {
	if spec.Schema != contractSchema || spec.Kind != "run_spec" {
		return errors.New("invalid run_spec schema or kind")
	}
	if !attemptIDPattern.MatchString(spec.AttemptID) || !capsuleIDPattern.MatchString(spec.CapsuleID) ||
		!surfaceIDPattern.MatchString(spec.SurfaceID) || !ownerIDPattern.MatchString(spec.OwnerID) ||
		!profileIDPattern.MatchString(spec.ProfileID) || strings.HasPrefix(spec.ProfileID, "srf-id-cuentas-") ||
		strings.HasPrefix(spec.ProfileID, "srf-id-perplexity-") || strings.HasPrefix(spec.ProfileID, "srf-pg-") ||
		spec.Generation == 0 || spec.Generation > maxGeneration || !imageIDPattern.MatchString(spec.ImageID) {
		return errors.New("invalid or protected run_spec identity, generation or image ID")
	}
	if err := ValidateResourceCaps(spec.ResourceCaps); err != nil {
		return err
	}
	if _, err := ResolveNetworkPolicy(spec.NetworkPolicy); err != nil {
		return err
	}
	if spec.PerceptionLevel < 0 || spec.PerceptionLevel > 2 {
		return errors.New("perception_level must be between 0 and 2")
	}
	if !validAbsolutePath(spec.ExchangeDir) || filepath.Base(spec.ExchangeDir) != "exchange" ||
		filepath.Dir(spec.ExchangeDir) == "/" {
		return errors.New("exchange_dir must be a canonical absolute <profile>/exchange path")
	}
	if (spec.RequireRecording || spec.RecordingID != "") && !recordingIDPattern.MatchString(spec.RecordingID) {
		return errors.New("invalid or missing recording_id")
	}
	if (spec.RequireRecording || spec.TraceDestination != "") && !validAbsolutePath(spec.TraceDestination) {
		return errors.New("invalid or missing trace_destination")
	}
	return nil
}

// ValidateResourceCaps checks the resource limits shared by admission and Docker.
func ValidateResourceCaps(caps ResourceCaps) error {
	if caps.MemoryMaxBytes == 0 || caps.MemoryMaxBytes > maxMemoryBytes ||
		caps.MemorySwapMaxBytes != 0 || caps.PidsMax == 0 || caps.PidsMax > 1<<53-1 {
		return errors.New("resource_caps require positive memory up to 8 GiB, zero swap and a positive pids limit")
	}
	return nil
}

// ResolveNetworkPolicy permits only Docker's built-in bridge and none networks.
func ResolveNetworkPolicy(policy string) (string, error) {
	switch policy {
	case "", NetworkBridge:
		return NetworkBridge, nil
	case NetworkNone:
		return NetworkNone, nil
	default:
		return "", fmt.Errorf("unsupported network_policy %q", policy)
	}
}

func validAbsolutePath(path string) bool {
	return len(path) >= 2 && len(path) <= 4096 && filepath.IsAbs(path) &&
		filepath.Clean(path) == path && !strings.ContainsAny(path, "\x00\r\n")
}
