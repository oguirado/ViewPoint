package dockermanaged

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func readDockerInspectFixture(t *testing.T, name string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("testdata", "docker-inspect", name+".json"))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestNormalizeDockerInspectGoldens(t *testing.T) {
	for _, name := range []string{"stopped", "running"} {
		t.Run(name, func(t *testing.T) {
			got, err := normalizeDockerInspect(readDockerInspectFixture(t, name))
			if err != nil {
				t.Fatal(err)
			}
			raw, err := json.Marshal(got)
			if err != nil {
				t.Fatal(err)
			}
			var want bytes.Buffer
			if err := json.Compact(&want, readDockerInspectFixture(t, name+".golden")); err != nil {
				t.Fatal(err)
			}
			if !bytes.Equal(raw, want.Bytes()) {
				t.Fatalf("normalized inspect:\n got %s\nwant %s", raw, want.Bytes())
			}
		})
	}
}

func TestNormalizeDockerInspectUncappedGoldens(t *testing.T) {
	for _, tc := range []struct {
		name, field string
	}{
		{"zero", "Memory"},
		{"missing", "PidsLimit"},
		{"unlimited", "MemorySwap"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := normalizeDockerInspect(readDockerInspectFixture(t, tc.name))
			if got != nil || err == nil || !strings.Contains(err.Error(), "HostConfig."+tc.field) {
				t.Fatalf("got %v, %v; want refusal of %s", got, err, tc.field)
			}
		})
	}
}

func TestParseDockerInspectPreservesUncappedIdentity(t *testing.T) {
	for _, tc := range []struct {
		name, idDigit, containerName, label, labelValue string
		running                                         bool
		pid                                             uint64
	}{
		{"zero", "c", "/foreign-fixture", "example.fixture.owner", "foreign", true, 2345},
		{"missing", "a", "/srf-dk-fixture", "metaviewer.fixture", "true", false, 0},
		{"unlimited", "a", "/srf-dk-fixture", "metaviewer.fixture", "true", false, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := parseDockerInspect(readDockerInspectFixture(t, tc.name))
			if err != nil {
				t.Fatal(err)
			}
			if got.ID != strings.Repeat(tc.idDigit, 64) || got.Name != tc.containerName ||
				got.Labels[tc.label] != tc.labelValue || got.Running != tc.running || got.PID != tc.pid {
				t.Fatalf("unexpected identity: %+v", got.inspectPayload)
			}
		})
	}
}

func TestDockerInspectFixturesKeepEngineShape(t *testing.T) {
	for _, name := range []string{"running", "stopped", "zero", "missing", "unlimited"} {
		t.Run(name, func(t *testing.T) {
			var rows []map[string]json.RawMessage
			if err := json.Unmarshal(readDockerInspectFixture(t, name), &rows); err != nil {
				t.Fatal(err)
			}
			if len(rows) != 1 {
				t.Fatalf("want one Docker inspect row, got %d", len(rows))
			}
			row := rows[0]
			requireInspectKeys(t, row, "Created", "Path", "Args", "Driver", "Platform", "GraphDriver", "NetworkSettings")

			var state, config, host map[string]json.RawMessage
			for section, fields := range map[string]*map[string]json.RawMessage{
				"State": &state, "Config": &config, "HostConfig": &host,
			} {
				if err := json.Unmarshal(row[section], fields); err != nil {
					t.Fatalf("%s: %v", section, err)
				}
			}
			requireInspectKeys(t, state, "Paused", "OOMKilled", "ExitCode")
			requireInspectKeys(t, config, "Env", "Volumes")
			requireInspectKeys(t, host, "Binds", "AutoRemove", "CgroupnsMode", "ShmSize", "MaskedPaths", "ReadonlyPaths")

			var env []string
			if err := json.Unmarshal(config["Env"], &env); err != nil || env == nil || len(env) != 0 {
				t.Fatal("want an empty Config.Env array")
			}

			var mounts []map[string]json.RawMessage
			if err := json.Unmarshal(row["Mounts"], &mounts); err != nil || len(mounts) == 0 {
				t.Fatal("want Docker inspect Mounts entries")
			}
			for _, mount := range mounts {
				requireInspectKeys(t, mount, "Type", "Source", "Destination", "Mode", "RW", "Propagation")
			}

			if name == "stopped" {
				if string(config["User"]) != `"10001:10001"` || string(config["WorkingDir"]) != `"/profile"` {
					t.Fatal("want capsule User and WorkingDir")
				}
				if !slices.ContainsFunc(mounts, func(mount map[string]json.RawMessage) bool {
					return string(mount["Type"]) == `"bind"` && string(mount["Destination"]) == `"/profile"` &&
						string(mount["RW"]) == "true"
				}) {
					t.Fatal("want a writable /profile bind mount")
				}
			}
		})
	}
}

func requireInspectKeys(t *testing.T, object map[string]json.RawMessage, keys ...string) {
	t.Helper()
	for _, key := range keys {
		if _, ok := object[key]; !ok {
			t.Errorf("Docker inspect fixture omitted %s", key)
		}
	}
}

func TestNormalizeDockerInspectCapFields(t *testing.T) {
	for _, field := range []string{"Memory", "MemorySwap", "PidsLimit"} {
		for _, tc := range []struct {
			name  string
			value json.RawMessage
		}{
			{"missing", nil},
			{"null", json.RawMessage("null")},
			{"zero", json.RawMessage("0")},
			{"negative", json.RawMessage("-1")},
			{"literal_max", json.RawMessage(`"max"`)},
		} {
			t.Run(field+"/"+tc.name, func(t *testing.T) {
				data := changeInspectHostConfig(t, func(host map[string]json.RawMessage) {
					if tc.value == nil {
						host["Unknown"+field] = host[field]
						delete(host, field)
					} else {
						host[field] = tc.value
					}
				})
				got, err := normalizeDockerInspect(data)
				if got != nil || err == nil || !strings.Contains(err.Error(), "HostConfig."+field) {
					t.Fatalf("got %v, %v; want refusal of %s", got, err, field)
				}
			})
		}
	}
}

func TestNormalizeDockerInspectMemoryAndSwapBounds(t *testing.T) {
	for _, tc := range []struct {
		name, memory, swap, badField string
	}{
		{"exact_8GiB", "8589934592", "8589934592", ""},
		{"above_8GiB", "8589934593", "8589934593", "Memory"},
		{"swap_nonzero", "805306368", "805306369", "MemorySwap"},
		{"combined_limit_below_memory", "805306368", "1", "MemorySwap"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data := changeInspectHostConfig(t, func(host map[string]json.RawMessage) {
				host["Memory"] = json.RawMessage(tc.memory)
				host["MemorySwap"] = json.RawMessage(tc.swap)
			})
			got, err := normalizeDockerInspect(data)
			if tc.badField == "" {
				if err != nil || got == nil {
					t.Fatalf("valid caps: got %v, %v", got, err)
				}
			} else if got != nil || err == nil || !strings.Contains(err.Error(), "HostConfig."+tc.badField) {
				t.Fatalf("got %v, %v; want refusal of %s", got, err, tc.badField)
			}
		})
	}
}

func TestDockerInspectConfiguredCapsMustMatchRequest(t *testing.T) {
	got, err := normalizeDockerInspect(readDockerInspectFixture(t, "stopped"))
	if err != nil {
		t.Fatal(err)
	}
	if err := got.validateConfiguredCaps(805306368, 48); err != nil {
		t.Fatal(err)
	}
	if err := got.validateConfiguredCaps(805306367, 48); err == nil {
		t.Fatal("accepted memory drift")
	}
	if err := got.validateConfiguredCaps(805306368, 49); err == nil {
		t.Fatal("accepted pids drift")
	}
}

func TestNormalizeDockerInspectSecurityOptions(t *testing.T) {
	for _, tc := range []struct {
		name, field, value string
		wantCapDrop        bool
		wantNoNewPriv      bool
	}{
		{"privileged", "Privileged", "true", false, false},
		{"add_caps", "CapAdd", `["CAP_NET_ADMIN"]`, false, true},
		{"all_missing", "CapDrop", `["NET_RAW"]`, false, true},
		{"enabled_equals", "SecurityOpt", `["no-new-privileges=true"]`, true, true},
		{"explicitly_disabled", "SecurityOpt", `["no-new-privileges","no-new-privileges=false"]`, true, false},
		{"similar_option", "SecurityOpt", `["no-new-privileges-extra"]`, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data := changeInspectHostConfig(t, func(host map[string]json.RawMessage) {
				host[tc.field] = json.RawMessage(tc.value)
			})
			got, err := normalizeDockerInspect(data)
			if err != nil {
				t.Fatal(err)
			}
			if *got.CapDropAll != tc.wantCapDrop || *got.NoNewPrivileges != tc.wantNoNewPriv {
				t.Fatalf("got CapDropAll=%t NoNewPrivileges=%t", *got.CapDropAll, *got.NoNewPrivileges)
			}
		})
	}
}

func TestNormalizeDockerInspectRejectsInvalidEnvelope(t *testing.T) {
	for _, tc := range []struct{ name, data string }{
		{"flat", `{"Running":false,"Pid":0}`},
		{"zero_rows", `[]`},
		{"two_rows", `[{},{}]`},
		{"missing_pid", `[{"State":{"Running":false}}]`},
		{"missing_running", `[{"State":{"Pid":0}}]`},
		{"trailing", `[{}] {}`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got, err := normalizeDockerInspect([]byte(tc.data)); got != nil || err == nil {
				t.Fatalf("got %v, %v; want refusal", got, err)
			}
		})
	}
}

func changeInspectHostConfig(t *testing.T, mutate func(map[string]json.RawMessage)) []byte {
	t.Helper()
	var rows []map[string]json.RawMessage
	if err := json.Unmarshal(readDockerInspectFixture(t, "stopped"), &rows); err != nil {
		t.Fatal(err)
	}
	var host map[string]json.RawMessage
	if err := json.Unmarshal(rows[0]["HostConfig"], &host); err != nil {
		t.Fatal(err)
	}
	mutate(host)
	raw, err := json.Marshal(host)
	if err != nil {
		t.Fatal(err)
	}
	rows[0]["HostConfig"] = raw
	data, err := json.Marshal(rows)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
