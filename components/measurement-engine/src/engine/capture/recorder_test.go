package capture

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const testProducer = 17

func newTestRecorder(t *testing.T, capacity int) *Recorder {
	t.Helper()
	recorder, err := NewRecorder(testProducer, capacity)
	if err != nil {
		t.Fatal(err)
	}
	return recorder
}

func boundary(sequence uint64) Boundary {
	return Boundary{Attempt: 1, Sequence: sequence, ClockDomain: 3, Stage: 1}
}

func await(t *testing.T, done <-chan struct{}, failure string) {
	t.Helper()
	select {
	case <-done:
	case <-time.After(3 * time.Second):
		t.Fatal(failure)
	}
}

func TestConcurrentReplayWithIndependentWorkWitness(t *testing.T) {
	const attempts, stages = 8, 3
	recorder := newTestRecorder(t, attempts*stages)
	epoch := time.Now()
	tick := func() uint64 { return uint64(time.Since(epoch).Nanoseconds()) }
	type work struct {
		terminal Terminal
		native   [stages]Boundary
	}
	var expected [attempts]work
	start := make(chan struct{})
	var workers sync.WaitGroup
	for i := range expected {
		workers.Add(1)
		go func() {
			defer workers.Done()
			<-start
			attempt := uint64(i + 1)
			witness := Terminal{
				Producer: testProducer, Attempt: attempt, ClockDomain: 3,
				StartNS: tick(), Disposition: Completed,
			}
			for stage := range expected[i].native {
				event := boundary(uint64(i*stages + stage + 100))
				event.Attempt = attempt
				event.Stage = uint16(stage + 1)
				event.TickNS = tick()
				event.CounterValid = stage != 1
				if event.CounterValid {
					event.Counter = uint64(stage)
				}
				expected[i].native[stage] = event
				if got := recorder.Offer(event, true); got != Emitted {
					t.Errorf("offer %d = %v, want Emitted", event.Sequence, got)
				}
			}
			witness.FinishNS = tick()
			expected[i].terminal = witness
		}()
	}
	close(start)
	workers.Wait()
	recorder.Seal()
	rows := make([]Record, attempts*stages)
	if n := recorder.Drain(rows); n != len(rows) {
		t.Fatalf("drained %d of %d rows", n, len(rows))
	}
	wantCounts := Counts{Offered: attempts * stages, Sampled: attempts * stages,
		Emitted: attempts * stages, Drained: attempts * stages}
	window := SequenceWindow{First: 100, Last: 100 + attempts*stages - 1}
	terminals := make([]Terminal, len(expected))
	for i := range expected {
		terminals[i] = expected[i].terminal
	}
	replay := ReplayCutWithTerminals(testProducer, wantCounts, rows, window, terminals)
	if replay.Counts != wantCounts || replay.Disposition != CompleteReplay ||
		!replay.SampledAttribution || !replay.ExactAttribution || replay.MissingOrdinals != 0 {
		t.Fatalf("clean replay = %+v", replay)
	}
	for _, row := range rows {
		event := row.Boundary
		witness := expected[(event.Sequence-window.First)/stages]
		want := witness.native[(event.Sequence-window.First)%stages]
		if event != want || row.Producer != witness.terminal.Producer ||
			event.Attempt != witness.terminal.Attempt || event.ClockDomain != witness.terminal.ClockDomain ||
			event.TickNS < witness.terminal.StartNS || event.TickNS > witness.terminal.FinishNS {
			t.Fatalf("row %+v differs from native event %+v or outer witness %+v", row, want, witness.terminal)
		}
	}
}

type terminalFile struct {
	*os.File
	syncs int
}

func (f *terminalFile) Sync() error {
	f.syncs++
	return f.File.Sync()
}

func TestOverflowWhileDrainIsDelayedPreservesMandatoryTerminals(t *testing.T) {
	recorder := newTestRecorder(t, 2)
	releaseDrain := make(chan struct{})
	var releaseOnce sync.Once
	release := func() { releaseOnce.Do(func() { close(releaseDrain) }) }
	defer release()
	drainDone := make(chan struct{})
	var rows []Record
	go func() {
		defer close(drainDone)
		<-releaseDrain
		batch := make([]Record, 4)
		rows = batch[:recorder.Drain(batch)]
	}()

	path := filepath.Join(t.TempDir(), "terminal.jsonl")
	file, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	journal := &terminalFile{File: file}
	epoch := time.Now()
	tick := func() uint64 { return uint64(time.Since(epoch).Nanoseconds()) }
	receipts := []Terminal{
		{Producer: testProducer, Attempt: 2, ClockDomain: 3, StartNS: tick(), Disposition: Completed},
		{Producer: testProducer, Attempt: 1, ClockDomain: 3, StartNS: tick(), Disposition: Stopped},
	}

	producerDone := make(chan struct{})
	go func() {
		defer close(producerDone)
		for i, want := range []OfferResult{Emitted, Unsampled, Emitted, Dropped, Dropped, Dropped} {
			if got := recorder.Offer(boundary(uint64(i+100)), i != 1); got != want {
				t.Errorf("offer %d = %v, want %v", i, got, want)
			}
		}
	}()
	await(t, producerDone, "optional producer waited for the paused drain")
	recorder.Seal()
	if got := recorder.Offer(boundary(106), true); got != Sealed {
		t.Fatalf("offer after seal = %v", got)
	}

	// The first attempt represents optional-off work. The second produces
	// mandatory evidence while its optional drain is still paused.
	for i := range receipts {
		receipts[i].FinishNS = tick()
		if err := AppendTerminal(journal, receipts[i]); err != nil {
			t.Fatal(err)
		}
	}
	window := SequenceWindow{First: 100, Last: 105}
	pending := recorder.Reconcile(nil, window)
	if pending.Disposition != PendingDrain || pending.SampledAttribution || pending.ExactAttribution {
		t.Fatalf("incomplete drain produced attribution: %+v", pending)
	}
	if journal.syncs != len(receipts) {
		t.Fatalf("terminal syncs = %d, want %d", journal.syncs, len(receipts))
	}
	if err := file.Close(); err != nil {
		t.Fatal(err)
	}
	saved, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer saved.Close()
	decoder := json.NewDecoder(bufio.NewReader(saved))
	for _, want := range receipts {
		var got Terminal
		if err := decoder.Decode(&got); err != nil || got != want {
			t.Fatalf("durable terminal = %+v, err = %v, want %+v", got, err, want)
		}
	}
	if err := decoder.Decode(new(Terminal)); err != io.EOF {
		t.Fatalf("terminal journal trailing row: %v", err)
	}

	release()
	await(t, drainDone, "paused drain did not complete")
	if len(rows) != 2 || rows[0].Ordinal != 1 || rows[1].Ordinal != 3 {
		t.Fatalf("drained ordinals = %+v", rows)
	}
	want := Counts{Offered: 6, Unsampled: 1, Sampled: 5, Emitted: 2, Dropped: 3, Drained: 2}
	replay := recorder.Reconcile(rows, window)
	if replay.Counts != want || replay.Disposition != Overflow || replay.MissingOrdinals != 4 ||
		replay.SampledAttribution || replay.ExactAttribution {
		t.Fatalf("overflow replay = %+v, counts want %+v", replay, want)
	}
	if got := ReplayCut(testProducer, want, rows, window); got != replay {
		t.Fatalf("replayed cut = %+v, want %+v", got, replay)
	}
	corruptCounts := want
	corruptCounts.Dropped--
	if got := ReplayCut(testProducer, corruptCounts, rows, window); got.Disposition != InvalidReplay {
		t.Fatalf("inconsistent loss counters = %+v", got)
	}
}

func TestReplayRejectsMissingDuplicateAndForeignRows(t *testing.T) {
	recorder := newTestRecorder(t, 2)
	recorder.Offer(boundary(7), true)
	recorder.Offer(boundary(8), true)
	window := SequenceWindow{First: 7, Last: 8}
	if got := recorder.Reconcile(nil, window); got.Disposition != OpenCut {
		t.Fatalf("open replay = %+v", got)
	}
	recorder.Seal()
	var rows [2]Record
	recorder.Drain(rows[:])
	if got := recorder.Reconcile(rows[:], window); !got.ExactAttribution {
		t.Fatalf("nominal replay = %+v", got)
	}
	duplicateOrdinal := rows
	duplicateOrdinal[1].Ordinal = duplicateOrdinal[0].Ordinal
	duplicateSequence := rows
	duplicateSequence[1].Boundary.Sequence = duplicateSequence[0].Boundary.Sequence
	foreign := rows
	foreign[1].Producer++
	tests := []struct {
		name   string
		rows   []Record
		window SequenceWindow
	}{
		{"missing_spooled_row", rows[:1], window},
		{"duplicate_ordinal", duplicateOrdinal[:], window},
		{"duplicate_native_sequence", duplicateSequence[:], window},
		{"foreign_producer", foreign[:], window},
		{"missing_native_boundary", rows[:], SequenceWindow{First: 7, Last: 9}},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := recorder.Reconcile(tc.rows, tc.window); got.Disposition != InvalidReplay ||
				got.SampledAttribution || got.ExactAttribution {
				t.Fatalf("invalid data produced attribution: %+v", got)
			}
		})
	}
}

func TestSamplingKeepsOnlyObservedCoverage(t *testing.T) {
	recorder := newTestRecorder(t, 1)
	recorder.Offer(boundary(1), false)
	recorder.Offer(boundary(2), true)
	recorder.Seal()
	var rows [1]Record
	recorder.Drain(rows[:])
	got := recorder.Reconcile(rows[:], SequenceWindow{First: 1, Last: 2})
	if got.Disposition != CompleteReplay || !got.SampledAttribution || got.ExactAttribution ||
		got.Dropped != 0 || got.Unsampled != 1 || got.MissingOrdinals != 1 {
		t.Fatalf("sample replay = %+v", got)
	}

	empty := newTestRecorder(t, 1)
	empty.Seal()
	got = empty.Reconcile(nil, SequenceWindow{})
	if got.Disposition != NoSampledRecords || got.SampledAttribution || got.ExactAttribution {
		t.Fatalf("empty replay = %+v", got)
	}
}

func TestSealWhileProducerIsActive(t *testing.T) {
	const capacity, producers = 64, 6
	recorder := newTestRecorder(t, capacity)
	firstOffer := make(chan struct{}, producers)
	resume := make(chan struct{})
	var resumeOnce sync.Once
	release := func() { resumeOnce.Do(func() { close(resume) }) }
	defer release()
	defer recorder.Seal()
	done := make(chan struct{})
	var next, offered atomic.Uint64
	excluded := make([]uint64, producers+1)
	var workers sync.WaitGroup
	// Hold native sequence 1 while later native sequences enter the recorder.
	// Exercise a guaranteed interior hole even on a serial scheduler.
	next.Store(1)
	workers.Add(1)
	go func() {
		defer workers.Done()
		<-resume
		if recorder.Offer(boundary(1), true) != Sealed {
			t.Error("reserved lower sequence entered after seal")
		}
		excluded[0] = 1
	}()
	for i := 1; i <= producers; i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			for first := true; ; first = false {
				sequence := next.Add(1)
				if recorder.Offer(boundary(sequence), true) == Sealed {
					excluded[i] = sequence
					return
				}
				offered.Add(1)
				if first {
					firstOffer <- struct{}{}
				}
			}
		}()
	}
	for i := 0; i < producers; i++ {
		select {
		case <-firstOffer:
		case <-time.After(3 * time.Second):
			t.Fatal("producer did not start")
		}
	}
	recorder.Seal()
	recorder.Seal()
	release()
	go func() {
		workers.Wait()
		close(done)
	}()
	await(t, done, "producer did not observe the seal")
	buffer := make([]Record, capacity)
	rows := buffer[:recorder.Drain(buffer)]
	window := SequenceWindow{First: 1, Last: next.Load(), SealedSequences: excluded}
	got := recorder.Reconcile(rows, window)
	if got.Disposition == InvalidReplay || got.Offered != offered.Load() ||
		got.Drained != uint64(len(rows)) || got.MissingOrdinals != offered.Load()-uint64(len(rows)) ||
		got.Dropped != got.MissingOrdinals || got.SealExcluded != producers+1 || got.ExactAttribution {
		t.Fatalf("seal race replay = %+v, offered = %d, drained = %d", got, offered.Load(), len(rows))
	}
	window.SealedSequences = excluded[1:]
	if got := recorder.Reconcile(rows, window); got.Disposition != InvalidReplay {
		t.Fatalf("unexplained hole in native coverage: %+v", got)
	}
}

func TestSealExclusionsCannotClaimRecordedOrDuplicateSequences(t *testing.T) {
	rows := []Record{{Producer: testProducer, Ordinal: 1, Boundary: boundary(2)}}
	counts := Counts{Offered: 1, Sampled: 1, Emitted: 1, Drained: 1}
	window := SequenceWindow{First: 1, Last: 3, SealedSequences: []uint64{3, 1}}
	if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != CompleteReplay ||
		result.ExactAttribution || !result.SampledAttribution || result.SealExcluded != 2 {
		t.Fatalf("interleaved seal exclusions: %+v", result)
	}
	for _, exclusions := range [][]uint64{{1, 1}, {1, 2}, {1, 4}} {
		window.SealedSequences = exclusions
		if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != InvalidReplay {
			t.Fatalf("accepted seal exclusions %v: %+v", exclusions, result)
		}
	}
}

func TestOptionalOffNativeWindowRequiresMandatoryWitness(t *testing.T) {
	window := SequenceWindow{First: 102, Last: 110}
	terminal := Terminal{Producer: testProducer, Attempt: 2, ClockDomain: 3,
		StartNS: 10, FinishNS: 15, Disposition: Censored}
	if result := ReplayCutWithTerminals(testProducer, Counts{}, nil, window, []Terminal{terminal}); result.Disposition != NoSampledRecords ||
		result.SampledAttribution || result.ExactAttribution {
		t.Fatalf("optional-off replay = %+v", result)
	}
	if result := ReplayCutWithTerminals(testProducer, Counts{}, nil, window, nil); result.Disposition != InvalidReplay {
		t.Fatalf("missing optional-off terminal = %+v", result)
	}
}

func TestOptionalOffRosterIsComplete(t *testing.T) {
	first := Terminal{Producer: testProducer, Attempt: 1, ClockDomain: 3,
		StartNS: 10, FinishNS: 15, Disposition: Completed}
	second := first
	second.Attempt = 2
	unassigned := first
	unassigned.Attempt = 3
	replay := func(terminals ...Terminal) ReplayDisposition {
		return ReplayAssignedCut(testProducer, Counts{}, nil, SequenceWindow{}, terminals, []uint64{1, 2}).Disposition
	}
	if got := replay(first, second); got != NoSampledRecords {
		t.Fatalf("complete roster: %s", got)
	}
	for name, rows := range map[string][]Terminal{
		"missing": {first}, "surplus": {first, second, unassigned}, "substituted": {first, unassigned},
	} {
		t.Run(name, func(t *testing.T) {
			if got := replay(rows...); got != InvalidReplay {
				t.Errorf("incorrect roster: %s", got)
			}
		})
	}
	if got := ReplayAssignedCut(testProducer, Counts{}, nil, SequenceWindow{},
		[]Terminal{first, second}, []uint64{1, 1}); got.Disposition != InvalidReplay {
		t.Fatalf("duplicate assignment: %+v", got)
	}
	if got := ReplayAssignedCut(testProducer, Counts{}, nil, SequenceWindow{}, nil, nil); got.Disposition != InvalidReplay {
		t.Fatalf("missing roster: %+v", got)
	}
	if got := ReplayAssignedCut(testProducer, Counts{}, nil, SequenceWindow{}, nil, []uint64{}); got.Disposition != NoSampledRecords {
		t.Fatalf("explicit empty roster: %+v", got)
	}
}

func TestMAINMilestonesPreserveIndependentWork(t *testing.T) {
	const scopes = 130
	terminal := Terminal{Producer: testProducer, Attempt: 1, ClockDomain: 3,
		StartNS: 1, FinishNS: scopes, Disposition: Completed}
	var wantTicks = []uint64{1, 65, 129}
	var workResults []uint64
	var journals []string
	var fullRecords []Record
	for _, arm := range []string{"full", "MAIN", "off"} {
		var journal memoryJournal
		recorder := newTestRecorder(t, scopes)
		var work, nativeSequence uint64
		for scope := uint64(1); scope <= scopes; scope++ {
			milestone := boundary(nativeSequence + 1)
			milestone.TickNS = scope
			switch arm {
			case "full":
				if recorder.Offer(milestone, true) != Emitted {
					t.Fatal("fully emitted contrast dropped a record")
				}
				nativeSequence++
			case "MAIN":
				switch recorder.OfferMAIN(scope, milestone) {
				case Emitted:
					nativeSequence++
				case Unsampled:
				default:
					t.Fatal("MAIN failed to emit a selected milestone")
				}
			}
			work += scope
		}
		if err := AppendTerminal(&journal, terminal); err != nil || journal.syncs != 1 {
			t.Fatalf("%s: mandatory append syncs = %d, err = %v", arm, journal.syncs, err)
		}
		terminals, err := ReadTerminals(bytes.NewReader(journal.Bytes()))
		if err != nil || !reflect.DeepEqual(terminals, []Terminal{terminal}) {
			t.Fatalf("%s: terminals = %+v, err = %v", arm, terminals, err)
		}
		workResults = append(workResults, work)
		journals = append(journals, journal.String())
		recorder.Seal()
		batch := make([]Record, scopes)
		rows := batch[:recorder.Drain(batch)]
		window := SequenceWindow{First: 1, Last: max(1, nativeSequence)}
		reconciled := recorder.Reconcile(rows, window)
		joined := ReplayCutWithTerminals(testProducer, reconciled.Counts, rows, window, terminals)
		switch arm {
		case "full":
			if !joined.ExactAttribution || len(rows) != scopes {
				t.Fatalf("full contrast = %+v", joined)
			}
			fullRecords = rows
		case "MAIN":
			if !joined.ExactAttribution || joined.Offered != uint64(len(wantTicks)) || joined.Unsampled != 0 {
				t.Fatalf("MAIN milestone cut = %+v", joined)
			}
			for i, tick := range wantTicks {
				want := fullRecords[tick-1].Boundary
				want.Sequence = uint64(i + 1)
				if rows[i].Boundary != want {
					t.Fatalf("MAIN milestone %d = %+v, want %+v", i, rows[i].Boundary, want)
				}
			}
		case "off":
			if joined.Disposition != NoSampledRecords || joined.Offered != 0 {
				t.Fatalf("optional-off cut = %+v", joined)
			}
		}
	}
	if workResults[0] != workResults[1] || workResults[0] != workResults[2] ||
		journals[0] != journals[1] || journals[0] != journals[2] {
		t.Fatal("capture policy changed work output or mandatory evidence")
	}
}

// DESIGN_GAP E03: this test documents the gap; invert it when fixed
func TestMAINPeriodicPhaseParity(t *testing.T) {
	const period, scopes = 64, 128
	for _, tc := range []struct {
		name     string
		phase    uint64
		wantMAIN int
	}{
		{name: "phase_1", phase: 1, wantMAIN: 2},
		{name: "phase_2", phase: 2, wantMAIN: 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			full, main := newTestRecorder(t, scopes), newTestRecorder(t, scopes)
			var mainSequence uint64
			for scope := uint64(1); scope <= scopes; scope++ {
				event := boundary(scope)
				event.TickNS = scope
				if scope%period == tc.phase {
					event.Stage = 2
				}
				if got := full.Offer(event, true); got != Emitted {
					t.Fatalf("full scope %d: %v", scope, got)
				}
				event.Sequence = mainSequence + 1
				switch got := main.OfferMAIN(scope, event); got {
				case Emitted:
					mainSequence++
				case Unsampled:
				default:
					t.Fatalf("MAIN scope %d: %v", scope, got)
				}
			}

			countPeriodic := func(recorder *Recorder, last uint64) int {
				recorder.Seal()
				batch := make([]Record, scopes)
				rows := batch[:recorder.Drain(batch)]
				cut := recorder.Reconcile(rows, SequenceWindow{First: 1, Last: last})
				if !cut.ExactAttribution || uint64(len(rows)) != last {
					t.Fatalf("invalid capture cut: %+v", cut)
				}
				count := 0
				for _, row := range rows {
					if row.Boundary.Stage == 2 {
						count++
					}
				}
				return count
			}
			if got := countPeriodic(full, scopes); got != 2 {
				t.Fatalf("full captured %d periodic events, want 2", got)
			}
			if got := countPeriodic(main, mainSequence); got != tc.wantMAIN {
				t.Fatalf("MAIN captured %d periodic events, want %d", got, tc.wantMAIN)
			}
		})
	}
}

func TestReplayRejectsCounterAndTickFaults(t *testing.T) {
	rows := []Record{
		{Producer: testProducer, Ordinal: 1, Boundary: boundary(2)},
		{Producer: testProducer, Ordinal: 2, Boundary: boundary(1)},
	}
	rows[0].Boundary.TickNS, rows[1].Boundary.TickNS = 15, 10
	counts := Counts{Offered: 2, Sampled: 2, Emitted: 2, Drained: 2}
	window := SequenceWindow{First: 1, Last: 2}
	if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != CompleteReplay {
		t.Fatalf("out-of-order drain of ordered ticks = %+v", result)
	}
	rows[0].Boundary.Counter = 5
	if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != InvalidReplay {
		t.Fatalf("unobserved nonzero counter = %+v", result)
	}
	rows[0].Boundary.CounterValid = true
	rows[0].Boundary.TickNS = 9
	if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != InvalidReplay {
		t.Fatalf("backwards native ticks = %+v", result)
	}
	rows[0].Boundary.ClockDomain = 4
	if result := ReplayCut(testProducer, counts, rows, window); result.Disposition != CompleteReplay {
		t.Fatalf("distinct clock epochs = %+v", result)
	}
}

func TestTerminalWitnessBindsAttemptProducerClockAndInterval(t *testing.T) {
	event := boundary(1)
	event.TickNS = 12
	rows := []Record{{Producer: testProducer, Ordinal: 1, Boundary: event}}
	counts := Counts{Offered: 1, Sampled: 1, Emitted: 1, Drained: 1}
	window := SequenceWindow{First: 1, Last: 1}
	witness := Terminal{Producer: testProducer, Attempt: 1, ClockDomain: 3,
		StartNS: 10, FinishNS: 15, Disposition: Completed}
	optionalOff := witness
	optionalOff.Attempt++
	optionalOff.Disposition = Failed
	replay := func(terminals ...Terminal) Replay {
		return ReplayCutWithTerminals(testProducer, counts, rows, window, terminals)
	}
	if result := replay(witness, optionalOff); result.Disposition != CompleteReplay || !result.ExactAttribution {
		t.Fatalf("bound witness = %+v", result)
	}
	for name, change := range map[string]func(*Terminal){
		"attempt":     func(row *Terminal) { row.Attempt++ },
		"producer":    func(row *Terminal) { row.Producer++ },
		"clock":       func(row *Terminal) { row.ClockDomain++ },
		"start":       func(row *Terminal) { row.StartNS = 13 },
		"finish":      func(row *Terminal) { row.FinishNS = 11 },
		"disposition": func(row *Terminal) { row.Disposition = "" },
	} {
		t.Run(name, func(t *testing.T) {
			bad := witness
			change(&bad)
			if result := replay(bad); result.Disposition != InvalidReplay || result.SampledAttribution || result.ExactAttribution {
				t.Fatalf("unbound witness = %+v", result)
			}
		})
	}
	if result := replay(witness, witness); result.Disposition != InvalidReplay {
		t.Fatalf("duplicate witness = %+v", result)
	}
}

func TestDenseAndSparseReplayRejectTheSameDuplicates(t *testing.T) {
	for _, width := range []uint64{128, maxDenseWindow + 1} {
		ordinals, sequences := replayIndices(width, width, 64, 0)
		wantDense := width <= maxDenseWindow
		if (ordinals.bits != nil) != wantDense || (sequences.bits != nil) != wantDense {
			t.Fatalf("unexpected duplicate tracking for window %d", width)
		}
		counts := Counts{Offered: width, Unsampled: width - 2, Sampled: 2, Emitted: 2, Drained: 2}
		window := SequenceWindow{First: 1, Last: width}
		rows := [2]Record{
			{Producer: testProducer, Ordinal: 1, Boundary: boundary(1)},
			{Producer: testProducer, Ordinal: width, Boundary: boundary(width)},
		}
		if result := ReplayCut(testProducer, counts, rows[:], window); result.Disposition != CompleteReplay {
			t.Fatalf("unique rows in window %d: %+v", width, result)
		}
		bad := rows
		bad[1].Ordinal = bad[0].Ordinal
		if result := ReplayCut(testProducer, counts, bad[:], window); result.Disposition != InvalidReplay {
			t.Fatalf("duplicate ordinal in window %d: %+v", width, result)
		}
		bad = rows
		bad[1].Boundary.Sequence = bad[0].Boundary.Sequence
		if result := ReplayCut(testProducer, counts, bad[:], window); result.Disposition != InvalidReplay {
			t.Fatalf("duplicate sequence in window %d: %+v", width, result)
		}
	}
}

type interruptedJournal struct {
	short bool
}

func (j interruptedJournal) Write(row []byte) (int, error) {
	if j.short {
		return len(row) - 1, nil
	}
	return len(row), nil
}

var errInterrupted = errors.New("interrupted terminal sync")

func (interruptedJournal) Sync() error { return errInterrupted }

func TestTerminalPersistenceReportsIncompleteWrites(t *testing.T) {
	row := Terminal{Producer: testProducer, Attempt: 1, ClockDomain: 3,
		StartNS: 9, FinishNS: 10, Disposition: Completed}
	if err := AppendTerminal(interruptedJournal{short: true}, row); err != io.ErrShortWrite {
		t.Fatalf("short write returned %v", err)
	}
	if err := AppendTerminal(interruptedJournal{}, row); err != errInterrupted {
		t.Fatalf("interrupted sync returned %v", err)
	}
}

type memoryJournal struct {
	bytes.Buffer
	syncs int
}

func (journal *memoryJournal) Sync() error {
	journal.syncs++
	return nil
}

func TestTerminalJSONLRequiresEveryTypedFieldAndFinalNewline(t *testing.T) {
	var journal memoryJournal
	var terminals []Terminal
	for i, disposition := range []TerminalDisposition{Completed, Failed, Stopped, Censored} {
		terminal := Terminal{Producer: testProducer, Attempt: uint64(i + 1), ClockDomain: 3,
			StartNS: 0, FinishNS: 15, Disposition: disposition}
		terminals = append(terminals, terminal)
		if err := AppendTerminal(&journal, terminal); err != nil {
			t.Fatal(err)
		}
		if !strings.Contains(journal.String(), `"disposition":"`+string(disposition)+`"`) {
			t.Fatalf("missing wire disposition %s", disposition)
		}
	}
	if journal.syncs != len(terminals) {
		t.Fatalf("mandatory sync count = %d", journal.syncs)
	}
	if got, err := ReadTerminals(bytes.NewReader(journal.Bytes())); err != nil || !reflect.DeepEqual(got, terminals) {
		t.Fatalf("round trip = %+v, err = %v", got, err)
	}
	valid := journal.String()
	for name, bad := range map[string]string{
		"partial":    strings.TrimSuffix(valid, "\n"),
		"schema":     strings.Replace(valid, `"viewpoint.capture.terminal.v1"`, `"other"`, 1),
		"zero_field": strings.Replace(valid, `,"start_ns":0`, "", 1),
		"null_field": strings.Replace(valid, `"start_ns":0`, `"start_ns":null`, 1),
		"duplicate":  strings.Replace(valid, `"start_ns":0`, `"start_ns":7,"start_ns":0`, 1),
		"integer":    strings.Replace(valid, `"COMPLETED"`, `1`, 1),
		"unknown":    strings.Replace(valid, `"start_ns":0`, `"private_payload":0,"start_ns":0`, 1),
		"blank_line": valid + "\n",
	} {
		t.Run(name, func(t *testing.T) {
			if got, err := ReadTerminals(strings.NewReader(bad)); err == nil || got != nil {
				t.Fatalf("invalid journal read as %+v, err = %v", got, err)
			}
		})
	}
}

func TestReadTerminalsRejectsSchemalessJournal(t *testing.T) {
	const legacy = `{"producer":17,"attempt":1,"clock_domain":3,"start_ns":0,"finish_ns":15,"disposition":3}`
	if got, err := ReadTerminals(strings.NewReader(legacy + "\n")); err == nil || got != nil {
		t.Fatalf("schemaless terminal = %+v, err = %v", got, err)
	}
}

func TestCutSidecarRoundTripsAndRejectsIncompleteEvidence(t *testing.T) {
	cut := Cut{
		Producer: testProducer,
		Counts:   Counts{Offered: 1, Sampled: 1, Emitted: 1, Drained: 1},
		Window:   SequenceWindow{First: 1, Last: 2, SealedSequences: []uint64{1}},
		Rows:     []Record{{Producer: testProducer, Ordinal: 1, Boundary: boundary(2)}},
	}
	var archive bytes.Buffer
	if err := WriteCut(&archive, cut); err != nil {
		t.Fatal(err)
	}
	if got, err := ReadCut(bytes.NewReader(archive.Bytes())); err != nil || !reflect.DeepEqual(got, cut) {
		t.Fatalf("round trip = %+v, err = %v", got, err)
	}
	valid := archive.String()
	lines := strings.Split(strings.TrimSuffix(valid, "\n"), "\n")
	wantKeys := []struct{ kind, key string }{
		{"header", "cut:17:1"},
		{"sealed_sequence", "cut:17:1:sequence:1"},
		{"record", "cut:17:1:sequence:2"},
	}
	if len(lines) != len(wantKeys) {
		t.Fatalf("sidecar has %d rows, want %d", len(lines), len(wantKeys))
	}
	for i, want := range wantKeys {
		var row struct {
			Schema   string `json:"schema"`
			Kind     string `json:"kind"`
			RowKey   string `json:"row_key"`
			Producer uint64 `json:"producer"`
		}
		if err := json.Unmarshal([]byte(lines[i]), &row); err != nil || row.Schema != "viewpoint.capture.cut.v1" ||
			row.Kind != want.kind || row.RowKey != want.key || row.Producer != testProducer {
			t.Fatalf("archive row %d = %s, err = %v", i, lines[i], err)
		}
	}
	for name, bad := range map[string]string{
		"partial_record": strings.TrimSuffix(valid, "\n"),
		"omitted_record": valid[:strings.LastIndex(strings.TrimSuffix(valid, "\n"), "\n")+1],
		"missing_count":  strings.Replace(valid, `"unsampled":0,`, "", 1),
		"duplicate_tick": strings.Replace(valid, `"tick_ns":0`, `"tick_ns":1,"tick_ns":0`, 1),
		"surplus_record": valid + lines[2] + "\n",
		"missing_key":    strings.Replace(valid, `"row_key":"cut:17:1:sequence:2",`, "", 1),
		"foreign_cut":    strings.Replace(valid, `"cut:17:1:sequence:2"`, `"cut:17:4:sequence:2"`, 1),
		"duplicate_key":  strings.Replace(valid, `"cut:17:1:sequence:2"`, `"cut:17:1:sequence:1"`, 1),
		"foreign_seal":   strings.Replace(valid, `"producer":17,"sealed_sequence":1`, `"producer":18,"sealed_sequence":1`, 1),
		"wrong_kind":     strings.Replace(valid, `"kind":"record"`, `"kind":"sealed_sequence"`, 1),
	} {
		t.Run(name, func(t *testing.T) {
			if _, err := ReadCut(strings.NewReader(bad)); err == nil {
				t.Fatal("invalid cut was accepted")
			}
		})
	}
	cut.Counts.Drained = 0
	if err := WriteCut(io.Discard, cut); err == nil {
		t.Fatal("undrained cut was published")
	}
}

func TestParallelOffersAndDrainPreserveQueueCapacityAndCounters(t *testing.T) {
	for _, capacity := range []int{1, 3, 64} {
		t.Run(strconv.Itoa(capacity), func(t *testing.T) {
			recorder := newTestRecorder(t, capacity)
			const producers, offers = 6, 257
			var workers sync.WaitGroup
			done := make(chan struct{})
			drained := make(chan []Record, 1)
			go func() {
				batch := make([]Record, capacity+1)
				var rows []Record
				for {
					rows = append(rows, batch[:recorder.Drain(batch)]...)
					select {
					case <-done:
						drained <- append(rows, batch[:recorder.Drain(batch)]...)
						return
					default:
						runtime.Gosched()
					}
				}
			}()
			var emitted, dropped, unsampled atomic.Uint64
			for producer := 0; producer < producers; producer++ {
				workers.Add(1)
				go func() {
					defer workers.Done()
					for i := 0; i < offers; i++ {
						seq := uint64(producer*offers + i + 1)
						switch recorder.Offer(boundary(seq), i%3 != 0) {
						case Emitted:
							emitted.Add(1)
						case Dropped:
							dropped.Add(1)
						case Unsampled:
							unsampled.Add(1)
						default:
							t.Error("unexpected sealed offer")
						}
					}
				}()
			}
			workers.Wait()
			recorder.Seal()
			close(done)
			rows := <-drained
			result := recorder.Reconcile(rows, SequenceWindow{First: 1, Last: producers * offers})
			want := Counts{Offered: producers * offers, Unsampled: unsampled.Load(),
				Sampled: emitted.Load() + dropped.Load(), Emitted: emitted.Load(),
				Dropped: dropped.Load(), Drained: uint64(len(rows))}
			if result.Disposition == InvalidReplay || result.Disposition == PendingDrain || result.Counts != want {
				t.Fatalf("concurrent replay = %+v, want counts %+v", result, want)
			}
		})
	}
}

func BenchmarkReplayCut(b *testing.B) {
	const size = 48_000
	counts := Counts{Offered: size, Sampled: size, Emitted: size, Drained: size}
	window := SequenceWindow{First: 1, Last: size}
	rows := make([]Record, size)
	for i := range rows {
		sequence := uint64(i + 1)
		rows[i] = Record{Producer: testProducer, Ordinal: sequence, Boundary: boundary(sequence)}
	}
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if result := ReplayCut(testProducer, counts, rows, window); !result.ExactAttribution {
			b.Fatal(result.Disposition)
		}
	}
}

// BenchmarkOffer separates the unselected path from a full collector and a
// live drain. Report accepted offers to show the pressure in each run.
func BenchmarkOffer(b *testing.B) {
	b.Run("Unsampled", func(b *testing.B) {
		recorder, _ := NewRecorder(testProducer, 256)
		event := boundary(1)
		b.ReportAllocs()
		b.ResetTimer()
		for i := 0; i < b.N; i++ {
			recorder.Offer(event, false)
		}
	})
	b.Run("Emitted", func(b *testing.B) {
		recorder, _ := NewRecorder(testProducer, 256)
		event := boundary(1)
		var batch [256]Record
		b.ReportAllocs()
		b.ResetTimer()
		for i := 0; i < b.N; i++ {
			if recorder.Offer(event, true) != Emitted {
				b.Fatal("serial offer dropped")
			}
			if i%len(batch) == len(batch)-1 {
				recorder.Drain(batch[:])
			}
		}
	})
	b.Run("MAINSerial", func(b *testing.B) {
		recorder, _ := NewRecorder(testProducer, 256)
		event := boundary(1)
		var batch [256]Record
		b.ReportAllocs()
		b.ResetTimer()
		for i := 0; i < b.N; i++ {
			if recorder.OfferMAIN(uint64(i+1), event) == Dropped {
				b.Fatal("serial MAIN milestone dropped")
			}
			if (i+1)%(len(batch)*mainScopeStride) == 0 {
				recorder.Drain(batch[:])
			}
		}
	})
	for _, mode := range []struct {
		name   string
		stride int
	}{
		{"ContendedEmitted", 1},
		{"MAINContendedEmitted", mainScopeStride},
	} {
		b.Run(mode.name, func(b *testing.B) {
			const workers, capacity = 8, 2048
			recorder, _ := NewRecorder(testProducer, capacity)
			event := boundary(1)
			batch := make([]Record, capacity)
			var pending sync.WaitGroup
			var starts [workers]chan int
			for i := range starts {
				starts[i] = make(chan int, 1)
				go func(start <-chan int) {
					for count := range start {
						if mode.stride == 1 {
							for i := 0; i < count; i++ {
								recorder.Offer(event, true)
							}
						} else {
							for i := 0; i < count; i++ {
								recorder.OfferMAIN(uint64(i+1), event)
							}
						}
						pending.Done()
					}
				}(starts[i])
			}
			defer func() {
				for _, start := range starts {
					close(start)
				}
			}()
			b.ReportAllocs()
			b.ResetTimer()
			for remaining := b.N; remaining > 0; {
				// Full batches align every worker's scope count with the
				// sampling stride and produce exactly one queue's worth.
				count := min(remaining, capacity*mode.stride)
				pending.Add(workers)
				var want int
				for i, start := range starts {
					workerCount := (count + i) / workers
					start <- workerCount
					want += (workerCount + mode.stride - 1) / mode.stride
				}
				pending.Wait()
				if n := recorder.Drain(batch); n != want {
					b.Fatalf("contended drain %d, want %d", n, want)
				}
				remaining -= count
			}
		})
	}
	for _, mode := range []struct {
		name      string
		liveDrain bool
		main      bool
	}{
		{"ContendedFull", false, false},
		{"Contended", true, false},
		{"MAINContended", true, true},
	} {
		b.Run(mode.name, func(b *testing.B) {
			recorder, _ := NewRecorder(testProducer, 256)
			event := boundary(1)
			if !mode.liveDrain {
				for i := 0; i < 256; i++ {
					recorder.Offer(event, true)
				}
			}
			done, drained := make(chan struct{}), make(chan uint64, 1)
			if mode.liveDrain {
				go func() {
					var batch [256]Record
					var total uint64
					for {
						total += uint64(recorder.Drain(batch[:]))
						select {
						case <-done:
							drained <- total + uint64(recorder.Drain(batch[:]))
							return
						default:
							runtime.Gosched()
						}
					}
				}()
			}
			b.ReportAllocs()
			b.ResetTimer()
			unit := "emitted/offer"
			if mode.main {
				unit = "emitted/scope"
				b.RunParallel(func(pb *testing.PB) {
					var scope uint64
					for pb.Next() {
						scope++
						recorder.OfferMAIN(scope, event)
					}
				})
			} else {
				b.RunParallel(func(pb *testing.PB) {
					for pb.Next() {
						recorder.Offer(event, true)
					}
				})
			}
			b.StopTimer()
			if mode.liveDrain {
				close(done)
				b.ReportMetric(float64(<-drained)/float64(b.N), unit)
			}
		})
	}
}
