package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"image/color"
	"image/png"
	"io"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type serveFixture struct {
	*streamFake
	renewed int
	idled   int
}

func (f *serveFixture) geometry(xid uint32) (imageGeometry, error) {
	return imageGeometry{xid: xid, width: sw, height: sh}, nil
}

func (f *serveFixture) imageAt(g imageGeometry) ([]byte, error) { return f.Image(g.xid) }
func (f *serveFixture) Renew(time.Duration) error               { f.renewed++; return nil }
func (f *serveFixture) idle() error                             { f.idled++; return nil }

func serveFixtureDeps() (dependencies, *serveFixture, *atomic.Int64) {
	f := &serveFixture{streamFake: &streamFake{img: func(int) []byte { return goodImage(7) }}}
	var clock atomic.Uint64
	var opens atomic.Int64
	d := dependencies{
		read: func() ([]byte, error) { return goodLegs(7), nil },
		open: func() (imageServer, error) { opens.Add(1); return f, nil },
		mono: func() uint64 { return clock.Add(1) },
	}
	return d, f, &opens
}

func dialFixture(t *testing.T, dir string, done <-chan error) *net.UnixConn {
	t.Helper()
	path := filepath.Join(dir, serveSocket)
	deadline := time.Now().Add(3 * time.Second)
	for {
		conn, err := net.DialUnix("unix", nil, &net.UnixAddr{Name: path, Net: "unix"})
		if err == nil {
			t.Cleanup(func() { _ = conn.Close() })
			if err := conn.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
				t.Fatal(err)
			}
			return conn
		}
		select {
		case err := <-done:
			t.Fatalf("serve exited early: %v", err)
		default:
		}
		if time.Now().After(deadline) {
			t.Fatal(err)
		}
		time.Sleep(time.Millisecond)
	}
}

func privateFixtureDir(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	return dir
}

func startFixture(t *testing.T, dir, stamps string, d dependencies) (context.CancelFunc, <-chan error) {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- serve(ctx, dir, "gen-1", 7, stamps, d)
		close(done)
	}()
	t.Cleanup(func() {
		cancel()
		select {
		case err := <-done:
			if err != nil {
				t.Errorf("serve shutdown: %v", err)
			}
		case <-time.After(4 * time.Second):
			t.Error("serve failed to shut down")
		}
	})
	return cancel, done
}

func fixtureRequest(t *testing.T, conn *net.UnixConn, request string) (serveReply, []byte) {
	t.Helper()
	defer conn.Close()
	if _, err := fmt.Fprintln(conn, request); err != nil {
		t.Fatal(err)
	}
	reader := bufio.NewReader(conn)
	line, err := reader.ReadBytes('\n')
	if err != nil {
		t.Fatal(err)
	}
	var reply serveReply
	if err := json.Unmarshal(line, &reply); err != nil {
		t.Fatal(err)
	}
	body, err := io.ReadAll(reader)
	if err != nil || int64(len(body)) != reply.PairBytes+int64(reply.PNGBytes) {
		t.Fatalf("response length %d, reply %+v, error %v", len(body), reply, err)
	}
	return reply, body
}

func TestServePairParityAndPrivateSocket(t *testing.T) {
	t.Setenv("MV_OBS_STAGES_PATH", "")
	dir := privateFixtureDir(t)
	path := filepath.Join(dir, serveSocket)
	stamps := filepath.Join(dir, "stages.jsonl")
	d, f, opens := serveFixtureDeps()
	var pair, diag bytes.Buffer
	if rc := run([]string{"pair", ":100", "7"}, &pair, &diag, d); rc != 0 {
		t.Fatalf("pair rc %d, %s", rc, &diag)
	}
	cancel, done := startFixture(t, dir, os.Getenv("MV_OBS_STAGES_PATH"), d)
	for _, id := range []string{"first", "second"} {
		conn := dialFixture(t, dir, done)
		reply, body := fixtureRequest(t, conn, fmt.Sprintf(`{"request_id":%q,"generation":"gen-1"}`, id))
		if reply.ID != id || reply.Generation != "gen-1" || reply.Error != "" || reply.StartNS == 0 || reply.EndNS != reply.StartNS+1 ||
			reply.Domain != "CLOCK_MONOTONIC" || reply.Boot == "" || reply.Namespace == "" || reply.JoinID != "" || !bytes.Equal(pair.Bytes(), body) {
			t.Fatalf("unexpected reply %+v or changed pair bytes", reply)
		}
	}
	if info, err := os.Lstat(path); err != nil || info.Mode() != os.ModeSocket|0600 {
		t.Fatalf("socket mode: %v, %v", info, err)
	}
	if err := serve(t.Context(), dir, "another-generation", 99, "", d); err == nil || !strings.Contains(err.Error(), "capture holder") {
		t.Fatalf("second holder: %v", err)
	}
	stale, _ := fixtureRequest(t, dialFixture(t, dir, done), `{"request_id":"stale","generation":"gen-2"}`)
	if stale.ID != "stale" || stale.Error != "stale_generation" || stale.StartNS != 0 || stale.EndNS != 0 {
		t.Fatalf("stale generation was not refused: %+v", stale)
	}
	if _, err := os.Lstat(stamps); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("disabled stamps: %v", err)
	}
	cancel()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if _, err := os.Lstat(path); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("socket remained: %v", err)
	}
	if opens.Load() != 2 || f.renewed != 2 || f.idled != 2 || f.closes != 2 {
		t.Fatalf("resident X lifetime: opens=%d renewals=%d idle=%d closes=%d", opens.Load(), f.renewed, f.idled, f.closes)
	}
}

func TestServeRejectsAmbiguousRequests(t *testing.T) {
	for _, line := range []string{
		`{"request_id":"x","request_id":"y","generation":"a"}`,
		`{"request_id":"x","generation":"a","generation":"b"}`,
		`{"request_id":"x","generation":"a","png":false,"png":true}`,
		`{"request_id":"x","generation":"a","png":null}`,
		`{"request_id":"x","generation":"a","xid":7}`,
		`{"request_id":"x","generation":"a"} {}`,
		`{"request_id":"x"}`,
	} {
		if _, ok := parseServeRequest([]byte(line)); ok {
			t.Errorf("accepted ambiguous request %s", line)
		}
	}
}

func TestServeRecoversStaleSocket(t *testing.T) {
	dir := privateFixtureDir(t)
	path := filepath.Join(dir, serveSocket)
	stale, err := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	stale.SetUnlinkOnClose(false)
	defer stale.Close()
	d, _, _ := serveFixtureDeps()
	if err := serve(t.Context(), dir, "gen-1", 7, "", d); err == nil || !strings.Contains(err.Error(), "already has a listener") {
		t.Fatalf("live foreign socket was not refused: %v", err)
	}
	if err := stale.Close(); err != nil {
		t.Fatal(err)
	}
	_, done := startFixture(t, dir, "", d)
	reply, _ := fixtureRequest(t, dialFixture(t, dir, done), `{"request_id":"recovered","generation":"gen-1"}`)
	if reply.Error != "" {
		t.Fatalf("stale socket did not recover: %+v", reply)
	}
}

func TestServeNativeStageRowsAndPNG(t *testing.T) {
	dir := privateFixtureDir(t)
	path := filepath.Join(dir, "stages.jsonl")
	d, _, _ := serveFixtureDeps()
	_, done := startFixture(t, dir, path, d)
	wantStages := []string{"native_geometry_begin", "native_pair_begin", "native_pair_end", "native_rgb_ready", "native_png_begin", "native_png_end"}
	seen := map[string]bool{}
	for _, wantPNG := range []bool{true, false, true} {
		req := fmt.Sprintf(`{"request_id":"same-id","generation":"gen-1","png":%t}`, wantPNG)
		reply, body := fixtureRequest(t, dialFixture(t, dir, done), req)
		if reply.Error != "" || reply.JoinID == "" || seen[reply.JoinID] || reply.PairBytes <= 16 {
			t.Fatalf("capture identity or body invalid: %+v", reply)
		}
		seen[reply.JoinID] = true
		if wantPNG {
			img, err := png.Decode(bytes.NewReader(body[reply.PairBytes:]))
			if err != nil || img.Bounds().Dx() != sw || img.Bounds().Dy() != sh {
				t.Fatalf("unexpected PNG geometry: %v", err)
			}
			rgb := streamRGB(sw, sh, 7)
			for y := range sh {
				for x := range sw {
					i := (y*sw + x) * 3
					want := color.NRGBA{R: rgb[i], G: rgb[i+1], B: rgb[i+2], A: 255}
					if got := color.NRGBAModel.Convert(img.At(x, y)); got != want {
						t.Fatalf("PNG pixel (%d,%d): %v, want %v", x, y, got, want)
					}
				}
			}
		}
		f, err := os.Open(path)
		if err != nil {
			t.Fatal(err)
		}
		dec := json.NewDecoder(f)
		var stages []string
		var last = reply.StartNS
		for {
			var row nativeRow
			err := dec.Decode(&row)
			if err == io.EOF {
				break
			}
			if err != nil {
				t.Fatal(err)
			}
			if row.JoinID != reply.JoinID {
				continue
			}
			if row.RequestID != reply.ID || row.Role != "native" || row.PID != os.Getpid() ||
				row.captureClock != reply.captureClock || row.Generation != reply.Generation || row.CaptureSeq != reply.Seq ||
				row.Mono <= last || row.Mono >= reply.EndNS {
				t.Fatalf("stage row lacks expected witnesses: %+v", row)
			}
			last = row.Mono
			stages = append(stages, row.Stage)
		}
		_ = f.Close()
		n := 3
		if wantPNG {
			n = 6
		}
		if strings.Join(stages, ",") != strings.Join(wantStages[:n], ",") {
			t.Fatalf("native subsequence %v, want %v", stages, wantStages[:n])
		}
	}
}

func TestServeTornPNGWithholdsBytes(t *testing.T) {
	dir := privateFixtureDir(t)
	path := filepath.Join(dir, "stages.jsonl")
	d, _, _ := serveFixtureDeps()
	d.read = func() ([]byte, error) { return goodLegs(8), nil }
	_, done := startFixture(t, dir, path, d)
	req := `{"request_id":"torn","generation":"gen-1","png":true}`
	reply, body := fixtureRequest(t, dialFixture(t, dir, done), req)
	if reply.Error != "png_failed" || len(body) != 0 {
		t.Fatalf("torn PNG was not refused: %+v", reply)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var last nativeRow
	lines := bytes.Split(bytes.TrimSuffix(data, []byte{'\n'}), []byte{'\n'})
	if len(lines) != 3 {
		t.Fatalf("torn capture reached %d stages", len(lines))
	}
	if err := json.Unmarshal(lines[len(lines)-1], &last); err != nil {
		t.Fatal(err)
	}
	if last.Stage != "native_pair_end" || last.Outcome != "error" || last.Reason != reply.Error {
		t.Fatalf("missing stage terminal reason: %+v", last)
	}
}

func TestServeRefusesClockRegression(t *testing.T) {
	dir := privateFixtureDir(t)
	path := filepath.Join(dir, "stages.jsonl")
	d, _, _ := serveFixtureDeps()
	d.mono = func() uint64 { return 100 }
	_, done := startFixture(t, dir, path, d)
	reply, body := fixtureRequest(t, dialFixture(t, dir, done), `{"request_id":"regression","generation":"gen-1"}`)
	if reply.Error == "" || len(body) != 0 {
		t.Fatalf("non-increasing capture clock: %+v", reply)
	}
	data, err := os.ReadFile(path)
	if err != nil || len(data) != 0 {
		t.Fatalf("published a regressive trace: %q, %v", data, err)
	}
}

func BenchmarkNativeStampsOff(b *testing.B) {
	stamps, err := openNativeStamps("")
	if err != nil || stamps != nil {
		b.Fatal("stamps enabled with no configured path")
	}
	var trace *nativeTrace
	b.ReportAllocs()
	for b.Loop() {
		trace.mark("native_geometry_begin")
		trace.mark("native_pair_begin")
		trace.mark("native_pair_end")
		trace.mark("native_rgb_ready")
		trace.mark("native_png_begin")
		trace.mark("native_png_end")
	}
}
