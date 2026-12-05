package measurement

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"syscall"
	"testing"
)

type testAppendFile struct {
	bytes.Buffer
	attempts int
	syncs    int
	closes   int
	syncErr  error
	write    func(int, []byte) (int, error)
}

func (f *testAppendFile) Write(data []byte) (int, error) {
	f.attempts++
	if f.write != nil {
		return f.write(f.attempts, data)
	}
	return f.Buffer.Write(data)
}
func (f *testAppendFile) Sync() error  { f.syncs++; return f.syncErr }
func (f *testAppendFile) Close() error { f.closes++; return nil }

func testRecorder(t *testing.T, f *testAppendFile) *Recorder {
	t.Helper()
	var now atomic.Uint64
	r, err := start(f, nil, "fixture-argv", "fixture-config", func() uint64 { return now.Add(1) })
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = r.Close(false) })
	return r
}

type testRow struct {
	Kind   string
	Name   string
	Reason string
	Status string
	Seq    uint64
	TimeNS uint64 `json:"t_mono_ns"`
	Rows   int
	Value  uint64
	Corr   map[string]string
}

func decodeRows(t *testing.T, f *testAppendFile) []testRow {
	t.Helper()
	var rows []testRow
	var previous uint64
	for i, line := range bytes.Split(bytes.TrimSuffix(f.Bytes(), []byte{'\n'}), []byte{'\n'}) {
		var row testRow
		if err := json.Unmarshal(line, &row); err != nil || row.Seq != uint64(i) || row.TimeNS < previous {
			t.Fatalf("bad row %d: %s (%v)", i, line, err)
		}
		rows = append(rows, row)
		previous = row.TimeNS
	}
	return rows
}

func TestRecorderRejectsInvalidOperation(t *testing.T) {
	for _, op := range []Operation{operationCount, 255} {
		t.Run(fmt.Sprint(op), func(t *testing.T) {
			f := &testAppendFile{}
			r := testRecorder(t, f)
			started := r.Begin(SurfaceInput)
			if r.Begin(op) != 0 {
				t.Fatal("admitted invalid operation")
			}
			r.Finish(op, started, "fixture-proposal", Timeout)
			r.Finish(SurfaceList, started, "", Timeout)
			r.Finish(SurfaceInput, started, "fixture-proposal", "")
			if err := r.Close(true); err != nil {
				t.Fatal(err)
			}
			rows := decodeRows(t, f)
			if len(rows) != 3 || rows[1].Kind != "span" || rows[1].Name != "surface.input" || rows[1].TimeNS != 3 || rows[1].Corr["proposal_id"] != "fixture-proposal" || rows[2].Status != "ok" {
				t.Fatalf("invalid operation affected the valid observation: %+v", rows)
			}
		})
	}
}

func TestRecorderInvalidCensor(t *testing.T) {
	f := &testAppendFile{}
	r := testRecorder(t, f)
	for _, reason := range []Censor{"fixture-invalid-reason", "backpressure", ""} {
		r.Finish(SurfaceInput, r.Begin(SurfaceInput), "fixture-proposal", reason)
	}
	if err := r.Close(true); err != nil {
		t.Fatal(err)
	}
	rows := decodeRows(t, f)
	if len(rows) != 5 || rows[1].Kind != "censored" || rows[1].Reason != "drop" || rows[1].Corr["proposal_id"] != "fixture-proposal" || rows[2].Reason != "backpressure" || rows[3].Kind != "span" || rows[4].Status != "ok" {
		t.Fatalf("censor affected the stream: %+v", rows)
	}
}

func TestRecorderClockLoss(t *testing.T) {
	for _, tc := range []struct {
		name   string
		stamps []uint64
		status string
	}{
		{"zero-begin", []uint64{10, 11, 12, 0, 15, 16, 17}, "ok"},
		{"zero-finish", []uint64{10, 11, 12, 13, 0, 15, 16, 17}, "ok"},
		{"backward-finish", []uint64{10, 11, 12, 14, 13, 15, 16, 17}, "ok"},
		{"backward-append", []uint64{10, 11, 12, 10, 11, 15, 16, 17}, "error"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := &testAppendFile{}
			var index atomic.Uint64
			r, err := start(f, nil, "fixture-argv", "fixture-config", func() uint64 {
				return tc.stamps[index.Add(1)-1]
			})
			if err != nil {
				t.Fatal(err)
			}
			r.Finish(SurfaceInput, r.Begin(SurfaceInput), "fixture-proposal", "")
			r.Finish(SurfaceList, r.Begin(SurfaceList), "", "")
			if err := r.Close(true); (err != nil) != (tc.status == "error") {
				t.Fatalf("unexpected clock result: %v", err)
			}
			rows := decodeRows(t, f)
			if len(rows) != 5 || rows[1].Kind != "span" || rows[1].Name != "surface.input" || rows[1].TimeNS != 12 || rows[2].Kind != "censored" || rows[2].Name != "surface.list" || rows[2].Reason != "drop" || rows[3].Name != "surface.list.drop" || rows[3].Value != 1 || rows[4].Status != tc.status || rows[4].Rows != len(rows) {
				t.Fatalf("bad clock-loss evidence: %+v", rows)
			}
		})
	}
}

func TestRecorderZeroClockOpen(t *testing.T) {
	f := &testAppendFile{}
	r, err := start(f, nil, "fixture-argv", "fixture-config", func() uint64 { return 0 })
	if r != nil {
		_ = r.Close(false)
	}
	if r != nil || err == nil || f.attempts != 0 || f.syncs != 1 || f.closes != 1 {
		t.Fatalf("zero clock wrote a row or lost cleanup: %v, writes=%d fsync=%d close=%d", err, f.attempts, f.syncs, f.closes)
	}
}

func TestRecorderQualifiesProposalBytes(t *testing.T) {
	f := &testAppendFile{}
	r := testRecorder(t, f)
	boundary := strings.Repeat("é", 64)
	r.Finish(SurfaceInput, r.Begin(SurfaceInput), boundary, "")
	r.Finish(SurfaceInput, r.Begin(SurfaceInput), boundary+"x", "")
	if err := r.Close(true); err != nil {
		t.Fatal(err)
	}
	rows := decodeRows(t, f)
	if len(rows) != 4 || rows[1].Kind != "span" || rows[1].Corr["proposal_id"] != boundary || rows[2].Kind != "span" || rows[2].Corr != nil || rows[3].Status != "ok" {
		t.Fatalf("proposal qualification affected the stream: %+v", rows)
	}
}

func TestRecorderRejectsPrivateHarnessMetadata(t *testing.T) {
	t.Setenv("VP_MEAS_RUN", "private-metadata-fixture")
	keys := []string{"VP_MEAS_PAIR", "VP_MEAS_ARM", "VP_MEAS_ORDER", "VP_MEAS_BLOCK"}
	for _, key := range keys {
		t.Setenv(key, "fixture")
	}
	for _, key := range keys {
		t.Run(key, func(t *testing.T) {
			for _, value := range []string{"sk-fixture", "/home/fixture/.config/private"} {
				t.Setenv(key, value)
				if fields, err := runMetadata(strings.Repeat("a", 40)); err == nil || fields != nil {
					t.Fatal("accepted private harness metadata")
				}
			}
		})
	}
}

func TestRecorderBackpressureAndOutstanding(t *testing.T) {
	f := &testAppendFile{}
	reached, release := make(chan struct{}), make(chan struct{})
	released := false
	f.write = func(attempt int, line []byte) (int, error) {
		if attempt == 2 {
			close(reached)
			<-release
		}
		return f.Buffer.Write(line)
	}
	r := testRecorder(t, f)
	t.Cleanup(func() {
		if !released {
			close(release)
		}
	})
	r.Finish(SurfaceInput, r.Begin(SurfaceInput), "fixture-proposal", Timeout)
	<-reached
	for range queueSize {
		r.Finish(SurfaceList, r.Begin(SurfaceList), "", "")
	}
	r.Finish(SurfaceList, r.Begin(SurfaceList), "", Timeout)
	late := r.Begin(SurfaceList)
	close(release)
	released = true
	if err := r.Close(true); err != nil {
		t.Fatal(err)
	}
	r.Finish(SurfaceList, late, "", Timeout)
	if r.Begin(SurfaceList) != 0 || f.syncs != 1 || f.closes != 1 {
		t.Fatalf("late admission or wrong cleanup: fsync=%d close=%d", f.syncs, f.closes)
	}
	rows := decodeRows(t, f)
	if rows[1].Kind != "censored" || rows[1].Reason != "timeout" || rows[1].Corr["proposal_id"] != "fixture-proposal" {
		t.Fatalf("lost timeout row or its correlation: %+v", rows[1])
	}
	counts := map[string]uint64{}
	var censored []string
	for _, row := range rows[2+queueSize:] {
		switch row.Kind {
		case "censored":
			censored = append(censored, row.Reason)
		case "counter":
			counts[row.Name] = row.Value
		}
	}
	last := rows[len(rows)-1]
	if strings.Join(censored, ",") != "backpressure,timeout,drop" || len(counts) != 3 || counts["surface.list.backpressure"] != 1 || counts["surface.list.timeout"] != 1 || counts["surface.list.drop"] != 2 || last.Kind != "run_close" || last.Status != "ok" || last.Rows != len(rows) {
		t.Fatalf("wrong loss or close evidence: %v %v %+v", censored, counts, last)
	}
}

func TestRecorderWriteFailures(t *testing.T) {
	for _, partial := range []bool{false, true} {
		t.Run(fmt.Sprintf("partial=%t", partial), func(t *testing.T) {
			f := &testAppendFile{}
			f.write = func(attempt int, line []byte) (int, error) {
				if attempt == 2 {
					if partial {
						n, _ := f.Buffer.Write(line[:len(line)/2])
						return n, syscall.ENOSPC
					}
					return 0, syscall.ENOSPC
				}
				return f.Buffer.Write(line)
			}
			r := testRecorder(t, f)
			for range 2 {
				r.Finish(SurfaceInput, r.Begin(SurfaceInput), "fixture-proposal", "")
			}
			if err := r.Close(true); !errors.Is(err, syscall.ENOSPC) || f.syncs != 1 || f.closes != 1 {
				t.Fatalf("write error or cleanup lost: %v, fsync=%d close=%d", err, f.syncs, f.closes)
			}
			if partial {
				if f.attempts != 2 || bytes.Count(f.Bytes(), []byte{'\n'}) != 1 || bytes.Contains(f.Bytes(), []byte("run_close")) {
					t.Fatalf("partial line was overwritten or followed by more rows: %s", f.Bytes())
				}
				return
			}
			rows := decodeRows(t, f)
			if len(rows) != 5 || rows[1].Kind != "span" || rows[2].Reason != "drop" || rows[3].Value != 1 || rows[4].Status != "error" || rows[4].Rows != len(rows) {
				t.Fatalf("wrong recovered sequence: %+v", rows)
			}
		})
	}
}

func TestRecorderSyncFailure(t *testing.T) {
	f := &testAppendFile{syncErr: syscall.EIO}
	r := testRecorder(t, f)
	for range 2 {
		if err := r.Close(true); !errors.Is(err, syscall.EIO) || f.syncs != 1 || f.closes != 1 {
			t.Fatalf("sync error or cleanup lost: %v, fsync=%d close=%d", err, f.syncs, f.closes)
		}
	}
}

func TestOpenExclusiveAndQualified(t *testing.T) {
	root := t.TempDir()
	for _, key := range []string{"VP_MEAS_PAIR", "VP_MEAS_ARM", "VP_MEAS_ORDER", "VP_MEAS_BLOCK"} {
		t.Setenv(key, "")
	}
	t.Setenv("VP_MEAS_RUN", "exclusive-fixture")
	build := strings.Repeat("a", 40)
	open := func(dir, revision string) (*Recorder, error) {
		return Open(dir, revision, nil, nil, func() uint64 { return 1 })
	}
	if _, err := open(root, ""); err == nil {
		t.Fatal("missing build accepted")
	}
	if err := os.Symlink(root, filepath.Join(root, "redirect")); err != nil {
		t.Fatal(err)
	}
	if _, err := open(filepath.Join(root, "redirect"), build); err == nil {
		t.Fatal("followed symlink in sink path")
	}
	t.Setenv("VP_MEAS_RUN", "../exclusive-fixture")
	if _, err := open(root, build); err == nil {
		t.Fatal("nonlocal run ID accepted")
	}
	t.Setenv("VP_MEAS_RUN", "exclusive-fixture")
	r, err := open(root, build)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = r.Close(false) })
	checkExclusive := func() {
		t.Helper()
		if other, err := open(root, build); !errors.Is(err, os.ErrExist) {
			if other != nil {
				_ = other.Close(false)
			}
			t.Fatalf("exclusive stream ownership lost: %v", err)
		}
	}
	checkExclusive()
	if err := r.Close(true); err != nil {
		t.Fatal(err)
	}
	checkExclusive()
	data, err := os.ReadFile(filepath.Join(root, component, "exclusive-fixture.jsonl"))
	if err != nil || bytes.Count(data, []byte{'\n'}) != 2 {
		t.Fatalf("stream was reused or damaged: %s (%v)", data, err)
	}
}
