package daemon

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/capsule"
	"metaviewer/daemon-adapter/internal/cli"
	"metaviewer/daemon-adapter/internal/frames"
	"metaviewer/daemon-adapter/internal/ipc"
	"metaviewer/daemon-adapter/internal/measurement"
)

const measurementStream = "daemon-adapter/daemon-fixture.jsonl"

// TestDaemonMeasurement exercises Run with the real v0.2 schema, sender and
// replay policy, framed Unix connection and production surface handler.
func TestDaemonMeasurement(t *testing.T) {
	build := fixtureBuild(t)
	var offReply string
	for _, mode := range []string{"off", "on", "sink-error"} {
		t.Run(mode, func(t *testing.T) {
			// Use a public path whose random suffix cannot resemble a token in
			// the manifest environment snapshot.
			root, err := os.MkdirTemp("", "vp-meas-")
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() {
				if err := os.RemoveAll(root); err != nil {
					t.Error(err)
				}
			})
			dir := root
			switch mode {
			case "off":
				dir = ""
			case "sink-error":
				// A failed open must preserve the operation and startup status.
				if err := os.WriteFile(filepath.Join(root, "daemon-adapter"), []byte("owned"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			for k, v := range map[string]string{
				"VP_MEAS_DIR": dir, "VP_MEAS_RUN": "daemon-fixture", "VP_MEAS_PAIR": "fixture-pair",
				"VP_MEAS_ARM": "fixture<&>\u2028arm", "VP_MEAS_ORDER": "1", "VP_MEAS_BLOCK": "fixture-block",
				"MV_COMPONENT_COMMIT": build,
			} {
				t.Setenv(k, v)
			}
			if mode == "off" {
				if err := os.Unsetenv("VP_MEAS_DIR"); err != nil {
					t.Fatal(err)
				}
			}
			reply, cfg := driveMeasurementFixture(t, build)
			if mode == "off" {
				offReply = reply
				entries, err := os.ReadDir(root)
				if err != nil || len(entries) != 0 {
					t.Fatalf("opt-out created measurement output: %v %v", entries, err)
				}
				return
			}
			if reply != offReply {
				t.Fatalf("outcome changed: %s vs %s", reply, offReply)
			}
			if mode == "sink-error" {
				b, err := os.ReadFile(filepath.Join(root, "daemon-adapter"))
				if err != nil || string(b) != "owned" {
					t.Fatalf("sink error damaged existing path: %q %v", b, err)
				}
				return
			}
			checkMeasurementFixture(t, root, build, cfg)
		})
	}
}

func fixtureBuild(t *testing.T) string {
	t.Helper()
	raw, err := exec.Command("git", "rev-parse", "HEAD").Output()
	if err != nil {
		t.Fatal(err)
	}
	return strings.TrimSpace(string(raw))
}

type unusedMeasurementRunner struct{}

func (unusedMeasurementRunner) Run(context.Context, []string, []byte) ([]byte, error) {
	panic("measurement fixture must not run native commands")
}

func driveMeasurementFixture(t *testing.T, build string) (string, ipc.Config) {
	t.Helper()
	dir := t.TempDir()
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	cfg := ipc.Config{SocketPath: filepath.Join(dir, "s.sock"), UID: uint32(os.Getuid()),
		MaxFrameBytes: 8192, MaxDepth: 32, MaxStringBytes: 4096, MaxKeys: 128, MaxArrayItems: 128,
		MaxReplayEntries: 32, MaxConnections: 4, HelloTimeout: time.Second, ReadTimeout: time.Second,
		WriteTimeout: time.Second, ProbeTimeout: time.Millisecond, ShutdownTimeout: time.Second}
	authority, err := newClientAuthority(filepath.Join(dir, "replay.jsonl"), monotonic())
	if err != nil {
		t.Fatal(err)
	}
	policy, err := ipc.NewPolicy(cfg, os.DirFS("../../../contracts/v0.2"), authority)
	if err != nil {
		_ = authority.file.Close()
		t.Fatal(err)
	}
	manager, err := capsule.NewManager(capsule.Config{BinDir: dir,
		Profiles:    map[string]capsule.Profile{"fixture": {Kind: "browser", NativeKind: "browser", RAMRoot: "/dev/shm", Display: ":100", Width: 3, Height: 2}},
		MaxSurfaces: 1, MaxOutputBytes: 8192, Timeout: time.Second, OriginNS: monotonic()}, unusedMeasurementRunner{}, monotonic)
	if err != nil {
		_ = authority.file.Close()
		t.Fatal(err)
	}
	handler, err := NewHandler(manager, &frames.Publisher{})
	if err != nil {
		_ = authority.file.Close()
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	var stderr bytes.Buffer
	var closeErr error
	done := make(chan int, 1)
	go func() {
		done <- Run(ctx, nil, &stderr, Runtime{Config: cfg, Policy: policy, Handler: handler, Close: func() { closeErr = authority.file.Close() }})
	}()
	t.Cleanup(func() {
		cancel()
		if done != nil {
			<-done
		}
	})
	var seq uint64
	connect := func() (*net.UnixConn, *ipc.Framer) {
		t.Helper()
		for {
			conn, err := net.DialUnix("unix", nil, &net.UnixAddr{Name: cfg.SocketPath, Net: "unix"})
			if err == nil {
				t.Cleanup(func() { _ = conn.Close() })
				framer, err := ipc.NewFramer(conn, cfg)
				if err != nil {
					t.Fatal(err)
				}
				return conn, framer
			}
			if ctx.Err() != nil {
				t.Fatal(err)
			}
			time.Sleep(time.Millisecond)
		}
	}
	send := func(f *ipc.Framer, body string) {
		t.Helper()
		seq++
		value, err := json.Marshal(ipc.Envelope{Schema: "envelope/v0.2", MsgID: fmt.Sprint("fixture-", seq),
			From: ipc.Endpoint{Component: "core", Instance: "fixture-core"}, To: ipc.Endpoint{Component: "daemon", Instance: "fixture-daemon"},
			SessionID: "fixture-session", Seq: seq, Nonce: fmt.Sprint("fixture-nonce-", seq), Body: json.RawMessage(body)})
		if err != nil {
			t.Fatal(err)
		}
		if err := f.Write(ctx, value); err != nil {
			t.Fatal(err)
		}
	}
	hello := `{"schema":"hello/v0.2","contract_version":"v0.2","component":"core","component_version":"0.1.1","component_commit":"` + build + `","dependencies":[]}`
	conn, framer := connect()
	send(framer, hello)
	send(framer, `{"schema":"surface_request/v0.2","op":"list","params":{}}`)
	// This ordered reply proves list completed without refusing the connection.
	send(framer, `{"schema":"capsule_state_request/v0.2","op":"list","operation_id":"fixture-state","profile_id":"fixture","slot_id":"fixture-slot","credential_copy_confirmed":false}`)
	frame, err := framer.Read(ctx)
	if err != nil {
		t.Fatal(err)
	}
	reply, err := policy.ValidateEnvelope(frame)
	if err != nil {
		t.Fatal(err)
	}
	var fields map[string]string
	if err := json.Unmarshal(reply.Body, &fields); err != nil {
		t.Fatal(err)
	}
	if fields["event"] != "refused" || fields["reason_code"] != "POLICY" {
		t.Fatalf("unexpected public reply: %s", reply.Body)
	}
	_ = conn.Close()
	// Each input changes only the correlation candidate. The Unicode ID is
	// within the wire schema's character limit but exceeds the sink's byte limit.
	longProposal := `"` + strings.Repeat("é", 65) + `"`
	for _, candidate := range []string{`"fixture-proposal"`, `"/home/fixture/.config/private"`, longProposal, `""`, `"fixture-proposal","corr":{"unknown":"fixture"}`} {
		conn, f := connect()
		send(f, hello)
		send(f, `{"schema":"surface_request/v0.2","op":"input","params":{"surface_id":"fixture-missing","proposal_id":`+candidate+`,"origin":"agent","action":{"type":"key","keys":["Return"]}}}`)
		if _, err := f.Read(ctx); !errors.Is(err, io.EOF) {
			t.Fatalf("missing surface or invalid request did not refuse: %v", err)
		}
		_ = conn.Close()
	}
	cancel()
	rc := <-done
	done = nil
	if rc != 0 || closeErr != nil {
		t.Fatalf("daemon exit=%d cleanup=%v logs=%q", rc, closeErr, stderr.String())
	}
	if stderr.String() != strings.Repeat("adapter: connection refused\n", 5) {
		t.Fatalf("unexpected refusal logs: %q", stderr.String())
	}
	return string(reply.Body), cfg
}

func checkMeasurementFixture(t *testing.T, root, build string, cfg ipc.Config) {
	t.Helper()
	stream, err := os.Open(filepath.Join(root, measurementStream))
	if err != nil {
		t.Fatalf("missing daemon measurement from Run: %v", err)
	}
	defer stream.Close()
	digest := sha256.New()
	scan := bufio.NewScanner(io.TeeReader(stream, digest))
	var kinds []string
	for scan.Scan() {
		var row struct {
			Build        string         `json:"build"`
			Kind         string         `json:"kind"`
			Name         string         `json:"name"`
			Arm          string         `json:"arm"`
			Pair         string         `json:"pair_id"`
			Order        string         `json:"order"`
			Block        string         `json:"block"`
			Status       string         `json:"status"`
			ArgvSHA256   string         `json:"argv_sha256"`
			ConfigSHA256 string         `json:"config_sha256"`
			Corr         map[string]any `json:"corr"`
		}
		if err := json.Unmarshal(scan.Bytes(), &row); err != nil {
			t.Fatal(err)
		}
		if row.Build != build || row.Arm != os.Getenv("VP_MEAS_ARM") || row.Pair != "fixture-pair" || row.Order != "1" || row.Block != "fixture-block" {
			t.Fatalf("bad public metadata at row %d", len(kinds))
		}
		kinds = append(kinds, row.Kind+"/"+row.Name)
		switch len(kinds) {
		case 1:
			args, _ := json.Marshal([]string{os.Args[0]})
			config, _ := json.Marshal(struct {
				Transport ipc.Config
				Client    bool
				Streaming bool
			}{Transport: cfg})
			if row.ArgvSHA256 != fmt.Sprintf("%x", sha256.Sum256(args)) || row.ConfigSHA256 != fmt.Sprintf("%x", sha256.Sum256(config)) {
				t.Fatalf("unexpected run_open fingerprints")
			}
		case 3:
			if len(row.Corr) != 1 || row.Corr["proposal_id"] != "fixture-proposal" {
				t.Fatalf("proposal correlation was lost: %v", row.Corr)
			}
		case 6:
			if row.Status != "ok" {
				t.Fatalf("unexpected close: %v", row.Status)
			}
		}
		if len(kinds) != 3 && row.Corr != nil {
			t.Fatalf("unexpected correlation at row %d: %v", len(kinds), row.Corr)
		}
	}
	if err := scan.Err(); err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(kinds, ","); got != "run_open/,span/surface.list,span/surface.input,span/surface.input,span/surface.input,run_close/" {
		t.Fatalf("unexpected row sequence: %s", got)
	}
	type entry struct {
		SHA256 string `json:"sha256"`
		Rows   int    `json:"rows"`
	}
	seal := struct {
		Status string            `json:"status"`
		Files  map[string]entry  `json:"files"`
		Env    map[string]string `json:"env"`
	}{Status: "CLOSED", Files: map[string]entry{measurementStream: {hex.EncodeToString(digest.Sum(nil)), len(kinds)}}, Env: map[string]string{}}
	for _, assignment := range os.Environ() {
		key, value, _ := strings.Cut(assignment, "=")
		if strings.HasPrefix(key, "VP_MEAS_") {
			seal.Env[key] = value
		}
	}
	check := func(want string) {
		t.Helper()
		raw, err := json.Marshal(seal)
		if err != nil {
			t.Fatal(err)
		}
		manifest := filepath.Join(root, "daemon-fixture.manifest.json")
		args := []string{"../../../components/measurement-engine/tools/sink_check.py", root, "--json"}
		if want != "" {
			manifest = filepath.Join(root, "negative-"+want+".json")
			args = append(args, "--manifest", manifest)
		}
		if err := os.WriteFile(manifest, raw, 0600); err != nil {
			t.Fatal(err)
		}
		cmd := exec.Command("python3", args...)
		out, err := cmd.CombinedOutput()
		var response struct {
			OK       bool                    `json:"ok"`
			Findings []struct{ Code string } `json:"findings"`
		}
		if json.Unmarshal(out, &response) != nil {
			t.Fatalf("sink_check response: %s (%v)", out, err)
		}
		if want == "" {
			if err != nil || !response.OK || len(response.Findings) != 0 {
				t.Fatalf("sink_check refused fixture: %s (%v)", out, err)
			}
			t.Logf("CLOSED manifest sha256=%x stream sha256=%s rows=%d", sha256.Sum256(raw), seal.Files[measurementStream].SHA256, len(kinds))
			return
		}
		if cmd.ProcessState.ExitCode() != 1 || response.OK || len(response.Findings) != 1 || response.Findings[0].Code != want {
			t.Fatalf("sink_check expected %s only: %s (%v)", want, out, err)
		}
		t.Logf("sink_check rejected %s (rc=1)", want)
	}
	check("")
	original := seal.Files[measurementStream]
	seal.Files[measurementStream] = entry{strings.Repeat("0", 64), original.Rows}
	check("MANIFEST_SHA")
	seal.Files[measurementStream] = original
	seal.Status = "OPEN"
	check("MANIFEST_STATUS")
}

func TestDaemonMeasurementOptOutCost(t *testing.T) {
	t.Setenv("VP_MEAS_DIR", "")
	if err := os.Unsetenv("VP_MEAS_DIR"); err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	call := func() {
		if Run(ctx, nil, nil) != 2 {
			panic("unexpected daemon status")
		}
	}
	if allocs := testing.AllocsPerRun(1000, call); allocs != 0 {
		t.Fatalf("opt-out allocated %.2f times per call", allocs)
	}
	if os.Getenv("MEASUREMENT_FIXTURE_TRACE") == "1" {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		fmt.Fprintln(os.Stderr, "daemon-measurement-opt-out-start")
		for range 10000 {
			call()
		}
		fmt.Fprintln(os.Stderr, "daemon-measurement-opt-out-end")
	}
}

func TestDaemonMeasurementCensorReasons(t *testing.T) {
	root := t.TempDir()
	for _, key := range []string{"VP_MEAS_PAIR", "VP_MEAS_ARM", "VP_MEAS_ORDER", "VP_MEAS_BLOCK"} {
		t.Setenv(key, "")
	}
	t.Setenv("VP_MEAS_RUN", "censor-fixture")
	sink, err := measurement.Open(root, fixtureBuild(t), nil, nil, monotonic)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = sink.Close(false) })
	deadline, stop := context.WithDeadline(context.Background(), time.Unix(1, 0))
	defer stop()
	cancelled, cancel := context.WithCancel(context.Background())
	cancel()
	request := ipc.Envelope{Body: json.RawMessage(`{"schema":"surface_request/v0.2","op":"input","params":{"proposal_id":"fixture-proposal"}}`)}
	replyBody := json.RawMessage(`{"reply":"fixture"}`)
	cases := []struct {
		name   string
		ctx    context.Context
		err    error
		reason string
	}{
		{"returned-deadline", context.Background(), fmt.Errorf("fixture: %w", context.DeadlineExceeded), "timeout"},
		{"context-deadline", deadline, nil, "timeout"},
		{"runner-timeout", context.Background(), &cli.Fault{Code: "timeout"}, "timeout"},
		{"returned-cancellation", context.Background(), fmt.Errorf("fixture: %w", context.Canceled), "drop"},
		{"context-cancellation", cancelled, nil, "drop"},
		{"ordinary-error", context.Background(), &cli.Fault{Code: "fixture-other"}, ""},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			handler := measureSurface(func(ctx context.Context, req ipc.Envelope) ([]json.RawMessage, error) {
				calls++
				if ctx != tc.ctx || !bytes.Equal(req.Body, request.Body) {
					t.Fatal("measurement changed the handler call")
				}
				return []json.RawMessage{replyBody}, tc.err
			}, sink)
			replies, err := handler(tc.ctx, request)
			if calls != 1 || err != tc.err || len(replies) != 1 || !bytes.Equal(replies[0], replyBody) {
				t.Fatalf("measurement changed the handler outcome: calls=%d replies=%s err=%v", calls, replies, err)
			}
		})
	}
	if err := sink.Close(true); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(filepath.Join(root, "daemon-adapter", "censor-fixture.jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	rows := bytes.Split(bytes.TrimSuffix(raw, []byte{'\n'}), []byte{'\n'})
	if len(rows) != len(cases)+2 {
		t.Fatalf("unexpected number of rows: %d", len(rows))
	}
	for i, tc := range cases {
		var row struct {
			Kind, Name, Reason string
			Corr               map[string]string
		}
		kind := "span"
		if tc.reason != "" {
			kind = "censored"
		}
		if err := json.Unmarshal(rows[i+1], &row); err != nil || row.Kind != kind || row.Name != "surface.input" || row.Reason != tc.reason || row.Corr["proposal_id"] != "fixture-proposal" {
			t.Errorf("%s: unexpected observation: %+v (%v)", tc.name, row, err)
		}
	}
}

func TestDaemonMeasurementErrorClose(t *testing.T) {
	root := t.TempDir()
	t.Setenv("VP_MEAS_DIR", root)
	t.Setenv("VP_MEAS_RUN", "error-fixture")
	t.Setenv("MV_COMPONENT_COMMIT", fixtureBuild(t))
	var logs bytes.Buffer
	closed := 0
	status := Run(context.Background(), []string{"unsupported-fixture-arg"}, &logs, Runtime{Close: func() { closed++ }})
	if status != 2 || closed != 1 || logs.String() != "adapter: unsupported arguments\n" {
		t.Fatalf("startup refusal or cleanup changed: rc=%d close=%d logs=%q", status, closed, logs.String())
	}
	raw, err := os.ReadFile(filepath.Join(root, "daemon-adapter", "error-fixture.jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	rows := bytes.Split(bytes.TrimSuffix(raw, []byte{'\n'}), []byte{'\n'})
	if len(rows) != 2 || !bytes.Contains(rows[1], []byte(`"status":"error"`)) || bytes.Contains(raw, []byte("unsupported-fixture-arg")) {
		t.Fatalf("bad closure or leaked arguments: %s", raw)
	}
}
