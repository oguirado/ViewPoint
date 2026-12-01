package dockercapsule

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

const validRunSpecFixture = "../../../contracts/examples/v0.4/docker_capsule_contract.valid.run_spec.json"

func fixtureRunSpec(t *testing.T) RunSpec {
	t.Helper()
	raw, err := os.ReadFile(validRunSpecFixture)
	if err != nil {
		t.Fatal(err)
	}
	spec, err := ParseRunSpec(raw)
	if err != nil {
		t.Fatal(err)
	}
	return spec
}

func TestParseRunSpecContractExamples(t *testing.T) {
	dir := filepath.Dir(validRunSpecFixture)
	for _, example := range []struct {
		name string
		ok   bool
	}{
		{"valid.run_spec", true},
		{"valid.run_spec-default-network", true},
		{"valid.run_spec-recording", true},
		{"invalid.memory-over-8g", false},
		{"invalid.memory-max-literal", false},
		{"invalid.missing-cap-field", false},
		{"invalid.missing-caps", false},
		{"invalid.pids-zero", false},
		{"invalid.root-exchange", false},
		{"invalid.swap-nonzero", false},
		{"invalid.unknown-network", false},
		{"invalid.retry-budget", false},
	} {
		t.Run(example.name, func(t *testing.T) {
			data, err := os.ReadFile(filepath.Join(dir, "docker_capsule_contract."+example.name+".json"))
			if err != nil {
				t.Fatal(err)
			}
			spec, err := ParseRunSpec(data)
			if (err == nil) != example.ok {
				t.Fatalf("valid = %v, error = %v", example.ok, err)
			}
			wantNetwork := NetworkNone
			if example.name == "valid.run_spec-default-network" {
				wantNetwork = NetworkBridge
				if spec.ResourceCaps != (ResourceCaps{MemoryMaxBytes: DefaultMemoryBytes, PidsMax: DefaultPidsMax}) {
					t.Fatalf("incorrect caps defaults: %+v", spec.ResourceCaps)
				}
			}
			if example.ok && spec.NetworkPolicy != wantNetwork {
				t.Fatalf("network = %q", spec.NetworkPolicy)
			}
		})
	}
}

func TestRunSpecBridgeAndRequiredZeroFields(t *testing.T) {
	data, err := os.ReadFile(validRunSpecFixture)
	if err != nil {
		t.Fatal(err)
	}
	bridge := bytes.Replace(data, []byte(`"none"`), []byte(`"bridge"`), 1)
	if spec, err := ParseRunSpec(bridge); err != nil || spec.NetworkPolicy != NetworkBridge {
		t.Fatalf("bridge = %q, %v", spec.NetworkPolicy, err)
	}
	for _, control := range []struct{ old, new string }{
		{`"none"`, "null"},
		{`"none"`, `"host"`},
		{`"none"`, `"custom"`},
		{`"none"`, `""`},
		{`"perception_level": 0`, `"perception_level": null`},
		{`"require_recording": false`, `"require_recording": null`},
		{`"memory_swap_max_bytes": 0`, `"memory_swap_max_bytes": null`},
	} {
		invalid := bytes.Replace(data, []byte(control.old), []byte(control.new), 1)
		if bytes.Equal(invalid, data) {
			t.Fatalf("control %s was not applied", control.old)
		}
		if _, err := ParseRunSpec(invalid); err == nil {
			t.Errorf("accepted control %s", control.new)
		}
	}
}
