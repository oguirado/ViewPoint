package capture

import (
	"bufio"
	"bytes"
	"cmp"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"slices"
	"strconv"
	"sync"
	"sync/atomic"
)

// Boundary is an allowlisted native event. IDs are opaque numeric keys bound
// by the owner. TickNS is monotonic within ClockDomain, which the producer
// assigns. CounterValid distinguishes an observed zero from a missing counter.
type Boundary struct {
	Attempt      uint64 `json:"attempt"`
	Sequence     uint64 `json:"sequence"`
	TickNS       uint64 `json:"tick_ns"`
	Counter      uint64 `json:"counter"`
	ClockDomain  uint32 `json:"clock_domain"`
	Stage        uint16 `json:"stage"`
	CounterValid bool   `json:"counter_valid"`
}

// Record carries both the native sequence and the recorder's ordinal. The
// ordinal includes skipped and dropped offers. Concurrent offers can drain
// in a different order from either sequence.
type Record struct {
	Producer uint64   `json:"producer"`
	Ordinal  uint64   `json:"ordinal"`
	Boundary Boundary `json:"boundary"`
}

type OfferResult uint8

const (
	Sealed OfferResult = iota
	Unsampled
	Emitted
	Dropped
)

// Recorder is one bounded queue per native producer stream. Create a fresh
// recorder for each closed cut. Use by pointer after NewRecorder.
type Recorder struct {
	producer uint64
	queue    chan Record

	// Only Seal uses the write lock. TryRLock keeps a pending seal from
	// making an optional producer wait.
	gate   sync.RWMutex
	sealed bool

	stats offerCounts

	// The drain and replay snapshot share this lock. Offer never takes it.
	drainMu sync.Mutex
	drained uint64
}

func NewRecorder(producer uint64, capacity int) (*Recorder, error) {
	if producer == 0 || capacity <= 0 {
		return nil, errors.New("a producer ID and positive queue capacity are required")
	}
	return &Recorder{producer: producer, queue: make(chan Record, capacity)}, nil
}

const mainScopeStride = 64

// OfferMAIN records one coarse milestone per 64 routine MAIN scopes. The
// owner assigns a positive scope ordinal before observing the outcome and a
// separate native sequence to each milestone. The cut window covers that
// milestone stream. Skipped scopes never enter recorder counters and are
// still part of the owner's independent work and overhead denominator.
func (r *Recorder) OfferMAIN(scopeOrdinal uint64, milestone Boundary) OfferResult {
	if scopeOrdinal%mainScopeStride != 1 {
		return Unsampled
	}
	return r.Offer(milestone, true)
}

// Offer never waits for queue space or collector I/O. selected is the result
// of the caller's sampling decision, made independently of the outcome.
// A caller that includes an in-flight Sealed result in its closed native
// window supplies that result's sequence in SequenceWindow.SealedSequences.
func (r *Recorder) Offer(boundary Boundary, selected bool) OfferResult {
	if !r.gate.TryRLock() {
		return Sealed
	}
	defer r.gate.RUnlock()
	if r.sealed {
		return Sealed
	}

	ordinal := r.stats.offered.Add(1)
	if !selected {
		r.stats.unsampled.Add(1)
		return Unsampled
	}

	record := Record{Producer: r.producer, Ordinal: ordinal, Boundary: boundary}
	select {
	case r.queue <- record:
		return Emitted
	default:
		r.stats.dropped.Add(1)
		return Dropped
	}
}

// Seal ends optional collection and leaves buffered records available.
func (r *Recorder) Seal() {
	r.gate.Lock()
	defer r.gate.Unlock()
	if !r.sealed {
		close(r.queue)
		r.sealed = true
	}
}

// Drain copies available records into caller-owned storage and returns the
// number copied. The caller can write the batch after this method returns.
func (r *Recorder) Drain(dst []Record) int {
	r.drainMu.Lock()
	defer r.drainMu.Unlock()
	for i := range dst {
		select {
		case record, ok := <-r.queue:
			if ok {
				dst[i] = record
				continue
			}
		default:
		}
		r.drained += uint64(i)
		return i
	}
	r.drained += uint64(len(dst))
	return len(dst)
}

// SequenceWindow is the inclusive native sequence range of an independently
// closed producer cut. The zero value represents an empty cut. SealedSequences
// lists native sequences within that range whose Offer returned Sealed. The
// caller collects them from concurrent producers outside the optional queue.
type SequenceWindow struct {
	First           uint64   `json:"first"`
	Last            uint64   `json:"last"`
	SealedSequences []uint64 `json:"sealed_sequences,omitempty"`
}

type Counts struct {
	Offered   uint64 `json:"offered"`
	Unsampled uint64 `json:"unsampled"`
	Sampled   uint64 `json:"sampled"`
	Emitted   uint64 `json:"emitted"`
	Dropped   uint64 `json:"dropped"`
	Drained   uint64 `json:"drained"`
}

type offerCounts struct {
	offered   atomic.Uint64
	unsampled atomic.Uint64
	dropped   atomic.Uint64
}

func (c *offerCounts) snapshot(drained uint64) Counts {
	offered := c.offered.Load()
	unsampled := c.unsampled.Load()
	dropped := c.dropped.Load()
	sampled := offered - unsampled
	return Counts{
		Offered: offered, Unsampled: unsampled, Sampled: sampled,
		Emitted: sampled - dropped, Dropped: dropped, Drained: drained,
	}
}

type Replay struct {
	Counts
	MissingOrdinals    uint64            `json:"missing_ordinals"`
	SealExcluded       uint64            `json:"seal_excluded"`
	Disposition        ReplayDisposition `json:"disposition"`
	SampledAttribution bool              `json:"sampled_attribution"`
	ExactAttribution   bool              `json:"exact_attribution"`
}

type ReplayDisposition string

const (
	OpenCut          ReplayDisposition = "OPEN_CUT"
	PendingDrain     ReplayDisposition = "PENDING_DRAIN"
	InvalidReplay    ReplayDisposition = "INVALID_REPLAY"
	Overflow         ReplayDisposition = "OVERFLOW"
	NoSampledRecords ReplayDisposition = "NO_SAMPLED_RECORDS"
	CompleteReplay   ReplayDisposition = "COMPLETE"
)

// Reconcile verifies all drained rows of a sealed cut after its final drain.
// A drop withholds attribution for the entire producer cut, since the missing
// boundary may have belonged to any attempt in it. Planned sampling permits
// attribution within the recorded sample and leaves full-cut attribution off.
func (r *Recorder) Reconcile(rows []Record, window SequenceWindow) Replay {
	r.gate.RLock()
	sealed := r.sealed
	r.gate.RUnlock()
	if !sealed {
		return Replay{Disposition: OpenCut}
	}

	r.drainMu.Lock()
	counts := r.stats.snapshot(r.drained)
	r.drainMu.Unlock()
	return ReplayCut(r.producer, counts, rows, window)
}

// ReplayCut verifies a sealed cut from its saved rows, final counters and
// independent native window. Verify their custody before calling ReplayCut.
// Attribution against the independent work witness uses ReplayCutWithTerminals.
func ReplayCut(producer uint64, counts Counts, rows []Record, window SequenceWindow) Replay {
	replay := Replay{Counts: counts, Disposition: InvalidReplay}
	if producer == 0 || counts.Unsampled > counts.Offered || counts.Sampled != counts.Offered-counts.Unsampled ||
		counts.Dropped > counts.Sampled || counts.Emitted != counts.Sampled-counts.Dropped ||
		counts.Drained > counts.Emitted {
		return replay
	}
	if counts.Drained != counts.Emitted {
		replay.Disposition = PendingDrain
		return replay
	}

	if uint64(len(rows)) != counts.Drained || !matchesWindow(window, counts.Offered) ||
		!validRows(rows, producer, counts.Offered, window) {
		return replay
	}

	replay.MissingOrdinals = counts.Offered - uint64(len(rows))
	replay.SealExcluded = uint64(len(window.SealedSequences))
	switch {
	case counts.Dropped != 0:
		replay.Disposition = Overflow
	case counts.Emitted == 0:
		replay.Disposition = NoSampledRecords
	default:
		replay.Disposition = CompleteReplay
		replay.SampledAttribution = true
		replay.ExactAttribution = counts.Unsampled == 0 && replay.SealExcluded == 0
	}
	return replay
}

func matchesWindow(window SequenceWindow, offered uint64) bool {
	excluded := uint64(len(window.SealedSequences))
	if window.First == 0 {
		return window.Last == 0 && offered == 0 && excluded == 0
	}
	if window.Last < window.First {
		return false
	}
	if offered == 0 && excluded == 0 {
		return true // A native window can exist with optional capture disabled.
	}
	width := window.Last - window.First + 1
	return excluded <= width && offered == width-excluded
}

const maxDenseWindow = 4_194_304

type seenIndices struct {
	bits   []uint64
	sparse map[uint64]struct{}
}

func (seen seenIndices) add(index uint64) bool {
	if seen.bits != nil {
		word, mask := &seen.bits[index/64], uint64(1)<<(index%64)
		fresh := *word&mask == 0
		*word |= mask
		return fresh
	}
	_, repeated := seen.sparse[index]
	seen.sparse[index] = struct{}{}
	return !repeated
}

func replayIndices(offered, width uint64, rows, excluded int) (seenIndices, seenIndices) {
	// Each compact window needs at most two bits per native sequence.
	// Use sparse storage when the window is large or little was observed.
	if width <= maxDenseWindow {
		ordinalWords, sequenceWords := (offered+63)/64, (width+63)/64
		if ordinalWords <= uint64(rows) && sequenceWords <= uint64(rows)+uint64(excluded) {
			bits := make([]uint64, ordinalWords+sequenceWords)
			return seenIndices{bits: bits[:ordinalWords]}, seenIndices{bits: bits[ordinalWords:]}
		}
	}
	return seenIndices{sparse: make(map[uint64]struct{}, rows)},
		seenIndices{sparse: make(map[uint64]struct{}, rows+excluded)}
}

func validRows(rows []Record, producer, offered uint64, window SequenceWindow) bool {
	if len(rows) == 0 && len(window.SealedSequences) == 0 {
		return true
	}
	width := window.Last - window.First + 1
	ordinals, sequences := replayIndices(offered, width, len(rows), len(window.SealedSequences))
	for _, sequence := range window.SealedSequences {
		if sequence < window.First || sequence > window.Last || !sequences.add(sequence-window.First) {
			return false
		}
	}

	ordered := true
	var previous uint64
	for _, row := range rows {
		boundary := row.Boundary
		if row.Producer != producer || row.Ordinal == 0 || row.Ordinal > offered ||
			boundary.Sequence < window.First || boundary.Sequence > window.Last ||
			boundary.Attempt == 0 || boundary.ClockDomain == 0 || boundary.Stage == 0 ||
			(!boundary.CounterValid && boundary.Counter != 0) ||
			!ordinals.add(row.Ordinal-1) || !sequences.add(boundary.Sequence-window.First) {
			return false
		}
		ordered = ordered && boundary.Sequence > previous
		previous = boundary.Sequence
	}
	if ordered {
		return monotonicTicks(len(rows), func(i int) Boundary { return rows[i].Boundary })
	}
	bySequence := make([]*Record, len(rows))
	for i := range rows {
		bySequence[i] = &rows[i]
	}
	slices.SortFunc(bySequence, func(left, right *Record) int {
		return cmp.Compare(left.Boundary.Sequence, right.Boundary.Sequence)
	})
	return monotonicTicks(len(rows), func(i int) Boundary { return bySequence[i].Boundary })
}

func monotonicTicks(length int, boundaryAt func(int) Boundary) bool {
	type attemptClock struct {
		attempt uint64
		clock   uint32
	}
	latest := make(map[attemptClock]uint64)
	for i := 0; i < length; i++ {
		boundary := boundaryAt(i)
		key := attemptClock{boundary.Attempt, boundary.ClockDomain}
		if boundary.TickNS < latest[key] {
			return false
		}
		latest[key] = boundary.TickNS
	}
	return true
}

// Cut is the sealed optional evidence. The terminal journal has separate
// ownership and durability and is joined only after both sources are closed.
type Cut struct {
	Producer uint64
	Counts   Counts
	Window   SequenceWindow
	Rows     []Record
}

const cutSchema = "viewpoint.capture.cut.v1"

type cutRowIdentity struct {
	Schema string `json:"schema"`
	Kind   string `json:"kind"`
	RowKey string `json:"row_key"`
}

type cutHeader struct {
	cutRowIdentity
	Producer    uint64 `json:"producer"`
	Counts      Counts `json:"counts"`
	First       uint64 `json:"first"`
	Last        uint64 `json:"last"`
	SealedCount uint64 `json:"sealed_count"`
}

type sealedSequence struct {
	cutRowIdentity
	Producer uint64 `json:"producer"`
	Sequence uint64 `json:"sealed_sequence"`
}

type cutRecord struct {
	cutRowIdentity
	Record
}

func cutKey(producer, first uint64) string {
	return "cut:" + strconv.FormatUint(producer, 10) + ":" + strconv.FormatUint(first, 10)
}

func cutSequenceKey(key string, sequence uint64) string {
	return key + ":sequence:" + strconv.FormatUint(sequence, 10)
}

// WriteCut writes a versioned JSONL header, seal exclusions, and record rows
// in buffered batches after the final drain. The caller owns publication and
// durable storage of the sidecar. The keys bind rows to the producer's native
// cut start and share one identity per sequence across records and exclusions.
func WriteCut(dst io.Writer, cut Cut) error {
	if !serializableCut(cut) {
		return errors.New("invalid or undrained capture cut")
	}
	writer := bufio.NewWriter(dst)
	encoder := json.NewEncoder(writer)
	key := cutKey(cut.Producer, cut.Window.First)
	header := cutHeader{
		cutRowIdentity: cutRowIdentity{cutSchema, "header", key},
		Producer:       cut.Producer, Counts: cut.Counts,
		First: cut.Window.First, Last: cut.Window.Last, SealedCount: uint64(len(cut.Window.SealedSequences)),
	}
	if err := encoder.Encode(header); err != nil {
		return err
	}
	for _, sequence := range cut.Window.SealedSequences {
		row := sealedSequence{
			cutRowIdentity: cutRowIdentity{cutSchema, "sealed_sequence", cutSequenceKey(key, sequence)},
			Producer:       cut.Producer, Sequence: sequence,
		}
		if err := encoder.Encode(row); err != nil {
			return err
		}
	}
	for _, record := range cut.Rows {
		row := cutRecord{
			cutRowIdentity: cutRowIdentity{cutSchema, "record", cutSequenceKey(key, record.Boundary.Sequence)},
			Record:         record,
		}
		if err := encoder.Encode(row); err != nil {
			return err
		}
	}
	return writer.Flush()
}

// ReadCut decodes a closed optional sidecar and checks replay parity. It
// rejects truncated rows, invalid counters and surplus rows.
func ReadCut(src io.Reader) (Cut, error) {
	reader := bufio.NewReader(src)
	var header cutHeader
	if err := readJSONLine(reader, &header, cutHeaderFields); err != nil {
		return Cut{}, fmt.Errorf("capture cut header: %w", err)
	}
	key := cutKey(header.Producer, header.First)
	if header.cutRowIdentity != (cutRowIdentity{cutSchema, "header", key}) {
		return Cut{}, errors.New("invalid capture cut header identity")
	}
	cut := Cut{
		Producer: header.Producer, Counts: header.Counts,
		Window: SequenceWindow{First: header.First, Last: header.Last},
	}
	for i := uint64(0); i < header.SealedCount; i++ {
		var excluded sealedSequence
		if err := readJSONLine(reader, &excluded, sealFields); err != nil {
			return Cut{}, fmt.Errorf("capture cut seal exclusion: %w", err)
		}
		if excluded.Producer != header.Producer ||
			excluded.cutRowIdentity != (cutRowIdentity{cutSchema, "sealed_sequence", cutSequenceKey(key, excluded.Sequence)}) {
			return Cut{}, errors.New("invalid capture cut seal exclusion identity")
		}
		cut.Window.SealedSequences = append(cut.Window.SealedSequences, excluded.Sequence)
	}
	for {
		var row cutRecord
		err := readJSONLine(reader, &row, recordFields)
		if err == io.EOF {
			break
		}
		if err != nil {
			return Cut{}, fmt.Errorf("capture cut record: %w", err)
		}
		if uint64(len(cut.Rows)) == header.Counts.Drained {
			return Cut{}, errors.New("surplus capture cut record")
		}
		if row.cutRowIdentity != (cutRowIdentity{cutSchema, "record", cutSequenceKey(key, row.Boundary.Sequence)}) {
			return Cut{}, errors.New("invalid capture cut record identity")
		}
		cut.Rows = append(cut.Rows, row.Record)
	}
	if !serializableCut(cut) {
		return Cut{}, errors.New("invalid or undrained capture cut")
	}
	return cut, nil
}

func serializableCut(cut Cut) bool {
	disposition := ReplayCut(cut.Producer, cut.Counts, cut.Rows, cut.Window).Disposition
	return disposition != InvalidReplay && disposition != PendingDrain
}

func readJSONLine(reader *bufio.Reader, dest any, fields jsonFields) error {
	// Every native row contains only bounded scalars. ReadSlice bounds the
	// space consumed by malformed input without buffering the entire sidecar.
	line, err := reader.ReadSlice('\n')
	if err == io.EOF && len(line) > 0 {
		return io.ErrUnexpectedEOF
	}
	if err != nil {
		return err
	}
	if fields != nil {
		if err := fields.validate(line); err != nil {
			return fmt.Errorf("invalid JSONL fields: %w", err)
		}
	}
	if err := json.Unmarshal(line, dest); err != nil {
		return fmt.Errorf("invalid JSONL row: %w", err)
	}
	return nil
}

type jsonFields map[string]jsonFields

var cutHeaderFields = jsonFields{
	"schema": nil, "kind": nil, "row_key": nil, "producer": nil,
	"first": nil, "last": nil, "sealed_count": nil,
	"counts": {"offered": nil, "unsampled": nil, "sampled": nil, "emitted": nil, "dropped": nil, "drained": nil},
}
var sealFields = jsonFields{
	"schema": nil, "kind": nil, "row_key": nil, "producer": nil, "sealed_sequence": nil,
}
var recordFields = jsonFields{
	"schema": nil, "kind": nil, "row_key": nil, "producer": nil, "ordinal": nil,
	"boundary": {"attempt": nil, "sequence": nil, "tick_ns": nil, "counter": nil,
		"clock_domain": nil, "stage": nil, "counter_valid": nil},
}
var terminalFields = jsonFields{
	"schema": nil, "producer": nil, "attempt": nil, "clock_domain": nil,
	"start_ns": nil, "finish_ns": nil, "disposition": nil,
}

// Check required fields before decoding. Go's normal struct decoder otherwise
// treats omitted/null scalars as zero and permits duplicate or case-varied keys.
func (fields jsonFields) validate(row []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(row))
	open, err := decoder.Token()
	if err != nil || open != json.Delim('{') {
		return errors.New("capture row must be an object")
	}
	seen := make(map[string]struct{}, len(fields))
	for decoder.More() {
		token, err := decoder.Token()
		if err != nil {
			return err
		}
		key := token.(string)
		nested, known := fields[key]
		_, repeated := seen[key]
		if !known || repeated {
			return errors.New("unknown or duplicate capture field")
		}
		var value json.RawMessage
		if err := decoder.Decode(&value); err != nil {
			return err
		}
		if bytes.Equal(value, []byte("null")) {
			return errors.New("null capture field")
		}
		if nested != nil {
			if err := nested.validate(value); err != nil {
				return err
			}
		}
		seen[key] = struct{}{}
	}
	if len(seen) != len(fields) {
		return errors.New("missing capture field")
	}
	return nil
}

type TerminalDisposition string

const (
	Completed TerminalDisposition = "COMPLETED"
	Failed    TerminalDisposition = "FAILED"
	Stopped   TerminalDisposition = "STOPPED"
	Censored  TerminalDisposition = "CENSORED"
)

const terminalSchema = "viewpoint.capture.terminal.v1"

// Terminal is the outer work witness, supplied by the authorized caller. Its
// timestamps and disposition are independent of optional collection.
type Terminal struct {
	Producer    uint64              `json:"producer"`
	Attempt     uint64              `json:"attempt"`
	ClockDomain uint32              `json:"clock_domain"`
	StartNS     uint64              `json:"start_ns"`
	FinishNS    uint64              `json:"finish_ns"`
	Disposition TerminalDisposition `json:"disposition"`
}

func (terminal Terminal) valid() bool {
	if terminal.Producer == 0 || terminal.Attempt == 0 || terminal.ClockDomain == 0 ||
		terminal.FinishNS < terminal.StartNS {
		return false
	}
	switch terminal.Disposition {
	case Completed, Failed, Stopped, Censored:
		return true
	default:
		return false
	}
}

func (terminal Terminal) appendJSON(row []byte) []byte {
	row = append(row, `{"schema":"`+terminalSchema+`","producer":`...)
	row = strconv.AppendUint(row, terminal.Producer, 10)
	row = append(row, `,"attempt":`...)
	row = strconv.AppendUint(row, terminal.Attempt, 10)
	row = append(row, `,"clock_domain":`...)
	row = strconv.AppendUint(row, uint64(terminal.ClockDomain), 10)
	row = append(row, `,"start_ns":`...)
	row = strconv.AppendUint(row, terminal.StartNS, 10)
	row = append(row, `,"finish_ns":`...)
	row = strconv.AppendUint(row, terminal.FinishNS, 10)
	row = append(row, `,"disposition":`...)
	row = strconv.AppendQuote(row, string(terminal.Disposition))
	return append(row, '}')
}

func (terminal Terminal) MarshalJSON() ([]byte, error) {
	if !terminal.valid() {
		return nil, errors.New("invalid mandatory terminal")
	}
	return terminal.appendJSON(nil), nil
}

func (terminal *Terminal) UnmarshalJSON(row []byte) error {
	if err := terminalFields.validate(row); err != nil {
		return err
	}
	type terminalScalars Terminal
	var wire struct {
		Schema string `json:"schema"`
		terminalScalars
	}
	if err := json.Unmarshal(row, &wire); err != nil {
		return err
	}
	if wire.Schema != terminalSchema {
		return errors.New("unknown mandatory terminal schema")
	}
	result := Terminal(wire.terminalScalars)
	if !result.valid() {
		return errors.New("invalid mandatory terminal")
	}
	*terminal = result
	return nil
}

// ReadTerminals reads a closed mandatory journal, rejecting partial final
// lines. Authenticate its source before using the rows as work witnesses.
func ReadTerminals(src io.Reader) ([]Terminal, error) {
	reader := bufio.NewReader(src)
	var rows []Terminal
	for {
		var row Terminal
		err := readJSONLine(reader, &row, nil)
		if err == io.EOF {
			return rows, nil
		}
		if err != nil {
			return nil, fmt.Errorf("mandatory terminal row: %w", err)
		}
		rows = append(rows, row)
	}
}

// ReplayCutWithTerminals joins each supplied terminal and emitted boundary.
// Use ReplayAssignedCut when the result must also prove roster completeness.
func ReplayCutWithTerminals(producer uint64, counts Counts, rows []Record, window SequenceWindow, terminals []Terminal) Replay {
	return replayWithTerminals(producer, counts, rows, window, terminals, nil)
}

// ReplayAssignedCut requires the independent roster for this producer cut,
// including attempts with optional capture disabled. A nil roster is invalid.
func ReplayAssignedCut(producer uint64, counts Counts, rows []Record, window SequenceWindow, terminals []Terminal, assigned []uint64) Replay {
	if assigned == nil {
		return Replay{Counts: counts, Disposition: InvalidReplay}
	}
	return replayWithTerminals(producer, counts, rows, window, terminals, assigned)
}

func replayWithTerminals(producer uint64, counts Counts, rows []Record, window SequenceWindow, terminals []Terminal, assigned []uint64) Replay {
	replay := ReplayCut(producer, counts, rows, window)
	if replay.Disposition == InvalidReplay || replay.Disposition == PendingDrain {
		return replay
	}
	if !validTerminalJoin(producer, rows, window, terminals, assigned) {
		replay.Disposition = InvalidReplay
		replay.SampledAttribution = false
		replay.ExactAttribution = false
	}
	return replay
}

func validTerminalJoin(producer uint64, rows []Record, window SequenceWindow, terminals []Terminal, assigned []uint64) bool {
	if window.First != 0 && len(terminals) == 0 {
		return false
	}
	byAttempt := make(map[uint64]Terminal, len(terminals))
	for _, terminal := range terminals {
		if !terminal.valid() || terminal.Producer != producer {
			return false
		}
		if _, repeated := byAttempt[terminal.Attempt]; repeated {
			return false
		}
		byAttempt[terminal.Attempt] = terminal
	}
	for _, row := range rows {
		boundary := row.Boundary
		terminal, present := byAttempt[boundary.Attempt]
		if !present || terminal.ClockDomain != boundary.ClockDomain ||
			boundary.TickNS < terminal.StartNS || boundary.TickNS > terminal.FinishNS {
			return false
		}
	}
	if assigned != nil {
		if len(assigned) != len(byAttempt) {
			return false
		}
		for _, attempt := range assigned {
			if _, found := byAttempt[attempt]; !found {
				return false
			}
			delete(byAttempt, attempt)
		}
	}
	return true
}

type DurableWriter interface {
	io.Writer
	Sync() error
}

// AppendTerminal writes one typed JSONL row to a separately owned, durably
// created mandatory journal already open for append. The owner serializes
// writes and handles persistence errors through its stop and recovery protocol.
func AppendTerminal(dst DurableWriter, terminal Terminal) error {
	if !terminal.valid() {
		return errors.New("invalid mandatory terminal")
	}
	var buffer [256]byte
	row := append(terminal.appendJSON(buffer[:0]), '\n')
	n, err := dst.Write(row)
	if err != nil {
		return err
	}
	if n != len(row) {
		return io.ErrShortWrite
	}
	return dst.Sync()
}
