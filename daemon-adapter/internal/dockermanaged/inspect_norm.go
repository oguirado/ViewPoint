package dockermanaged

import (
	"encoding/json"
	"fmt"
	"slices"
	"strings"
)

const maxInspectMemoryBytes = 8 << 30

// normalizedInspect retains the existing posture payload and the extra
// HostConfig fields needed for the pre-start cap and later scope checks.
type normalizedInspect struct {
	inspectPayload
	Memory       uint64
	MemorySwap   uint64
	PidsLimit    uint64
	CgroupParent string
}

// parsedDockerInspect retains identity and posture even when the caps are
// missing or invalid, so callers can classify or retire the container.
type parsedDockerInspect struct {
	inspectPayload
	CgroupParent                  string
	memory, memorySwap, pidsLimit json.RawMessage
	networks                      map[string]json.RawMessage
	sandboxKey                    string
	hasNetworkRules               bool
	startedAt                     string
}

// parseDockerInspect accepts Docker's one-container inspect array without
// enforcing caps. StartTicks is left to the kernel observer to prove.
func parseDockerInspect(data []byte) (*parsedDockerInspect, error) {
	var rows []struct {
		ID    string `json:"Id"`
		Name  string
		Image string
		State struct {
			Running   *bool
			PID       *uint64 `json:"Pid"`
			StartedAt string
		}
		Config struct {
			User       string
			WorkingDir string
			Labels     map[string]string
		}
		HostConfig      json.RawMessage
		NetworkSettings struct {
			Networks   map[string]json.RawMessage
			SandboxKey string
		}
		Mounts []struct {
			Source      string `json:"Source"`
			Destination string `json:"Destination"`
			RW          bool   `json:"RW"`
		}
	}
	if err := json.Unmarshal(data, &rows); err != nil {
		return nil, fmt.Errorf("decode Docker inspect: %w", err)
	}
	if len(rows) != 1 {
		return nil, fmt.Errorf("Docker inspect returned %d containers, expected one", len(rows))
	}
	row := rows[0]
	if row.State.Running == nil || row.State.PID == nil {
		return nil, fmt.Errorf("Docker inspect omitted State.Running or State.Pid")
	}
	// Docker supplies many unrelated HostConfig keys. Look up the exact cap
	// names so a renamed or omitted key cannot silently become a limit.
	var configFields map[string]json.RawMessage
	if err := json.Unmarshal(row.HostConfig, &configFields); err != nil {
		return nil, fmt.Errorf("decode Docker inspect HostConfig: %w", err)
	}
	var host struct {
		NetworkMode     string
		ReadonlyRootfs  bool
		CapDrop         []string
		CapAdd          []string
		SecurityOpt     []string
		Privileged      bool
		CgroupParent    string
		PortBindings    map[string]json.RawMessage
		PublishAllPorts bool
		Links           []string
	}
	if err := json.Unmarshal(row.HostConfig, &host); err != nil {
		return nil, fmt.Errorf("decode Docker inspect posture: %w", err)
	}
	capDropAll := !host.Privileged && len(host.CapAdd) == 0 && slices.Contains(host.CapDrop, "ALL")
	noNewPrivileges := !host.Privileged && inspectNoNewPrivileges(host.SecurityOpt)
	return &parsedDockerInspect{
		inspectPayload: inspectPayload{
			ID: row.ID, Name: row.Name, Image: row.Image,
			Running: *row.State.Running, PID: *row.State.PID,
			NetworkMode: host.NetworkMode, ReadonlyRootfs: host.ReadonlyRootfs,
			CapDropAll: &capDropAll, NoNewPrivileges: &noNewPrivileges,
			User: row.Config.User, Workdir: row.Config.WorkingDir,
			Labels: row.Config.Labels, Mounts: row.Mounts,
		},
		CgroupParent: host.CgroupParent, networks: row.NetworkSettings.Networks,
		sandboxKey:      row.NetworkSettings.SandboxKey,
		hasNetworkRules: host.PublishAllPorts || len(host.PortBindings) != 0 || len(host.Links) != 0,
		startedAt:       row.State.StartedAt,
		memory:          configFields["Memory"], memorySwap: configFields["MemorySwap"], pidsLimit: configFields["PidsLimit"],
	}, nil
}

func (in *parsedDockerInspect) neverStarted() bool {
	return !in.Running && in.PID == 0 && in.sandboxKey == "" && in.startedAt == "0001-01-01T00:00:00Z"
}

// normalizeDockerInspect requires bounded configured caps for posture checks.
func normalizeDockerInspect(data []byte) (*normalizedInspect, error) {
	parsed, err := parseDockerInspect(data)
	if err != nil {
		return nil, err
	}
	return parsed.configuredCaps()
}

// configuredCaps validates the Docker cap fields without affecting identity.
func (in *parsedDockerInspect) configuredCaps() (*normalizedInspect, error) {
	memory, err := readInspectCap(in.memory, "Memory")
	if err != nil {
		return nil, err
	}
	swap, err := readInspectCap(in.memorySwap, "MemorySwap")
	if err != nil {
		return nil, err
	}
	pids, err := readInspectCap(in.pidsLimit, "PidsLimit")
	if err != nil {
		return nil, err
	}
	result := &normalizedInspect{
		inspectPayload: in.inspectPayload, CgroupParent: in.CgroupParent,
		Memory: memory, MemorySwap: swap, PidsLimit: pids,
	}
	if err := result.validateConfiguredCaps(memory, pids); err != nil {
		return nil, err
	}
	return result, nil
}

func readInspectCap(raw json.RawMessage, name string) (uint64, error) {
	var value uint64
	if json.Unmarshal(raw, &value) != nil || value == 0 {
		return 0, fmt.Errorf("Docker inspect HostConfig.%s must be a positive integer", name)
	}
	return value, nil
}

func inspectNoNewPrivileges(options []string) bool {
	enabled := false
	for _, option := range options {
		key, value, hasValue := strings.Cut(option, "=")
		if !hasValue {
			key, value, hasValue = strings.Cut(option, ":")
		}
		if key != "no-new-privileges" {
			continue
		}
		if hasValue && value != "true" {
			return false
		}
		enabled = true
	}
	return enabled
}

// validateConfiguredCaps checks the requested caps before the caller starts
// the container. Docker's MemorySwap is the combined memory and swap limit.
func (in *normalizedInspect) validateConfiguredCaps(memory, pids uint64) error {
	if memory == 0 || memory > maxInspectMemoryBytes || in.Memory != memory {
		return fmt.Errorf("Docker inspect HostConfig.Memory does not match the requested cap within 8 GiB")
	}
	if in.MemorySwap != memory {
		return fmt.Errorf("Docker inspect HostConfig.MemorySwap must equal Memory for zero swap")
	}
	if pids == 0 || in.PidsLimit != pids {
		return fmt.Errorf("Docker inspect HostConfig.PidsLimit does not match the requested cap")
	}
	return nil
}
